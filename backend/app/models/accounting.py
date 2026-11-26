import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, TimestampMixin
from app.models.lists import Carrier, Customer, Driver


class Invoice(TimestampMixin, Base):
    """Loads link here through loads.invoice_id, so one invoice can cover many loads later."""

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'paid', 'void')", name="invoices_status_valid"),
    )

    invoice_number: Mapped[int] = mapped_column(Integer, unique=True)  # never reused
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    invoice_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="open")
    total_cents: Mapped[int] = mapped_column(Integer)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)

    customer: Mapped[Customer] = relationship(lazy="joined")


class DriverSettlement(TimestampMixin, Base):
    __tablename__ = "driver_settlements"
    __table_args__ = (
        CheckConstraint("status IN ('generated', 'reversed')", name="settlements_status_valid"),
    )

    driver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("drivers.id"), index=True)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="generated")
    total_cents: Mapped[int] = mapped_column(Integer)

    driver: Mapped[Driver] = relationship(lazy="joined")
    lines: Mapped[list["SettlementLine"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="SettlementLine.created_at"
    )


class SettlementLine(TimestampMixin, Base):
    __tablename__ = "settlement_lines"

    settlement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("driver_settlements.id", ondelete="CASCADE"), index=True
    )
    load_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("loads.id"))
    # standard | addition | deduction | reimbursement | recurring_addition | recurring_deduction
    kind: Mapped[str] = mapped_column(String(30))
    description: Mapped[str] = mapped_column(String(255))
    amount_cents: Mapped[int] = mapped_column(Integer)  # signed: deductions are negative


class CarrierBill(TimestampMixin, Base):
    __tablename__ = "carrier_bills"
    __table_args__ = (
        CheckConstraint("status IN ('received', 'paid')", name="carrier_bills_status_valid"),
    )

    load_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loads.id"), unique=True)
    carrier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("carriers.id"), index=True)
    carrier_invoice_number: Mapped[str] = mapped_column(String(100))
    received_date: Mapped[date] = mapped_column(Date)
    amount_cents: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="received")
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_reference: Mapped[str | None] = mapped_column(String(100))

    carrier: Mapped[Carrier] = relationship(lazy="joined")
