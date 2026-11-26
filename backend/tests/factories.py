"""Small helpers that create master records through the API, so tests use the real paths."""

from typing import Any

from fastapi.testclient import TestClient

API = "/api/v1"


def create(client: TestClient, path: str, **body: Any) -> dict[str, Any]:
    r = client.post(f"{API}/{path}", json=body)
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def basic_load_body(client: TestClient, **overrides: Any) -> dict[str, Any]:
    customer = create(client, "customers", name="Acme Foods")
    shipper = create(client, "locations", name="Acme DC", city="Dallas", state="TX")
    consignee = create(client, "locations", name="Grocer", city="Denver", state="CO")
    body: dict[str, Any] = {
        "customer_id": customer["id"],
        "equipment_type": "Reefer",
        "cust_rate_cents": 1_000_000,
        "cust_pd_cents": 50_000,
        "cust_fsc_type": "percent",
        "cust_fsc_value": 1800,
        "stops": [
            {"stop_type": "pickup", "location_id": shipper["id"], "date": "2026-11-20"},
            {"stop_type": "delivery", "location_id": consignee["id"], "date": "2026-11-22"},
        ],
        "charges": [{"side": "customer", "description": "Lumper", "amount_cents": 10_000}],
    }
    body.update(overrides)
    return body


def create_load(client: TestClient, pending: bool = False, **overrides: Any) -> dict[str, Any]:
    r = client.post(
        f"{API}/loads" + ("?pending=true" if pending else ""),
        json=basic_load_body(client, **overrides),
    )
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def move(client: TestClient, load: dict[str, Any], to: str) -> dict[str, Any]:
    r = client.post(f"{API}/loads/{load['id']}/status", json={"to": to, "version": load["version"]})
    assert r.status_code == 200, r.text
    data: dict[str, Any] = r.json()
    return data
