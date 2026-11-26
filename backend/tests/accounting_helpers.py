from datetime import date, timedelta
from typing import Any

from fastapi.testclient import TestClient

from tests.factories import create, create_load, move

FLAT_2200 = {
    "cust_rate_cents": 220_000, "cust_pd_cents": 0, "cust_fsc_type": "flat",
    "cust_fsc_value": 0, "charges": [],
}  # fmt: skip


def window() -> dict[str, str]:
    """A from/to range around today, wide enough for any server timezone."""
    return {
        "from": str(date.today() - timedelta(days=2)),
        "to": str(date.today() + timedelta(days=2)),
    }


def driver_and_truck(client: TestClient) -> tuple[dict[str, Any], dict[str, Any]]:
    driver = create(client, "drivers", first_name="Sam", last_name="Lee",
                    default_pay_type="percent", default_pay_rate=8000)  # fmt: skip
    truck = create(client, "trucks", unit_number=f"T{driver['id'][:6]}")
    return driver, truck


def delivered_load(client: TestClient, **overrides: Any) -> dict[str, Any]:
    """Create a load and run it to Delivered. Needs an admin or dispatcher session."""
    load = create_load(client, **{**FLAT_2200, **overrides})
    for to in ("dispatched", "on_route", "delivered"):
        load = move(client, load, to)
    return load


def delivered_driver_load(
    client: TestClient, driver: dict[str, Any], truck: dict[str, Any]
) -> dict[str, Any]:
    return delivered_load(
        client, assignment_type="driver", driver_id=driver["id"], truck_id=truck["id"]
    )
