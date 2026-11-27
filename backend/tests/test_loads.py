from datetime import date

from fastapi.testclient import TestClient

from tests.conftest import login, make_company, make_user
from tests.factories import (
    API,
    carrier,
    create_load,
    deliver,
    driver_and_truck,
    load_body,
    make_lists,
    move,
)


def _dispatcher(client: TestClient, email: str = "d@x.com"):  # type: ignore[no-untyped-def]
    company = make_company()
    user = make_user(email, "dispatcher", company=company)
    lists = make_lists(company, user)
    login(client, email)
    return company, user, lists


def test_new_load_gets_number_and_totals(client: TestClient) -> None:
    _, user, lists = _dispatcher(client)
    load = create_load(client, lists)
    assert load["status"] == "open" and load["load_number"] == 1001
    assert load["dispatcher"]["id"] == str(user.id)
    assert load["money"]["customer"]["total"] == 1_240_000  # AED 12,400 with the lumper
    assert load["money"]["margin_bp"] == 10000  # nothing assigned, no cost yet


def test_load_numbers_are_per_company(client: TestClient) -> None:
    _, _, lists = _dispatcher(client)
    assert create_load(client, lists)["load_number"] == 1001
    other = make_company("Other Co")
    other_lists = make_lists(other, make_user("o@other.com", "dispatcher", company=other))
    login(client, "o@other.com")
    assert create_load(client, other_lists)["load_number"] == 1001
    # And the other company's customer cannot be used here.
    r = client.post(f"{API}/loads", json=load_body(lists))
    assert r.status_code == 404


def test_dispatcher_books_only_for_assigned_customers(client: TestClient) -> None:
    company, _, lists = _dispatcher(client)
    unassigned = make_lists(company, None, name="Unassigned Co")
    r = client.post(f"{API}/loads", json=load_body(lists, customer_id=unassigned.customer))
    assert r.status_code == 403 and "not assigned to you" in r.json()["detail"]
    # The admin can book for any customer.
    make_user("a@x.com", "admin", company=company)
    login(client, "a@x.com")
    create_load(client, unassigned)


def test_records_of_another_company_cannot_be_used(client: TestClient) -> None:
    _, _, lists = _dispatcher(client)
    other = make_company("Other Co")
    foreign = driver_and_truck(other)
    r = client.post(f"{API}/loads", json=load_body(lists, **foreign))
    assert r.status_code == 404 and "driver" in r.json()["detail"]
    foreign_lists = make_lists(other, None)
    r = client.post(f"{API}/loads", json=load_body(lists, stops=[
        {"stop_type": "pickup", "location_id": foreign_lists.shipper},
        {"stop_type": "delivery", "location_id": lists.consignee},
    ]))  # fmt: skip
    assert r.status_code == 404


def test_dispatchers_never_see_each_others_loads(client: TestClient) -> None:
    company, _, lists = _dispatcher(client, "omar@x.com")
    omars = create_load(client, lists)
    priya = make_user("priya@x.com", "dispatcher", company=company)
    priya_lists = make_lists(company, priya, name="Priya Customer")
    login(client, "priya@x.com")
    create_load(client, priya_lists)
    page = client.get(f"{API}/loads").json()
    assert page["total"] == 1 and page["items"][0]["customer"]["name"] == "Priya Customer"
    assert client.get(f"{API}/loads/{omars['id']}").status_code == 404
    r = client.post(f"{API}/loads/{omars['id']}/status", json={"to": "covered", "version": 1})
    assert r.status_code == 404
    assert client.post(f"{API}/loads/{omars['id']}/duplicate").status_code == 404
    # The admin sees both.
    make_user("a@x.com", "admin", company=company)
    login(client, "a@x.com")
    assert client.get(f"{API}/loads").json()["total"] == 2


def test_pending_load_has_no_number_until_opened(client: TestClient) -> None:
    _, _, lists = _dispatcher(client)
    pending = create_load(client, lists, pending=True, stops=[])
    assert pending["load_number"] is None and pending["status"] == "pending"
    deleted = move(client, create_load(client, lists, pending=True, stops=[]), "deleted")
    assert deleted["load_number"] is None  # deleting a pending load uses no number
    r = client.post(f"{API}/loads/{pending['id']}/status",
                    json={"to": "open", "version": pending["version"]})  # fmt: skip
    assert r.status_code == 400  # an active load needs stops
    body = load_body(lists, version=pending["version"])
    pending = client.patch(f"{API}/loads/{pending['id']}", json=body).json()
    assert move(client, pending, "open")["load_number"] == 1001


