"""Master lists: customers, drivers, trucks, trailers (and the places typed on load stops).
One set per company."""

import uuid
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, CompanyMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User

PAY_TYPES = ("per_mile", "percent", "hourly", "flat")

# The truck types a company can pick from (the frontend shows the same list).
TRUCK_TYPES = (
    "Pickup Truck (1–3 Ton)",
    "5 Ton Truck",
    "10 Ton Truck",
    "15–20 Ton Truck",
    "Flatbed Truck / Trailer",
    "Dry Van Trailer",
    "Reefer Truck / Trailer",
    "Curtain-Side Truck",
    "Skeletal Trailer",
    "Tipper / Dump Truck",
    "Lowbed / Lowboy Trailer",
    "Concrete Mixer Truck",
    "Fuel Tanker Truck",
    "Water Tanker Truck",
    "Chemical Tanker Truck",
    "Car Carrier Truck",
    "Garbage Compactor Truck",
    "Box Truck",
    "Chiller Truck",
    "Boom Truck",
    "Crane Truck",
    "Hook Loader Truck",
    "Vacuum Tanker Truck",
    "Livestock Truck",
    "Logging / Trailer Truck",
    "Extendable Flatbed Trailer",
    "Side Loader Truck",
    "Car Recovery Truck",
    "Garbage Tipper Truck",
    "20ft Container Trailer",
    "40ft Container Trailer",
)


class AddressMixin:
    address1: Mapped[str | None] = mapped_column(String(255))
    address2: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(50))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    country: Mapped[str] = mapped_column(String(2), default="AE")


class Customer(CompanyMixin, TimestampMixin, AddressMixin, Base):
    __tablename__ = "customers"

    name: Mapped[str] = mapped_column(String(255), index=True)
    # The dispatcher who books this customer's loads (set by the client admin).
    dispatcher_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    contact_name: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    payment_terms_days: Mapped[int] = mapped_column(Integer, default=30)
    credit_limit_cents: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    dispatcher: Mapped["User | None"] = relationship(lazy="joined")

    @property
    def dispatcher_name(self) -> str | None:
        return self.dispatcher.full_name if self.dispatcher else None


class Location(CompanyMixin, TimestampMixin, AddressMixin, Base):
    """Shippers and consignees share one list."""

    __tablename__ = "locations"

    name: Mapped[str] = mapped_column(String(255), index=True)
    contact_name: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(50))
    hours: Mapped[str | None] = mapped_column(String(100))
    appointment_required: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text)  # printed on the rate confirmation
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Driver(CompanyMixin, TimestampMixin, Base):
    __tablename__ = "drivers"
    __table_args__ = (
        CheckConstraint(f"default_pay_type IN {PAY_TYPES}", name="drivers_pay_type_valid"),
    )

    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100), index=True)
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    # cents/mile, basis points, cents/hour or cents/load, depending on the type
    default_pay_type: Mapped[str] = mapped_column(String(20), default="per_mile")
    default_pay_rate: Mapped[int] = mapped_column(Integer, default=0)
    cdl_number: Mapped[str | None] = mapped_column(String(50))
    cdl_expiry: Mapped[date | None] = mapped_column(Date)
    medical_card_expiry: Mapped[date | None] = mapped_column(Date)
    drug_test_date: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class Truck(CompanyMixin, TimestampMixin, Base):
    __tablename__ = "trucks"
    __table_args__ = (UniqueConstraint("company_id", "unit_number", name="trucks_unit_unique"),)

    unit_number: Mapped[str] = mapped_column(String(50))
    truck_type: Mapped[str | None] = mapped_column(String(100))
    make: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    year: Mapped[int | None] = mapped_column(Integer)
    vin: Mapped[str | None] = mapped_column(String(50))
    plate: Mapped[str | None] = mapped_column(String(50))
    plate_state: Mapped[str | None] = mapped_column(String(50))
    plate_expiry: Mapped[date | None] = mapped_column(Date)
    inspection_expiry: Mapped[date | None] = mapped_column(Date)
    insurance_expiry: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Trailer(CompanyMixin, TimestampMixin, Base):
    __tablename__ = "trailers"
    __table_args__ = (UniqueConstraint("company_id", "unit_number", name="trailers_unit_unique"),)

    unit_number: Mapped[str] = mapped_column(String(50))
    trailer_type: Mapped[str | None] = mapped_column(String(50))
    plate: Mapped[str | None] = mapped_column(String(50))
    plate_expiry: Mapped[date | None] = mapped_column(Date)
    inspection_expiry: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Carrier(CompanyMixin, TimestampMixin, AddressMixin, Base):
    __tablename__ = "carriers"

    name: Mapped[str] = mapped_column(String(255), index=True)
    contact_name: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    mc_number: Mapped[str | None] = mapped_column(String(50))
    dot_number: Mapped[str | None] = mapped_column(String(50))
    tax_id: Mapped[str | None] = mapped_column(String(50))
    payment_terms_days: Mapped[int] = mapped_column(Integer, default=30)
    insurance_provider: Mapped[str | None] = mapped_column(String(255))
    insurance_expiry: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
