"""Spec §6.6 global rate limit: 120/minute per user on /api/*, user-claim
keying with IP fallback, /health (+ /docs family) exempt.

The suite runs with RATE_LIMIT_ENABLED=false (conftest); these tests flip the
shared limiter on for the duration and reset its in-memory storage afterwards,
so no other test ever sees a warmed bucket.
"""
import pytest
from slowapi.wrappers import LimitGroup

from app.core.rate_limit import limiter

TEST_DEFAULT_LIMIT = "5/minute"


@pytest.fixture()
def limited(monkeypatch):
    """Enable the limiter with a small global default so the bucket exhausts
    in a handful of requests instead of 120 (keeps the suite fast)."""
    monkeypatch.setattr(limiter, "enabled", True)
    monkeypatch.setattr(limiter, "_default_limits",
                        [LimitGroup(TEST_DEFAULT_LIMIT, limiter._key_func, None, False,
                                    None, None, None, 1, False)])
    limiter.reset()
    yield limiter
    limiter.reset()


def _hammer(api, headers, n=8):
    return [api.get("/api/records", headers=headers) for _ in range(n)]


def test_global_default_limit_429s_with_retry_after(api, auth, limited):
    _, h = auth("operator")
    responses = _hammer(api, h)
    hit = next((r for r in responses if r.status_code == 429), None)
    assert hit is not None, [r.status_code for r in responses]
    assert hit.headers["retry-after"].isdigit()
    assert hit.json()["error"].startswith("Rate limit exceeded")


def test_limit_is_keyed_by_user_not_ip(api, auth, limited):
    # one user drains their bucket; a different authenticated user on the same
    # "client IP" (TestClient) must still be served — keying is the sub claim.
    _, h1 = auth("operator")
    _, h2 = auth("reviewer")
    assert any(r.status_code == 429 for r in _hammer(api, h1))
    assert api.get("/api/records", headers=h2).status_code == 200


def test_health_is_exempt_from_global_limit(api, auth, limited):
    _, h = auth("operator")
    _hammer(api, h)
    assert api.get("/api/records", headers=h).status_code == 429   # bucket exhausted
    assert api.get("/health").status_code == 200                   # probe still served


def test_limiter_disabled_by_default_for_suite(api, auth):
    # conftest pins RATE_LIMIT_ENABLED=false: the very same hammering that 429s
    # above must pass untouched when the limiter is off (suite-wide behaviour).
    _, h = auth("operator")
    assert all(r.status_code == 200 for r in _hammer(api, h, n=8))
