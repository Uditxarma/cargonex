"""Loads: create (active or pending), edit with optimistic locking, status moves, duplicate,
check calls, warnings, board/summary listing and CSV export.

Who sees what (see visible()):
- a dispatcher sees only the loads they created, and only until they send the load to
  Accounts (To Invoice); after that it is gone from their screens;
- Accounts sees only loads that are with Accounts (To Invoice, Invoiced);
- the admin sees every load of the company.
"""

import csv
import io
import itertools
import json
import urllib.request
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime
from typing import Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings as env
from app.db import get_db
from app.models.accounting import Invoice
from app.models.lists import Carrier, Customer, Driver, Location, Trailer, Truck
from app.models.load import Load, LoadCharge, LoadEvent, Stop
from app.models.user import User
from app.schemas.loads import (
    EventIn,
    EventOut,
    LoadIn,
    LoadOut,
    LoadPage,
    LoadRow,
    LoadUpdate,
    Place,
    Ref,
    StatusIn,
    StopOut,
    Warning,
)
from app.security import Ctx, get_owned, log_audit, require_role
from app.services import rates
from app.services.numbering import next_load_number
from app.services.status import (
    BOARD,
    LABELS,
    WITH_ACCOUNTS,
    allowed_moves,
    check_move,
    is_assigned,
)
from app.services.warnings import assignment_warnings

router = APIRouter(prefix="/loads", tags=["loads"])
ANY_ROLE = require_role("admin", "dispatcher", "accounts")
DISPATCH = require_role("admin", "dispatcher")

STALE = "This load was changed by someone else. Reload to see their changes."

# ---- Helpers ------------------------------------------------------------------------------


def visible(query: Select[tuple[Load]], ctx: Ctx) -> Select[tuple[Load]]:
    query = query.where(Load.company_id == ctx.company_id)
    if ctx.role == "dispatcher":
        query = query.where(Load.dispatcher_id == ctx.user.id, Load.status.not_in(WITH_ACCOUNTS))
    elif ctx.role == "accounts":
        query = query.where(Load.status.in_(WITH_ACCOUNTS))
    return query


def get_load(db: Session, load_id: uuid.UUID, ctx: Ctx, *, for_update: bool = False) -> Load:
    query = visible(select(Load).where(Load.id == load_id), ctx)
    if for_update:
        query = query.with_for_update(of=Load)
    load = db.scalars(query).unique().first()
    if load is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That load was not found.")
    return load


def _ref(obj: Any, name: str | None = None, phone: str | None = None) -> Ref | None:
    if obj is None:
        return None
    return Ref(id=obj.id, name=name or obj.name, phone=phone)


def _event_out(e: LoadEvent) -> EventOut:
    out = EventOut.model_validate(e)
    out.user_name = e.user.full_name if e.user else None
    return out


def _ends(load: Load) -> tuple[Stop | None, Stop | None]:
    pickups = [s for s in load.stops if s.stop_type == "pickup"]
    deliveries = [s for s in load.stops if s.stop_type == "delivery"]
    return (pickups[0] if pickups else None, deliveries[-1] if deliveries else None)


def _invoice(db: Session, load: Load) -> Invoice | None:
    return db.get(Invoice, load.invoice_id) if load.invoice_id else None


def _locked_reason(load: Load) -> str | None:
    if load.status in WITH_ACCOUNTS:
        return "This load is with Accounts. Ask Accounts or an admin to reopen it to change it."
    return None


