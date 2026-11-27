from fastapi.testclient import TestClient

from tests.conftest import login, make_company, make_user
from tests.factories import API, create


def test_csv_import_keeps_good_rows_and_reports_bad_ones(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    rows = ["name,city,payment_terms_days"]
    rows += [f"Customer {i},Dubai,30" for i in range(47)]
    rows += [",Dubai,30", "No Terms,Dubai,abc", "Too Long Terms,Dubai,999"]  # 3 bad rows
    r = client.post(
        f"{API}/customers/import",
        files={"file": ("customers.csv", "\n".join(rows).encode(), "text/csv")},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["imported"], body["rejected"]) == (47, 3)
    assert [e["row"] for e in body["errors"]] == [49, 50, 51]
    assert client.get(f"{API}/customers?page_size=500").json()["total"] == 47


def test_only_the_admin_adds_customers_and_truckers(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    make_user("acc@x.com", "accounts")
    for email in ("d@x.com", "acc@x.com"):
        login(client, email)
        assert client.post(f"{API}/customers", json={"name": "Nope"}).status_code == 403
        driver = {"first_name": "A", "last_name": "B"}
        assert client.post(f"{API}/drivers", json=driver).status_code == 403
        assert client.post(f"{API}/trucks", json={"unit_number": "T1"}).status_code == 403
        assert client.post(f"{API}/trailers", json={"unit_number": "R1"}).status_code == 403
        assert client.post(f"{API}/carriers", json={"name": "C"}).status_code == 403
    # Dispatchers add pickup/delivery locations while booking loads; Accounts does not.
    login(client, "d@x.com")
    location = create(client, "locations", name="Jebel Ali DC", city="Dubai")
    assert location["country"] == "AE"
    login(client, "acc@x.com")
    assert client.post(f"{API}/locations", json={"name": "X"}).status_code == 403


def test_admin_assigns_customers_and_dispatchers_see_only_theirs(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    omar = make_user("omar@x.com", "dispatcher")
    make_user("priya@x.com", "dispatcher")
    accounts = make_user("acc@x.com", "accounts")
    outsider = make_user("d@other.com", "dispatcher", company=make_company("Other Co"))

    login(client, "a@x.com")
    mine = create(client, "customers", name="Emirates Fresh", dispatcher_id=str(omar.id))
    assert mine["dispatcher_name"] == "Omar"
    other = create(client, "customers", name="Desert Rose")
    for bad in (accounts.id, outsider.id):
        r = client.patch(f"{API}/customers/{other['id']}", json={"dispatcher_id": str(bad)})
        assert r.status_code == 400
    assert client.get(f"{API}/customers").json()["total"] == 2

    login(client, "omar@x.com")
    listed = client.get(f"{API}/customers").json()
    assert [c["name"] for c in listed["items"]] == ["Emirates Fresh"]
    assert client.get(f"{API}/customers/{other['id']}").status_code == 404
    login(client, "priya@x.com")
    assert client.get(f"{API}/customers").json()["total"] == 0


def test_companies_never_see_each_others_lists(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    make_user("b@other.com", "admin", company=make_company("Other Co"))
    login(client, "a@x.com")
    truck = create(client, "trucks", unit_number="101")
    login(client, "b@other.com")
    assert client.get(f"{API}/trucks").json()["total"] == 0
    assert client.get(f"{API}/trucks/{truck['id']}").status_code == 404
    assert client.patch(f"{API}/trucks/{truck['id']}", json={"make": "X"}).status_code == 404
    create(client, "trucks", unit_number="101")  # unit numbers are unique per company only


def test_search_active_filter_patch_and_unique_units(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    truck = create(client, "trucks", unit_number="101", make="Volvo")
    create(client, "trucks", unit_number="202", make="Scania")
    assert client.post(f"{API}/trucks", json={"unit_number": "101"}).status_code == 409
    r = client.patch(f"{API}/trucks/{truck['id']}", json={"is_active": False})
    assert r.status_code == 200 and r.json()["make"] == "Volvo"  # PATCH keeps other fields
    assert client.get(f"{API}/trucks?active=true").json()["total"] == 1
    assert client.get(f"{API}/trucks?q=volvo").json()["items"][0]["unit_number"] == "101"
    bad = client.patch(f"{API}/trucks/{truck['id']}", json={"year": 1800})
    assert bad.status_code == 422 and "year" in bad.json()["field_errors"]
    assert client.get(f"{API}/trucks/template.csv").text.startswith("unit_number,")


def test_settings_are_per_company_and_numbers_only_go_up(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    s = client.get(f"{API}/settings").json()
    assert (s["next_load_number"], s["currency"]) == (1001, "AED")
    assert client.patch(f"{API}/settings", json={"next_load_number": 2000}).status_code == 200
    assert client.patch(f"{API}/settings", json={"next_load_number": 1500}).status_code == 400
    make_user("b@other.com", "admin", company=make_company("Other Co"))
    login(client, "b@other.com")
    assert client.get(f"{API}/settings").json()["next_load_number"] == 1001
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    assert client.patch(f"{API}/settings", json={"name": "X"}).status_code == 403
