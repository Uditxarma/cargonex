from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import login, make_user
from tests.factories import API, basic_load_body, create, create_load, move


def _driver_assignment(client: TestClient) -> dict[str, str]:
    driver = create(client, "drivers", first_name="Sam", last_name="Lee",
                    default_pay_type="percent", default_pay_rate=8000)  # fmt: skip
    truck = create(client, "trucks", unit_number="T1")
    return {"assignment_type": "driver", "driver_id": driver["id"], "truck_id": truck["id"]}


def test_new_load_gets_number_and_totals(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    load = create_load(client)
    assert load["status"] == "open" and load["load_number"] == 1001
    assert load["money"]["customer"]["total"] == 1_240_000  # $12,400 with the lumper
    assert load["money"]["margin_bp"] == 10000  # nothing assigned, no cost yet


def test_pending_load_has_no_number_until_opened(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    pending = create_load(client, pending=True, stops=[])
    assert pending["load_number"] is None and pending["status"] == "pending"
    deleted = move(client, create_load(client, pending=True, stops=[]), "deleted")
    assert deleted["load_number"] is None  # deleting a pending load uses no number
    r = client.post(f"{API}/loads/{pending['id']}/status",
                    json={"to": "open", "version": pending["version"]})  # fmt: skip
    assert r.status_code == 400  # an active load needs stops
    body = basic_load_body(client, version=pending["version"])
    pending = client.patch(f"{API}/loads/{pending['id']}", json=body).json()
    opened = move(client, pending, "open")
    assert opened["load_number"] == 1001


def test_stale_version_and_invalid_move_return_409(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    load = create_load(client)
    body = basic_load_body(client, version=load["version"], customer_ref="PO-1")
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


def test_full_lifecycle_and_roles(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    make_user("acc@x.com", "accounting")
    login(client, "d@x.com")
    load = create_load(client)
    body = basic_load_body(client, version=load["version"], **_driver_assignment(client))
    load = client.patch(f"{API}/loads/{load['id']}", json=body).json()
    assert load["money"]["driver_pay_cents"] == 984_000  # 80% of (10,000 + 500 P/D + 1,800 FSC)
    for to in ("dispatched", "on_route", "delivered"):
        load = move(client, load, to)
    assert "completed" not in load["allowed_moves"]
    r = client.post(f"{API}/loads/{load['id']}/status",
                    json={"to": "completed", "version": load["version"]})  # fmt: skip
    assert r.status_code == 403
    r = client.post(f"{API}/loads/{load['id']}/events", json={"city": "Amarillo", "state": "TX"})
    assert r.status_code == 201

    login(client, "acc@x.com")
    assert client.post(f"{API}/loads", json=body).status_code == 403
    load = move(client, load, "completed")
    assert load["completed_at"] is not None
    events = client.get(f"{API}/loads/{load['id']}/events").json()
    assert [e["to_status"] for e in events if e["event_type"] == "status_change"][:2] == [
        "completed", "delivered",
    ]  # fmt: skip


def test_refused_load_restores_to_previous_status(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    load = move(client, create_load(client), "covered")
    load = move(client, load, "refused")
    assert load["allowed_moves"] == ["covered"]
    load = move(client, load, "covered")
    assert load["load_number"] == 1001


def test_load_numbers_are_sequential_under_concurrency(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    client.get(f"{API}/settings")  # make the settings row exist before the race
    body = basic_load_body(client)
    cookies = dict(client.cookies)

    def one(_: int) -> int:
        with TestClient(app, headers={"X-Requested-With": "cargonex"}, cookies=cookies) as c:
            r = c.post(f"{API}/loads", json=body)
            assert r.status_code == 201, r.text
            number: int = r.json()["load_number"]
            return number

    with ThreadPoolExecutor(max_workers=20) as pool:
        numbers = sorted(pool.map(one, range(20)))
    assert numbers == list(range(1001, 1021))


def test_expired_carrier_insurance_warns_and_blocks(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    carrier = create(client, "carriers", name="Old Insurance LLC", insurance_expiry="2020-01-01")
    warnings = client.get(f"{API}/loads/warnings?carrier_id={carrier['id']}").json()
    assert warnings[0]["level"] == "block"
    r = client.post(f"{API}/loads", json=basic_load_body(
        client, assignment_type="carrier", carrier_id=carrier["id"]))  # fmt: skip
    assert r.status_code == 409


def test_board_listing_and_search(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    create_load(client, customer_ref="REF-777")
    create_load(client, pending=True, stops=[])
    board = client.get(f"{API}/loads?group=board").json()
    assert board["total"] == 2
    row = next(r for r in board["items"] if r["load_number"])
    assert row["origin"] == {"city": "Dallas", "state": "TX"}
    assert row["pickup_date"] == "2026-11-20"
    assert client.get(f"{API}/loads?q=REF-777").json()["total"] == 1
    assert client.get(f"{API}/loads?q=1001").json()["total"] == 1
    assert client.get(f"{API}/loads?from=2026-11-21").json()["total"] == 0
    assert "load_number" in client.get(f"{API}/loads/export.csv").text
