"""All money maths. Integers are cents; percentages are basis points (1800 = 18.00%).

Routers never compute money themselves: they call these functions.
"""

from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.models.load import Load


def round_cents(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def percent_of(amount_cents: int, bp: int) -> int:
    return round_cents(Decimal(amount_cents) * bp / 10000)


@dataclass(frozen=True)
class SideTotal:
    line_haul: int
    pd: int
    fsc: int
    other: int
    total: int


def side_total(
    rate_type: str,
    rate_cents: int,
    loaded_miles: int,
    pd_cents: int,
    fsc_type: str,
    fsc_value: int,
    other_cents: int = 0,
) -> SideTotal:
    line_haul = rate_cents * loaded_miles if rate_type == "per_mile" else rate_cents
    fsc = percent_of(line_haul, fsc_value) if fsc_type == "percent" else fsc_value
    return SideTotal(
        line_haul, pd_cents, fsc, other_cents, line_haul + pd_cents + fsc + other_cents
    )


def driver_standard_pay(
    pay_type: str,
    pay_rate: int,
    *,
    customer: SideTotal,
    driver_miles: int | None,
    loaded_miles: int,
    empty_miles: int,
    driver_hours: Decimal | None,
) -> int:
    if pay_type == "per_mile":
        miles = driver_miles if driver_miles is not None else loaded_miles + empty_miles
        return pay_rate * miles
    if pay_type == "percent":
        # Other charges (lumper etc.) are pass-through, so they are not part of the base.
        return percent_of(customer.line_haul + customer.fsc + customer.pd, pay_rate)
    if pay_type == "hourly":
        return round_cents(Decimal(pay_rate) * (driver_hours or Decimal(0)))
    return pay_rate  # flat


def pay_basis(pay_type: str, pay_rate: int, miles: int, hours: Decimal | None) -> str:
    """Human text for documents, e.g. '$0.65/mi × 812 mi'."""
    if pay_type == "per_mile":
        return f"{dollars(pay_rate)}/mi × {miles:,} mi"
    if pay_type == "percent":
        return f"{Decimal(pay_rate) / 100:.2f}% of line haul + FSC + P/D"
    if pay_type == "hourly":
        return f"{dollars(pay_rate)}/hr × {hours or 0} hr"
    return "Flat per load"


def settlement_total(
    standard: list[int],
    additions: list[int],
    deductions: list[int],
    reimbursements: list[int],
    recurring_additions: list[int] = [],  # noqa: B006 - never mutated
    recurring_deductions: list[int] = [],  # noqa: B006
) -> int:
    return (
        sum(standard) + sum(additions) - sum(deductions) + sum(reimbursements)
        + sum(recurring_additions) - sum(recurring_deductions)
    )  # fmt: skip


def dollars(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}${abs(cents) / 100:,.2f}"


# ---- Load-level helpers -------------------------------------------------------------------


def customer_side(load: "Load") -> SideTotal:
    other = sum(c.amount_cents for c in load.charges if c.side == "customer")
    return side_total(
        load.cust_rate_type, load.cust_rate_cents, load.loaded_miles,
        load.cust_pd_cents, load.cust_fsc_type, load.cust_fsc_value, other,
    )  # fmt: skip


def carrier_side(load: "Load") -> SideTotal:
    other = sum(c.amount_cents for c in load.charges if c.side == "carrier")
    return side_total(
        load.carr_rate_type, load.carr_rate_cents, load.loaded_miles,
        load.carr_pd_cents, load.carr_fsc_type, load.carr_fsc_value, other,
    )  # fmt: skip


def effective_driver_pay(load: "Load") -> tuple[str, int]:
    """(pay_type, pay_rate) using the load override, else the driver's default."""
    if load.driver_pay_type and load.driver_pay_rate is not None:
        return load.driver_pay_type, load.driver_pay_rate
    if load.driver:
        return load.driver.default_pay_type, load.driver.default_pay_rate
    return "flat", 0


def driver_pay(load: "Load") -> int:
    pay_type, pay_rate = effective_driver_pay(load)
    return driver_standard_pay(
        pay_type, pay_rate,
        customer=customer_side(load), driver_miles=load.driver_miles,
        loaded_miles=load.loaded_miles, empty_miles=load.empty_miles,
        driver_hours=load.driver_hours,
    )  # fmt: skip


def load_money(load: "Load") -> dict[str, Any]:
    customer = customer_side(load)
    carrier = carrier_side(load)
    if load.assignment_type == "carrier":
        cost = carrier.total
    elif load.assignment_type == "driver":
        cost = driver_pay(load)
    else:
        cost = 0
    margin = customer.total - cost
    return {
        "customer": asdict(customer),
        "carrier": asdict(carrier),
        "driver_pay_cents": driver_pay(load) if load.assignment_type == "driver" else 0,
        "cost_cents": cost,
        "margin_cents": margin,
        # None renders as "—" when the customer total is zero
        "margin_bp": round_cents(Decimal(margin) * 10000 / customer.total)
        if customer.total
        else None,
    }
