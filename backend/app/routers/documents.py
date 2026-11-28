"""Load documents as PDFs. Every view is logged on the load. Nothing is emailed from here."""

import uuid
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.accounting import Invoice
from app.models.load import Load
from app.routers.loads import add_event, get_load
from app.security import Ctx, require_role
from app.services import documents
from app.services.pdf import to_pdf

router = APIRouter(prefix="/loads/{load_id}/documents", tags=["documents"])
ANY_ROLE = require_role("admin", "dispatcher", "accounts")

DocType = Literal["ratecon", "driver-sheet", "bol", "invoice"]
TITLES = {
    "ratecon": "Rate confirmation",
    "driver-sheet": "Driver load sheet",
    "bol": "Bill of lading",
    "invoice": "Invoice",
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
    ctx: Ctx = Depends(ANY_ROLE),
    db: Session = Depends(get_db),
) -> Response:
    load = get_load(db, load_id, ctx)
    pdf, filename = _render(db, load, doc)
    add_event(db, load, ctx.user, "document_generated", note=f"{TITLES[doc]} generated")
    db.commit()
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )
