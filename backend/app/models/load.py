"""Loads and everything hanging off one: stops, charges, pay adjustments, events, files."""

import uuid
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Time,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, TimestampMixin
from app.models.lists import Carrier, Customer, Driver, Location, Trailer, Truck
from app.models.user import User

STATUSES = (
    "pending", "open", "covered", "dispatched", "loading", "on_route", "unloading",
    "in_yard", "delivered", "completed", "refused", "deleted",
)  # fmt: skip


class Load(TimestampMixin, Base):
    __tablename__ = "loads"
    __table_args__ = (
        CheckConstraint(f"status IN {STATUSES}", name="loads_status_valid"),
        CheckConstraint(
            "assignment_type IN ('none', 'driver', 'carrier')", name="loads_assignment_valid"
        ),
    )

    load_number: Mapped[int | None] = mapped_column(Integer, unique=True)  # null while pending
    status: Mapped[str] = mapped_column(String(20), index=True)
    previous_status: Mapped[str | None] = mapped_column(String(20))  # restore from refused/deleted
    version: Mapped[int] = mapped_column(Integer, default=1)

    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    dispatcher_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    customer_ref: Mapped[str | None] = mapped_column(String(100))
    equipment_type: Mapped[str | None] = mapped_column(String(50))
    freight_terms: Mapped[str] = mapped_column(String(20), default="prepaid")

    # Customer rate. fsc_value is cents when the type is flat, basis points when percent.
    cust_rate_type: Mapped[str] = mapped_column(String(10), default="flat")
    cust_rate_cents: Mapped[int] = mapped_column(Integer, default=0)
    cust_pd_cents: Mapped[int] = mapped_column(Integer, default=0)
    cust_fsc_type: Mapped[str] = mapped_column(String(10), default="flat")
    cust_fsc_value: Mapped[int] = mapped_column(Integer, default=0)

    assignment_type: Mapped[str] = mapped_column(String(10), default="none")
    driver_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("drivers.id"), index=True)
    truck_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trucks.id"))
    trailer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trailers.id"))
    driver_pay_type: Mapped[str | None] = mapped_column(String(20))  # null = driver default
    driver_pay_rate: Mapped[int | None] = mapped_column(Integer)
    driver_miles: Mapped[int | None] = mapped_column(Integer)
    driver_hours: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))

    carrier_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("carriers.id"), index=True)
    carr_rate_type: Mapped[str] = mapped_column(String(10), default="flat")
    carr_rate_cents: Mapped[int] = mapped_column(Integer, default=0)
    carr_pd_cents: Mapped[int] = mapped_column(Integer, default=0)
    carr_fsc_type: Mapped[str] = mapped_column(String(10), default="flat")
    carr_fsc_value: Mapped[int] = mapped_column(Integer, default=0)

    loaded_miles: Mapped[int] = mapped_column(Integer, default=0)
    empty_miles: Mapped[int] = mapped_column(Integer, default=0)

    dispatch_notes: Mapped[str | None] = mapped_column(Text)  # carrier and driver see these
    customer_notes: Mapped[str | None] = mapped_column(Text)  # customer sees these
    internal_notes: Mapped[str | None] = mapped_column(Text)  # staff only

    invoice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("invoices.id"), index=True)
    driver_settlement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("driver_settlements.id"), index=True
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    customer: Mapped[Customer] = relationship(lazy="joined")
    dispatcher: Mapped[User | None] = relationship(lazy="joined")
    driver: Mapped[Driver | None] = relationship(lazy="joined")
    truck: Mapped[Truck | None] = relationship(lazy="joined")
    trailer: Mapped[Trailer | None] = relationship(lazy="joined")
    carrier: Mapped[Carrier | None] = relationship(lazy="joined")
    stops: Mapped[list["Stop"]] = relationship(
        order_by="Stop.sequence", cascade="all, delete-orphan", lazy="selectin"
    )
    charges: Mapped[list["LoadCharge"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin"
    )
    pay_adjustments: Mapped[list["DriverPayAdjustment"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin"
    )


class Stop(TimestampMixin, Base):
    __tablename__ = "stops"
    __table_args__ = (
        CheckConstraint("stop_type IN ('pickup', 'delivery')", name="stops_type_valid"),
    )

    load_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("loads.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    stop_type: Mapped[str] = mapped_column(String(10))
    location_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("locations.id"))
    date: Mapped[date | None] = mapped_column(Date)
    time_from: Mapped[time | None] = mapped_column(Time)
    time_to: Mapped[time | None] = mapped_column(Time)
    reference_numbers: Mapped[str | None] = mapped_column(String(255))
    commodity: Mapped[str | None] = mapped_column(String(255))
    pieces: Mapped[int | None] = mapped_column(Integer)
    weight_lbs: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)

    location: Mapped[Location] = relationship(lazy="joined")


class LoadCharge(TimestampMixin, Base):
    """Other charges such as lumper or detention."""

    __tablename__ = "load_charges"
    __table_args__ = (
        CheckConstraint("side IN ('customer', 'carrier')", name="charges_side_valid"),
    )

    load_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("loads.id", ondelete="CASCADE"), index=True
    )
    side: Mapped[str] = mapped_column(String(10))
    description: Mapped[str] = mapped_column(String(255))
    amount_cents: Mapped[int] = mapped_column(Integer)


class DriverPayAdjustment(TimestampMixin, Base):
    __tablename__ = "driver_pay_adjustments"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('addition', 'deduction', 'reimbursement')", name="adjustments_kind_valid"
        ),
    )

    load_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("loads.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(String(255))
    amount_cents: Mapped[int] = mapped_column(Integer)  # always positive; kind gives the sign


class LoadEvent(TimestampMixin, Base):
    """The load's history: status changes, check calls, emails, documents, notes."""

    __tablename__ = "load_events"

    load_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("loads.id", ondelete="CASCADE"), index=True
    )
    event_type: Mapped[str] = mapped_column(String(30))
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str | None] = mapped_column(String(20))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(50))
    is_late: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    user: Mapped[User | None] = relationship(lazy="joined")


class File(TimestampMixin, Base):
    __tablename__ = "files"

    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[uuid.UUID] = mapped_column(index=True)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    original_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(20), default="other")
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
