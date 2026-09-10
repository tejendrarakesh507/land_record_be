import uuid
from datetime import datetime, timezone
from app.core import security
from app.models import AuditLog, RefreshToken, User

PW = "supersecret10"

def make_user(db, role="operator", email=None):
    u = User(email=email or f"{uuid.uuid4().hex[:8]}@t.co", full_name="T",
             hashed_password=security.hash_password(PW), role=role)
    db.add(u); db.commit(); return u

def login(client, email, pw=PW):
    return client.post("/api/auth/login", json={"email": email, "password": pw})

def test_login_success_sets_cookie(api, db_session):
    u = make_user(db_session)
    r = login(api, u.email)
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["email"] == u.email and body["access_token"]
    assert "refresh_token" in r.headers.get("set-cookie", "").lower()

def test_login_bad_password_uniform_401(api, db_session):
    u = make_user(db_session)
    r = login(api, u.email, "wrong")
    assert r.status_code == 401 and r.json()["detail"] == "Invalid email or password."
    r = login(api, "ghost@no.where")
    assert r.status_code == 401 and r.json()["detail"] == "Invalid email or password."

def test_lockout_after_threshold(api, db_session):
    u = make_user(db_session)
    for _ in range(5):
        login(api, u.email, "wrong")
    r = login(api, u.email)  # even the CORRECT password is locked out now
    assert r.status_code == 423 and "retry_after_seconds" not in r.text
    assert r.headers["retry-after"].isdigit()   # countdown is header-delivered, not a body field
    db_session.expire_all()
    assert u.locked_until is not None

def test_refresh_rotation_and_reuse_detection(api, db_session):
    u = make_user(db_session)
    login(api, u.email)
    r1 = api.post("/api/auth/refresh")
    assert r1.status_code == 200 and r1.json()["access_token"]
    # capture cookie after first refresh, refresh again (rotates), then replay old
    stale = api.cookies.get("refresh_token")
    api.post("/api/auth/refresh")
    api.cookies.set("refresh_token", stale)
    r3 = api.post("/api/auth/refresh")
    assert r3.status_code == 401
    assert db_session.query(RefreshToken).filter(RefreshToken.revoked_at.is_(None)).count() == 0

def test_logout_revokes(api, db_session):
    u = make_user(db_session)
    login(api, u.email)
    assert api.post("/api/auth/logout").status_code == 204
    r = api.post("/api/auth/refresh")
    assert r.status_code == 401

def test_me_requires_token(api):
    assert api.get("/api/auth/me").status_code == 401

def test_me_with_token_returns_user(api, db_session):
    u = make_user(db_session)
    access = login(api, u.email).json()["access_token"]
    r = api.get("/api/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert r.status_code == 200
    assert r.json()["email"] == u.email and r.json()["role"] == "operator"

def test_audit_events_emitted_on_lockout(api, db_session):
    u = make_user(db_session)
    for _ in range(5):
        login(api, u.email, "wrong")
    events = db_session.query(AuditLog).order_by(AuditLog.id).all()
    failed = [e for e in events if e.event == "login_failed"]
    locked = [e for e in events if e.event == "user_locked"]
    assert len(failed) == 5 and len(locked) == 1
    assert all(e.record_id is None and e.details == {"email": u.email,
                                                     "reason": "bad_password"} for e in failed)
    assert locked[0].actor_id == u.id and locked[0].details == {"email": u.email}

def test_refresh_lost_claim_revokes_family(api, db_session):
    # Deterministic double-spend simulation: token 1's row is revoked out-of-band
    # (as the winning racer would), then replayed -- the atomic claim must find
    # rowcount == 0, treat it as reuse, and kill every live token of the family.
    u = make_user(db_session)
    login(api, u.email)
    t1 = api.cookies.get("refresh_token")
    login(api, u.email)  # second live token, now in the cookie jar
    row1 = db_session.query(RefreshToken).filter(
        RefreshToken.token_hash == security.hash_refresh_token(t1)).one()
    row1.revoked_at = datetime.now(timezone.utc)  # direct DB write: the "winner"
    db_session.commit()
    api.cookies.set("refresh_token", t1)  # replay the loser
    r = api.post("/api/auth/refresh")
    assert r.status_code == 401
    assert r.json()["detail"] == "Refresh token reuse detected."
    # the other token, which was live moments ago, is gone too
    assert db_session.query(RefreshToken).filter(RefreshToken.revoked_at.is_(None)).count() == 0

def test_refresh_inactive_user_revocation_persisted(api, db_session):
    u = make_user(db_session)
    login(api, u.email)
    u.is_active = False
    db_session.commit()
    r = api.post("/api/auth/refresh")
    assert r.status_code == 401
    db_session.expire_all()
    # the presented token must actually be revoked, not rolled back with the request
    assert db_session.query(RefreshToken).filter(RefreshToken.revoked_at.is_(None)).count() == 0
