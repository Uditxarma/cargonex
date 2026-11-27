"""Spec 6.1 and 6.4: these exact numbers come from a real training example."""

from decimal import Decimal

from app.services.rates import driver_standard_pay, money_text, side_total

D = 100  # fils per dirham


def test_customer_total_with_percent_fsc_and_lumper() -> None:
    base = side_total("flat", 10_000 * D, 0, 500 * D, "percent", 1800)
    assert base.fsc == 1_800 * D
    assert base.total == 12_300 * D
    with_lumper = side_total("flat", 10_000 * D, 0, 500 * D, "percent", 1800, other_cents=100 * D)
    assert with_lumper.total == 12_400 * D


def test_carrier_total_with_flat_and_percent_fsc() -> None:
    assert side_total("flat", 8_500 * D, 0, 500 * D, "flat", 1_800 * D).total == 10_800 * D
    percent = side_total("flat", 8_500 * D, 0, 500 * D, "percent", 1800)
    assert percent.fsc == 1_530 * D
    assert percent.total == 10_530 * D


def test_per_mile_line_haul_and_half_up_rounding() -> None:
    t = side_total("per_mile", 250, 812, 0, "percent", 1825)  # $2.50/mi x 812 mi
    assert t.line_haul == 203_000
    assert t.fsc == 37_048  # 37047.5 rounds half up
    assert side_total("flat", 5, 0, 0, "percent", 5000).fsc == 3  # 2.5 -> 3, not banker's 2


def test_driver_pay_80_percent_example() -> None:
    customer = side_total("flat", 2_200 * D, 0, 0, "flat", 0)
    standard = driver_standard_pay(
        "percent", 8000, customer=customer, driver_miles=None, loaded_miles=0,
        empty_miles=0, driver_hours=None,
    )  # fmt: skip
    assert standard == 1_760 * D


def test_money_is_shown_in_aed() -> None:
    assert money_text(123_456) == "AED 1,234.56"
    assert money_text(-5) == "-AED 0.05"


def test_percent_pay_excludes_pass_through_charges() -> None:
    customer = side_total("flat", 1_000 * D, 0, 100 * D, "flat", 100 * D, other_cents=500 * D)
    pay = driver_standard_pay(
        "percent", 5000, customer=customer, driver_miles=None, loaded_miles=0,
        empty_miles=0, driver_hours=None,
    )  # fmt: skip
    assert pay == 600 * D  # 50% of 1,200, the lumper is not included


def test_other_driver_pay_types() -> None:
    c = side_total("flat", 0, 0, 0, "flat", 0)

    def pay(kind: str, rate: int, miles: int | None = None, hours: str | None = None) -> int:
        return driver_standard_pay(
            kind, rate, customer=c, driver_miles=miles, loaded_miles=500, empty_miles=100,
            driver_hours=Decimal(hours) if hours else None,
        )  # fmt: skip

    assert pay("per_mile", 65) == 39_000  # falls back to loaded + empty miles
    assert pay("per_mile", 65, miles=812) == 52_780
    assert pay("hourly", 2550, hours="7.5") == 19_125
    assert pay("flat", 45_000) == 45_000
