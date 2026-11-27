from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.user import RefreshToken, User
from app.schemas.auth import ChangePasswordIn, LoginIn, UserOut
from app.security import (
    REFRESH_COOKIE,
    clear_session_cookies,
    current_user,
    hash_password,
    hash_token,
    log_audit,
    password_problem,
    revoke_all_refresh_tokens,
    start_session,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])

MAX_FAILED_LOGINS = 5
LOCKOUT = timedelta(minutes=15)


@router.post("/login", response_model=UserOut)
def login(
    body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> User:
    now = datetime.now(UTC)
    user = db.scalar(select(User).where(User.email == body.email))

    if user and user.locked_until and user.locked_until > now:
        log_audit(db, request, "login_failed", actor_id=None, entity_id=user.id,
                  details={"email": body.email, "reason": "locked"})  # fmt: skip
        db.commit()
        raise HTTPException(
            status.HTTP_423_LOCKED,
            "Too many failed attempts. This account is locked for 15 minutes.",
        )

    # verify_password runs even for unknown emails, so timing does not reveal which exist.
    password_ok = verify_password(body.password, user.password_hash if user else None)
    if not (user and user.is_active and password_ok):
        if user and user.is_active:
            user.failed_login_count += 1
            if user.failed_login_count >= MAX_FAILED_LOGINS:
                user.failed_login_count = 0
                user.locked_until = now + LOCKOUT
        log_audit(db, request, "login_failed", actor_id=None,
                  company_id=user.company_id if user else None,
                  entity_id=user.id if user else None, details={"email": body.email})  # fmt: skip
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password.")

    # Right password, but the company cannot be used: say so plainly. An unpaid company's
    # admin still signs in, to reach the Billing page.
    if user.company and (
        problem := user.company.block_reason(user.role, date.today(), allow_unpaid=True)
    ):
        log_audit(db, request, "login_failed", actor_id=None, company_id=user.company_id,
                  entity_id=user.id,
                  details={"email": body.email, "reason": "subscription"})  # fmt: skip
        db.commit()
        raise HTTPException(status.HTTP_403_FORBIDDEN, problem)

    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    start_session(db, response, user)
    log_audit(db, request, "login_success", actor_id=user.id, company_id=user.company_id,
              entity_id=user.id)  # fmt: skip
    db.commit()
    return user


@router.post("/refresh", response_model=UserOut)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)) -> User:
    raw = request.cookies.get(REFRESH_COOKIE)
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw or "")))
    now = datetime.now(UTC)

    if token and token.revoked_at:
        # A rotated token came back: someone kept a copy. End every session for this user.
        revoke_all_refresh_tokens(db, token.user_id)
        db.commit()
    if not token or token.revoked_at or token.expires_at <= now or not token.user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired. Sign in again.")
    company = token.user.company
    if company and company.block_reason(token.user.role, date.today(), allow_unpaid=True):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired. Sign in again.")

    token.revoked_at = now
    start_session(db, response, token.user)
    db.commit()
    return token.user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> None:
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)))
        if token and not token.revoked_at:
            token.revoked_at = datetime.now(UTC)
            log_audit(db, request, "logout", actor_id=token.user_id,
                      company_id=token.user.company_id, entity_id=token.user_id)  # fmt: skip
            db.commit()
    clear_session_cookies(response)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.post("/change-password", response_model=UserOut)
def change_password(
    body: ChangePasswordIn,
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> User:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect.")
    if body.new_password == body.current_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a password you have not used.")
    if problem := password_problem(body.new_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, problem)

    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    revoke_all_refresh_tokens(db, user.id)  # signs out every other device
    start_session(db, response, user)
    log_audit(db, request, "password_changed", actor_id=user.id, company_id=user.company_id,
              entity_id=user.id)  # fmt: skip
    db.commit()
    return user
