"""The Accounts portal: loads waiting to be invoiced, invoices (sent / not sent / paid), and
reopening a load back to its dispatcher. Admin and Accounts only.

Flow: the dispatcher moves a delivered load to To Invoice → it appears here under
"Waiting to invoice" → Accounts generates an invoice (load becomes Invoiced) → marks it sent
(or emails it, which marks it sent) → marks it paid. Admin or Accounts can reopen a load at any
point before payment: the load goes back to Delivered, with its dispatcher, and an open
invoice it was on is voided (its other loads go back to Waiting to invoice).
"""

import smtplib
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.accounting import Invoice
from app.models.lists import Customer
from app.models.load import Load
from app.routers.loads import add_event
from app.schemas.auth import Email
from app.schemas.loads import Ref
from app.security import Ctx, log_audit, require_role
from app.services import documents, email, pdf, rates
from app.services.numbering import next_invoice_number

router = APIRouter(tags=["accounting"])
MONEY = require_role("admin", "accounts")
MAX_ROWS = 500  # ponytail: no pagination; add it if a tab ever holds more than this

Tab = Literal["to_invoice", "not_sent", "sent", "paid"]


# ---- Helpers ------------------------------------------------------------------------------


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


def _lock(db: Session, ctx: Ctx, ids: list[uuid.UUID]) -> list[Load]:
    """Row-lock this company's loads for the transaction, so two requests cannot bill twice."""
    loads = list(
        db.scalars(
            select(Load)
            .where(Load.id.in_(ids), Load.company_id == ctx.company_id)
            .with_for_update(of=Load)
        ).unique()
    )
    if len(loads) != len(set(ids)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "One of the selected loads was not found.")
    return sorted(loads, key=lambda load: load.load_number or 0)


def _invoice_loads(db: Session, inv: Invoice) -> list[Load]:
    return list(
        db.scalars(
            select(Load).where(Load.invoice_id == inv.id).order_by(Load.load_number)
        ).unique()
    )


def _get_invoice(
    db: Session, ctx: Ctx, invoice_id: uuid.UUID, *, for_update: bool = False
) -> Invoice:
    query = select(Invoice).where(Invoice.id == invoice_id, Invoice.company_id == ctx.company_id)
    if for_update:
        query = query.with_for_update(of=Invoice)
    inv = db.scalars(query).unique().first()
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That invoice was not found.")
    return inv


def _audit(
    db: Session, request: Request, ctx: Ctx, action: str, entity_type: str, entity_id: Any,
    **details: Any,
) -> None:  # fmt: skip
    log_audit(db, request, action, actor_id=ctx.user.id, company_id=ctx.company_id,
              entity_type=entity_type, entity_id=entity_id, details=details)  # fmt: skip


# ---- The portal lists ---------------------------------------------------------------------


class AccountsRow(BaseModel):
    load_id: uuid.UUID
    load_number: int | None
    version: int
    status: str
    customer: Ref
    customer_ref: str | None
    dispatcher_name: str | None
    origin: str | None
    destination: str | None
    delivery_date: date | None
    sent_to_accounts_at: datetime | None
    total_cents: int
    invoice_id: uuid.UUID | None = None
    invoice_number: int | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    invoice_status: str | None = None
    invoice_sent_at: datetime | None = None
    paid_at: datetime | None = None
    days_outstanding: int | None = None


def _tab_query(ctx: Ctx, tab: Tab) -> Select[tuple[Load]]:
    query = (
        select(Load)
        .join(Customer, Customer.id == Load.customer_id)
        .where(Load.company_id == ctx.company_id)
    )
    if tab == "to_invoice":
        return query.where(Load.status == "to_invoice").order_by(Load.sent_to_accounts_at)
    query = query.join(Invoice, Invoice.id == Load.invoice_id).where(Load.status == "invoiced")
    if tab == "not_sent":
        query = query.where(Invoice.status == "open", Invoice.sent_at.is_(None))
    elif tab == "sent":
        query = query.where(Invoice.status == "open", Invoice.sent_at.is_not(None))
    else:
        query = query.where(Invoice.status == "paid")
    return query.order_by(Invoice.invoice_number.desc(), Load.load_number)


