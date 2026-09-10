"""Security middleware: headers, restricted CORS, correlation-id 500 handler (spec §6)."""
import pytest
from fastapi.testclient import TestClient

# Pinned literal on purpose: the guard must trip on the exact shipped default,
# not on whatever constant main.py currently points at.
_DEV_DEFAULT_SECRET = "dev-only-secret-change-me-0123456789abcdef"

def test_security_headers_on_every_response(api):
    r = api.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "strict-transport-security" not in r.headers      # env=dev in tests

def test_auth_responses_not_cached(api, db_session, user_factory):
    u = user_factory()
    r = api.post("/api/auth/login", json={"email": u.email, "password": "supersecret10"})
    assert r.headers.get("cache-control") == "no-store"

def test_cors_restricted(api):
    r = api.get("/health", headers={"Origin": "https://evil.example"})
    assert "https://evil.example" not in r.headers.get("access-control-allow-origin", "")
    r2 = api.get("/health", headers={"Origin": "http://localhost:5173"})
    assert r2.headers.get("access-control-allow-origin") == "http://localhost:5173"

def test_unhandled_error_returns_correlation_id(api, db_session, auth, monkeypatch):
    from app.api.routes import records as records_route
    from app.main import app as fastapi_app
    def boom(*a, **k):
        raise RuntimeError("kaboom")
    monkeypatch.setattr(records_route, "filter_records", boom)
    _, h = auth("operator")
    # ServerErrorMiddleware always re-raises after sending its response, so the
    # client must not surface it if we want to inspect the handler's 500 body.
    raw = TestClient(fastapi_app, raise_server_exceptions=False)
    r = raw.get("/api/records", headers=h)
    assert r.status_code == 500
    body = r.json()
    assert body["detail"] == "Internal server error"
    assert len(body["correlation_id"]) == 8
    assert "kaboom" not in r.text
    # the handler's response bypasses the middleware stack (ServerErrorMiddleware
    # is outermost), so it must stamp its own security headers (spec: EVERY response)
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"

def test_unhandled_error_500_cors_headers(api, auth, monkeypatch):
    from app.api.routes import records as records_route
    from app.main import app as fastapi_app
    def boom(*a, **k):
        raise RuntimeError("kaboom")
    monkeypatch.setattr(records_route, "filter_records", boom)
    _, h = auth("operator")
    raw = TestClient(fastapi_app, raise_server_exceptions=False)
    r = raw.get("/api/records", headers={**h, "Origin": "http://localhost:5173"})
    assert r.status_code == 500
    # an allowed origin's XHR must be able to read the correlation_id — the
    # axios client is withCredentials:true, so credentials must be echoed too
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert r.headers.get("access-control-allow-credentials") == "true"
    r_evil = raw.get("/api/records", headers={**h, "Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r_evil.headers

def test_production_rejects_default_secret(monkeypatch):
    from app.core.config import settings
    from app.main import create_app
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "jwt_secret", _DEV_DEFAULT_SECRET)
    with pytest.raises(RuntimeError, match="changed from the default"):
        create_app()

def test_production_accepts_real_secret(monkeypatch):
    from app.core.config import settings
    from app.main import create_app
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "jwt_secret", "a" * 40)
    create_app()  # must not raise
