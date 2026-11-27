"""Dashboard tiles, weekly revenue/margin and the "needs attention" list.

The admin sees the whole company. A dispatcher sees only their own loads that are still with
dispatch, and gets operational numbers only: the money keys are left out of the response.
Accounts has no dashboard; their home is the Accounts portal.
"""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.accounting import Invoice
from app.models.lists import Carrier, Driver, Trailer, Truck
from app.models.load import Load, LoadEvent
from app.routers.loads import visible
from app.security import Ctx, require_role
from app.services import rates
from app.services.status import BOARD
from app.services.warnings import SOON_DAYS

router = APIRouter(tags=["dashboard"])
DASHBOARD_ROLES = require_role("admin", "dispatcher")
STALE_HOURS = 4
DONE = ("delivered", "to_invoice", "invoiced")


class Week(BaseModel):
    week_start: date
    revenue_cents: int
    margin_cents: int


class Attention(BaseModel):
    kind: Literal["check_call", "expiry"]
    name: str
    what: str
    when: date | None = None
    expired: bool = False
    load_id: uuid.UUID | None = None
    list: str | None = None  # master list name, with `id`, for expiry items
    id: uuid.UUID | None = None


class Dashboard(BaseModel):
    period_from: date
    period_to: date
    open_loads: int
    delivered_count: int
    delivered_not_invoiced_count: int
    attention: list[Attention]
    # Money: only set for Admin and Accounting (excluded from the JSON when unset)
    revenue_cents: int | None = None
    margin_cents: int | None = None
    margin_bp: int | None = None
    delivered_not_invoiced_cents: int | None = None
    unpaid_invoices_cents: int | None = None
    weekly: list[Week] | None = None


def _week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())  # Monday


def _stale_loads(db: Session, ctx: Ctx, now: datetime) -> list[Attention]:
    loads = list(db.scalars(visible(select(Load), ctx).where(Load.status == "on_route")).unique())
    if not loads:
        return []
    last: dict[uuid.UUID, datetime] = {}
    calls = db.execute(
        select(LoadEvent.load_id, func.max(LoadEvent.created_at))
        .where(
            LoadEvent.load_id.in_([x.id for x in loads]),
            (LoadEvent.event_type == "check_call")
            | ((LoadEvent.event_type == "status_change") & (LoadEvent.to_status == "on_route")),
        )
        .group_by(LoadEvent.load_id)
    )
    for load_id, at in calls:
        last[load_id] = at
    out = []
    for load in loads:
        seen = last.get(load.id, load.updated_at)
        hours = (now - seen).total_seconds() / 3600
        if hours >= STALE_HOURS:
            out.append(Attention(
                kind="check_call", name=f"Load #{load.load_number}",
                what=f"No check call for {int(hours)} hours", load_id=load.id,
            ))  # fmt: skip
    return out


def _expiring(db: Session, ctx: Ctx, today: date) -> list[Attention]:
    limit = today + timedelta(days=SOON_DAYS)
    checks: list[tuple[str, Any, list[tuple[str, str]], str]] = [
        ("drivers", Driver, [("cdl_expiry", "CDL"), ("medical_card_expiry", "Medical card")],
         "name"),
        ("trucks", Truck, [("plate_expiry", "Plate"), ("inspection_expiry", "Inspection"),
                           ("insurance_expiry", "Insurance")], "unit_number"),
        ("trailers", Trailer, [("plate_expiry", "Plate"), ("inspection_expiry", "Inspection")],
         "unit_number"),
        ("carriers", Carrier, [("insurance_expiry", "Insurance")], "name"),
    ]  # fmt: skip
    out = []
    for list_name, model, fields, label in checks:
        rows = db.scalars(
            select(model).where(model.company_id == ctx.company_id, model.is_active.is_(True))
        )
        for row in rows:
            for field, what in fields:
                when: date | None = getattr(row, field)
                if when is not None and when <= limit:
                    name = getattr(row, label)
                    if list_name in ("trucks", "trailers"):
                        name = f"{list_name[:-1].title()} {name}"
                    out.append(Attention(
                        kind="expiry", name=name, what=what, when=when,
                        expired=when < today, list=list_name, id=row.id,
                    ))  # fmt: skip
    return sorted(out, key=lambda a: a.when or today)


@router.get("/dashboard", response_model=Dashboard, response_model_exclude_unset=True)
def dashboard(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    ctx: Ctx = Depends(DASHBOARD_ROLES),
    db: Session = Depends(get_db),
) -> Dashboard:
    today = date.today()
    start = date_from or today.replace(day=1)
    end = date_to or (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(1)

    # ponytail: totals computed in Python over the period's loads; fine for thousands of loads,
    # move to SQL sums if the dashboard gets slow.
    loads = visible(select(Load), ctx)
    delivered = list(
        db.scalars(
            loads.where(
                Load.status.in_(DONE),
                Load.delivered_at >= datetime.combine(start, time.min, UTC),
                Load.delivered_at < datetime.combine(end + timedelta(days=1), time.min, UTC),
            )
        ).unique()
    )
    not_invoiced = list(
        db.scalars(loads.where(Load.status.in_(("delivered", "to_invoice")))).unique()
    )
    open_loads = (
        db.scalar(
            select(func.count()).select_from(
                loads.where(Load.status.in_(BOARD)).order_by(None).subquery()
            )
        )
        or 0
    )
    out = Dashboard(
        period_from=start, period_to=end, open_loads=open_loads,
        delivered_count=len(delivered), delivered_not_invoiced_count=len(not_invoiced),
        attention=_stale_loads(db, ctx, datetime.now(UTC)) + _expiring(db, ctx, today),
    )  # fmt: skip
    if ctx.role != "admin":
        return out

    weeks: dict[date, list[int]] = {}
    week = _week_start(start)
    while week <= end:
        weeks[week] = [0, 0]
        week += timedelta(days=7)
    revenue = margin = 0
    for load in delivered:
        money = rates.load_money(load)
        revenue += money["customer"]["total"]
        margin += money["margin_cents"]
        assert load.delivered_at is not None
        bucket = weeks.setdefault(_week_start(load.delivered_at.astimezone().date()), [0, 0])
        bucket[0] += money["customer"]["total"]
        bucket[1] += money["margin_cents"]

    out.revenue_cents = revenue
    out.margin_cents = margin
    out.margin_bp = rates.round_cents(Decimal(margin) * 10000 / revenue) if revenue else None
    out.delivered_not_invoiced_cents = sum(rates.customer_side(x).total for x in not_invoiced)
    out.unpaid_invoices_cents = (
        db.scalar(
            select(func.sum(Invoice.total_cents)).where(
                Invoice.company_id == ctx.company_id, Invoice.status == "open"
            )
        )
        or 0
    )
    out.weekly = [Week(week_start=w, revenue_cents=r, margin_cents=m)
                  for w, (r, m) in sorted(weeks.items())]  # fmt: skip
    return out
