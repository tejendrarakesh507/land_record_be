import uuid
from app.db.base import Base
from app.db.session import SessionLocal  # overridden in conftest for tests
from app.models import User, Record, AuditLog

def test_user_record_roundtrip(db_session):
    u = User(email="a@b.c", full_name="A", hashed_password="x", role="admin")
    db_session.add(u); db_session.commit()
    r = Record(file_name="f.pdf", file_type="pdf", file_size_bytes=10,
               stored_path="data/uploads/x.pdf", uploaded_by=u.id,
               validation_status="processing", owner_name="Ramesh",
               survey_number="123", village="Rampur", tehsil="Sadar")
    db_session.add(r); db_session.commit()
    a = AuditLog(record_id=r.id, actor_id=u.id, event="upload", details={"size": 10})
    db_session.add(a); db_session.commit()
    got = db_session.query(Record).one()
    assert got.owner_name == "Ramesh" and isinstance(got.id, uuid.UUID)
    assert db_session.query(AuditLog).one().event == "upload"
