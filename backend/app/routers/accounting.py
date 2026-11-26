"""Accounting (spec 6.5): receivables and invoices, driver pay and settlements, carrier bills.

Pattern for all three: run a report, tick rows, preview, Generate (locks the rows so nobody is
paid twice), and every Generate can be undone. Admin and Accounting only.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import Date, Select, cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.accounting import CarrierBill, DriverSettlement, Invoice, SettlementLine
from app.models.lists import Customer, Driver, DriverRecurringItem
from app.models.load import Load
from app.models.user import User
from app.schemas.loads import AdjustmentOut, Ref
from app.security import log_audit, require_role
from app.services import pdf, rates
from app.services.numbering import get_settings, next_invoice_number

router = APIRouter(tags=["accounting"])
MONEY = require_role("admin", "accounting")
CLOSED = ("delivered", "completed")
MAX_ROWS = 500  # ponytail: no pagination; add it if a tab ever holds more than this


# ---- Shared helpers -----------------------------------------------------------------------


def _place(load: Load, kind: str, last: bool) -> str | None:
    stops = [s for s in load.stops if s.stop_type == kind]
    if not stops:
        return None
    loc = (stops[-1] if last else stops[0]).location
    return ", ".join(p for p in (loc.city, loc.state) if p) or loc.name


def _delivery_date(load: Load) -> date | None:
    deliveries = [s for s in load.stops if s.stop_type == "delivery" and s.date]
    if deliveries:
        return deliveries[-1].date
    return load.delivered_at.date() if load.delivered_at else None


def _lock(db: Session, ids: list[uuid.UUID]) -> list[Load]:
    """Row-lock the loads for this transaction, so two requests cannot act on them at once."""
    loads = list(db.scalars(select(Load).where(Load.id.in_(ids)).with_for_update(of=Load)).unique())
    if len(loads) != len(set(ids)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "One of the selected loads was not found.")
    return sorted(loads, key=lambda load: load.load_number or 0)


def _pdf_response(html: str, filename: str) -> Response:
    return Response(
        pdf.to_pdf(html),
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(filename)}"},
    )


def _ref(obj: Customer | Driver) -> Ref:
    return Ref(id=obj.id, name=obj.name, phone=obj.phone)


# ---- Receivables and invoices -------------------------------------------------------------


class ReceivableRow(BaseModel):
    load_id: uuid.UUID
    load_number: int | None
    version: int
    status: str
    customer: Ref
    customer_ref: str | None
    origin: str | None
    destination: str | None
    delivery_date: date | None
    total_cents: int
    invoice_id: uuid.UUID | None = None
    invoice_number: int | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    invoice_status: str | None = None
    paid_at: datetime | None = None
    days_outstanding: int | None = None


class InvoiceIn(BaseModel):
    load_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=200)]


class InvoiceOut(BaseModel):
    id: uuid.UUID
    invoice_number: int
    customer: Ref
    invoice_date: date
    due_date: date
    status: str
    total_cents: int
    paid_at: datetime | None
    load_ids: list[uuid.UUID]


def _invoice_out(db: Session, inv: Invoice) -> InvoiceOut:
    ids = list(db.scalars(select(Load.id).where(Load.invoice_id == inv.id)))
    return InvoiceOut(
        id=inv.id, invoice_number=inv.invoice_number, customer=_ref(inv.customer),
        invoice_date=inv.invoice_date, due_date=inv.due_date, status=inv.status,
        total_cents=inv.total_cents, paid_at=inv.paid_at, load_ids=ids,
    )  # fmt: skip


def _get_invoice(db: Session, invoice_id: uuid.UUID, *, for_update: bool = False) -> Invoice:
    query = select(Invoice).where(Invoice.id == invoice_id)
    if for_update:
        query = query.with_for_update(of=Invoice)
    inv = db.scalars(query).unique().first()
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That invoice was not found.")
    return inv


@router.get(
    "/accounting/receivables", response_model=list[ReceivableRow], dependencies=[Depends(MONEY)]
)
def receivables(
    tab: Literal["delivered", "completed", "invoiced", "paid"] = "delivered",
    customer_id: uuid.UUID | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
) -> list[ReceivableRow]:
    query: Select[tuple[Load]] = select(Load).join(Customer, Customer.id == Load.customer_id)
    if tab == "delivered":
        query = query.where(Load.status == "delivered").order_by(Load.delivered_at.desc())
    elif tab == "completed":
        query = query.where(Load.status == "completed", Load.invoice_id.is_(None)).order_by(
            Customer.name, Load.load_number
        )
    else:
        query = (
            query.join(Invoice, Invoice.id == Load.invoice_id)
            .where(Invoice.status == ("open" if tab == "invoiced" else "paid"))
            .order_by(Invoice.invoice_number.desc())
        )
    if customer_id:
        query = query.where(Load.customer_id == customer_id)
    if q and q.strip():
        term = q.strip().lstrip("#")
        conditions: list[Any] = [
            Customer.name.ilike(f"%{term}%"),
            Load.customer_ref.ilike(f"%{term}%"),
        ]
        if term.isdigit():
            conditions.append(Load.load_number == int(term))
        query = query.where(or_(*conditions))
    loads = list(db.scalars(query.limit(MAX_ROWS)).unique())
    invoices = {
        i.id: i
        for i in db.scalars(
            select(Invoice).where(Invoice.id.in_([x.invoice_id for x in loads if x.invoice_id]))
        ).unique()
    }
    today = date.today()
    rows = []
    for load in loads:
        inv = invoices.get(load.invoice_id) if load.invoice_id else None
        row = ReceivableRow(
            load_id=load.id, load_number=load.load_number, version=load.version,
            status=load.status, customer=_ref(load.customer), customer_ref=load.customer_ref,
            origin=_place(load, "pickup", last=False),
            destination=_place(load, "delivery", last=True),
            delivery_date=_delivery_date(load), total_cents=rates.customer_side(load).total,
        )  # fmt: skip
        if inv:
            row.invoice_id, row.invoice_number = inv.id, inv.invoice_number
            row.invoice_date, row.due_date = inv.invoice_date, inv.due_date
            row.invoice_status, row.paid_at = inv.status, inv.paid_at
            if inv.status == "open":
                row.days_outstanding = (today - inv.invoice_date).days
        rows.append(row)
    return rows


@router.post("/invoices", response_model=InvoiceOut, status_code=201)
def create_invoice(
    body: InvoiceIn,
    request: Request,
    user: User = Depends(MONEY),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    loads = _lock(db, body.load_ids)
    for load in loads:
        if load.invoice_id:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Load #{load.load_number} is already invoiced."
            )
        if load.status != "completed":
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Load #{load.load_number} is not Completed. Only Completed loads can be invoiced.",
            )
    if len({load.customer_id for load in loads}) > 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invoice one customer at a time.")

    settings = get_settings(db)
    customer = loads[0].customer
    delivered = [load.delivered_at.date() for load in loads if load.delivered_at]
    invoice_date = (
        max(delivered) if settings.invoice_date_mode == "delivery" and delivered else date.today()
    )
    inv = Invoice(
        invoice_number=next_invoice_number(db), customer_id=customer.id,
        invoice_date=invoice_date,
        due_date=invoice_date + timedelta(days=customer.payment_terms_days),
        status="open", total_cents=sum(rates.customer_side(load).total for load in loads),
        note=settings.invoice_note,
    )  # fmt: skip
    db.add(inv)
    db.flush()
    for load in loads:
        load.invoice_id = inv.id
    log_audit(db, request, "invoice_created", actor_id=user.id, entity_type="invoice",
              entity_id=inv.id, details={"invoice_number": inv.invoice_number,
              "load_numbers": [load.load_number for load in loads],
              "total_cents": inv.total_cents})  # fmt: skip
    db.commit()
    db.refresh(inv)
    return _invoice_out(db, inv)


@router.post("/invoices/{invoice_id}/void", response_model=InvoiceOut)
def void_invoice(
    invoice_id: uuid.UUID,
    request: Request,
    user: User = Depends(MONEY),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    """The number stays on the void invoice for the record; the loads go back to Completed."""
    inv = _get_invoice(db, invoice_id, for_update=True)
    if inv.status != "open":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Only open invoices can be voided. Mark it unpaid first."
            if inv.status == "paid"
            else "This invoice is already void.",
        )
    loads = list(db.scalars(select(Load).where(Load.invoice_id == inv.id)).unique())
    for load in loads:
        load.invoice_id = None
    inv.status = "void"
    log_audit(db, request, "invoice_voided", actor_id=user.id, entity_type="invoice",
              entity_id=inv.id, details={"invoice_number": inv.invoice_number,
              "load_numbers": [load.load_number for load in loads]})  # fmt: skip
    db.commit()
    return _invoice_out(db, inv)


def _set_paid(
    db: Session, request: Request, user: User, invoice_id: uuid.UUID, paid: bool
) -> Invoice:
    inv = _get_invoice(db, invoice_id, for_update=True)
    if inv.status != ("open" if paid else "paid"):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Only open invoices can be marked paid." if paid else "This invoice is not paid.",
        )
    inv.status = "paid" if paid else "open"
    inv.paid_at = datetime.now(UTC) if paid else None
    log_audit(db, request, "invoice_paid" if paid else "invoice_unpaid", actor_id=user.id,
              entity_type="invoice", entity_id=inv.id,
              details={"invoice_number": inv.invoice_number})  # fmt: skip
    db.commit()
    return inv


@router.post("/invoices/{invoice_id}/paid", response_model=InvoiceOut)
def mark_paid(
    invoice_id: uuid.UUID,
    request: Request,
    user: User = Depends(MONEY),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    return _invoice_out(db, _set_paid(db, request, user, invoice_id, paid=True))


@router.post("/invoices/{invoice_id}/unpaid", response_model=InvoiceOut)
def mark_unpaid(
    invoice_id: uuid.UUID,
    request: Request,
    user: User = Depends(MONEY),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    return _invoice_out(db, _set_paid(db, request, user, invoice_id, paid=False))


@router.get("/invoices/{invoice_id}.pdf", dependencies=[Depends(MONEY)])
def invoice_pdf(invoice_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    from app.services.documents import invoice_html  # written by the documents work stream

    inv = _get_invoice(db, invoice_id)
    loads = list(
        db.scalars(
            select(Load).where(Load.invoice_id == inv.id).order_by(Load.load_number)
        ).unique()
    )
    return _pdf_response(invoice_html(db, loads, inv), f"invoice-{inv.invoice_number}.pdf")


# ---- Driver pay and settlements -----------------------------------------------------------


class DriverPayRow(BaseModel):
    load_id: uuid.UUID
    load_number: int | None
    status: str
    delivery_date: date | None
    origin: str | None
    destination: str | None
    pay_basis: str
    standard_pay_cents: int
    adjustments: list[AdjustmentOut]
    total_cents: int


class RecurringOut(BaseModel):
    id: uuid.UUID
    kind: str
    description: str
    amount_cents: int


class SettlementSummary(BaseModel):
    id: uuid.UUID
    created_at: datetime
    period_start: date
    period_end: date
    status: str
    total_cents: int
    load_count: int


class DriverPayReport(BaseModel):
    driver: Ref
    loads: list[DriverPayRow]
    recurring_items: list[RecurringOut]
    settlements: list[SettlementSummary]


class SettlementIn(BaseModel):
    driver_id: uuid.UUID
    period_start: date
    period_end: date
    load_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=200)]
    include_recurring: bool = True


class LineOut(BaseModel):
    kind: str
    description: str
    amount_cents: int  # signed: deductions are negative
    load_id: uuid.UUID | None = None


class SettlementPreview(BaseModel):
    driver: Ref
    period_start: date
    period_end: date
    lines: list[LineOut]
    total_cents: int


class SettlementOut(SettlementPreview):
    id: uuid.UUID
    status: str
    created_at: datetime


def _basis(load: Load) -> str:
    pay_type, pay_rate = rates.effective_driver_pay(load)
    miles = (
        load.driver_miles
        if load.driver_miles is not None
        else (load.loaded_miles + load.empty_miles)
    )
    return rates.pay_basis(pay_type, pay_rate, miles, load.driver_hours)


def _route(load: Load) -> str:
    origin = _place(load, "pickup", last=False) or "?"
    return f"{origin} → {_place(load, 'delivery', last=True) or '?'}"


def _get_driver(db: Session, driver_id: uuid.UUID) -> Driver:
    driver = db.get(Driver, driver_id)
    if driver is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That driver was not found.")
    return driver


def _lines(
    db: Session, driver: Driver, loads: list[Load], include_recurring: bool
) -> tuple[list[LineOut], int]:
    """Settlement lines and total. Signs: deductions negative, everything else positive."""
    lines: list[LineOut] = []
    buckets: dict[str, list[int]] = {k: [] for k in (
        "standard", "addition", "deduction", "reimbursement",
        "recurring_addition", "recurring_deduction")}  # fmt: skip
    for load in loads:
        pay = rates.driver_pay(load)
        buckets["standard"].append(pay)
        lines.append(LineOut(kind="standard", load_id=load.id, amount_cents=pay,
                             description=f"Load #{load.load_number} · {_route(load)} · "
                                         f"{_basis(load)}"))  # fmt: skip
        for adj in load.pay_adjustments:
            buckets[adj.kind].append(adj.amount_cents)
            sign = -1 if adj.kind == "deduction" else 1
            lines.append(LineOut(kind=adj.kind, load_id=load.id,
                                 description=f"Load #{load.load_number} · {adj.description}",
                                 amount_cents=sign * adj.amount_cents))  # fmt: skip
    if include_recurring:
        for item in _recurring(db, driver.id):
            kind = f"recurring_{item.kind}"
            buckets[kind].append(item.amount_cents)
            sign = -1 if item.kind == "deduction" else 1
            lines.append(LineOut(kind=kind, description=item.description,
                                 amount_cents=sign * item.amount_cents))  # fmt: skip
    total = rates.settlement_total(
        buckets["standard"], buckets["addition"], buckets["deduction"],
        buckets["reimbursement"], buckets["recurring_addition"], buckets["recurring_deduction"],
    )  # fmt: skip
    return lines, total


def _recurring(db: Session, driver_id: uuid.UUID) -> list[DriverRecurringItem]:
    return list(
        db.scalars(
            select(DriverRecurringItem)
            .where(DriverRecurringItem.driver_id == driver_id, DriverRecurringItem.is_active)
            .order_by(DriverRecurringItem.created_at)
        )
    )


def _check_settleable(loads: list[Load], driver: Driver) -> None:
    for load in loads:
        if load.driver_settlement_id:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Load #{load.load_number} is already settled."
            )
        if load.assignment_type != "driver" or load.driver_id != driver.id:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"Load #{load.load_number} is not {driver.name}'s load.",
            )
        if load.status not in CLOSED:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Load #{load.load_number} is not delivered yet, so it cannot be settled.",
            )


@router.get("/accounting/driver-pay", response_model=DriverPayReport, dependencies=[Depends(MONEY)])
def driver_pay_report(
    driver_id: uuid.UUID,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    db: Session = Depends(get_db),
) -> DriverPayReport:
    driver = _get_driver(db, driver_id)
    delivered_on = cast(Load.delivered_at, Date)
    query = select(Load).where(
        Load.driver_id == driver.id, Load.assignment_type == "driver",
        Load.status.in_(CLOSED), Load.driver_settlement_id.is_(None),
    )  # fmt: skip
    if date_from:
        query = query.where(delivered_on >= date_from)
    if date_to:
        query = query.where(delivered_on <= date_to)
    loads = list(db.scalars(query.order_by(Load.delivered_at).limit(MAX_ROWS)).unique())

    rows = []
    for load in loads:
        _, total = _lines(db, driver, [load], include_recurring=False)
        rows.append(DriverPayRow(
            load_id=load.id, load_number=load.load_number, status=load.status,
            delivery_date=_delivery_date(load), origin=_place(load, "pickup", last=False),
            destination=_place(load, "delivery", last=True), pay_basis=_basis(load),
            standard_pay_cents=rates.driver_pay(load),
            adjustments=[AdjustmentOut.model_validate(a) for a in load.pay_adjustments],
            total_cents=total,
        ))  # fmt: skip

    counts = dict(
        db.execute(
            select(Load.driver_settlement_id, func.count())
            .where(Load.driver_settlement_id.is_not(None), Load.driver_id == driver.id)
            .group_by(Load.driver_settlement_id)
        )
        .tuples()
        .all()
    )
    settlements = db.scalars(
        select(DriverSettlement)
        .where(DriverSettlement.driver_id == driver.id)
        .order_by(DriverSettlement.created_at.desc())
        .limit(50)
    ).unique()
    return DriverPayReport(
        driver=_ref(driver),
        loads=rows,
        recurring_items=[
            RecurringOut.model_validate(i, from_attributes=True) for i in _recurring(db, driver.id)
        ],  # fmt: skip
        settlements=[
            SettlementSummary(
                id=s.id,
                created_at=s.created_at,
                period_start=s.period_start,
                period_end=s.period_end,
                status=s.status,
                total_cents=s.total_cents,
                load_count=counts.get(s.id, 0)
                if s.status == "generated"
                else len({ln.load_id for ln in s.lines if ln.load_id}),
            )  # fmt: skip
            for s in settlements
        ],
    )


@router.post(
    "/settlements/preview", response_model=SettlementPreview, dependencies=[Depends(MONEY)]
)
def preview_settlement(body: SettlementIn, db: Session = Depends(get_db)) -> SettlementPreview:
    driver = _get_driver(db, body.driver_id)
    loads = list(db.scalars(select(Load).where(Load.id.in_(body.load_ids))).unique())
    if len(loads) != len(set(body.load_ids)):
        raise HTTPException(404, "One of the selected loads was not found.")
    loads.sort(key=lambda load: load.load_number or 0)
    _check_settleable(loads, driver)
    lines, total = _lines(db, driver, loads, body.include_recurring)
    return SettlementPreview(
        driver=_ref(driver), period_start=body.period_start, period_end=body.period_end,
        lines=lines, total_cents=total,
    )  # fmt: skip


def _settlement_out(s: DriverSettlement) -> SettlementOut:
    return SettlementOut(
        id=s.id, status=s.status, created_at=s.created_at, driver=_ref(s.driver),
        period_start=s.period_start, period_end=s.period_end, total_cents=s.total_cents,
        lines=[LineOut(kind=ln.kind, description=ln.description, amount_cents=ln.amount_cents,
                       load_id=ln.load_id) for ln in s.lines],
    )  # fmt: skip


@router.post("/settlements", response_model=SettlementOut, status_code=201)
def generate_settlement(
    body: SettlementIn,
    request: Request,
    user: User = Depends(MONEY),
    db: Session = Depends(get_db),
) -> SettlementOut:
    if body.period_end < body.period_start:
        raise HTTPException(400, "The period ends before it starts.")
    driver = _get_driver(db, body.driver_id)
    loads = _lock(db, body.load_ids)
    _check_settleable(loads, driver)
    lines, total = _lines(db, driver, loads, body.include_recurring)
    settlement = DriverSettlement(
        driver_id=driver.id, period_start=body.period_start, period_end=body.period_end,
        status="generated", total_cents=total,
        lines=[SettlementLine(**ln.model_dump()) for ln in lines],
    )  # fmt: skip
    db.add(settlement)
    db.flush()
    for load in loads:
        load.driver_settlement_id = settlement.id
    log_audit(db, request, "settlement_generated", actor_id=user.id, entity_type="settlement",
              entity_id=settlement.id, details={"driver": driver.name, "total_cents": total,
              "load_numbers": [load.load_number for load in loads]})  # fmt: skip
    db.commit()
    db.refresh(settlement)
    return _settlement_out(settlement)


def _get_settlement(
    db: Session, settlement_id: uuid.UUID, *, for_update: bool = False
) -> DriverSettlement:
    query = select(DriverSettlement).where(DriverSettlement.id == settlement_id)
    if for_update:
        query = query.with_for_update(of=DriverSettlement)
    s = db.scalars(query).unique().first()
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That settlement was not found.")
    return s


@router.post("/settlements/{settlement_id}/reverse", response_model=SettlementOut)
def reverse_settlement(
    settlement_id: uuid.UUID,
    request: Request,
    user: User = Depends(MONEY),
    db: Session = Depends(get_db),
) -> SettlementOut:
    """Unlink the loads so they can be settled again; the settlement stays, marked reversed."""
    s = _get_settlement(db, settlement_id, for_update=True)
    if s.status != "generated":
        raise HTTPException(status.HTTP_409_CONFLICT, "This settlement is already reversed.")
    for load in db.scalars(select(Load).where(Load.driver_settlement_id == s.id)).unique():
        load.driver_settlement_id = None
    s.status = "reversed"
    log_audit(db, request, "settlement_reversed", actor_id=user.id, entity_type="settlement",
              entity_id=s.id, details={"driver": s.driver.name})  # fmt: skip
    db.commit()
    return _settlement_out(s)


@router.get("/settlements/{settlement_id}.pdf", dependencies=[Depends(MONEY)])
def settlement_pdf(settlement_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    s = _get_settlement(db, settlement_id)
    return _pdf_response(
        settlement_html(db, s), f"settlement-{s.period_end}-{s.driver.last_name}.pdf"
    )


def settlement_html(db: Session, s: DriverSettlement) -> str:
    groups = {
        "Loads": ["standard"],
        "Additions": ["addition"],
        "Deductions": ["deduction"],
        "Reimbursements": ["reimbursement"],
        "Recurring items": ["recurring_addition", "recurring_deduction"],
    }
    sections = [
        (title, [ln for ln in s.lines if ln.kind in kinds]) for title, kinds in groups.items()
    ]
    return pdf.render_html("settlement.html", db, settlement=s,
                           sections=[(t, lines) for t, lines in sections if lines])  # fmt: skip


# ---- Carrier pay --------------------------------------------------------------------------


class BillOut(BaseModel):
    id: uuid.UUID
    carrier_invoice_number: str
    received_date: date
    amount_cents: int
    status: str
    paid_at: datetime | None
    paid_reference: str | None


class CarrierPayRow(BaseModel):
    load_id: uuid.UUID
    load_number: int | None
    status: str
    carrier: Ref
    delivery_date: date | None
    origin: str | None
    destination: str | None
    agreed_cents: int
    bill: BillOut | None
    aging_days: int | None


class BillIn(BaseModel):
    load_id: uuid.UUID
    carrier_invoice_number: Annotated[str, Field(min_length=1, max_length=100)]
    received_date: date
    amount_cents: Annotated[int, Field(ge=0, le=2_000_000_000)]


class BillCreated(BillOut):
    warning: str | None = None


class PayIn(BaseModel):
    bill_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500)]
    paid_reference: Annotated[str, Field(min_length=1, max_length=100)]


@router.get("/accounting/carrier-pay", response_model=list[CarrierPayRow],
            dependencies=[Depends(MONEY)])  # fmt: skip
def carrier_pay(
    tab: Literal["unbilled", "received", "paid"] = "unbilled",
    carrier_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
) -> list[CarrierPayRow]:
    query = (
        select(Load, CarrierBill)
        .outerjoin(CarrierBill, CarrierBill.load_id == Load.id)
        .where(
            Load.assignment_type == "carrier", Load.carrier_id.is_not(None), Load.status.in_(CLOSED)
        )  # fmt: skip
    )
    if tab == "unbilled":
        query = query.where(CarrierBill.id.is_(None)).order_by(Load.delivered_at)
    else:
        query = query.where(CarrierBill.status == tab).order_by(CarrierBill.received_date)
    if carrier_id:
        query = query.where(Load.carrier_id == carrier_id)
    today = date.today()
    rows = []
    for load, bill in db.execute(query.limit(MAX_ROWS)).unique().all():
        rows.append(CarrierPayRow(
            load_id=load.id, load_number=load.load_number, status=load.status,
            carrier=Ref(id=load.carrier.id, name=load.carrier.name, phone=load.carrier.phone),
            delivery_date=_delivery_date(load), origin=_place(load, "pickup", last=False),
            destination=_place(load, "delivery", last=True),
            agreed_cents=rates.carrier_side(load).total,
            bill=BillOut.model_validate(bill, from_attributes=True) if bill else None,
            aging_days=(today - bill.received_date).days
            if bill and bill.status == "received" else None,
        ))  # fmt: skip
    return rows


@router.post("/carrier-bills", response_model=BillCreated, status_code=201)
def receive_bill(
    body: BillIn,
    request: Request,
    user: User = Depends(MONEY),
    db: Session = Depends(get_db),
) -> BillCreated:
    load = _lock(db, [body.load_id])[0]
    if load.assignment_type != "carrier" or load.carrier_id is None:
        raise HTTPException(400, "Bills are for loads run by an outside carrier.")
    if load.status not in CLOSED:
        raise HTTPException(409, f"Load #{load.load_number} is not delivered yet.")
    if db.scalar(select(CarrierBill.id).where(CarrierBill.load_id == load.id)):
        raise HTTPException(409, f"A bill for load #{load.load_number} was already received.")
    bill = CarrierBill(carrier_id=load.carrier_id, status="received", **body.model_dump())
    db.add(bill)
    log_audit(db, request, "carrier_bill_received", actor_id=user.id, entity_type="load",
              entity_id=load.id, details={"amount_cents": body.amount_cents,
              "carrier_invoice_number": body.carrier_invoice_number})  # fmt: skip
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A bill for this load was already received.") from None
    agreed = rates.carrier_side(load).total
    out = BillCreated.model_validate(bill, from_attributes=True)
    if body.amount_cents != agreed:
        out.warning = (
            f"The bill ({rates.dollars(body.amount_cents)}) differs from the agreed carrier "
            f"cost ({rates.dollars(agreed)}) by {rates.dollars(body.amount_cents - agreed)}."
        )
    return out


@router.post("/carrier-bills/pay", response_model=list[BillOut])
def pay_bills(
    body: PayIn,
    request: Request,
    user: User = Depends(MONEY),
    db: Session = Depends(get_db),
) -> list[CarrierBill]:
    bills = list(
        db.scalars(
            select(CarrierBill)
            .where(CarrierBill.id.in_(body.bill_ids))
            .with_for_update(of=CarrierBill)
        ).unique()
    )
    if len(bills) != len(set(body.bill_ids)):
        raise HTTPException(404, "One of the selected bills was not found.")
    if any(b.status != "received" for b in bills):
        raise HTTPException(409, "One of the selected bills is already paid.")
    now = datetime.now(UTC)
    for b in bills:
        b.status, b.paid_at, b.paid_reference = "paid", now, body.paid_reference
        log_audit(db, request, "carrier_bill_paid", actor_id=user.id, entity_type="carrier_bill",
                  entity_id=b.id, details={"reference": body.paid_reference,
                  "amount_cents": b.amount_cents})  # fmt: skip
    db.commit()
    return bills


@router.post("/carrier-bills/{bill_id}/unpay", response_model=BillOut)
def unpay_bill(
    bill_id: uuid.UUID,
    request: Request,
    user: User = Depends(MONEY),
    db: Session = Depends(get_db),
) -> CarrierBill:
    bill = (
        db.scalars(
            select(CarrierBill).where(CarrierBill.id == bill_id).with_for_update(of=CarrierBill)
        )
        .unique()
        .first()
    )
    if bill is None:
        raise HTTPException(404, "That bill was not found.")
    if bill.status != "paid":
        raise HTTPException(409, "This bill is not paid.")
    log_audit(db, request, "carrier_bill_unpaid", actor_id=user.id, entity_type="carrier_bill",
              entity_id=bill.id, details={"reference": bill.paid_reference})  # fmt: skip
    bill.status, bill.paid_at, bill.paid_reference = "received", None, None
    db.commit()
    return bill


@router.get("/carrier-bills/payments.pdf", dependencies=[Depends(MONEY)])
def payments_pdf(
    ids: list[uuid.UUID] = Query(..., min_length=1), db: Session = Depends(get_db)
) -> Response:
    bills = list(
        db.scalars(
            select(CarrierBill).where(CarrierBill.id.in_(ids)).order_by(CarrierBill.received_date)
        ).unique()
    )
    numbers = dict(
        db.execute(select(Load.id, Load.load_number).where(Load.id.in_([b.load_id for b in bills])))
        .tuples()
        .all()
    )
    html = pdf.render_html(
        "carrier_payments.html", db, bills=bills, load_numbers=numbers,
        total=sum(b.amount_cents for b in bills),
    )  # fmt: skip
    return _pdf_response(html, "carrier-payments.pdf")
