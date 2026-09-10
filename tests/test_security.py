import time
import jwt as pyjwt
import pytest
from app.core import security
from app.core.config import settings

def test_password_hash_roundtrip():
    h = security.hash_password("correct horse battery")
    assert h != "correct horse battery"
    assert security.verify_password("correct horse battery", h)
    assert not security.verify_password("wrong", h)

def test_access_token_roundtrip():
    class U:  # minimal duck-typed user
        id = "11111111-1111-1111-1111-111111111111"; email = "a@b.c"; role = "reviewer"
    tok = security.create_access_token(U())  # type: ignore[arg-type]
    claims = security.decode_access_token(tok)
    assert claims["sub"] == U.id and claims["role"] == "reviewer" and claims["type"] == "access"

def test_expired_token_rejected():
    class U:
        id = "22222222-2222-2222-2222-222222222222"; email = "a@b.c"; role = "operator"
    tok = security.create_access_token(U(), expires_minutes=-1)  # type: ignore[arg-type]
    with pytest.raises(pyjwt.PyJWTError):
        security.decode_access_token(tok)

def test_refresh_token_pair():
    t = security.generate_refresh_token()
    assert len(t) > 32 and security.hash_refresh_token(t) != t
