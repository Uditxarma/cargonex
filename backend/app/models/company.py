"""A client company (tenant): its subscription, its profile on documents and its numbering."""

from datetime import date
from typing import Literal

from sqlalchemy import Boolean, CheckConstraint, Date, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, TimestampMixin
from app.models.lists import AddressMixin

PLANS = ("trial", "standard")
# manual: dates set by the super admin (the only way companies are set up now). The other
# values are kept only so old rows stay valid.
BILLING_STATUSES = ("manual", "pending", "active", "past_due", "canceled")

SUSPENDED = "Your company's account is suspended. Contact CARGONEX support."
UNPAID_ADMIN = "Your subscription has ended. Contact CARGONEX to renew it."
UNPAID_STAFF = "Your company's subscription has ended. Ask your admin to contact CARGONEX."


class Company(TimestampMixin, AddressMixin, Base):
    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint(f"plan IN {PLANS}", name="companies_plan_valid"),
        CheckConstraint(f"billing_status IN {BILLING_STATUSES}", name="companies_billing_valid"),
        CheckConstraint(
            "invoice_date_mode IN ('creation', 'delivery')", name="companies_invoice_date_mode"
        ),
    )

    # Subscription
    name: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # False = suspended by us
    plan: Mapped[str] = mapped_column(String(20), default="trial")
    subscription_ends_on: Mapped[date | None] = mapped_column(Date)  # paid through; null = open
    max_users: Mapped[int | None] = mapped_column(Integer)  # null = unlimited
    platform_notes: Mapped[str | None] = mapped_column(Text)  # super admin only
    billing_status: Mapped[str] = mapped_column(String(20), default="manual")
    stripe_customer_id: Mapped[str | None] = mapped_column(String(255), index=True)
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(255))

    # Profile and document settings (managed by the client admin)
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    mc_number: Mapped[str | None] = mapped_column(String(50))
    dot_number: Mapped[str | None] = mapped_column(String(50))
    logo_file_key: Mapped[str | None] = mapped_column(String(255))
    currency: Mapped[str] = mapped_column(String(3), default="AED")
    next_load_number: Mapped[int] = mapped_column(Integer, default=1001)
    next_invoice_number: Mapped[int] = mapped_column(Integer, default=5001)
    invoice_date_mode: Mapped[str] = mapped_column(String(20), default="creation")
    require_carrier_insurance: Mapped[bool] = mapped_column(Boolean, default=True)
    ratecon_note: Mapped[str | None] = mapped_column(Text)
    driver_sheet_note: Mapped[str | None] = mapped_column(Text)
    bol_note: Mapped[str | None] = mapped_column(Text)
    invoice_note: Mapped[str | None] = mapped_column(Text)

    def access_problem(self, today: date) -> Literal["suspended", "unpaid"] | None:
        """Why this company's users cannot work right now, or None.

        suspended: switched off by the super admin; nobody gets in.
        unpaid: the subscription end date set by the super admin has passed; nobody in the
        company can sign in until the super admin extends it.
        """
        if not self.is_active:
            return "suspended"
        if self.billing_status == "pending":
            return "unpaid"
        if self.subscription_ends_on is not None and self.subscription_ends_on < today:
            return "unpaid"
        return None

    @property
    def access(self) -> str:
        """ok | unpaid | suspended, for the frontend."""
        return self.access_problem(date.today()) or "ok"

    def block_reason(self, role: str, today: date) -> str | None:
        """The message that keeps a user of this company out, or None."""
        problem = self.access_problem(today)
        if problem == "suspended":
            return SUSPENDED
        if problem == "unpaid":
            return UNPAID_ADMIN if role == "admin" else UNPAID_STAFF
        return None
