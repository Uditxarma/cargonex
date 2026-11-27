"""HTML for the load documents. Each function picks exactly the money its reader may see
(spec 6.8): carriers and drivers never see the customer rate; customers never see the
carrier rate or driver pay. All amounts come from services/rates.py."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models.accounting import Invoice
from app.models.company import Company
from app.models.load import Load, Stop
from app.services import rates
from app.services.pdf import render_html


@dataclass
class Line:
    description: str
    amount: int


def _side_lines(total: rates.SideTotal, load: Load, side: str) -> list[Line]:
    """Line haul, P/D, FSC and each other charge for one side, skipping zero lines."""
    if (load.cust_rate_type if side == "customer" else load.carr_rate_type) == "per_mile":
        rate = load.cust_rate_cents if side == "customer" else load.carr_rate_cents
        haul = f"Line haul ({rates.money_text(rate)}/mi × {load.loaded_miles:,} mi)"
    else:
        haul = "Line haul"
    lines = [Line(haul, total.line_haul)]
    if total.pd:
        lines.append(Line("Extra picks / drops", total.pd))
    if total.fsc:
        lines.append(Line("Fuel surcharge", total.fsc))
    lines += [Line(c.description, c.amount_cents) for c in load.charges if c.side == side]
    return lines


def _ends(load: Load) -> tuple[Stop | None, Stop | None]:
    pickups = [s for s in load.stops if s.stop_type == "pickup"]
    deliveries = [s for s in load.stops if s.stop_type == "delivery"]
    return (pickups[0] if pickups else None, deliveries[-1] if deliveries else None)


def _common(load: Load) -> dict[str, Any]:
    shipper, consignee = _ends(load)
    return {
        "load": load,
        "number": load.load_number or "Pending",
        "stops": load.stops,
        "shipper": shipper,
        "consignee": consignee,
    }


def _company(db: Session, load: Load) -> Company:
    company = db.get(Company, load.company_id)
    assert company is not None
    return company


def ratecon_html(db: Session, load: Load) -> str:
    total = rates.carrier_side(load)
    company = _company(db, load)
    return render_html(
        "ratecon.html", company, **_common(load),
        lines=_side_lines(total, load, "carrier"), total=total.total,
        note=company.ratecon_note,
    )  # fmt: skip


def driver_sheet_html(db: Session, load: Load) -> str:
    pay_type, pay_rate = rates.effective_driver_pay(load)
    miles = (
        load.driver_miles if load.driver_miles is not None else load.loaded_miles + load.empty_miles
    )
    company = _company(db, load)
    return render_html(
        "driver_sheet.html", company, **_common(load),
        pay_basis=rates.pay_basis(pay_type, pay_rate, miles, load.driver_hours),
        standard_pay=rates.driver_pay(load),
        note=company.driver_sheet_note,
    )  # fmt: skip


def bol_html(db: Session, load: Load) -> str:
    items = [s for s in load.stops if s.stop_type == "pickup" and (s.commodity or s.pieces)]
    company = _company(db, load)
    return render_html(
        "bol.html", company, **_common(load),
        items=items,
        total_pieces=sum(s.pieces or 0 for s in items),
        total_weight=sum(s.weight_lbs or 0 for s in items),
        references=[s.reference_numbers for s in load.stops if s.reference_numbers],
        terms={"prepaid": "Prepaid", "collect": "Collect",
               "third_party": "Third party"}.get(load.freight_terms, load.freight_terms),
        note=company.bol_note,
    )  # fmt: skip


def invoice_html(db: Session, loads: list[Load], invoice: Invoice | None) -> str:
    """One invoice over one or more loads. invoice=None renders a DRAFT preview."""
    settings = _company(db, loads[0])
    customer = loads[0].customer
    if invoice is not None:
        number: str = str(invoice.invoice_number)
        invoice_date, due_date = invoice.invoice_date, invoice.due_date
    else:
        number = "DRAFT"
        delivered = [x.delivered_at.date() for x in loads if x.delivered_at]
        use_delivery = settings.invoice_date_mode == "delivery" and delivered
        invoice_date = max(delivered) if use_delivery else date.today()
        due_date = invoice_date + timedelta(days=customer.payment_terms_days)
    sections = []
    for load in loads:
        total = rates.customer_side(load)
        sections.append({**_common(load), "lines": _side_lines(total, load, "customer"),
                         "total": total.total})  # fmt: skip
    return render_html(
        "invoice.html", settings,
        number=number, invoice=invoice, customer=customer,
        invoice_date=invoice_date, due_date=due_date, sections=sections,
        grand_total=sum(s["total"] for s in sections),
        note=(invoice.note if invoice and invoice.note else None) or settings.invoice_note,
    )  # fmt: skip
