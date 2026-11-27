"""Load and invoice numbers, per company. The company row is locked (Postgres) until the caller
commits, so numbers never repeat or skip."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.company import Company


def _locked(db: Session, company_id: uuid.UUID) -> Company:
    # populate_existing: the request already loaded this row; re-read it under the lock.
    company = db.scalar(
        select(Company)
        .where(Company.id == company_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert company is not None
    return company


def next_load_number(db: Session, company_id: uuid.UUID) -> int:
    company = _locked(db, company_id)
    number = company.next_load_number
    company.next_load_number = number + 1
    return number


def next_invoice_number(db: Session, company_id: uuid.UUID) -> int:
    company = _locked(db, company_id)
    number = company.next_invoice_number
    company.next_invoice_number = number + 1
    return number