@router.get("/accounting/loads", response_model=list[AccountsRow])
def accounts_loads(
    tab: Tab = "to_invoice",
    customer_id: uuid.UUID | None = None,
    q: str | None = None,
    ctx: Ctx = Depends(MONEY),
    db: Session = Depends(get_db),
) -> list[AccountsRow]:
    query = _tab_query(ctx, tab)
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
        row = AccountsRow(
            load_id=load.id, load_number=load.load_number, version=load.version,
            status=load.status, customer=Ref(id=load.customer.id, name=load.customer.name),
            customer_ref=load.customer_ref,
            dispatcher_name=load.dispatcher.full_name if load.dispatcher else None,
            origin=_place(load, "pickup", last=False),
            destination=_place(load, "delivery", last=True),
            delivery_date=_delivery_date(load), sent_to_accounts_at=load.sent_to_accounts_at,
            total_cents=rates.customer_side(load).total,
        )  # fmt: skip
        if inv:
            row.invoice_id, row.invoice_number = inv.id, inv.invoice_number
            row.invoice_date, row.due_date = inv.invoice_date, inv.due_date
            row.invoice_status, row.invoice_sent_at = inv.status, inv.sent_at
            row.paid_at = inv.paid_at
            if inv.status == "open":
                row.days_outstanding = (today - inv.invoice_date).days
        rows.append(row)
    return rows


class TabCount(BaseModel):
    count: int
    total_cents: int


@router.get("/accounting/summary", response_model=dict[str, TabCount])
def accounts_summary(ctx: Ctx = Depends(MONEY), db: Session = Depends(get_db)) -> Any:
    """Count and value of each tab, for the tab badges."""
    out = {}
    for tab in ("to_invoice", "not_sent", "sent", "paid"):
        loads = list(db.scalars(_tab_query(ctx, tab).limit(MAX_ROWS)).unique())
        out[tab] = TabCount(
            count=len(loads), total_cents=sum(rates.customer_side(x).total for x in loads)
        )
    return out


# ---- Invoices -----------------------------------------------------------------------------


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
    sent_at: datetime | None
    paid_at: datetime | None
    load_ids: list[uuid.UUID]


def _invoice_out(db: Session, inv: Invoice) -> InvoiceOut:
    ids = list(db.scalars(select(Load.id).where(Load.invoice_id == inv.id)))
    return InvoiceOut(
        id=inv.id, invoice_number=inv.invoice_number,
        customer=Ref(id=inv.customer.id, name=inv.customer.name),
        invoice_date=inv.invoice_date, due_date=inv.due_date, status=inv.status,
        total_cents=inv.total_cents, sent_at=inv.sent_at, paid_at=inv.paid_at, load_ids=ids,
    )  # fmt: skip


@router.post("/invoices", response_model=InvoiceOut, status_code=201)
def create_invoice(
    body: InvoiceIn,
    request: Request,
    ctx: Ctx = Depends(MONEY),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    loads = _lock(db, ctx, body.load_ids)
    for load in loads:
        if load.status != "to_invoice":
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Load #{load.load_number} is not waiting to be invoiced.",
            )
    if len({load.customer_id for load in loads}) > 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invoice one customer at a time.")

    company = ctx.company
    customer = loads[0].customer
    delivered = [load.delivered_at.date() for load in loads if load.delivered_at]
    invoice_date = (
        max(delivered) if company.invoice_date_mode == "delivery" and delivered else date.today()
    )
    inv = Invoice(
        company_id=ctx.company_id, invoice_number=next_invoice_number(db, ctx.company_id),
        customer_id=customer.id, invoice_date=invoice_date,
        due_date=invoice_date + timedelta(days=customer.payment_terms_days),
        status="open", total_cents=sum(rates.customer_side(load).total for load in loads),
        note=company.invoice_note,
    )  # fmt: skip
    db.add(inv)
    db.flush()
    for load in loads:
        load.invoice_id = inv.id
        load.status = "invoiced"
        load.version += 1
        add_event(db, load, ctx.user, "status_change", from_status="to_invoice",
                  to_status="invoiced", note=f"Invoice #{inv.invoice_number} created")  # fmt: skip
    _audit(db, request, ctx, "invoice_created", "invoice", inv.id,
           invoice_number=inv.invoice_number, total_cents=inv.total_cents,
           load_numbers=[load.load_number for load in loads])  # fmt: skip
    db.commit()
    db.refresh(inv)
    return _invoice_out(db, inv)


