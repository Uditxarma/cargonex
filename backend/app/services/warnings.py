"""Assignment warnings (spec 6.6). Warn, do not block, except expired carrier insurance when
the company requires it."""

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.lists import Carrier, Driver, Trailer, Truck
from app.models.load import Load
from app.schemas.loads import Warning
from app.security import Ctx
from app.services.status import ACTIVE

SOON_DAYS = 30


def _expiry(what: str, when: date | None, today: date) -> str | None:
    if when is None:
        return None
    if when < today:
        return f"{what} expired on {when:%b %d, %Y}."
    if when <= today + timedelta(days=SOON_DAYS):
        return f"{what} expires on {when:%b %d, %Y}."
    return None


def assignment_warnings(
    db: Session,
    ctx: Ctx,
    *,
    driver_id: uuid.UUID | None = None,
    truck_id: uuid.UUID | None = None,
    trailer_id: uuid.UUID | None = None,
    carrier_id: uuid.UUID | None = None,
    exclude_load_id: uuid.UUID | None = None,
) -> list[Warning]:
    today = date.today()
    out: list[Warning] = []

    def add(msg: str | None) -> None:
        if msg:
            out.append(Warning(level="warning", message=msg))

    def own(model: type[Any], row_id: uuid.UUID | None) -> Any:
        row = db.get(model, row_id) if row_id else None
        return row if row is not None and row.company_id == ctx.company_id else None

    def busy(column: Any, label: str, value: uuid.UUID) -> None:
        query = select(Load.load_number).where(
            Load.company_id == ctx.company_id, column == value, Load.status.in_(ACTIVE)
        )
        if exclude_load_id:
            query = query.where(Load.id != exclude_load_id)
        number = db.scalars(query.limit(1)).first()
        if number is not None:
            add(f"{label} is already on load #{number}, which is in progress.")

    if driver_id and (d := own(Driver, driver_id)):
        add(_expiry(f"{d.name}'s medical card", d.medical_card_expiry, today))
        add(_expiry(f"{d.name}'s CDL", d.cdl_expiry, today))
        busy(Load.driver_id, d.name, driver_id)
    if truck_id and (t := own(Truck, truck_id)):
        label = f"Truck {t.unit_number}"
        add(_expiry(f"{label} plate", t.plate_expiry, today))
        add(_expiry(f"{label} inspection", t.inspection_expiry, today))
        add(_expiry(f"{label} insurance", t.insurance_expiry, today))
        busy(Load.truck_id, label, truck_id)
    if trailer_id and (tr := own(Trailer, trailer_id)):
        label = f"Trailer {tr.unit_number}"
        add(_expiry(f"{label} plate", tr.plate_expiry, today))
        add(_expiry(f"{label} inspection", tr.inspection_expiry, today))
    if carrier_id and (c := own(Carrier, carrier_id)):
        msg = _expiry(f"{c.name}'s insurance", c.insurance_expiry, today)
        expired = c.insurance_expiry is not None and c.insurance_expiry < today
        if expired and ctx.company.require_carrier_insurance:
            out.append(Warning(level="block", message=f"{msg} Company rules block this carrier."))
        else:
            add(msg)
    return out
