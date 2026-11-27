import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, CompanyMixin, TimestampMixin, UTCDateTime
from app.models.lists import Customer


class Invoice(CompanyMixin, TimestampMixin, Base):
    """Loads link here through loads.invoice_id, so one invoice can cover several loads."""

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'paid', 'void')", name="invoices_status_valid"),
        UniqueConstraint("company_id", "invoice_number", name="invoices_number_unique"),
    )

    invoice_number: Mapped[int] = mapped_column(Integer)  # never reused within a company
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    invoice_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="open")
    total_cents: Mapped[int] = mapped_column(Integer)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # null = not sent yet
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    note: Mapped[str | None] = mapped_column(Text)

    customer: Mapped[Customer] = relationship(lazy="joined")
