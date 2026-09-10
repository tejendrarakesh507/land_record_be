import os
os.environ.setdefault("JWT_SECRET", "test-secret-0123456789abcdef0123456789abcdef")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

def client() -> TestClient:
    return TestClient(app)


import pytest  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402
from app.db.base import Base  # noqa: E402

@pytest.fixture()
def db_engine():
    # StaticPool: one shared connection so requests served on the TestClient's
    # thread see the same in-memory database the test thread created.
    engine = create_engine("sqlite+pysqlite:///:memory:",
                           connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    import app.models  # noqa: F401 — ensure tables registered
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()

@pytest.fixture()
def db_session(db_engine):
    Session = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = Session()
    yield session
    session.close()

@pytest.fixture()
def api(db_engine, db_session):
    import app.main as main_module
    from app.core import deps
    main_module.app.dependency_overrides[deps.get_db] = lambda: db_session
    with TestClient(main_module.app) as c:
        yield c
    main_module.app.dependency_overrides.clear()


import uuid  # noqa: E402

from app.core import security as sec  # noqa: E402
from app.models import User as UserModel  # noqa: E402

@pytest.fixture()
def user_factory(db_session):
    def _make(role="operator", email=None):
        u = UserModel(email=email or f"{uuid.uuid4().hex[:8]}@t.co", full_name="T U",
                      hashed_password=sec.hash_password("supersecret10"), role=role)
        db_session.add(u); db_session.commit(); return u
    return _make

@pytest.fixture()
def auth(api, user_factory):
    """Returns fn(role) -> (user, headers)."""
    def _auth(role):
        u = user_factory(role=role)
        r = api.post("/api/auth/login", json={"email": u.email, "password": "supersecret10"})
        return u, {"Authorization": f"Bearer {r.json()['access_token']}"}
    return _auth

@pytest.fixture()
def shared_pipeline_session(db_engine, monkeypatch):
    """Point pipeline.run_pipeline's own SessionLocal at the shared test engine.

    run_pipeline is self-contained (opens its own session, so it works from a
    background worker); without this patch its writes would go to the real
    configured database instead of the test's in-memory one.
    """
    from app.services import pipeline
    monkeypatch.setattr(pipeline, "SessionLocal",
                        sessionmaker(bind=db_engine, expire_on_commit=False))

@pytest.fixture()
def seed_record(db_session, user_factory):
    """Directly insert one finished record (no OCR) for list/detail tests."""
    from app.models import Record as Rec
    def _seed(status="validated", **kw):
        status = kw.pop("validation_status", status)   # honor the explicit alias
        rec = Rec(file_name=kw.get("file_name", "doc.pdf"), file_type="pdf",
                  file_size_bytes=100, stored_path="data/uploads/x.pdf",
                  validation_status=status, owner_name=kw.get("owner_name", "Ramesh"),
                  survey_number=kw.get("survey_number", "123"),
                  village=kw.get("village", "Rampur"), tehsil=kw.get("tehsil", "Sadar"),
                  fields=kw.get("fields"), average_confidence=kw.get("average_confidence", 90.0),
                  duplicate_of_id=kw.get("duplicate_of_id"),
                  pipeline_ms=kw.get("pipeline_ms"),
                  reviewer=kw.get("reviewer"), reviewer_id=kw.get("reviewer_id"))
        db_session.add(rec); db_session.commit(); return rec
    return _seed
