from datetime import datetime
from sqlalchemy import BigInteger, Integer, String, DateTime, ForeignKey, Uuid, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.models.user import utcnow

JSONType = JSON().with_variant(JSONB(), "postgresql")

class AuditLog(Base):
    __tablename__ = "audit_log"
    # BigInteger PK: sqlite only autoincrements on INTEGER PRIMARY KEY, hence the variant
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    record_id: Mapped[object | None] = mapped_column(Uuid, ForeignKey("records.id"), nullable=True, index=True)
    actor_id: Mapped[object | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    event: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
