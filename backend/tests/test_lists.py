from fastapi.testclient import TestClient

from tests.conftest import login, make_user
from tests.factories import API, create


def test_csv_import_keeps_good_rows_and_reports_bad_ones(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    rows = ["name,city,payment_terms_days"]
    rows += [f"Customer {i},Austin,30" for i in range(47)]
    rows += [",Austin,30", "No Terms,Austin,abc", "Too Long Terms,Austin,999"]  # 3 bad rows
    r = client.post(
        f"{API}/customers/import",
        files={"file": ("customers.csv", "\n".join(rows).encode(), "text/csv")},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["imported"], body["rejected"]) == (47, 3)
    assert [e["row"] for e in body["errors"]] == [49, 50, 51]
    assert client.get(f"{API}/customers?page_size=500").json()["total"] == 47


def test_accounting_can_view_but_not_edit_lists(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    make_user("acc@x.com", "accounting")
    login(client, "d@x.com")
    customer = create(client, "customers", name="Acme")
    login(client, "acc@x.com")
    assert client.get(f"{API}/customers").status_code == 200
    assert client.post(f"{API}/customers", json={"name": "Nope"}).status_code == 403
    r = client.patch(f"{API}/customers/{customer['id']}", json={"name": "Nope"})
    assert r.status_code == 403
    assert client.post(f"{API}/trucks", json={"unit_number": "T1"}).status_code == 403


def test_search_active_filter_patch_and_unique_units(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    truck = create(client, "trucks", unit_number="101", make="Volvo")
    create(client, "trucks", unit_number="202", make="Kenworth")
    assert client.post(f"{API}/trucks", json={"unit_number": "101"}).status_code == 409
    r = client.patch(f"{API}/trucks/{truck['id']}", json={"is_active": False})
    assert r.status_code == 200 and r.json()["make"] == "Volvo"  # PATCH keeps other fields
    assert client.get(f"{API}/trucks?active=true").json()["total"] == 1
    assert client.get(f"{API}/trucks?q=volvo").json()["items"][0]["unit_number"] == "101"
    bad = client.patch(f"{API}/trucks/{truck['id']}", json={"year": 1800})
    assert bad.status_code == 422 and "year" in bad.json()["field_errors"]
    assert client.get(f"{API}/trucks/template.csv").text.startswith("unit_number,")


def test_settings_numbers_only_go_up(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    assert client.get(f"{API}/settings").json()["next_load_number"] == 1001
    assert client.patch(f"{API}/settings", json={"next_load_number": 2000}).status_code == 200
    assert client.patch(f"{API}/settings", json={"next_load_number": 1500}).status_code == 400
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    assert client.patch(f"{API}/settings", json={"name": "X"}).status_code == 403
