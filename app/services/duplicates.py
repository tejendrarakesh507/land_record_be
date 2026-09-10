"""Deterministic duplicate detection: normalized (survey, village, tehsil) key."""
import re
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from app.models import AuditLog, Record

def _clean(value: str | None, upper: bool = False) -> str | None:
    if not value or not str(value).strip():
        return None
    collapsed = re.sub(r"\s+", " ", str(value).strip())
    return collapsed.upper() if upper else collapsed.lower()

def normalize_key(survey_number, village, tehsil) -> tuple[str, str, str] | None:
    s, v, t = _clean(survey_number, upper=True), _clean(village), _clean(tehsil)
    if not s or not v or not t:
        return None
    return (s, v, t)

def _record_key(record: Record) -> tuple[str, str, str] | None:
    return normalize_key(record.survey_number, record.village, record.tehsil)

def find_duplicate(db: Session, record: Record) -> Record | None:
    key = _record_key(record)
    if key is None:
        return None
    candidates = (
        db.query(Record)
          .filter(
              Record.id != record.id,
              Record.validation_status != "failed_ocr",
              Record.survey_number.isnot(None),
              Record.village.isnot(None),
              Record.tehsil.isnot(None),
          )
          .order_by(Record.created_at.asc())
          .all()
    )
    for other in candidates:
        if _record_key(other) == key:
            return other
    return None

def flag_duplicate(db: Session, record: Record, original: Record) -> None:
    record.duplicate_of_id = original.id
    db.add(AuditLog(record_id=record.id, event="duplicate_flagged", details={
        "duplicate_id": str(record.id), "original_id": str(original.id),
        "key": list(_record_key(record) or [])}))