def load_out(db: Session, load: Load, role: str) -> LoadOut:
    data = {c: getattr(load, c) for c in LoadIn.model_fields if c not in ("stops", "charges")}
    inv = _invoice(db, load)
    driver = load.driver
    return LoadOut(
        **data,
        id=load.id, load_number=load.load_number, status=load.status,
        previous_status=load.previous_status, version=load.version,
        created_at=load.created_at, updated_at=load.updated_at,
        customer=_ref(load.customer, phone=load.customer.phone),
        dispatcher=_ref(load.dispatcher, load.dispatcher.full_name) if load.dispatcher else None,
        driver=_ref(driver, phone=driver.phone) if driver else None,
        truck=_ref(load.truck, load.truck.unit_number) if load.truck else None,
        trailer=_ref(load.trailer, load.trailer.unit_number) if load.trailer else None,
        carrier=_ref(load.carrier, phone=load.carrier.phone) if load.carrier else None,
        stops=[
            StopOut.model_validate({
                **{k: getattr(s, k) for k in StopOut.model_fields if hasattr(s, k)},
                "location_name": s.location.name,
                "address": s.location.address1,
                "city": s.location.city,
                "state": s.location.state,
                "location_notes": s.location.notes,
            })
            for s in load.stops
        ],
        charges=load.charges,
        money=rates.load_money(load), allowed_moves=allowed_moves(load, role),
        invoice_id=load.invoice_id, invoice_number=inv.invoice_number if inv else None,
        invoice_status=inv.status if inv else None,
        invoice_sent_at=inv.sent_at if inv else None,
        delivered_at=load.delivered_at, sent_to_accounts_at=load.sent_to_accounts_at,
        locked_reason=_locked_reason(load),
        can_reopen=role in ("admin", "accounts") and load.status in WITH_ACCOUNTS,
    )  # fmt: skip


def add_event(db: Session, load: Load, user: User | None, event_type: str, **fields: Any) -> None:
    db.add(LoadEvent(load_id=load.id, event_type=event_type,
                     user_id=user.id if user else None, **fields))  # fmt: skip


def _check_refs(db: Session, ctx: Ctx, body: LoadIn) -> None:
    """Every record the load points at must belong to this company. A dispatcher may only
    book loads for the customers the admin assigned to them."""
    customer = get_owned(db, Customer, body.customer_id, ctx, "customer")
    if ctx.role == "dispatcher" and customer.dispatcher_id != ctx.user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This customer is not assigned to you. Ask your admin to assign it.",
        )
    refs: list[tuple[Any, uuid.UUID | None, str]] = [
        (Driver, body.driver_id, "driver"), (Truck, body.truck_id, "truck"),
        (Trailer, body.trailer_id, "trailer"), (Carrier, body.carrier_id, "carrier"),
        *((Location, s.location_id, "location") for s in body.stops),
    ]  # fmt: skip
    for model, row_id, what in refs:
        if row_id is not None:
            get_owned(db, model, row_id, ctx, what)


def _apply(db: Session, load: Load, body: LoadIn) -> None:
    """Copy the form onto the load and replace its stops and charges."""
    for key, value in body.model_dump(exclude={"stops", "charges"}).items():
        setattr(load, key, value)
    # Keep only the side that is in use, so money and documents never mix them up.
    if body.assignment_type != "driver":
        load.driver_id = load.truck_id = load.trailer_id = None
    if body.assignment_type != "carrier":
        load.carrier_id = None
    load.stops = [Stop(sequence=i + 1, **s.model_dump()) for i, s in enumerate(body.stops)]
    load.charges = [LoadCharge(**c.model_dump()) for c in body.charges]


def _validate(db: Session, ctx: Ctx, load: Load) -> None:
    if load.status != "pending":
        kinds = {s.stop_type for s in load.stops}
        if kinds != {"pickup", "delivery"}:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "An active load needs at least one pickup and one delivery.",
            )
    if load.status not in ("pending", "open", "covered", "refused", "deleted") and not (
        is_assigned(load)
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"A load at {LABELS[load.status]} needs a driver and truck, or a carrier.",
        )
    blocks = [
        w.message
        for w in assignment_warnings(db, ctx, carrier_id=load.carrier_id, exclude_load_id=load.id)
        if w.level == "block"
    ]
    if blocks:
        raise HTTPException(status.HTTP_409_CONFLICT, blocks[0])


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "One of the selected records no longer exists."
        ) from None


# ---- Listing ------------------------------------------------------------------------------

PICKUP_DATE = (
    select(func.min(Stop.date))
    .where(Stop.load_id == Load.id, Stop.stop_type == "pickup")
    .correlate(Load)
    .scalar_subquery()
)
DELIVERY_DATE = (
    select(func.max(Stop.date))
    .where(Stop.load_id == Load.id, Stop.stop_type == "delivery")
    .correlate(Load)
    .scalar_subquery()
)
SORTS: dict[str, Any] = {
    "load_number": Load.load_number,
    "status": Load.status,
    "customer": Customer.name,
    "pickup_date": PICKUP_DATE,
    "delivery_date": DELIVERY_DATE,
    "created_at": Load.created_at,
}


