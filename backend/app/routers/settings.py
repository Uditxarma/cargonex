"""The company's profile, document settings and logo, and its audit log (admin only, except
the read-only profile). Subscription fields are changed only by the super admin (platform.py)."""

import uuid
from datetime import date, datetime, time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.company import Company
from app.models.user import AuditLog, User
from app.schemas.lists import Opt, Text
from app.security import Ctx, log_audit, require_role
from app.services import storage

router = APIRouter(tags=["settings"])
admin_only = require_role("admin")
any_role = require_role("admin", "dispatcher", "accounts")


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: Annotated[str, Field(min_length=1, max_length=255)] | None = None
    address1: Opt = None
    address2: Opt = None
    city: Opt = None
    state: Opt = None
    postal_code: Opt = None
    country: Opt = None
    phone: Opt = None
    email: Opt = None
    mc_number: Opt = None
    dot_number: Opt = None
    next_load_number: Annotated[int, Field(ge=1)] | None = None
    next_invoice_number: Annotated[int, Field(ge=1)] | None = None
    invoice_date_mode: Literal["creation", "delivery"] | None = None
    require_carrier_insurance: bool | None = None
    ratecon_note: Text = None
    driver_sheet_note: Text = None
    bol_note: Text = None
    invoice_note: Text = None


class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    plan: str
    subscription_ends_on: date | None
    max_users: int | None
    address1: str | None
    address2: str | None
    city: str | None
    state: str | None
    postal_code: str | None
    country: str
    phone: str | None
    email: str | None
    mc_number: str | None
    dot_number: str | None
    has_logo: bool = False
    currency: str
    next_load_number: int
    next_invoice_number: int
    invoice_date_mode: str
    require_carrier_insurance: bool
    ratecon_note: str | None
    driver_sheet_note: str | None
    bol_note: str | None
    invoice_note: str | None
    maps_enabled: bool = False


def _out(company: Company) -> SettingsOut:
    from app.config import settings as env

    out = SettingsOut.model_validate(company)
    out.has_logo = bool(company.logo_file_key)
    out.maps_enabled = bool(env.google_maps_api_key)
    return out


@router.get("/settings", response_model=SettingsOut)
def read_settings(ctx: Ctx = Depends(any_role)) -> SettingsOut:
    return _out(ctx.company)


@router.patch("/settings", response_model=SettingsOut)
def update_settings(
    body: SettingsIn,
    request: Request,
    ctx: Ctx = Depends(admin_only),
    db: Session = Depends(get_db),
) -> SettingsOut:
    s = ctx.company
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if getattr(s, k) != v}
    # Numbers only go up, so a number is never handed out twice.
    for field in ("next_load_number", "next_invoice_number"):
        if field in changes and changes[field] < getattr(s, field):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Numbers can only be raised, never lowered.",
            )
    if "name" in changes and changes["name"] is None:
        del changes["name"]
    for key, value in changes.items():
        setattr(s, key, value)
    if changes:
        log_audit(db, request, "settings_changed", actor_id=ctx.user.id,
                  company_id=ctx.company_id, entity_type="settings",
                  details={k: str(v) for k, v in changes.items()})  # fmt: skip
    db.commit()
    return _out(s)


@router.post("/settings/logo", response_model=SettingsOut)
async def upload_logo(
    file: UploadFile,
    request: Request,
    ctx: Ctx = Depends(admin_only),
    db: Session = Depends(get_db),
) -> SettingsOut:
    data = await file.read(storage.MAX_BYTES + 1)
    content_type = storage.sniff(data)
    if content_type not in ("image/png", "image/jpeg"):
        raise HTTPException(400, "The logo must be a PNG or JPG image.")
    if len(data) > storage.MAX_BYTES:
        raise HTTPException(413, "Files can be at most 10 MB.")
    s = ctx.company
    old = s.logo_file_key
    s.logo_file_key = storage.save(data, content_type, f"companies/{s.id}/logo")
    log_audit(db, request, "settings_changed", actor_id=ctx.user.id, company_id=ctx.company_id,
              entity_type="settings", details={"logo": "uploaded"})  # fmt: skip
    db.commit()
    if old:
        storage.delete(old)
    return _out(s)


@router.get("/settings/logo")
def get_logo(ctx: Ctx = Depends(any_role)) -> Response:
    s = ctx.company
    if not s.logo_file_key:
        raise HTTPException(404, "No logo uploaded.")
    data = storage.load(s.logo_file_key)
    return Response(data, media_type=storage.sniff(data) or "application/octet-stream")


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    user_name: str | None = None
    action: str
    entity_type: str
    entity_id: str | None
    details: dict[str, Any] | None
    ip_address: str | None


class AuditPage(BaseModel):
    items: list[AuditOut]
    total: int


@router.get("/audit-log", response_model=AuditPage)
def audit_log(
    action: str | None = None,
    user_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 50,
    ctx: Ctx = Depends(admin_only),
    db: Session = Depends(get_db),
) -> AuditPage:
    query = (
        select(AuditLog, User.full_name)
        .outerjoin(User, User.id == AuditLog.user_id)
        .where(AuditLog.company_id == ctx.company_id)
    )
    if action:
        query = query.where(AuditLog.action.ilike(f"%{action}%"))
    if user_id:
        query = query.where(AuditLog.user_id == user_id)
    if date_from:
        query = query.where(AuditLog.created_at >= datetime.combine(date_from, time.min))
    if date_to:
        query = query.where(AuditLog.created_at <= datetime.combine(date_to, time.max))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    page_size = max(1, min(page_size, 200))
    rows = db.execute(
        query.order_by(AuditLog.created_at.desc())
        .offset((max(page, 1) - 1) * page_size)
        .limit(page_size)
    ).all()
    items = []
    for log, name in rows:
        out = AuditOut.model_validate(log)
        out.user_name = name
        items.append(out)
    return AuditPage(items=items, total=total)
