"""Ingest pipeline orchestration: OCR -> extract -> validate -> persist + audit."""
import time
from uuid import UUID

from app.db.session import SessionLocal
from app.models import AuditLog, Record
from app.services import duplicates, extractor, ocr, validation
from app.services.queries import denormalize


def run_pipeline(record_id: UUID, data: bytes, ext: str) -> None:
    """Process an uploaded document end to end for an existing record row.

    Self-contained: loads the record through its own SessionLocal so it can
    run from a background worker as well as inline from the upload route.
    On OCR failure the record is marked ``failed_ocr`` + audited, then the
    OCR error is re-raised so the synchronous upload route can surface it
    (V1 semantics: 422 unreadable, 503 engine missing); the background
    caller (``_run_pipeline_bg`` in the records route) catches and logs it.
    Any non-OCR crash downstream (extractor/validation) is also terminal:
    the record is failed + audited and the function returns, so a
    background run never leaves a ``processing`` zombie.
    """
    db = SessionLocal()
    try:
        record = db.get(Record, record_id)
        if record is None:
            return
        started = time.perf_counter()
        try:
            result = ocr.ocr_bytes(data, ext)
        except ocr.OcrUnavailableError as exc:
            _fail(db, record, str(exc)); db.commit(); raise
        except (ocr.OcrUnreadableError, ocr.UnsupportedFileError) as exc:
            _fail(db, record, str(exc)); db.commit(); raise

        try:
            extraction = extractor.extract_fields(result.text)
            outcome = validation.validate(extraction, result.words)
        except Exception as exc:  # noqa: BLE001 — background safety net
            _fail(db, record, f"pipeline error: {exc.__class__.__name__}: {exc}")
            db.commit()
            return
        elapsed_ms = int((time.perf_counter() - started) * 1000)

        record.ocr_engine = result.engine
        record.ocr_language = result.language
        record.ocr_language_requested = result.language_requested
        record.ocr_preprocessing = list(result.preprocessing or [])
        record.raw_text = result.text
        record.fields = outcome.fields
        record.average_confidence = outcome.average_confidence
        record.validation_status = outcome.status
        record.validation_report = outcome.report()
        record.pipeline_ms = elapsed_ms
        denormalize(record, extraction.fields)

        db.add(AuditLog(record_id=record.id, event="ocr_completed", details={
            "ocr_engine": result.engine,
            "ocr_language_used": result.language,
            "ocr_language_requested": result.language_requested,
            "language_fallback": result.language_fallback,
            "preprocessing": record.ocr_preprocessing,
            "pages": result.pages,
            "fields_found": sorted(extraction.found()),
            "average_confidence": round(outcome.average_confidence, 1),
            "validation_status": outcome.status,
            "pipeline_ms": elapsed_ms,
        }))
        db.commit()

        dup = duplicates.find_duplicate(db, record)
        if dup is not None:
            duplicates.flag_duplicate(db, record, dup)
            db.commit()
    finally:
        db.close()


def _fail(db, record: Record, reason: str) -> None:
    record.validation_status = "failed_ocr"
    record.average_confidence = 0.0
    db.add(AuditLog(record_id=record.id, event="ocr_failed", details={"reason": reason}))