def _filtered(
    ctx: Ctx,
    group: str,
    statuses: list[str],
    date_field: str,
    date_from: date | None,
    date_to: date | None,
    customer_id: uuid.UUID | None,
    driver_id: uuid.UUID | None,
    carrier_id: uuid.UUID | None,
    invoice_status: str | None,
    q: str | None,
) -> Select[tuple[Load]]:
    query = visible(select(Load).join(Customer, Customer.id == Load.customer_id), ctx)
    if group == "board":
        query = query.where(Load.status.in_(BOARD))
    elif group == "delivered":
        query = query.where(Load.status == "delivered")
    else:
        query = query.where(Load.status != "deleted") if "deleted" not in statuses else query
    if statuses:
        query = query.where(Load.status.in_(statuses))
    column = DELIVERY_DATE if date_field == "delivery" else PICKUP_DATE
    if date_from:
        query = query.where(column >= date_from)
    if date_to:
        query = query.where(column <= date_to)
    if customer_id:
        query = query.where(Load.customer_id == customer_id)
    if driver_id:
        query = query.where(Load.driver_id == driver_id)
    if carrier_id:
        query = query.where(Load.carrier_id == carrier_id)
    if invoice_status == "none":
        query = query.where(Load.invoice_id.is_(None))
    elif invoice_status in ("open", "paid", "void"):
        query = query.join(Invoice, Invoice.id == Load.invoice_id).where(
            Invoice.status == invoice_status
        )
    if q and q.strip():
        term = q.strip()
        like = f"%{term}%"
        conditions: list[Any] = [Load.customer_ref.ilike(like), Customer.name.ilike(like)]
        if term.lstrip("#").isdigit():
            conditions.append(Load.load_number == int(term.lstrip("#")))
        query = query.where(or_(*conditions))
    return query


def _rows(db: Session, loads: list[Load], role: str) -> list[LoadRow]:
    ids = [load.id for load in loads]
    calls: dict[uuid.UUID, list[LoadEvent]] = defaultdict(list)
    if ids:
        for e in db.scalars(
            select(LoadEvent)
            .where(LoadEvent.load_id.in_(ids), LoadEvent.event_type == "check_call")
            .order_by(LoadEvent.created_at.desc())
        ):
            if len(calls[e.load_id]) < 3:
                calls[e.load_id].append(e)
    invoices = {
        i.id: i
        for i in db.scalars(
            select(Invoice).where(Invoice.id.in_([x.invoice_id for x in loads if x.invoice_id]))
        )
    }
    rows = []
    for load in loads:
        first, last = _ends(load)
        money = rates.load_money(load)
        inv = invoices.get(load.invoice_id) if load.invoice_id else None
        rows.append(LoadRow(
            id=load.id, load_number=load.load_number, status=load.status, version=load.version,
            customer=Ref(id=load.customer.id, name=load.customer.name),
            customer_ref=load.customer_ref, equipment_type=load.equipment_type,
            origin=Place(city=first.location.city, state=first.location.state) if first else None,
            destination=Place(city=last.location.city, state=last.location.state)
            if last else None,
            pickup_date=first.date if first else None,
            delivery_date=last.date if last else None,
            assignment_type=load.assignment_type,
            driver=_ref(load.driver, phone=load.driver.phone) if load.driver else None,
            carrier=_ref(load.carrier, phone=load.carrier.phone) if load.carrier else None,
            truck_unit=load.truck.unit_number if load.truck else None,
            trailer_unit=load.trailer.unit_number if load.trailer else None,
            customer_total_cents=money["customer"]["total"], margin_cents=money["margin_cents"],
            invoice_status=inv.status if inv else None,
            invoice_number=inv.invoice_number if inv else None,
            recent_check_calls=[_event_out(e) for e in calls[load.id]],
            allowed_moves=allowed_moves(load, role), created_at=load.created_at,
        ))  # fmt: skip
    return rows


