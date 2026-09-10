import uuid
import pytest
from tests.test_auth_api import PW, make_user
from app.core import security
from app.models import AuditLog

def as_user(api, db, role):
    u = make_user(db, role=role)
    r = api.post("/api/auth/login", json={"email": u.email, "password": PW})
    return u, {"Authorization": f"Bearer {r.json()['access_token']}"}

def test_operator_cannot_list_users(api, db_session):
    _, h = as_user(api, db_session, "operator")
    assert api.get("/api/users", headers=h).status_code == 403

@pytest.mark.parametrize("method,path,body", [
    ("GET", "/api/users", None),
    ("POST", "/api/users", {"email": f"{uuid.uuid4().hex[:8]}@t.co", "full_name": "R",
                            "role": "operator", "password": "tenchars12"}),
    ("PATCH", "self", {"role": "admin"}),
], ids=["list", "create", "patch"])
def test_reviewer_cannot_manage_users(api, db_session, method, path, body):
    """RBAC matrix rows: every /api/users verb is admin-only — reviewer gets 403
    even when patching their own account (role check fires before self-rules)."""
    reviewer, h = as_user(api, db_session, "reviewer")
    target = f"/api/users/{reviewer.id}" if path == "self" else path
    assert api.request(method, target, headers=h, json=body).status_code == 403

def test_admin_crud_roundtrip(api, db_session):
    admin, h = as_user(api, db_session, "admin")
    email = f"{uuid.uuid4().hex[:8]}@t.co"
    r = api.post("/api/users", headers=h,
                 json={"email": email, "full_name": "New", "role": "reviewer",
                       "password": "tenchars12"})
    assert r.status_code == 201 and r.json()["role"] == "reviewer"
    uid = r.json()["id"]
    created = db_session.query(AuditLog).filter(AuditLog.event == "user_created").all()
    assert len(created) == 1 and created[0].actor_id == admin.id
    assert created[0].details == {"email": email, "role": "reviewer"}
    dup = api.post("/api/users", headers=h,
                   json={"email": email, "full_name": "Dup", "role": "operator",
                         "password": "tenchars12"})
    assert dup.status_code == 400
    short = api.post("/api/users", headers=h,
                     json={"email": "x@y.z", "full_name": "S", "role": "operator",
                           "password": "short"})
    assert short.status_code == 422  # password policy
    r2 = api.patch(f"/api/users/{uid}", headers=h, json={"role": "operator"})
    assert r2.status_code == 200 and r2.json()["role"] == "operator"
    updated = db_session.query(AuditLog).filter(AuditLog.event == "user_updated").all()
    assert len(updated) == 1 and updated[0].actor_id == admin.id
    assert updated[0].details["email"] == email
    assert updated[0].details["changes"]["role"] == {"before": "reviewer", "after": "operator"}
    r3 = api.patch(f"/api/users/{uid}", headers=h, json={"is_active": False})
    assert r3.status_code == 200 and not r3.json()["is_active"]
    assert api.patch(f"/api/users/{uuid.uuid4()}", headers=h, json={"role": "admin"}).status_code == 404

def test_admin_cannot_deactivate_or_demote_self(api, db_session):
    admin, h = as_user(api, db_session, "admin")
    assert api.patch(f"/api/users/{admin.id}", headers=h, json={"is_active": False}).status_code == 400
    assert api.patch(f"/api/users/{admin.id}", headers=h, json={"role": "operator"}).status_code == 400
