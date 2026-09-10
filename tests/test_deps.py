import uuid
from datetime import datetime, timedelta, timezone
import jwt as pyjwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from app.core import deps, security
from app.core.config import settings
from app.models import User

@pytest.fixture()
def api(db_session):
    app = FastAPI()
    app.dependency_overrides[deps.get_db] = lambda: db_session  # swap get_db for this test file

    @app.get("/who")
    def who(user: User = Depends(deps.get_current_user)):
        return {"email": user.email}

    @app.get("/admin-only")
    def admin_only(user: User = Depends(deps.require_role("admin"))):
        return {"ok": True}

    return TestClient(app)

def make_user(db, role="operator"):
    u = User(email=f"{uuid.uuid4().hex[:8]}@t.co", full_name="T",
             hashed_password=security.hash_password("pw"), role=role)
    db.add(u); db.commit(); return u

def auth_header(user):
    return {"Authorization": f"Bearer {security.create_access_token(user)}"}

def test_missing_token_401(api):
    assert api.get("/who").status_code == 401

def test_invalid_token_401(api, db_session):
    assert api.get("/who", headers={"Authorization": "Bearer nope"}).status_code == 401

def test_valid_token_identifies_user(api, db_session):
    u = make_user(db_session)
    assert api.get("/who", headers=auth_header(u)).json() == {"email": u.email}

def test_role_gate_403_for_operator(api, db_session):
    u = make_user(db_session, role="operator")
    assert api.get("/admin-only", headers=auth_header(u)).status_code == 403

def test_role_gate_200_for_admin(api, db_session):
    u = make_user(db_session, role="admin")
    assert api.get("/admin-only", headers=auth_header(u)).status_code == 200

def test_inactive_user_401_with_challenge(api, db_session):
    u = make_user(db_session)
    u.is_active = False
    db_session.commit()
    r = api.get("/who", headers=auth_header(u))
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"

def test_malformed_sub_401_not_500(api, db_session):
    # signed but structurally invalid: sub is not a UUID
    token = pyjwt.encode({"sub": "not-a-uuid", "type": "access"},
                         settings.jwt_secret, algorithm="HS256")
    r = api.get("/who", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"

def test_absent_sub_token_401(api, db_session):
    # sub: None -> UUID(None) raises TypeError, which must also 401
    token = pyjwt.encode({"sub": None, "type": "access"},
                         settings.jwt_secret, algorithm="HS256")
    r = api.get("/who", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"

def test_non_access_type_token_401(api, db_session):
    # a token minted as a refresh-type JWT must never authenticate /who
    u = make_user(db_session)
    now = datetime.now(timezone.utc)
    token = pyjwt.encode({"sub": str(u.id), "email": u.email, "role": u.role,
                          "type": "refresh", "iat": now,
                          "exp": now + timedelta(minutes=15)},
                         settings.jwt_secret, algorithm="HS256")
    r = api.get("/who", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"