class Filters:
    """Query parameters shared by the listing and the CSV export."""

    def __init__(
        self,
        group: Literal["board", "delivered", "all"] = "all",
        status_in: list[str] = Query([], alias="status"),
        date_field: Literal["pickup", "delivery"] = "pickup",
        date_from: date | None = Query(None, alias="from"),
        date_to: date | None = Query(None, alias="to"),
        customer_id: uuid.UUID | None = None,
        driver_id: uuid.UUID | None = None,
        carrier_id: uuid.UUID | None = None,
        invoice_status: str | None = None,
        q: str | None = None,
        sort: str = "-load_number",
    ) -> None:
        statuses = [s for v in status_in for s in v.split(",") if s]
        self.args = (group, statuses, date_field, date_from, date_to,
                     customer_id, driver_id, carrier_id, invoice_status, q)  # fmt: skip
        self.sort = sort

    def query(self, ctx: Ctx) -> Select[tuple[Load]]:
        query = _filtered(ctx, *self.args)
        column = SORTS.get(self.sort.lstrip("-"), Load.load_number)
        order = column.desc().nulls_last() if self.sort.startswith("-") else column.asc()
        return query.order_by(order, Load.created_at.desc())


@router.get("", response_model=LoadPage)
def list_loads(
    filters: Filters = Depends(),
    page: int = 1,
    page_size: int = 50,
    ctx: Ctx = Depends(ANY_ROLE),
    db: Session = Depends(get_db),
) -> LoadPage:
    query = filters.query(ctx)
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    page_size = max(1, min(page_size, 500))
    loads = list(db.scalars(query.offset((max(page, 1) - 1) * page_size).limit(page_size)).unique())
    return LoadPage(items=_rows(db, loads, ctx.role), total=total)


@router.get("/export.csv")
def export_csv(
    filters: Filters = Depends(),
    ctx: Ctx = Depends(ANY_ROLE),
    db: Session = Depends(get_db),
) -> Response:
    loads = list(db.scalars(filters.query(ctx).limit(10_000)).unique())
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([
        "load_number", "status", "customer", "customer_ref", "origin", "destination",
        "pickup_date", "delivery_date", "driver_or_carrier", "truck",
        "customer_total", "margin", "invoice_number", "invoice_status",
    ])  # fmt: skip
    for r in _rows(db, loads, ctx.role):
        writer.writerow([
            r.load_number or "", LABELS[r.status], r.customer.name, r.customer_ref or "",
            f"{r.origin.city}, {r.origin.state}" if r.origin else "",
            f"{r.destination.city}, {r.destination.state}" if r.destination else "",
            r.pickup_date or "", r.delivery_date or "",
            (r.driver or r.carrier).name if (r.driver or r.carrier) else "",  # type: ignore[union-attr]
            r.truck_unit or "", f"{r.customer_total_cents / 100:.2f}",
            f"{r.margin_cents / 100:.2f}", r.invoice_number or "", r.invoice_status or "",
        ])  # fmt: skip
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="loads.csv"'},
    )


class MilesIn(BaseModel):
    location_ids: list[uuid.UUID]


@router.post("/miles")
def calculate_miles(
    body: MilesIn, ctx: Ctx = Depends(DISPATCH), db: Session = Depends(get_db)
) -> dict[str, int]:
    """Loaded miles across the stops in order, from Google's Distance Matrix API."""
    key = env.google_maps_api_key
    if not key:
        raise HTTPException(404, "Mileage lookup is not configured.")
    if len(body.location_ids) < 2:
        raise HTTPException(400, "Add at least two stops with locations.")
    addresses = []
    for location_id in body.location_ids[:25]:
        loc = db.get(Location, location_id)
        if loc is None or loc.company_id != ctx.company_id:
            raise HTTPException(400, "One of the stop locations no longer exists.")
        parts = [loc.address1, loc.city, loc.state, loc.postal_code, loc.country]
        addresses.append(", ".join(p for p in parts if p))
    meters = 0
    for origin, destination in itertools.pairwise(addresses):
        query = urlencode({"origins": origin, "destinations": destination,
                           "units": "imperial", "key": key})  # fmt: skip
        url = f"https://maps.googleapis.com/maps/api/distancematrix/json?{query}"
        try:
            with urllib.request.urlopen(url, timeout=10) as r:  # noqa: S310 - fixed https host
                element = json.load(r)["rows"][0]["elements"][0]
        except (OSError, KeyError, IndexError, ValueError):
            raise HTTPException(502, "Could not reach Google Maps. Enter miles by hand.") from None
        if element.get("status") != "OK":
            raise HTTPException(400, f"Google could not route {origin} → {destination}.")
        meters += element["distance"]["value"]
    return {"miles": round(meters / 1609.344)}


