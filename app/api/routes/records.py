import logging
import uuid as uuid_mod
from datetime import datetime, timezone
from uuid import UUID
from fastapi import (APIRouter, BackgroundTasks, Depends, File, HTTPException, Query,
                     Request, Response, UploadFile)
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from app.core import deps
from app.core.config import MAX_UPLOAD_MB, UPLOAD_DIR, ensure_dirs
from app.core.config import FIELDS as FIELD_NAMES
from app.core.rate_limit import limiter
from app.models import AuditLog, Record, User
from app.schemas.record import AuditOut, RecordListItem, RecordListOut, RecordOut, ReviewIn
from app.services import exports, filegates, ocr, pipeline
from app.services import validation as validation_svc
from app.services.extractor import Extraction
from app.services.queries import denormalize, filter_records

router = APIRouter(prefix="/api/records", tags=["records"])

logger = logging.getLogger("sih_new.bulk")

_UPLOAD_BYTES = int(MAX_UPLOAD_MB * 1024 * 1024)
_CONTENT_LENGTH_SLACK = 1024 * 1024   # multipart framing overhead around the file
_BULK_MAX_FILES = 20

def _reject_oversize_body(request: Request) -> None:
    """413 on the declared Content-Length before any bytes are read/parsed.

    Header-only check: the client cannot be trusted, so the capped read below
    remains the real gate; this just fails huge uploads early.
    """
    raw = request.headers.get("content-length")
    if raw is None:
        return
    try:
        declared = int(raw)
    except ValueError:
        return
    if declared > _UPLOAD_BYTES + _CONTENT_LENGTH_SLACK:
        raise HTTPException(413, f"Request body exceeds the {MAX_UPLOAD_MB:g} MB "
                                 f"upload limit ({declared / 1024 / 1024:.1f} MB).")

def _read_capped(file: UploadFile) -> bytes:
    """Read at most MAX_UPLOAD_MB (+1 sentinel byte) — never an unbounded read."""
    data = file.file.read(_UPLOAD_BYTES + 1)
    if len(data) > _UPLOAD_BYTES:
        raise HTTPException(413, f"File exceeds the {MAX_UPLOAD_MB:g} MB limit.")
    return data

def _run_pipeline_bg(record_id, data: bytes, ext: str) -> None:
    """BackgroundTasks aborts remaining tasks on first exception — isolate each file."""
    try:
        pipeline.run_pipeline(record_id, data, ext)
    except Exception:
        logger.exception("background pipeline failed for record %s", record_id)

def _get_or_404(db: Session, record_id: UUID) -> Record:
    record = db.get(Record, record_id)
    if record is None:
        raise HTTPException(404, f"Record {record_id} not found.")
    return record

@router.get("", response_model=RecordListOut)
def list_records(status: str | None = None, q: str | None = None,
                 duplicates_only: bool = False, limit: int = Query(50, ge=1, le=500),
                 offset: int = Query(0, ge=0),
                 _: User = Depends(deps.get_current_user),
                 db: Session = Depends(deps.get_db)):
    query = filter_records(db, status=status, q=q, duplicates_only=duplicates_only)
    return RecordListOut(items=query.limit(limit).offset(offset).all(),
                         total=query.count())

@router.get("/export")
def export_records(format: str = "csv", status: str | None = None, q: str | None = None,
                   duplicates_only: bool = False,
                   _: User = Depends(deps.get_current_user),
                   db: Session = Depends(deps.get_db)):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    if format == "csv":
        text = exports.export_csv(db, status, q, duplicates_only)
        return StreamingResponse(iter([text]), media_type="text/csv",
                                 headers={"Content-Disposition":
                                          f'attachment; filename="records-{stamp}.csv"'})
    if format == "xlsx":
        blob = exports.export_xlsx(db, status, q, duplicates_only)
        return StreamingResponse(blob, media_type="application/vnd.openxmlformats-"
                                 "officedocument.spreadsheetml.sheet",
                                 headers={"Content-Disposition":
                                          f'attachment; filename="records-{stamp}.xlsx"'})
    raise HTTPException(400, "format must be 'csv' or 'xlsx'")

@router.get("/{record_id}", response_model=RecordOut)
def get_record(record_id: UUID, _: User = Depends(deps.get_current_user),
               db: Session = Depends(deps.get_db)):
    return _get_or_404(db, record_id)

@router.get("/{record_id}/audit", response_model=list[AuditOut])
def get_audit(record_id: UUID, _: User = Depends(deps.get_current_user),
              db: Session = Depends(deps.get_db)):
    _get_or_404(db, record_id)
    rows = (db.query(AuditLog, User.email.label("actor_email"))
              .outerjoin(User, AuditLog.actor_id == User.id)
              .filter(AuditLog.record_id == record_id)
              .order_by(AuditLog.id).all())
    return [AuditOut(id=a.id, record_id=a.record_id, actor_id=a.actor_id,
                     actor_email=email, event=a.event, details=a.details,
                     created_at=a.created_at) for a, email in rows]

