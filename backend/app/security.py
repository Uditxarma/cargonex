"""Password hashing, JWT and refresh-token cookies, and the access dependencies.

Every company endpoint depends on require_role(...), which returns a Ctx: the user, the company
they act for and their effective role. Routers filter every query on ctx.company_id and load
rows by id through get_owned(), so one company can never read another's data.
"""

import hashlib
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models.company import Company
from app.models.user import AuditLog, RefreshToken, User

# Which company a super admin is looking at. Browser-opened links (PDFs, CSV) cannot set
# headers, so they pass the same value as the ?as_company= query parameter.
COMPANY_HEADER = "X-Company-Id"
COMPANY_PARAM = "as_company"

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
REFRESH_PATH = "/api/v1/auth"  # the browser only sends the refresh token to the auth endpoints

_hasher = PasswordHash((Argon2Hasher(),))
# Verified against when the email is unknown, so both paths take the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

# ponytail: small bundled list as the spec asks; swap for a top-10k file if policy tightens.
COMMON_PASSWORDS = frozenset(
    {
        "123456789012",
        "1234567890123",
        "qwertyuiop12",
        "qwertyuiopas",
        "password1234",
        "password12345",
        "passwordpassword",
        "administrator",
        "admin1234567",
        "adminadmin12",
        "changeme1234",
        "letmein12345",
        "welcome12345",
        "iloveyou1234",
        "trustno11234",
        "cargonex1234",
        "dispatch1234",
        "trucking1234",
    }
)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    return _hasher.verify(password, password_hash or _DUMMY_HASH) and password_hash is not None


def password_problem(password: str) -> str | None:
    """Return why a new password is not allowed, or None if it is fine."""
    if len(password) < 12:
        return "Password must be at least 12 characters."
    if password.lower() in COMMON_PASSWORDS:
        return "That password is too common. Choose another."
    return None


def _now() -> datetime:
    return datetime.now(UTC)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def start_session(db: Session, response: Response, user: User) -> None:
    """Issue a fresh access JWT and refresh token and set both cookies. Caller commits."""
    now = _now()
    access = jwt.encode(
        {
            "sub": str(user.id),
            "iat": now,
            "exp": now + timedelta(minutes=settings.access_token_minutes),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    refresh = secrets.token_urlsafe(32)  # 256 bits
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh),
            expires_at=now + timedelta(hours=settings.refresh_token_hours),
        )
    )
    # Browsers treat http://localhost as secure, but the dev proxy and tests run plain http.
    common: dict[str, Any] = {
        "httponly": True,
        "secure": settings.app_env != "development",
        "samesite": "strict",
        "domain": settings.cookie_domain or None,
    }
    response.set_cookie(
        ACCESS_COOKIE, access, max_age=settings.access_token_minutes * 60, path="/", **common
    )
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=settings.refresh_token_hours * 3600,
        path=REFRESH_PATH,
        **common,
    )


def clear_session_cookies(response: Response) -> None:
    domain = settings.cookie_domain or None
    response.delete_cookie(ACCESS_COOKIE, path="/", domain=domain)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH, domain=domain)


def revoke_all_refresh_tokens(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Any logged-in, active user, even one who still has to change their password.

    Only the auth endpoints use this directly; everything else uses require_role or
    require_super_admin, which also block must_change_password users.
    """
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in.")
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise unauthorized
    try:
        user_id = uuid.UUID(jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized from None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


@dataclass
class Ctx:
    """Who is asking and for which company. A super admin who opened a company acts as its
    admin."""

    user: User
    company: Company
    role: str

    @property
    def company_id(self) -> uuid.UUID:
        return self.company.id


def require_role(*roles: str, allow_unpaid: bool = False) -> Callable[..., Ctx]:
    """allow_unpaid: also open to the admin of a company whose subscription is unpaid (the
    billing endpoints, so they can pay)."""

    def dependency(
        request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)
    ) -> Ctx:
        if user.must_change_password:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Change your password first.")
        if user.role == "super_admin":
            try:
                raw = request.headers.get(COMPANY_HEADER) or request.query_params.get(
                    COMPANY_PARAM, ""
                )
                company_id = uuid.UUID(raw)
            except ValueError:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST, "Open a company first (Platform → Companies)."
                ) from None
            company = db.get(Company, company_id)
            if company is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "That company was not found.")
            role = "admin"
        else:
            assert user.company is not None  # enforced by users_company_matches_role
            company = user.company
            if reason := company.block_reason(user.role, date.today(), allow_unpaid=allow_unpaid):
                raise HTTPException(status.HTTP_403_FORBIDDEN, reason)
            role = user.role
        if role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to this.")
        return Ctx(user=user, company=company, role=role)

    return dependency


def require_super_admin(user: User = Depends(current_user)) -> User:
    if user.must_change_password:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Change your password first.")
    if user.role != "super_admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to this.")
    return user


def get_owned[T](db: Session, model: type[T], row_id: uuid.UUID, ctx: Ctx, what: str) -> T:
    """Load a row by id, but only if it belongs to the caller's company (else 404)."""
    row = db.get(model, row_id)
    if row is None or getattr(row, "company_id", None) != ctx.company_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"That {what} was not found.")
    return row


def client_ip(request: Request) -> str | None:
    # ponytail: direct peer only; read X-Forwarded-For once Nginx sits in front (Phase 8).
    return request.client.host if request.client else None


def log_audit(
    db: Session,
    request: Request | None,  # None from the CLI
    action: str,
    *,
    actor_id: uuid.UUID | None,
    company_id: uuid.UUID | None = None,
    entity_type: str = "user",
    entity_id: uuid.UUID | str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            company_id=company_id,
            user_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id else None,
            details=details,
            ip_address=client_ip(request) if request else None,
        )
    )