@router.get("/warnings", response_model=list[Warning])
def warnings_for_selection(
    driver_id: uuid.UUID | None = None,
    truck_id: uuid.UUID | None = None,
    trailer_id: uuid.UUID | None = None,
    carrier_id: uuid.UUID | None = None,
    load_id: uuid.UUID | None = None,
    ctx: Ctx = Depends(DISPATCH),
    db: Session = Depends(get_db),
) -> list[Warning]:
    """For the load form, before the selection is saved."""
    return assignment_warnings(
        db, ctx, driver_id=driver_id, truck_id=truck_id, trailer_id=trailer_id,
        carrier_id=carrier_id, exclude_load_id=load_id,
    )  # fmt: skip


# ---- One load -----------------------------------------------------------------------------


@router.post("", response_model=LoadOut, status_code=201)
def create_load(
    body: LoadIn,
    request: Request,
    pending: bool = False,
    ctx: Ctx = Depends(DISPATCH),
    db: Session = Depends(get_db),
) -> LoadOut:
    _check_refs(db, ctx, body)
    load = Load(status="pending" if pending else "open", version=1, company_id=ctx.company_id,
                dispatcher_id=ctx.user.id)  # fmt: skip
    _apply(db, load, body)
    db.add(load)
    db.flush()
    _validate(db, ctx, load)
    if not pending:
        load.load_number = next_load_number(db, ctx.company_id)
    add_event(db, load, ctx.user, "status_change", to_status=load.status, note="Load created")
    log_audit(db, request, "load_created", actor_id=ctx.user.id, company_id=ctx.company_id,
              entity_type="load", entity_id=load.id,
              details={"load_number": load.load_number, "status": load.status})  # fmt: skip
    _commit(db)
    db.refresh(load)
    return load_out(db, load, ctx.role)


@router.get("/{load_id}", response_model=LoadOut)
def read_load(
    load_id: uuid.UUID, ctx: Ctx = Depends(ANY_ROLE), db: Session = Depends(get_db)
) -> LoadOut:
    return load_out(db, get_load(db, load_id, ctx), ctx.role)


@router.patch("/{load_id}", response_model=LoadOut)
def update_load(
    load_id: uuid.UUID,
    body: LoadUpdate,
    request: Request,
    ctx: Ctx = Depends(DISPATCH),
    db: Session = Depends(get_db),
) -> LoadOut:
    load = get_load(db, load_id, ctx, for_update=True)
    if load.version != body.version:
        raise HTTPException(status.HTTP_409_CONFLICT, STALE)
    if reason := _locked_reason(load):
        raise HTTPException(status.HTTP_409_CONFLICT, reason)
    _check_refs(db, ctx, body)
    _apply(db, load, body)
    load.version += 1
    db.flush()
    _validate(db, ctx, load)
    log_audit(db, request, "load_changed", actor_id=ctx.user.id, company_id=ctx.company_id,
              entity_type="load", entity_id=load.id)  # fmt: skip
    _commit(db)
    db.refresh(load)
    return load_out(db, load, ctx.role)


