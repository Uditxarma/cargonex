"""Helpers that set up a company's master records and loads.

Master records the dispatcher is not allowed to create (customers, drivers, trucks...) are
written straight to the database; everything under test goes through the API.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models.company import Company
from app.models.lists import Carrier, Customer, Driver, Truck
from app.models.load import Load
from app.models.user import User

API = "/api/v1"


def create(client: TestClient, path: str, **body: Any) -> dict[str, Any]:
    r = client.post(f"{API}/{path}", json=body)
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def add(model: type[Any], company: Company, **fields: Any) -> str:
    """Insert one master record for the company; returns its id as a string."""
    with SessionLocal() as db:
        row = model(company_id=company.id, **fields)
        db.add(row)
        db.commit()
        return str(row.id)


@dataclass
class Lists:
    customer: str
    shipper: dict[str, str]  # a stop's typed-in place
    consignee: dict[str, str]


def make_lists(company: Company, dispatcher: User | None, name: str = "Acme Foods") -> Lists:
    """A customer (assigned to `dispatcher`) and two places for stops."""
    return Lists(
        customer=add(
            Customer, company, name=name, dispatcher_id=dispatcher.id if dispatcher else None
        ),  # fmt: skip
        shipper={"location_name": "Jebel Ali DC", "city": "Dubai", "state": "DU"},
        consignee={"location_name": "Mussafah WH", "city": "Abu Dhabi", "state": "AZ"},
    )


def driver_and_truck(company: Company, **driver: Any) -> dict[str, str]:
    fields = {"first_name": "Sam", "last_name": "Lee", "default_pay_type": "percent",
              "default_pay_rate": 8000, **driver}  # fmt: skip
    return {
        "assignment_type": "driver",
        "driver_id": add(Driver, company, **fields),
        "truck_id": add(Truck, company, unit_number=f"T-{uuid.uuid4().hex[:6]}"),
    }


def carrier_load(
    client: TestClient,
    company: Company,
    lists: Lists,
    carrier: dict[str, Any] | None = None,
    booking: dict[str, Any] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    """A legacy load assigned to a carrier. The app no longer lets anyone assign carriers, so
    this flips an ordinary load in the database; it keeps the carrier-side money and the rate
    confirmation covered for loads booked before carriers were dropped."""
    load = create_load(client, lists, **(booking or {}))
    carrier_id = add(Carrier, company, **{"name": "Haul Co", **(carrier or {})})
    with SessionLocal() as db:
        row = db.get(Load, uuid.UUID(load["id"]))
        assert row is not None
        row.assignment_type, row.carrier_id = "carrier", uuid.UUID(carrier_id)
        for key, value in fields.items():
            setattr(row, key, value)
        db.commit()
    r = client.get(f"{API}/loads/{load['id']}")
    data: dict[str, Any] = r.json()
    return data


def load_body(lists: Lists, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "customer_id": lists.customer,
        "equipment_type": "Reefer",
        "cust_rate_cents": 1_000_000,
        "cust_pd_cents": 50_000,
        "cust_fsc_type": "percent",
        "cust_fsc_value": 1800,
        "stops": [
            {"stop_type": "pickup", **lists.shipper, "date": "2026-11-20"},
            {"stop_type": "delivery", **lists.consignee, "date": "2026-11-22"},
        ],
        "charges": [{"side": "customer", "description": "Lumper", "amount_cents": 10_000}],
    }
    body.update(overrides)
    return body


def create_load(client: TestClient, lists: Lists, **overrides: Any) -> dict[str, Any]:
    r = client.post(f"{API}/loads", json=load_body(lists, **overrides))
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def move(client: TestClient, load: dict[str, Any], to: str) -> dict[str, Any]:
    r = client.post(f"{API}/loads/{load['id']}/status", json={"to": to, "version": load["version"]})
    assert r.status_code == 200, r.text
    data: dict[str, Any] = r.json()
    return data


def deliver(
    client: TestClient, company: Company, lists: Lists, **assignment: Any
) -> dict[str, Any]:
    """A load taken all the way to Delivered by the logged-in dispatcher/admin."""
    body: dict[str, Any] = assignment or driver_and_truck(company)
    load = create_load(client, lists, **body)
    for to in ("dispatched", "on_route", "delivered"):
        load = move(client, load, to)
    return load
