"""Super admin (CARGONEX owner): client companies, their subscriptions and every user.

To work inside one company's data, the super admin "opens" it: the frontend then sends the
X-Company-Id header and every company endpoint answers as if they were that company's admin.
"""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.accounting import Invoice
from app.models.company import Company
from app.models.load import Load
from app.models.user import User
from app.routers.users import email_taken, with_temp_password
from app.schemas.auth import Email, Name, UserOut
from app.schemas.lists import Text
from app.schemas.user import UserWithPassword
from app.security import log_audit, require_super_admin, revoke_all_refresh_tokens

router = APIRouter(prefix="/platform", tags=["platform"])

Plan = Literal["trial", "standard"]  # standard = the paid plan (AED 350/month)
CompanyName = Annotated[str, Field(min_length=1, max_length=255)]


class SubscriptionIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: CompanyName | None = None
    is_active: bool | None = None
    plan: Plan | None = None
    subscription_ends_on: date | None = None
    max_users: Annotated[int, Field(ge=1, le=10_000)] | None = None
    platform_notes: Text = None


class CompanyCreate(BaseModel):
    name: CompanyName
    plan: Plan = "trial"
    subscription_ends_on: date | None = None
    max_users: Annotated[int, Field(ge=1, le=10_000)] | None = None
    platform_notes: Text = None
    admin_email: Email
    admin_name: Name


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    is_active: bool
    plan: str
    subscription_ends_on: date | None
    max_users: int | None
    platform_notes: str | None
    phone: str | None
    email: str | None
    city: str | None
    country: str
    billing_status: str  # manual | pending | active | past_due | canceled
    stripe_customer_id: str | None
    stripe_subscription_id: str | None
    # filled in by _out
    status: str = "active"  # active | unpaid | suspended
    active_users: int = 0
    load_count: int = 0
    open_invoices_cents: int = 0


class CompanyCreated(BaseModel):
    company: CompanyOut
    admin: UserWithPassword


class PlatformUserOut(UserOut):
    company_name: str | None = None


def _out(db: Session, company: Company) -> CompanyOut:
    out = CompanyOut.model_validate(company)
    out.status = company.access_problem(date.today()) or "active"
    out.active_users = (
        db.scalar(
            select(func.count()).where(User.company_id == company.id, User.is_active.is_(True))
        )
        or 0
    )
    out.load_count = (
        db.scalar(
            select(func.count()).where(Load.company_id == company.id, Load.status != "deleted")
        )
        or 0
    )
    out.open_invoices_cents = (
        db.scalar(
            select(func.sum(Invoice.total_cents)).where(
                Invoice.company_id == company.id, Invoice.status == "open"
            )
        )
        or 0
    )
    return out


def _get(db: Session, company_id: uuid.UUID) -> Company:
    company = db.get(Company, company_id)
    if company is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That company was not found.")
    return company


@router.get("/companies", response_model=list[CompanyOut])
def list_companies(
    _: User = Depends(require_super_admin), db: Session = Depends(get_db)
) -> list[CompanyOut]:
    return [_out(db, c) for c in db.scalars(select(Company).order_by(Company.name))]


@router.get("/companies/{company_id}", response_model=CompanyOut)
def get_company(
    company_id: uuid.UUID, _: User = Depends(require_super_admin), db: Session = Depends(get_db)
) -> CompanyOut:
    return _out(db, _get(db, company_id))


@router.post("/companies", response_model=CompanyCreated, status_code=201)
def create_company(
    body: CompanyCreate,
    request: Request,
    me: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> CompanyCreated:
    """A client buys a subscription: create the company and its first admin."""
    email_taken(db, body.admin_email)
    company = Company(**body.model_dump(exclude={"admin_email", "admin_name"}))
    db.add(company)
    db.flush()
    admin = User(company_id=company.id, email=body.admin_email, full_name=body.admin_name,
                 role="admin", password_hash="")  # fmt: skip
    db.add(admin)
    admin_out = with_temp_password(db, admin)
    log_audit(db, request, "company_created", actor_id=me.id, company_id=company.id,
              entity_type="company", entity_id=company.id,
              details={"name": company.name, "plan": company.plan,
                       "admin_email": admin.email})  # fmt: skip
    db.commit()
    return CompanyCreated(company=_out(db, company), admin=admin_out)


@router.patch("/companies/{company_id}", response_model=CompanyOut)
def update_company(
    company_id: uuid.UUID,
    body: SubscriptionIn,
    request: Request,
    me: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> CompanyOut:
    company = _get(db, company_id)
    changes = {
        k: v for k, v in body.model_dump(exclude_unset=True).items() if getattr(company, k) != v
    }
    if changes.get("name", "") is None or changes.get("is_active", False) is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Name and active cannot be blank.")
    for key, value in changes.items():
        setattr(company, key, value)
    if changes.get("is_active") is False:  # suspended: sign everyone out
        for user_id in db.scalars(select(User.id).where(User.company_id == company.id)):
            revoke_all_refresh_tokens(db, user_id)
    if changes:
        log_audit(db, request, "company_changed", actor_id=me.id, company_id=company.id,
                  entity_type="company", entity_id=company.id,
                  details={k: str(v) for k, v in changes.items()})  # fmt: skip
    db.commit()
    return _out(db, company)


@router.get("/users", response_model=list[PlatformUserOut])
def list_all_users(
    company_id: uuid.UUID | None = None,
    q: str | None = None,
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> list[PlatformUserOut]:
    query = select(User).outerjoin(Company, Company.id == User.company_id)
    if company_id:
        query = query.where(User.company_id == company_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(
            or_(User.email.ilike(like), User.full_name.ilike(like), Company.name.ilike(like))
        )
    users = db.scalars(query.order_by(Company.name, User.full_name).limit(1000)).unique()
    out = []
    for u in users:
        row = PlatformUserOut.model_validate(u)
        row.company_name = u.company.name if u.company else None
        out.append(row)
    return out


class PlatformUserUpdate(BaseModel):
    is_active: bool


@router.patch("/users/{user_id}", response_model=PlatformUserOut)
def set_user_active(
    user_id: uuid.UUID,
    body: PlatformUserUpdate,
    request: Request,
    me: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> PlatformUserOut:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That user was not found.")
    if user.id == me.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot deactivate yourself.")
    if user.is_active != body.is_active:
        user.is_active = body.is_active
        if not body.is_active:
            revoke_all_refresh_tokens(db, user.id)
        log_audit(db, request, "user_changed", actor_id=me.id, company_id=user.company_id,
                  entity_id=user.id, details={"is_active": body.is_active})  # fmt: skip
        db.commit()
    out = PlatformUserOut.model_validate(user)
    out.company_name = user.company.name if user.company else None
    return out


@router.post("/users/{user_id}/reset-password", response_model=UserWithPassword)
def reset_any_password(
    user_id: uuid.UUID,
    request: Request,
    me: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> UserWithPassword:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That user was not found.")
    out = with_temp_password(db, user)
    revoke_all_refresh_tokens(db, user.id)
    log_audit(db, request, "password_reset", actor_id=me.id, company_id=user.company_id,
              entity_id=user.id)  # fmt: skip
    db.commit()
    return out