@router.post("/{load_id}/status", response_model=LoadOut)
def change_status(
    load_id: uuid.UUID,
    body: StatusIn,
    request: Request,
    ctx: Ctx = Depends(DISPATCH),
    db: Session = Depends(get_db),
) -> LoadOut:
    load = get_load(db, load_id, ctx, for_update=True)
    if load.version != body.version:
        raise HTTPException(status.HTTP_409_CONFLICT, STALE)
    check_move(load, body.to, ctx.role)
    before, now = load.status, datetime.now(UTC)

    if before == "pending" and body.to == "open":
        load.status = "open"
        _validate(db, ctx, load)  # an active load needs its stops
        load.load_number = next_load_number(db, ctx.company_id)
    if body.to in ("refused", "deleted"):
        load.previous_status = before
    elif before in ("refused", "deleted"):
        load.previous_status = None
    if body.to == "delivered":
        load.delivered_at = now
    elif before == "delivered" and body.to == "on_route":
        load.delivered_at = None
    note = None
    if body.to == "to_invoice":  # handed to Accounts; leaves the dispatcher's screens
        load.sent_to_accounts_at = now
        note = "Sent to Accounts for invoicing"

    load.status = body.to
    load.version += 1
    add_event(db, load, ctx.user, "status_change", from_status=before, to_status=body.to,
              note=note)  # fmt: skip
    log_audit(db, request, "load_status_changed", actor_id=ctx.user.id,
              company_id=ctx.company_id, entity_type="load", entity_id=load.id,
              details={"from": before, "to": body.to,
                       "load_number": load.load_number})  # fmt: skip
    _commit(db)
    db.refresh(load)
    return load_out(db, load, ctx.role)


@router.post("/{load_id}/duplicate", response_model=LoadOut, status_code=201)
def duplicate_load(
    load_id: uuid.UUID,
    request: Request,
    ctx: Ctx = Depends(DISPATCH),
    db: Session = Depends(get_db),
) -> LoadOut:
    """Same customer, rates, stops and charges; no dates, no assignment, a new number."""
    src = get_load(db, load_id, ctx)
    body = LoadIn.model_validate({
        **{c: getattr(src, c) for c in LoadIn.model_fields if c not in ("stops", "charges")},
        "assignment_type": "none", "driver_id": None, "truck_id": None, "trailer_id": None,
        "carrier_id": None,
        "stops": [{**{k: getattr(s, k) for k in ("stop_type", "location_id", "time_from",
                   "time_to", "commodity", "pieces", "weight_lbs", "notes")}} for s in src.stops],
        "charges": [{"side": c.side, "description": c.description,
                     "amount_cents": c.amount_cents} for c in src.charges],
    })  # fmt: skip
    return create_load(body, request, pending=src.status == "pending", ctx=ctx, db=db)


# ---- Events (history and check calls) -----------------------------------------------------


@router.get("/{load_id}/events", response_model=list[EventOut])
def list_events(
    load_id: uuid.UUID, ctx: Ctx = Depends(ANY_ROLE), db: Session = Depends(get_db)
) -> list[EventOut]:
    get_load(db, load_id, ctx)
    events = db.scalars(
        select(LoadEvent).where(LoadEvent.load_id == load_id).order_by(LoadEvent.created_at.desc())
    )
    return [_event_out(e) for e in events]


@router.post("/{load_id}/events", response_model=EventOut, status_code=201)
def add_check_call(
    load_id: uuid.UUID,
    body: EventIn,
    ctx: Ctx = Depends(ANY_ROLE),
    db: Session = Depends(get_db),
) -> EventOut:
    load = get_load(db, load_id, ctx)
    if body.event_type == "check_call" and ctx.role == "accounts":
        raise HTTPException(403, "Accounts can add notes, not check calls.")
    if body.event_type == "check_call" and not (body.city or body.note):
        raise HTTPException(400, "Give at least a city or a note for the check call.")
    event = LoadEvent(load_id=load.id, user_id=ctx.user.id, **body.model_dump())
    db.add(event)
    db.commit()
    db.refresh(event)
    return _event_out(event)


@router.get("/{load_id}/warnings", response_model=list[Warning])
def load_warnings(
    load_id: uuid.UUID, ctx: Ctx = Depends(ANY_ROLE), db: Session = Depends(get_db)
) -> list[Warning]:
    load = get_load(db, load_id, ctx)
    return assignment_warnings(
        db, ctx, driver_id=load.driver_id, truck_id=load.truck_id, trailer_id=load.trailer_id,
        carrier_id=load.carrier_id, exclude_load_id=load.id,
    )  # fmt: skip
