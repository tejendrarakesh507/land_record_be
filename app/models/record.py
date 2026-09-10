import uuid
from datetime import datetime
from sqlalchemy import String, Integer, Float, DateTime, ForeignKey, Text, Uuid, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.models.user import utcnow

JSONType = JSON().with_variant(JSONB(), "postgresql")

class Record(Base):
    __tablename__ = "records"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    file_name: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(16))
    file_size_bytes: Mapped[int] = mapped_column(Integer)
    stored_path: Mapped[str] = mapped_column(String(512))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    # OCR traceability (V1 kept)
    ocr_engine: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ocr_language: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ocr_language_requested: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ocr_preprocessing: Mapped[dict | list | None] = mapped_column(JSONType, nullable=True)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Extraction + validation
    fields: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    owner_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    survey_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    village: Mapped[str | None] = mapped_column(String(255), nullable=True)
    tehsil: Mapped[str | None] = mapped_column(String(255), nullable=True)
    average_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    validation_status: Mapped[str] = mapped_column(String(24), default="processing", index=True)
    validation_report: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    # Review
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    reviewer: Mapped[str | None] = mapped_column(String(255), nullable=True)  # legacy display name/email
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Duplicates + metrics
    duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("records.id"), nullable=True, index=True)
    pipeline_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
