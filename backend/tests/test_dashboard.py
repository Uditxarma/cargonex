from datetime import date

from fastapi.testclient import TestClient

from app.models.lists import Driver
from tests.conftest import login, make_company, make_user
from tests.factories import (
    API,
    add,
    carrier_load,
    create_load,
    deliver,
    driver_and_truck,
    make_lists,
    move,
)

MONEY_KEYS = {
    "revenue_cents", "margin_cents", "margin_bp", "delivered_not_invoiced_cents",
    "unpaid_invoices_cents", "weekly",
}  # fmt: skip


def test_dashboard_totals_match_hand_calculation(client: TestClient) -> None:
    company = make_company()
    make_user("a@x.com", "admin", company=company)
    lists = make_lists(company, None)
    login(client, "a@x.com")
    # Each load bills AED 12,400 (10,000 + 500 P/D + 18% FSC 1,800 + 100 lumper).
    legacy = carrier_load(client, company, lists, carr_rate_cents=850_000, carr_pd_cents=50_000,
                          carr_fsc_value=180_000)  # fmt: skip
    for to in ("dispatched", "on_route", "delivered"):
        legacy = move(client, legacy, to)
    move(client, deliver(client, company, lists), "to_invoice")  # with Accounts: still counted
    create_load(client, lists)  # open

    d = client.get(f"{API}/dashboard").json()
    assert d["revenue_cents"] == 2 * 1_240_000
    # carrier margin 12,400 - 10,800 = 1,600; driver margin 12,400 - 80% of 12,300 = 2,560
    assert d["margin_cents"] == 160_000 + 256_000
    assert d["margin_bp"] == round(416_000 * 10000 / 2_480_000)
    assert d["open_loads"] == 1
    assert (d["delivered_not_invoiced_count"], d["delivered_not_invoiced_cents"]) == (2, 2_480_000)
    assert d["unpaid_invoices_cents"] == 0
    assert sum(w["revenue_cents"] for w in d["weekly"]) == 2_480_000


def test_dispatcher_sees_own_loads_no_money_and_expiring_documents(client: TestClient) -> None:
    company = make_company()
    omar = make_user("omar@x.com", "dispatcher", company=company)
    priya = make_user("priya@x.com", "dispatcher", company=company)
    add(Driver, company, first_name="Old", last_name="Card", medical_card_expiry=date(2020, 1, 1))
    login(client, "priya@x.com")
    create_load(client, make_lists(company, priya, name="Priya Co"))
    login(client, "omar@x.com")
    lists = make_lists(company, omar)
    create_load(client, lists)
    move(client, deliver(client, company, lists, **driver_and_truck(company)), "to_invoice")

    d = client.get(f"{API}/dashboard").json()
    assert not MONEY_KEYS & d.keys()
    assert d["open_loads"] == 1  # Priya's load is not counted
    assert d["delivered_count"] == 0  # the delivered one went to Accounts
    item = next(a for a in d["attention"] if a["kind"] == "expiry")
    assert (item["name"], item["what"], item["expired"], item["list"]) == (
        "Old Card", "Medical card", True, "drivers",
    )  # fmt: skip


def test_accounts_has_no_dashboard(client: TestClient) -> None:
    make_user("acc@x.com", "accounts")
    login(client, "acc@x.com")
    assert client.get(f"{API}/dashboard").status_code == 403
