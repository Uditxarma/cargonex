"""Load documents as PDFs, and emailing them. Every view and email is logged on the load."""

import smtplib
import uuid
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.accounting import Invoice
from app.models.load import Load
from app.models.user import User
from app.routers.loads import add_event, get_load
from app.schemas.auth import Email
from app.security import require_role
from app.services import documents, email
from app.services.numbering import get_settings
from app.services.pdf import to_pdf

router = APIRouter(prefix="/loads/{load_id}/documents", tags=["documents"])
ANY_ROLE = require_role("admin", "dispatcher", "accounting")

DocType = Literal["ratecon", "driver-sheet", "bol", "invoice"]
TITLES = {
    "ratecon": "Rate confirmation",
    "driver-sheet": "Driver load sheet",
    "bol": "Bill of lading",
    "invoice": "Invoice",
}
EMAIL_ROLES = {
    "ratecon": {"admin", "dispatcher"},
    "driver-sheet": {"admin", "dispatcher"},
    "bol": {"admin", "dispatcher"},
    "invoice": {"admin", "dispatcher", "accounting"},
}


def _invoice_html(db: Session, load: Load) -> str:
    """The real invoice (all its loads) once invoiced; a DRAFT preview before that."""
    invoice = db.get(Invoice, load.invoice_id) if load.invoice_id else None
    if invoice is None:
        return documents.invoice_html(db, [load], None)
    loads = list(
        db.scalars(
            select(Load).where(Load.invoice_id == invoice.id).order_by(Load.load_number)
        ).unique()
    )
    return documents.invoice_html(db, loads, invoice)


BUILDERS: dict[str, Callable[[Session, Load], str]] = {
    "ratecon": documents.ratecon_html,
    "driver-sheet": documents.driver_sheet_html,
    "bol": documents.bol_html,
    "invoice": _invoice_html,
}


def _render(db: Session, load: Load, doc: str) -> tuple[bytes, str]:
    if doc == "ratecon" and load.assignment_type != "carrier":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "A rate confirmation is for carrier loads. Assign a carrier first.",
        )
    if doc == "driver-sheet" and load.assignment_type != "driver":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "A driver load sheet is for company-driver loads. Assign a driver first.",
        )
    filename = f"{doc}-{load.load_number or 'pending'}.pdf"
    return to_pdf(BUILDERS[doc](db, load)), filename


@router.get("/{doc}.pdf")
def get_document(
    load_id: uuid.UUID,
    doc: DocType,
    user: User = Depends(ANY_ROLE),
    db: Session = Depends(get_db),
) -> Response:
    load = get_load(db, load_id)
    pdf, filename = _render(db, load, doc)
    add_event(db, load, user, "document_generated", note=f"{TITLES[doc]} generated")
    db.commit()
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


class EmailIn(BaseModel):
    to: Annotated[list[Email], Field(min_length=1, max_length=10)]
    cc: Annotated[list[Email], Field(max_length=10)] = []
    message: Annotated[str, Field(max_length=5000)] | None = None


class EmailOut(BaseModel):
    sent: bool
    detail: str


@router.post("/{doc}/email", response_model=EmailOut)
def email_document(
    load_id: uuid.UUID,
    doc: DocType,
    body: EmailIn,
    user: User = Depends(ANY_ROLE),
    db: Session = Depends(get_db),
) -> EmailOut:
    if user.role not in EMAIL_ROLES[doc]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot email this document.")
    load = get_load(db, load_id)
    pdf, filename = _render(db, load, doc)
    company = get_settings(db).name
    subject = f"{company}: {TITLES[doc]} for load #{load.load_number or 'pending'}"
    text = (body.message or f"Please find the {TITLES[doc].lower()} attached.") + (
        f"\n\n{user.full_name}\n{company}\n{user.email}"
    )
    try:
        sent = email.send(body.to, body.cc, subject, text, user.email,
                          [(filename, pdf, "application/pdf")])  # fmt: skip
    except (smtplib.SMTPException, OSError) as e:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, f"The mail server refused the email: {e}"
        ) from None
    recipients = ", ".join(body.to + body.cc)
    note = f"{TITLES[doc]} emailed to {recipients}"
    if not sent:
        note += " (logged, SMTP not configured)"
    add_event(db, load, user, "email_sent", note=note)
    db.commit()
    return EmailOut(
        sent=sent,
        detail="Email sent." if sent else "Logged (SMTP not configured).",
    )
