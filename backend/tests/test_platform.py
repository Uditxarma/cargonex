"""The super admin: sells subscriptions (companies), sees every user, opens any company."""

from datetime import date, timedelta

from fastapi.testclient import TestClient

from tests.conftest import login, make_company, make_user, open_company
from tests.factories import API, create_load, make_lists

PLATFORM = f"{API}/platform"


def test_super_admin_sells_a_subscription_and_the_client_admin_signs_in(
    client: TestClient,
) -> None:
    make_user("owner@cargonex.com", "super_admin")
    login(client, "owner@cargonex.com")
    ends = (date.today() + timedelta(days=365)).isoformat()
    r = client.post(f"{PLATFORM}/companies", json={
        "name": "Desert Freight LLC", "plan": "standard", "subscription_ends_on": ends,
        "max_users": 5, "admin_email": "boss@desert.ae", "admin_name": "Boss",
    })  # fmt: skip
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["company"]["status"] == "active" and created["company"]["active_users"] == 1
    assert created["admin"]["role"] == "admin"
    duplicate = client.post(f"{PLATFORM}/companies", json={
        "name": "Again", "admin_email": "boss@desert.ae", "admin_name": "Boss"})  # fmt: skip
    assert duplicate.status_code == 409

    login(client, "boss@desert.ae", created["admin"]["temporary_password"])
    me = client.get(f"{API}/auth/me").json()
    assert me["company"]["name"] == "Desert Freight LLC" and me["must_change_password"]


def test_only_the_super_admin_reaches_the_platform(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    assert client.get(f"{PLATFORM}/companies").status_code == 403
    assert client.get(f"{PLATFORM}/users").status_code == 403


def test_super_admin_sees_every_user_and_can_open_any_company(client: TestClient) -> None:
    acme = make_company("Acme")
    globex = make_company("Globex")
    dispatcher = make_user("d@acme.com", "dispatcher", company=acme)
    make_user("a@globex.com", "admin", company=globex)
    lists = make_lists(acme, dispatcher)
    login(client, "d@acme.com")
    load = create_load(client, lists)

    make_user("owner@cargonex.com", "super_admin")
    login(client, "owner@cargonex.com")
    users = client.get(f"{PLATFORM}/users").json()
    assert {(u["email"], u["company_name"]) for u in users} == {
        ("d@acme.com", "Acme"), ("a@globex.com", "Globex"), ("owner@cargonex.com", None),
    }  # fmt: skip
    assert len(client.get(f"{PLATFORM}/users?company_id={globex.id}").json()) == 1
    companies = {c["name"]: c for c in client.get(f"{PLATFORM}/companies").json()}
    assert companies["Acme"]["load_count"] == 1

    # Company data needs a company to be opened first.
    assert client.get(f"{API}/loads").status_code == 400
    open_company(client, acme)
    assert client.get(f"{API}/loads").json()["total"] == 1
    assert client.get(f"{API}/loads/{load['id']}").status_code == 200
    assert client.get(f"{API}/users").status_code == 200  # acts as Acme's admin
    open_company(client, globex)
    assert client.get(f"{API}/loads").json()["total"] == 0
    assert client.get(f"{API}/loads/{load['id']}").status_code == 404


def test_suspending_a_company_locks_its_users_out(client: TestClient) -> None:
    acme = make_company("Acme")
    make_user("d@acme.com", "dispatcher", company=acme)
    staff = TestClient(client.app, headers={"X-Requested-With": "cargonex"})
    login(staff, "d@acme.com")
    assert staff.get(f"{API}/loads").status_code == 200

    make_user("owner@cargonex.com", "super_admin")
    login(client, "owner@cargonex.com")
    r = client.patch(f"{PLATFORM}/companies/{acme.id}", json={"is_active": False})
    assert r.status_code == 200 and r.json()["status"] == "suspended"

    r = staff.get(f"{API}/loads")
    assert r.status_code == 403 and "suspended" in r.json()["detail"]
    assert staff.post(f"{API}/auth/refresh").status_code == 401

    # Renewing with a past end date shows as unpaid; a future one reactivates.
    past = (date.today() - timedelta(days=1)).isoformat()
    r = client.patch(f"{PLATFORM}/companies/{acme.id}",
                     json={"is_active": True, "subscription_ends_on": past})  # fmt: skip
    assert r.json()["status"] == "unpaid"
    future = (date.today() + timedelta(days=30)).isoformat()
    r = client.patch(f"{PLATFORM}/companies/{acme.id}", json={"subscription_ends_on": future})
    assert r.json()["status"] == "active"
    login(staff, "d@acme.com")


def test_super_admin_can_see_users_but_not_reset_or_deactivate_them(client: TestClient) -> None:
    acme = make_company("Acme")
    boss = make_user("boss@acme.com", "admin", company=acme)
    target = make_user("d@acme.com", "dispatcher", company=acme)
    make_user("owner@cargonex.com", "super_admin")
    login(client, "owner@cargonex.com")
    assert {u["email"] for u in client.get(f"{PLATFORM}/users").json()} >= {"d@acme.com"}
    # The old platform-level actions are gone ...
    assert client.post(f"{PLATFORM}/users/{target.id}/reset-password").status_code in (404, 405)
    assert client.patch(f"{PLATFORM}/users/{target.id}", json={"is_active": False}).status_code in (
        404,
        405,
    )
    # ... and opening the company does not bring them back: only its own admin may do them.
    scope = {"X-Company-Id": str(acme.id)}
    assert len(client.get(f"{API}/users", headers=scope).json()) == 2
    r = client.post(f"{API}/users/{target.id}/reset-password", headers=scope)
    assert r.status_code == 403 and "Only the company's admin" in r.json()["detail"]
    r = client.patch(f"{API}/users/{target.id}", json={"is_active": False}, headers=scope)
    assert r.status_code == 403
    login(client, "boss@acme.com")
    assert client.post(f"{API}/users/{target.id}/reset-password").status_code == 200
    r = client.patch(f"{API}/users/{target.id}", json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert boss.id != target.id


def test_super_admin_opens_company_links_with_a_query_parameter(client: TestClient) -> None:
    acme = make_company("Acme")
    make_user("owner@cargonex.com", "super_admin")
    login(client, "owner@cargonex.com")
    assert client.get(f"{API}/loads/export.csv").status_code == 400
    r = client.get(f"{API}/loads/export.csv?as_company={acme.id}")
    assert r.status_code == 200 and r.text.startswith("load_number")
