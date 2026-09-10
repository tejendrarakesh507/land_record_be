from sqlalchemy import or_
from sqlalchemy.orm import Session, Query
from app.models import Record

def filter_records(db: Session, status: str | None = None, q: str | None = None,
                   duplicates_only: bool = False) -> Query:
    query = db.query(Record)
    if status:
        query = query.filter(Record.validation_status == status)
    if duplicates_only:
        query = query.filter(Record.duplicate_of_id.isnot(None))
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Record.file_name.ilike(like), Record.owner_name.ilike(like),
                                 Record.survey_number.ilike(like), Record.village.ilike(like),
                                 Record.tehsil.ilike(like)))
    return query.order_by(Record.created_at.desc())

def denormalize(record: Record, fields: dict) -> None:
    """Copy the canonical field values onto the record's search columns.

    Accepts both shapes: {"owner_name": {"value": ...}} (stored record.fields)
    and {"owner_name": "Ramesh"} (raw extraction output).
    """
    get = lambda k: (fields.get(k) or {}).get("value") if isinstance(fields.get(k), dict) else fields.get(k)
    record.owner_name = get("owner_name")
    record.survey_number = get("survey_number")
    record.village = get("village")
    record.tehsil = get("tehsil")
