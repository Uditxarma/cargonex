from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import login, make_user
from tests.factories import API, basic_load_body, create, create_load, move

MONEY_KEYS = {
    "revenue_cents", "margin_cents", "margin_bp", "delivered_not_invoiced_cents",
    "unpaid_invoices_cents", "weekly",
}  # fmt: skip


def _deliver(client: TestClient, **assignment: Any) -> None:
    load = create_load(client)
    body = basic_load_body(client, version=load["version"], **assignment)
    load = client.patch(f"{API}/loads/{load['id']}", json=body).json()
    for to in ("dispatched", "on_route", "delivered"):
        load = move(client, load, to)


def test_dashboard_totals_match_hand_calculation(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    carrier = create(client, "carriers", name="Haul Co")
    driver = create(client, "drivers", first_name="Sam", last_name="Lee",
                    default_pay_type="percent", default_pay_rate=8000)  # fmt: skip
    truck = create(client, "trucks", unit_number="T1")
    # Each load bills $12,400 (10,000 + 500 P/D + 18% FSC 1,800 + 100 lumper).
    _deliver(client, assignment_type="carrier", carrier_id=carrier["id"],
             carr_rate_cents=850_000, carr_pd_cents=50_000, carr_fsc_value=180_000)  # fmt: skip
    _deliver(client, assignment_type="driver", driver_id=driver["id"], truck_id=truck["id"])
    create_load(client)  # open
    create_load(client, pending=True, stops=[])  # pending

    d = client.get(f"{API}/dashboard").json()
    assert d["revenue_cents"] == 2 * 1_240_000
    # carrier margin 12,400 - 10,800 = 1,600; driver margin 12,400 - 80% of 12,300 = 2,560
    assert d["margin_cents"] == 160_000 + 256_000
    assert d["margin_bp"] == round(416_000 * 10000 / 2_480_000)
    assert d["open_loads"] == 2
    assert (d["delivered_not_invoiced_count"], d["delivered_not_invoiced_cents"]) == (2, 2_480_000)
    assert d["unpaid_invoices_cents"] == 0
    assert sum(w["revenue_cents"] for w in d["weekly"]) == 2_480_000


def test_dispatcher_gets_no_money_and_sees_expiring_documents(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    create(client, "drivers", first_name="Old", last_name="Card",
           medical_card_expiry="2020-01-01")  # fmt: skip
    d = client.get(f"{API}/dashboard").json()
    assert not MONEY_KEYS & d.keys()
    item = next(a for a in d["attention"] if a["kind"] == "expiry")
    assert (item["name"], item["what"], item["expired"], item["list"]) == (
        "Old Card", "Medical card", True, "drivers",
    )  # fmt: skip
