import csv
import io
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from app.models import Record
from app.services.queries import filter_records

EXPORT_COLUMNS = ["id", "file_name", "validation_status", "average_confidence",
                  "owner_name", "survey_number", "khata_number", "area", "village",
                  "tehsil", "district", "land_classification", "mutation_number",
                  "registration_date", "reviewer", "duplicate", "created_at"]
_JSON_FIELDS = ["owner_name", "survey_number", "khata_number", "area", "village", "tehsil",
                "district", "land_classification", "mutation_number", "registration_date"]

_FORMULA_PREFIXES = ("=", "+", "-", "@")

def _safe_cell(value) -> object:
    """Neutralize spreadsheet formula injection from OCR-derived text."""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value

def _row(record: Record) -> list:
    fields = record.fields or {}
    def val(name):
        entry = fields.get(name)
        return (entry or {}).get("value", "") if isinstance(entry, dict) else ""
    row = [str(record.id), record.file_name, record.validation_status,
           round(record.average_confidence, 1) if record.average_confidence is not None else "",
           val("owner_name"), val("survey_number"), val("khata_number"), val("area"),
           val("village"), val("tehsil"), val("district"), val("land_classification"),
           val("mutation_number"), val("registration_date"), record.reviewer or "",
           "yes" if record.duplicate_of_id else "no",
           record.created_at.isoformat() if record.created_at else ""]
    return [_safe_cell(v) for v in row]

def _fetch(db: Session, status, q, duplicates_only) -> list[Record]:
    return filter_records(db, status=status, q=q, duplicates_only=duplicates_only).all()

def export_csv(db: Session, status=None, q=None, duplicates_only=False) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(EXPORT_COLUMNS)
    for record in _fetch(db, status, q, duplicates_only):
        writer.writerow(_row(record))
    return "\ufeff" + buf.getvalue()   # BOM: Excel reads Devanagari correctly

def export_xlsx(db: Session, status=None, q=None, duplicates_only=False) -> io.BytesIO:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook(); ws = wb.active; ws.title = "records"
    ws.append(EXPORT_COLUMNS)
    for c in ws[1]:
        c.font = Font(bold=True)
    for record in _fetch(db, status, q, duplicates_only):
        ws.append(_row(record))
    for i, col in enumerate(EXPORT_COLUMNS, 1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = max(
            12, min(36, len(col) + 6))
    out = io.BytesIO(); wb.save(out); out.seek(0)
    return out
