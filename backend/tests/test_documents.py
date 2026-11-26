"""Spec 6.8: each document shows only the money its reader may see."""

import uuid
from typing import Any

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.routers.loads import get_load
from app.services import documents
from tests.conftest import login, make_user
from tests.factories import API, basic_load_body, create

CUSTOMER_AMOUNTS = ["$9,876.54", "$98.76", "$1,777.78", "$11,753.08"]  # rate, P/D, 18% FSC, total
CARRIER_AMOUNTS = ["$4,321.09", "$43.21", "$4,364.30"]  # rate, P/D, total
DRIVER_RATE = 73  # 73¢/mi × 917 mi = $669.41
DRIVER_AMOUNTS = ["$0.73", "$669.41"]


def _load(client: TestClient, **assignment: Any) -> str:
    body = basic_load_body(
        client, cust_rate_cents=987_654, cust_pd_cents=9_876, cust_fsc_type="percent",
        cust_fsc_value=1800, carr_rate_cents=432_109, carr_pd_cents=4_321, charges=[],
        loaded_miles=917, **assignment,
    )  # fmt: skip
    r = client.post(f"{API}/loads", json=body)
    assert r.status_code == 201, r.text
    load_id: str = r.json()["id"]
    return load_id


def _html(load_id: str) -> dict[str, str]:
    with SessionLocal() as db:
        load = get_load(db, uuid.UUID(load_id))
        out = {"bol": documents.bol_html(db, load),
               "invoice": documents.invoice_html(db, [load], None)}  # fmt: skip
        if load.assignment_type == "carrier":
            out["ratecon"] = documents.ratecon_html(db, load)
        else:
            out["driver_sheet"] = documents.driver_sheet_html(db, load)
        return out


def _setup(client: TestClient) -> tuple[str, str]:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    carrier = create(client, "carriers", name="Fast Lane LLC", email="ops@fastlane.test")
    driver = create(client, "drivers", first_name="Ana", last_name="Diaz",
                    default_pay_type="per_mile", default_pay_rate=DRIVER_RATE)  # fmt: skip
    truck = create(client, "trucks", unit_number="T9")
    carrier_load = _load(client, assignment_type="carrier", carrier_id=carrier["id"])
    driver_load = _load(client, assignment_type="driver", driver_id=driver["id"],
                        truck_id=truck["id"])  # fmt: skip
    return carrier_load, driver_load


def test_each_document_hides_the_other_sides_money(client: TestClient) -> None:
    carrier_load, driver_load = _setup(client)
    carrier_docs, driver_docs = _html(carrier_load), _html(driver_load)

    for amount in CARRIER_AMOUNTS:
        assert amount in carrier_docs["ratecon"]
    for amount in DRIVER_AMOUNTS:
        assert amount in driver_docs["driver_sheet"]
    for amount in CUSTOMER_AMOUNTS:
        assert amount in carrier_docs["invoice"]
        assert amount not in carrier_docs["ratecon"], amount
        assert amount not in driver_docs["driver_sheet"], amount
        assert amount not in carrier_docs["bol"] and amount not in driver_docs["bol"]
    for amount in CARRIER_AMOUNTS + DRIVER_AMOUNTS:
        for doc in (carrier_docs["invoice"], driver_docs["invoice"],
                    carrier_docs["bol"], driver_docs["bol"]):  # fmt: skip
            assert amount not in doc, amount
    assert "DRAFT" in carrier_docs["invoice"]


def test_wrong_document_for_assignment_is_400(client: TestClient) -> None:
    carrier_load, driver_load = _setup(client)
    assert client.get(f"{API}/loads/{carrier_load}/documents/driver-sheet.pdf").status_code == 400
    assert client.get(f"{API}/loads/{driver_load}/documents/ratecon.pdf").status_code == 400


def test_pdf_and_email_without_smtp(client: TestClient) -> None:
    carrier_load, _ = _setup(client)
    r = client.get(f"{API}/loads/{carrier_load}/documents/ratecon.pdf")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")

    r = client.post(
        f"{API}/loads/{carrier_load}/documents/ratecon/email",
        json={"to": ["ops@fastlane.test"], "message": "Please sign and return."},
    )
    assert r.status_code == 200, r.text
    assert r.json()["sent"] is False
    events = client.get(f"{API}/loads/{carrier_load}/events").json()
    kinds = {e["event_type"] for e in events}
    assert {"document_generated", "email_sent"} <= kinds
    sent = next(e for e in events if e["event_type"] == "email_sent")
    assert "ops@fastlane.test" in sent["note"] and "SMTP not configured" in sent["note"]

    bad = client.post(f"{API}/loads/{carrier_load}/documents/ratecon/email", json={"to": []})
    assert bad.status_code == 422


def test_accounting_can_email_invoice_but_not_ratecon(client: TestClient) -> None:
    carrier_load, _ = _setup(client)
    make_user("acc@x.com", "accounting")
    login(client, "acc@x.com")
    body = {"to": ["ap@acme.test"]}
    assert client.post(f"{API}/loads/{carrier_load}/documents/ratecon/email",
                       json=body).status_code == 403  # fmt: skip
    assert client.post(f"{API}/loads/{carrier_load}/documents/invoice/email",
                       json=body).status_code == 200  # fmt: skip
