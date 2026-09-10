from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import update
from sqlalchemy.orm import Session
from app.core import deps, security
from app.core.config import REFRESH_COOKIE, settings
from app.core.rate_limit import limiter
from app.models import AuditLog, RefreshToken, User
from app.schemas.auth import LoginIn, TokenOut, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])
_bearer = HTTPBearer(auto_error=False)

def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE, token, max_age=settings.refresh_token_days * 86400,
        httponly=True, samesite="lax", path="/api/auth",
        secure=settings.env == "production",
    )

def _issue(db: Session, user: User, response: Response) -> TokenOut:
    refresh = security.generate_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=security.hash_refresh_token(refresh),
                        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_days)))
    _set_refresh_cookie(response, refresh)
    return TokenOut(access_token=security.create_access_token(user), user=UserOut.model_validate(user))

def _audit(db: Session, event: str, actor_id=None, details: dict | None = None) -> None:
    db.add(AuditLog(record_id=None, actor_id=actor_id, event=event, details=details))

def _aware(dt: datetime) -> datetime:
    # SQLite (and any driver without tz support) returns naive UTC datetimes;
    # re-anchor them to UTC so they can be compared against aware `now`.
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)

@router.post("/login", response_model=TokenOut)
@limiter.limit("5/minute")
def login(request: Request, body: LoginIn, response: Response, db: Session = Depends(deps.get_db)):
    user = db.query(User).filter(User.email == body.email.lower()).one_or_none()
    now = datetime.now(timezone.utc)
    if user is not None and user.locked_until and _aware(user.locked_until) > now:
        wait = int((_aware(user.locked_until) - now).total_seconds()) + 1
        raise HTTPException(423, "Account locked due to failed logins.",
                            headers={"Retry-After": str(wait)})
    if user is None or not security.verify_password(body.password, user.hashed_password):
        if user is not None:
            user.failed_login_attempts += 1
            _audit(db, "login_failed", details={"email": user.email, "reason": "bad_password"})
            if user.failed_login_attempts >= settings.lockout_threshold:
                user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
                user.failed_login_attempts = 0
                _audit(db, "user_locked", actor_id=user.id, details={"email": user.email})
        db.commit()
        raise HTTPException(401, "Invalid email or password.")
    if not user.is_active:
        raise HTTPException(401, "Invalid email or password.")
    user.failed_login_attempts = 0
    user.last_login_at = now
    out = _issue(db, user, response)
    db.commit()
    return out

def _rotate(db: Session, response: Response, raw_token: str | None) -> TokenOut:
    if not raw_token:
        raise HTTPException(401, "Missing refresh token.")
    row = db.query(RefreshToken).filter(
        RefreshToken.token_hash == security.hash_refresh_token(raw_token)).one_or_none()
    now = datetime.now(timezone.utc)
    if row is None:
        raise HTTPException(401, "Invalid refresh token.")
    # Atomic claim: exactly one concurrent request can flip revoked_at NULL -> now.
    result = db.execute(update(RefreshToken)
                        .where(RefreshToken.id == row.id, RefreshToken.revoked_at.is_(None))
                        .values(revoked_at=now))
    if result.rowcount == 0:  # replayed/rotated token or lost the race -> kill the family
        db.query(RefreshToken).filter(RefreshToken.user_id == row.user_id,
                                      RefreshToken.revoked_at.is_(None)
                                      ).update({"revoked_at": now})
        db.commit()
        raise HTTPException(401, "Refresh token reuse detected.")
    if _aware(row.expires_at) < now:
        raise HTTPException(401, "Refresh token expired.")
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        db.commit()  # persist the claim so a dead token can never rotate again
        raise HTTPException(401, "Account not available.")
    out = _issue(db, user, response)
    db.commit()
    return out

@router.post("/refresh", response_model=TokenOut)
def refresh(request: Request, response: Response, db: Session = Depends(deps.get_db)):
    return _rotate(db, response, request.cookies.get(REFRESH_COOKIE))

@router.post("/logout", status_code=204)
def logout(request: Request, db: Session = Depends(deps.get_db)):
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        row = db.query(RefreshToken).filter(
            RefreshToken.token_hash == security.hash_refresh_token(raw)).one_or_none()
        if row is not None and row.revoked_at is None:
            row.revoked_at = datetime.now(timezone.utc)
            db.commit()
    return Response(status_code=204)

@router.get("/me", response_model=UserOut)
def me(user: User = Depends(deps.get_current_user)):
    return user
