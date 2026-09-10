from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from uuid import UUID
from app.core import deps, security
from app.models import AuditLog, User
from app.schemas.auth import UserCreateIn, UserOut, UserUpdateIn

router = APIRouter(prefix="/api/users", tags=["users"])

@router.get("", response_model=list[UserOut])
def list_users(_: User = Depends(deps.require_role("admin")), db: Session = Depends(deps.get_db)):
    return db.query(User).order_by(User.created_at).all()

@router.post("", response_model=UserOut, status_code=201)
def create_user(body: UserCreateIn, admin: User = Depends(deps.require_role("admin")),
                db: Session = Depends(deps.get_db)):
    email = body.email.lower()
    if db.query(User).filter(User.email == email).one_or_none():
        raise HTTPException(400, "Email already registered.")
    user = User(email=email, full_name=body.full_name, role=body.role,
                hashed_password=security.hash_password(body.password))
    db.add(user)
    db.add(AuditLog(actor_id=admin.id, event="user_created", details={"email": email, "role": body.role}))
    db.commit()
    db.refresh(user)
    return user

@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: UUID, body: UserUpdateIn,
                admin: User = Depends(deps.require_role("admin")),
                db: Session = Depends(deps.get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found.")
    changes = {}
    if body.role is not None and body.role != user.role:
        if user.id == admin.id:
            raise HTTPException(400, "You cannot change your own role.")
        changes["role"] = {"before": user.role, "after": body.role}
        user.role = body.role
    if body.is_active is not None and body.is_active != user.is_active:
        if user.id == admin.id and not body.is_active:
            raise HTTPException(400, "You cannot deactivate your own account.")
        changes["is_active"] = {"before": user.is_active, "after": body.is_active}
        user.is_active = body.is_active
    if body.password is not None:
        user.hashed_password = security.hash_password(body.password)
        changes["password"] = "reset"
    if not changes:
        raise HTTPException(400, "Nothing to update.")
    db.add(AuditLog(actor_id=admin.id, event="user_updated",
                    details={"email": user.email, "changes": changes}))
    db.commit(); db.refresh(user)
    return user