def _back_to_queue(db: Session, ctx: Ctx, inv: Invoice, note: str) -> list[Load]:
    """Void an open invoice: its loads go back to Waiting to invoice."""
    loads = _invoice_loads(db, inv)
    for load in loads:
        load.invoice_id = None
        load.status = "to_invoice"
        load.version += 1
        add_event(db, load, ctx.user, "status_change", from_status="invoiced",
                  to_status="to_invoice", note=note)  # fmt: skip
    inv.status = "void"
    return loads


@router.post("/invoices/{invoice_id}/void", response_model=InvoiceOut)
def void_invoice(
    invoice_id: uuid.UUID,
    request: Request,
    ctx: Ctx = Depends(MONEY),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    """The number stays on the void invoice for the record; the loads wait to be invoiced
    again."""
    inv = _get_invoice(db, ctx, invoice_id, for_update=True)
    if inv.status != "open":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Only unpaid invoices can be voided. Mark it unpaid first."
            if inv.status == "paid"
            else "This invoice is already void.",
        )
    loads = _back_to_queue(db, ctx, inv, f"Invoice #{inv.invoice_number} voided")
    _audit(db, request, ctx, "invoice_voided", "invoice", inv.id,
           invoice_number=inv.invoice_number,
           load_numbers=[load.load_number for load in loads])  # fmt: skip
    db.commit()
    return _invoice_out(db, inv)


InvoiceAction = Literal["sent", "unsent", "paid", "unpaid"]
# action: (invoice status it needs, message when it has another)
_RULES: dict[str, tuple[str, str]] = {
    "sent": ("open", "Only unpaid invoices can be marked sent."),
    "unsent": ("open", "Only unpaid invoices can be marked not sent."),
    "paid": ("open", "Only unpaid invoices can be marked paid."),
    "unpaid": ("paid", "This invoice is not paid."),
}


def _mark(inv: Invoice, action: InvoiceAction) -> None:
    required, message = _RULES[action]
    if inv.status != required:
        raise HTTPException(status.HTTP_409_CONFLICT, message)
    now = datetime.now(UTC)
    if action == "sent":
        inv.sent_at = inv.sent_at or now
    elif action == "unsent":
        inv.sent_at = None
    elif action == "paid":
        inv.status, inv.paid_at = "paid", now
        inv.sent_at = inv.sent_at or now  # a paid invoice was obviously received
    else:
        inv.status, inv.paid_at = "open", None


class EmailIn(BaseModel):
    to: Annotated[list[Email], Field(min_length=1, max_length=10)]
    cc: Annotated[list[Email], Field(max_length=10)] = []
    message: Annotated[str, Field(max_length=5000)] | None = None


class EmailOut(BaseModel):
    sent: bool
    detail: str
    invoice: InvoiceOut