@router.patch("/{record_id}/review", response_model=RecordOut)
def review_record(record_id: UUID, body: ReviewIn,
                  user: User = Depends(deps.require_role("reviewer", "admin")),
                  db: Session = Depends(deps.get_db)):
    record = _get_or_404(db, record_id)
    current: dict = dict(record.fields or {})
    if not current:
        raise HTTPException(400, "Record has no extracted fields to review.")
    changes = []
    for name, new_value in body.fields.items():
        if name not in FIELD_NAMES:
            raise HTTPException(400, f"Unknown field '{name}'. Valid fields: " + ", ".join(FIELD_NAMES))
        old = (current.get(name) or {}).get("value")
        current[name] = {"value": new_value, "confidence": 100.0, "source": "human",
                         "format_ok": True, "issue": None}
        changes.append({"field": name, "before": old, "after": new_value})

    extraction = Extraction(fields={k: (v or {}).get("value") for k, v in current.items()})
    words = [(entry["value"], float(entry["confidence"]))
             for entry in current.values()
             if entry.get("value") is not None and entry.get("confidence") is not None]
    outcome = validation_svc.validate(extraction, words)
    status = "needs_review" if body.decision == "reject" else "human_verified"

    record.fields = current
    record.average_confidence = outcome.average_confidence
    record.validation_status = status
    record.validation_report = outcome.report()
    record.reviewer_id = user.id
    record.reviewer = user.email
    record.reviewed_at = datetime.now(timezone.utc)
    denormalize(record, current)

    db.add(AuditLog(record_id=record.id, actor_id=user.id, event="review", details={
        "decision": body.decision, "changes": changes, "comment": body.comment,
        "average_confidence_after": round(outcome.average_confidence, 1),
        "status_after": status}))
    db.commit(); db.refresh(record)
    return record

@router.post("/upload", response_model=RecordOut, status_code=201)
@limiter.limit("30/minute")
def upload_record(request: Request, response: Response, file: UploadFile = File(...),
                  user: User = Depends(deps.get_current_user),
                  db: Session = Depends(deps.get_db)):
    _reject_oversize_body(request)
    data = _read_capped(file)
    ext = filegates.validate_upload(file.filename or "upload", data)
    ensure_dirs()
    stored = UPLOAD_DIR / f"{uuid_mod.uuid4().hex}{ext}"
    stored.write_bytes(data)

    record = Record(file_name=file.filename or stored.name, file_type=ext.lstrip("."),
                    file_size_bytes=len(data), stored_path=str(stored),
                    validation_status="processing", uploaded_by=user.id)
    db.add(record); db.flush()   # PK assigned, transaction still open
    db.add(AuditLog(record_id=record.id, actor_id=user.id, event="upload",
                    details={"file_name": file.filename, "size_bytes": len(data), "type": ext}))
    db.commit()   # record + its upload audit land atomically

    try:
        pipeline.run_pipeline(record.id, data, ext)   # synchronous for single uploads
    except ocr.OcrUnavailableError as exc:
        db.rollback()
        raise HTTPException(503, str(exc))
    except (ocr.OcrUnreadableError, ocr.UnsupportedFileError) as exc:
        db.rollback()
        raise HTTPException(422, str(exc))
    db.expire_all()
    return _get_or_404(db, record.id)

@router.post("/bulk", response_model=RecordListOut, status_code=202)
@limiter.limit("30/minute")
def bulk_upload(request: Request, response: Response, background: BackgroundTasks,
                files: list[UploadFile] = File(...),
                user: User = Depends(deps.get_current_user),
                db: Session = Depends(deps.get_db)):
    _reject_oversize_body(request)
    if len(files) > _BULK_MAX_FILES:
        raise HTTPException(413, f"Bulk upload limited to {_BULK_MAX_FILES} files per request.")
    created: list[Record] = []
    for upload in files:
        data = _read_capped(upload)
        try:
            ext = filegates.validate_upload(upload.filename or "upload", data)
        except HTTPException as exc:
            ensure_dirs()
            stored = UPLOAD_DIR / f"{uuid_mod.uuid4().hex}.bin"
            stored.write_bytes(data)
            rec = Record(file_name=upload.filename or stored.name, file_type="unknown",
                         file_size_bytes=len(data), stored_path=str(stored),
                         validation_status="failed_ocr", uploaded_by=user.id,
                         average_confidence=0.0)
            db.add(rec); db.flush()
            db.add(AuditLog(record_id=rec.id, actor_id=user.id, event="upload",
                            details={"file_name": upload.filename, "size_bytes": len(data)}))
            db.add(AuditLog(record_id=rec.id, actor_id=user.id, event="ocr_failed",
                            details={"reason": exc.detail}))
            db.commit()
            created.append(rec)
            continue
        ensure_dirs()
        stored = UPLOAD_DIR / f"{uuid_mod.uuid4().hex}{ext}"
        stored.write_bytes(data)
        rec = Record(file_name=upload.filename or stored.name, file_type=ext.lstrip("."),
                     file_size_bytes=len(data), stored_path=str(stored),
                     validation_status="processing", uploaded_by=user.id)
        db.add(rec); db.flush()
        db.add(AuditLog(record_id=rec.id, actor_id=user.id, event="upload",
                        details={"file_name": upload.filename, "size_bytes": len(data), "type": ext}))
        db.commit()
        background.add_task(_run_pipeline_bg, rec.id, data, ext)
        created.append(rec)
    return RecordListOut(items=created, total=len(created))