def test_stale_version_and_invalid_move_return_409(client: TestClient) -> None:
    _, _, lists = _dispatcher(client)
    load = create_load(client, lists)
    body = load_body(lists, version=load["version"], customer_ref="PO-1")
    assert client.patch(f"{API}/loads/{load['id']}", json=body).status_code == 200
    stale = client.patch(f"{API}/loads/{load['id']}", json=body)  # same old version again
    assert stale.status_code == 409 and "changed by someone else" in stale.json()["detail"]

    fresh = client.get(f"{API}/loads/{load['id']}").json()
    r = client.post(f"{API}/loads/{load['id']}/status",
                    json={"to": "delivered", "version": fresh["version"]})  # fmt: skip
    assert r.status_code == 409 and "cannot move" in r.json()["detail"]
    r = client.post(f"{API}/loads/{load['id']}/status",
                    json={"to": "dispatched", "version": fresh["version"]})  # fmt: skip
    assert r.status_code == 409 and "Assign" in r.json()["detail"]


def test_sending_to_invoice_hands_the_load_to_accounts(client: TestClient) -> None:
    company, _, lists = _dispatcher(client)
    make_user("acc@x.com", "accounts", company=company)
    load = deliver(client, company, lists)
    assert load["money"]["driver_pay_cents"] == 984_000  # 80% of (10,000 + 500 P/D + 1,800)
    assert load["allowed_moves"] == ["on_route", "to_invoice"]
    r = client.post(f"{API}/loads/{load['id']}/events", json={"city": "Dubai"})
    assert r.status_code == 201

    login(client, "acc@x.com")  # Accounts does not see loads still with dispatch
    assert client.get(f"{API}/loads/{load['id']}").status_code == 404
    assert client.post(f"{API}/loads", json=load_body(lists)).status_code == 403

    login(client, "d@x.com")
    sent = move(client, load, "to_invoice")
    assert sent["status"] == "to_invoice" and sent["sent_to_accounts_at"]
    # Gone from the dispatcher's screens, and no way to touch it.
    assert client.get(f"{API}/loads").json()["total"] == 0
    assert client.get(f"{API}/loads/{load['id']}").status_code == 404

    login(client, "acc@x.com")
    seen = client.get(f"{API}/loads/{load['id']}").json()
    assert seen["status"] == "to_invoice" and seen["allowed_moves"] == []
    assert seen["can_reopen"] is True and "with Accounts" in seen["locked_reason"]
    events = client.get(f"{API}/loads/{load['id']}/events").json()
    assert events[0]["note"] == "Sent to Accounts for invoicing"

    make_user("a@x.com", "admin", company=company)
    login(client, "a@x.com")  # even the admin cannot edit it until it is reopened
    body = load_body(lists, version=seen["version"])
    r = client.patch(f"{API}/loads/{load['id']}", json=body)
    assert r.status_code == 409 and "reopen" in r.json()["detail"]
    r = client.post(f"{API}/loads/{load['id']}/status",
                    json={"to": "delivered", "version": seen["version"]})  # fmt: skip
    assert r.status_code == 409


def test_refused_load_restores_to_previous_status(client: TestClient) -> None:
    _, _, lists = _dispatcher(client)
    load = move(client, create_load(client, lists), "covered")
    load = move(client, load, "refused")
    assert load["allowed_moves"] == ["covered"]
    assert move(client, load, "covered")["load_number"] == 1001


def test_expired_carrier_insurance_warns_and_blocks(client: TestClient) -> None:
    company, _, lists = _dispatcher(client)
    old = carrier(company, name="Old Insurance LLC", insurance_expiry=date(2020, 1, 1))
    warnings = client.get(f"{API}/loads/warnings?carrier_id={old}").json()
    assert warnings[0]["level"] == "block"
    r = client.post(f"{API}/loads",
                    json=load_body(lists, assignment_type="carrier", carrier_id=old))  # fmt: skip
    assert r.status_code == 409


def test_board_listing_and_summary_search(client: TestClient) -> None:
    _, _, lists = _dispatcher(client)
    create_load(client, lists, customer_ref="REF-777")
    create_load(client, lists, pending=True, stops=[])
    board = client.get(f"{API}/loads?group=board").json()
    assert board["total"] == 2
    row = next(r for r in board["items"] if r["load_number"])
    assert row["origin"] == {"city": "Dubai", "state": "DU"}
    assert row["pickup_date"] == "2026-11-20"
    assert client.get(f"{API}/loads?q=REF-777").json()["total"] == 1
    assert client.get(f"{API}/loads?q=1001").json()["total"] == 1
    assert client.get(f"{API}/loads?from=2026-11-21").json()["total"] == 0
    assert "load_number" in client.get(f"{API}/loads/export.csv").text