@router.post("/invoices/{invoice_id}/email", response_model=EmailOut)
def email_invoice(
    invoice_id: uuid.UUID,
    body: EmailIn,
    request: Request,
    ctx: Ctx = Depends(MONEY),
    db: Session = Depends(get_db),
) -> EmailOut:
    """Email the invoice PDF to the customer and mark it sent."""
    inv = _get_invoice(db, ctx, invoice_id, for_update=True)
    if inv.status != "open":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only unpaid invoices can be emailed.")
    loads = _invoice_loads(db, inv)
    data = pdf.to_pdf(documents.invoice_html(db, loads, inv))
    company = ctx.company.name
    text = (body.message or "Please find our invoice attached.") + (
        f"\n\n{ctx.user.full_name}\n{company}\n{ctx.user.email}"
    )
    try:
        attachment = (f"invoice-{inv.invoice_number}.pdf", data, "application/pdf")
        subject = f"{company}: Invoice #{inv.invoice_number}"
        sent = email.send(body.to, body.cc, subject, text, ctx.user.email, [attachment])
    except (smtplib.SMTPException, OSError) as e:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, f"The mail server refused the email: {e}"
        ) from None
    _mark(inv, "sent")
    note = f"Invoice #{inv.invoice_number} emailed to {', '.join(body.to + body.cc)}"
    if not sent:
        note += " (logged, SMTP not configured)"
    for load in loads:
        add_event(db, load, ctx.user, "email_sent", note=note)
    _audit(db, request, ctx, "invoice_emailed", "invoice", inv.id,
           invoice_number=inv.invoice_number, to=body.to)  # fmt: skip
    db.commit()
    return EmailOut(
        sent=sent,
        detail="Email sent." if sent else "Logged (SMTP not configured).",
        invoice=_invoice_out(db, inv),
    )


@router.get("/invoices/{invoice_id}.pdf")
def invoice_pdf(
    invoice_id: uuid.UUID, ctx: Ctx = Depends(MONEY), db: Session = Depends(get_db)
) -> Response:
    inv = _get_invoice(db, ctx, invoice_id)
    html = documents.invoice_html(db, _invoice_loads(db, inv), inv)
    return Response(
        pdf.to_pdf(html),
        media_type="application/pdf",
        headers={
            "Content-Disposition": "inline; filename*=UTF-8''"
            + quote(f"invoice-{inv.invoice_number}.pdf")
        },  # fmt: skip
    )


@router.post("/invoices/{invoice_id}/{action}", response_model=InvoiceOut)
def mark_invoice(
    invoice_id: uuid.UUID,
    action: InvoiceAction,
    request: Request,
    ctx: Ctx = Depends(MONEY),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    """Mark an invoice sent / not sent / paid / unpaid. Declared last so /void and /email
    match first."""
    inv = _get_invoice(db, ctx, invoice_id, for_update=True)
    _mark(inv, action)
    _audit(db, request, ctx, f"invoice_{action}", "invoice", inv.id,
           invoice_number=inv.invoice_number)  # fmt: skip
    db.commit()
    return _invoice_out(db, inv)


# ---- Reopen -------------------------------------------------------------------------------


class ReopenIn(BaseModel):
    version: int
    reason: Annotated[str, Field(min_length=1, max_length=1000)]


@router.post("/loads/{load_id}/reopen", status_code=204)
def reopen_load(
    load_id: uuid.UUID,
    body: ReopenIn,
    request: Request,
    ctx: Ctx = Depends(MONEY),
    db: Session = Depends(get_db),
) -> None:
    """Send a load that is with Accounts back to its dispatcher (status Delivered)."""
    [load] = _lock(db, ctx, [load_id])
    if load.version != body.version:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This load was changed by someone else. Reload to see their changes.",
        )
    if load.status not in ("to_invoice", "invoiced"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Only loads with Accounts can be reopened.")
    voided = None
    if load.invoice_id:
        inv = _get_invoice(db, ctx, load.invoice_id, for_update=True)
        if inv.status == "paid":
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Invoice #{inv.invoice_number} is paid. Mark it unpaid before reopening.",
            )
        _back_to_queue(db, ctx, inv, f"Invoice #{inv.invoice_number} voided: load "
                                     f"#{load.load_number} reopened")  # fmt: skip
        voided = inv.invoice_number
    before = "invoiced" if voided else load.status
    load.status = "delivered"
    load.invoice_id = None
    load.sent_to_accounts_at = None
    load.version += 1
    add_event(db, load, ctx.user, "status_change", from_status=before, to_status="delivered",
              note=f"Reopened and sent back to the dispatcher: {body.reason}")  # fmt: skip
    _audit(db, request, ctx, "load_reopened", "load", load.id,
           load_number=load.load_number, reason=body.reason, voided_invoice=voided)  # fmt: skip
    db.commit()
