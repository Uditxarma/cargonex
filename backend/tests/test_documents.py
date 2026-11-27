"""Each document shows only the money its reader may see, in AED."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models.company import Company
from app.models.load import Load
from app.services import documents
from tests.conftest import login, make_company, make_user, requires_pdf
from tests.factories import API, Lists, carrier, driver_and_truck, load_body, make_lists

# rate, P/D, 18% FSC, total
CUSTOMER_AMOUNTS = ["AED 9,876.54", "AED 98.76", "AED 1,777.78", "AED 11,753.08"]
CARRIER_AMOUNTS = ["AED 4,321.09", "AED 43.21", "AED 4,364.30"]  # rate, P/D, total
DRIVER_RATE = 73  # AED 0.73/mi × 917 mi = AED 669.41
DRIVER_AMOUNTS = ["AED 0.73", "AED 669.41"]


def _load(client: TestClient, lists: Lists, **assignment: Any) -> str:
    body = load_body(
        lists, cust_rate_cents=987_654, cust_pd_cents=9_876, cust_fsc_type="percent",
        cust_fsc_value=1800, carr_rate_cents=432_109, carr_pd_cents=4_321, charges=[],
        loaded_miles=917, **assignment,
    )  # fmt: skip
    r = client.post(f"{API}/loads", json=body)
    assert r.status_code == 201, r.text
    load_id: str = r.json()["id"]
    return load_id


def _html(load_id: str) -> dict[str, str]:
    with SessionLocal() as db:
        load = db.get(Load, uuid.UUID(load_id))
        assert load is not None
        out = {"bol": documents.bol_html(db, load),
               "invoice": documents.invoice_html(db, [load], None)}  # fmt: skip
        if load.assignment_type == "carrier":
            out["ratecon"] = documents.ratecon_html(db, load)
        else:
            out["driver_sheet"] = documents.driver_sheet_html(db, load)
        return out


def _setup(client: TestClient) -> tuple[Company, str, str]:
    company = make_company()
    dispatcher = make_user("d@x.com", "dispatcher", company=company)
    lists = make_lists(company, dispatcher)
    login(client, "d@x.com")
    carrier_id = carrier(company, name="Fast Lane LLC", email="ops@fastlane.test")
    carrier_load = _load(client, lists, assignment_type="carrier", carrier_id=carrier_id)
    driver = driver_and_truck(company, default_pay_type="per_mile", default_pay_rate=DRIVER_RATE)
    driver_load = _load(client, lists, **driver)
    return company, carrier_load, driver_load


def test_each_document_hides_the_other_sides_money(client: TestClient) -> None:
    _, carrier_load, driver_load = _setup(client)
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
    assert "DRAFT" in carrier_docs["invoice"] and "$" not in carrier_docs["invoice"]
    assert "Test Co" in carrier_docs["invoice"]  # the company's own name on its documents


def test_wrong_document_for_assignment_is_400(client: TestClient) -> None:
    _, carrier_load, driver_load = _setup(client)
    assert client.get(f"{API}/loads/{carrier_load}/documents/driver-sheet.pdf").status_code == 400
    assert client.get(f"{API}/loads/{driver_load}/documents/ratecon.pdf").status_code == 400


def test_email_without_smtp_is_logged(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.routers.documents.to_pdf", lambda html: b"%PDF-test")
    _, carrier_load, _ = _setup(client)
    r = client.post(
        f"{API}/loads/{carrier_load}/documents/ratecon/email",
        json={"to": ["ops@fastlane.test"], "message": "Please sign and return."},
    )
    assert r.status_code == 200, r.text
    assert r.json()["sent"] is False
    events = client.get(f"{API}/loads/{carrier_load}/events").json()
    sent = next(e for e in events if e["event_type"] == "email_sent")
    assert "ops@fastlane.test" in sent["note"] and "SMTP not configured" in sent["note"]
    bad = client.post(f"{API}/loads/{carrier_load}/documents/ratecon/email", json={"to": []})
    assert bad.status_code == 422
    # Invoices go out from the Accounts portal, not from dispatch.
    r = client.post(f"{API}/loads/{carrier_load}/documents/invoice/email",
                    json={"to": ["ap@acme.test"]})  # fmt: skip
    assert r.status_code == 403


@requires_pdf
def test_real_pdf(client: TestClient) -> None:
    _, carrier_load, _ = _setup(client)
    r = client.get(f"{API}/loads/{carrier_load}/documents/ratecon.pdf")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    events = client.get(f"{API}/loads/{carrier_load}/events").json()
    assert any(e["event_type"] == "document_generated" for e in events)
