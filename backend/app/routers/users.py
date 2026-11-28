"""A company's own users: its single Admin plus Dispatchers and Accounts staff, managed by that
admin. The admin is created with the company and there is never a second one.

The super admin can open a company and read its users, but only the client admin may
deactivate a user or reset a password. Companies themselves are managed in routers/platform.py.
"""

import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.company import Company
from app.models.user import User
from app.schemas.auth import UserOut
from app.schemas.user import UserCreate, UserUpdate, UserWithPassword
from app.security import (
    Ctx,
    get_owned,
    hash_password,
    log_audit,
    require_role,
    revoke_all_refresh_tokens,
)

router = APIRouter(prefix="/users", tags=["users"])
ADMIN = require_role("admin")


def with_temp_password(db: Session, user: User) -> UserWithPassword:
    temp = secrets.token_urlsafe(12)  # 16 chars, ~96 bits
    user.password_hash = hash_password(temp)
    user.must_change_password = True
    user.failed_login_count = 0
    user.locked_until = None
    db.flush()
    db.refresh(user)
    return UserWithPassword.model_validate({**UserOut.model_validate(user).model_dump(),
                                            "temporary_password": temp})  # fmt: skip


def check_seat(db: Session, company: Company) -> None:
    """Raise if the company's plan has no free user seat."""
    if company.max_users is None:
        return
    active = db.scalar(
        select(func.count()).where(User.company_id == company.id, User.is_active.is_(True))
    )
    if (active or 0) >= company.max_users:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Your plan allows {company.max_users} active users. Deactivate a user or "
            "contact CARGONEX to upgrade.",
        )


def admin_only(ctx: Ctx) -> None:
    """Deactivating users and resetting passwords belongs to the client admin."""
    if ctx.user.role == "super_admin":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only the company's admin can do this. The super admin can only view users.",
        )


def email_taken(db: Session, email: str) -> None:
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with this email already exists.")


@router.get("", response_model=list[UserOut])
def list_users(ctx: Ctx = Depends(ADMIN), db: Session = Depends(get_db)) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(User.company_id == ctx.company_id)
            .order_by(User.is_active.desc(), User.full_name)
        )
    )


@router.post("", response_model=UserWithPassword, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreate,
    request: Request,
    ctx: Ctx = Depends(ADMIN),
    db: Session = Depends(get_db),
) -> UserWithPassword:
    email_taken(db, body.email)
    check_seat(db, ctx.company)
    user = User(company_id=ctx.company_id, email=body.email, full_name=body.full_name,
                role=body.role, password_hash="")  # fmt: skip
    db.add(user)
    out = with_temp_password(db, user)
    log_audit(db, request, "user_created", actor_id=ctx.user.id, company_id=ctx.company_id,
              entity_id=user.id, details={"email": user.email, "role": user.role})  # fmt: skip
    db.commit()
    return out


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    request: Request,
    ctx: Ctx = Depends(ADMIN),
    db: Session = Depends(get_db),
) -> User:
    user = get_owned(db, User, user_id, ctx, "user")
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items()
               if v is not None and getattr(user, k) != v}  # fmt: skip
    if user.role == "admin" and changes:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "The company admin cannot be changed or deactivated."
        )
    if "is_active" in changes:
        admin_only(ctx)
    if not changes:
        return user
    if changes.get("is_active") is True:
        check_seat(db, ctx.company)

    for key, value in changes.items():
        setattr(user, key, value)
    if changes.get("is_active") is False:
        revoke_all_refresh_tokens(db, user.id)
    action = "user_deactivated" if changes.get("is_active") is False else "user_changed"
    log_audit(db, request, action, actor_id=ctx.user.id, company_id=ctx.company_id,
              entity_id=user.id, details=changes)  # fmt: skip
    db.commit()
    return user


@router.post("/{user_id}/reset-password", response_model=UserWithPassword)
def reset_password(
    user_id: uuid.UUID,
    request: Request,
    ctx: Ctx = Depends(ADMIN),
    db: Session = Depends(get_db),
) -> UserWithPassword:
    admin_only(ctx)
    user = get_owned(db, User, user_id, ctx, "user")
    out = with_temp_password(db, user)
    revoke_all_refresh_tokens(db, user.id)
    log_audit(db, request, "password_reset", actor_id=ctx.user.id, company_id=ctx.company_id,
              entity_id=user.id)  # fmt: skip
    db.commit()
    return out
