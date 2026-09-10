from datetime import datetime
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

class FieldExtraction(BaseModel):
    value: str | None = None
    confidence: float | None = None
    source: str = "ocr"          # ocr | regex | human
    format_ok: bool | None = None
    issue: str | None = None

class ReviewIn(BaseModel):
    decision: Literal["approve", "correct", "reject"] = "approve"
    fields: dict[str, str] = Field(default_factory=dict)
    comment: str | None = None

class AuditOut(BaseModel):
    id: int; record_id: UUID | None; actor_id: UUID | None; actor_email: str | None
    event: str; details: dict | None; created_at: datetime | None

class RecordListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # responses built from ORM rows
    id: UUID; file_name: str; file_type: str; file_size_bytes: int
    ocr_engine: str | None = None; ocr_language: str | None = None
    ocr_language_requested: str | None = None; ocr_preprocessing: Any = None
    fields: dict[str, FieldExtraction] | None = None
    owner_name: str | None = None; survey_number: str | None = None
    village: str | None = None; tehsil: str | None = None
    average_confidence: float | None = None; validation_status: str | None = None
    reviewer: str | None = None; reviewer_id: UUID | None = None
    reviewed_at: datetime | None = None
    duplicate_of_id: UUID | None = None; pipeline_ms: int | None = None
    created_at: datetime | None = None

class RecordOut(RecordListItem):
    raw_text: str | None = None
    validation_report: Any = None

class RecordListOut(BaseModel):
    items: list[RecordListItem]; total: int
