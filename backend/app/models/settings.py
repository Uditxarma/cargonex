from sqlalchemy import Boolean, CheckConstraint, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, TimestampMixin
from app.models.lists import AddressMixin


class CompanySettings(TimestampMixin, AddressMixin, Base):
    """Exactly one row; get_settings() creates it on first use."""

    __tablename__ = "company_settings"
    __table_args__ = (
        CheckConstraint(
            "invoice_date_mode IN ('creation', 'delivery')", name="settings_invoice_date_mode"
        ),
    )

    name: Mapped[str] = mapped_column(String(255), default="My Trucking Company")
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    mc_number: Mapped[str | None] = mapped_column(String(50))
    dot_number: Mapped[str | None] = mapped_column(String(50))
    logo_file_key: Mapped[str | None] = mapped_column(String(255))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    next_load_number: Mapped[int] = mapped_column(Integer, default=1001)
    next_invoice_number: Mapped[int] = mapped_column(Integer, default=5001)
    invoice_date_mode: Mapped[str] = mapped_column(String(20), default="creation")
    require_carrier_insurance: Mapped[bool] = mapped_column(Boolean, default=True)
    ratecon_note: Mapped[str | None] = mapped_column(Text)
    driver_sheet_note: Mapped[str | None] = mapped_column(Text)
    bol_note: Mapped[str | None] = mapped_column(Text)
    invoice_note: Mapped[str | None] = mapped_column(Text)
