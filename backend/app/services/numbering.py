"""Load and invoice numbers. Row lock on company_settings, so numbers never repeat or skip."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.settings import CompanySettings


def get_settings(db: Session, *, for_update: bool = False) -> CompanySettings:
    query = select(CompanySettings).limit(1)
    if for_update:
        query = query.with_for_update()
    row = db.scalar(query)
    if row is None:
        row = CompanySettings()
        db.add(row)
        db.flush()
        if for_update:  # lock the row we just created, too
            db.scalar(select(CompanySettings).with_for_update())
    return row


def next_load_number(db: Session) -> int:
    """Take the next load number. The lock holds until the caller commits."""
    s = get_settings(db, for_update=True)
    number = s.next_load_number
    s.next_load_number = number + 1
    return number


def next_invoice_number(db: Session) -> int:
    s = get_settings(db, for_update=True)
    number = s.next_invoice_number
    s.next_invoice_number = number + 1
    return number
