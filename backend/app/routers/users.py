import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.user import User
from app.schemas.auth import UserOut
from app.schemas.user import UserCreate, UserUpdate, UserWithPassword
from app.security import hash_password, log_audit, require_role, revoke_all_refresh_tokens

router = APIRouter(prefix="/users", tags=["users"])
admin_only = require_role("admin")


def _with_temp_password(db: Session, user: User) -> UserWithPassword:
    temp = secrets.token_urlsafe(12)  # 16 chars, ~96 bits
    user.password_hash = hash_password(temp)
    user.must_change_password = True
    user.failed_login_count = 0
    user.locked_until = None
    db.flush()
    return UserWithPassword.model_validate({**UserOut.model_validate(user).model_dump(),
                                            "temporary_password": temp})  # fmt: skip


def _get(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    return user


@router.get("", response_model=list[UserOut], dependencies=[Depends(admin_only)])
def list_users(db: Session = Depends(get_db)) -> list[User]:
    # ponytail: no pagination; an internal company has tens of users, not thousands.
    return list(db.scalars(select(User).order_by(User.is_active.desc(), User.full_name)))


@router.post("", response_model=UserWithPassword, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreate,
    request: Request,
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
) -> UserWithPassword:
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with this email already exists.")
    user = User(email=body.email, full_name=body.full_name, role=body.role, password_hash="")
    db.add(user)
    out = _with_temp_password(db, user)
    log_audit(db, request, "user_created", actor_id=admin.id, entity_id=user.id,
              details={"email": user.email, "role": user.role})  # fmt: skip
    db.commit()
    return out


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    request: Request,
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
) -> User:
    user = _get(db, user_id)
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items()
               if v is not None and getattr(user, k) != v}  # fmt: skip
    # Stops the only admin from locking everyone out of user management.
    if user.id == admin.id and (changes.get("role", "admin") != "admin" or "is_active" in changes):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot demote or deactivate yourself")
    if not changes:
        return user

    for key, value in changes.items():
        setattr(user, key, value)
    if changes.get("is_active") is False:
        revoke_all_refresh_tokens(db, user.id)
    action = "user_deactivated" if changes.get("is_active") is False else "user_changed"
    log_audit(db, request, action, actor_id=admin.id, entity_id=user.id, details=changes)
    db.commit()
    return user


@router.post("/{user_id}/reset-password", response_model=UserWithPassword)
def reset_password(
    user_id: uuid.UUID,
    request: Request,
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
) -> UserWithPassword:
    user = _get(db, user_id)
    out = _with_temp_password(db, user)
    revoke_all_refresh_tokens(db, user.id)
    log_audit(db, request, "password_reset", actor_id=admin.id, entity_id=user.id)
    db.commit()
    return out
