from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.models.accounting import DriverSettlement
from app.routers.accounting import settlement_html
from tests.accounting_helpers import (
    delivered_driver_load,
    delivered_load,
    driver_and_truck,
    window,
)
from tests.conftest import login, make_user
from tests.factories import API, create, move


def test_driver_settlement_1690_generate_and_reverse(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    driver, truck = driver_and_truck(client)
    load = delivered_driver_load(client, driver, truck)
    for kind, desc, cents in [("addition", "Unloading", 10_000),
                              ("deduction", "Fuel advance", 25_000),
                              ("reimbursement", "Tolls", 8_000)]:  # fmt: skip
        r = client.post(f"{API}/loads/{load['id']}/pay-adjustments",
                        json={"kind": kind, "description": desc,
                              "amount_cents": cents})  # fmt: skip
        assert r.status_code == 201, r.text

    report = client.get(f"{API}/accounting/driver-pay",
                        params={"driver_id": driver["id"], **window()}).json()  # fmt: skip
    [row] = report["loads"]
    assert (row["standard_pay_cents"], row["total_cents"]) == (176_000, 169_000)

    body = {"driver_id": driver["id"], "period_start": window()["from"],
            "period_end": window()["to"], "load_ids": [load["id"]],
            "include_recurring": True}  # fmt: skip
    assert client.post(f"{API}/settlements/preview", json=body).json()["total_cents"] == 169_000
    r = client.post(f"{API}/settlements", json=body)
    assert r.status_code == 201, r.text
    settlement = r.json()
    assert settlement["total_cents"] == 169_000
    assert sorted(ln["amount_cents"] for ln in settlement["lines"]) == [
        -25_000,
        8_000,
        10_000,
        176_000,
    ]
    assert client.post(f"{API}/settlements", json=body).status_code == 409  # paid once only

    after = client.get(
        f"{API}/accounting/driver-pay", params={"driver_id": driver["id"], **window()}
    )
    assert after.json()["loads"] == []
    with SessionLocal() as db:
        s = db.scalars(select(DriverSettlement)).unique().one()
        html = settlement_html(db, s)
    assert "$1,690.00" in html and "Fuel advance" in html and "-$250.00" in html

    r = client.post(f"{API}/settlements/{settlement['id']}/reverse")
    assert r.status_code == 200 and r.json()["status"] == "reversed"
    again = client.get(
        f"{API}/accounting/driver-pay", params={"driver_id": driver["id"], **window()}
    )
    assert [x["load_id"] for x in again.json()["loads"]] == [load["id"]]
    assert again.json()["settlements"][0]["status"] == "reversed"


def test_recurring_items_apply_once_per_settlement(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    driver, truck = driver_and_truck(client)
    loads = [delivered_driver_load(client, driver, truck) for _ in range(2)]
    client.post(f"{API}/drivers/{driver['id']}/recurring-items",
                json={"kind": "deduction", "description": "Insurance",
                      "amount_cents": 5_000})  # fmt: skip
    body = {"driver_id": driver["id"], "period_start": window()["from"],
            "period_end": window()["to"], "load_ids": [x["id"] for x in loads]}  # fmt: skip
    preview = client.post(f"{API}/settlements/preview", json=body).json()
    assert preview["total_cents"] == 2 * 176_000 - 5_000
    without = client.post(f"{API}/settlements/preview", json={**body, "include_recurring": False})
    assert without.json()["total_cents"] == 2 * 176_000


def test_invoice_once_void_keeps_number(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    driver, truck = driver_and_truck(client)
    load = move(client, delivered_driver_load(client, driver, truck), "completed")
    completed = client.get(f"{API}/accounting/receivables?tab=completed").json()
    assert [r["load_id"] for r in completed] == [load["id"]]

    r = client.post(f"{API}/invoices", json={"load_ids": [load["id"]]})
    assert r.status_code == 201, r.text
    first = r.json()
    assert (first["invoice_number"], first["total_cents"]) == (5001, 220_000)
    again = client.post(f"{API}/invoices", json={"load_ids": [load["id"]]})
    assert again.status_code == 409  # a load cannot be invoiced twice
    invoiced = client.get(f"{API}/accounting/receivables?tab=invoiced").json()
    assert invoiced[0]["invoice_number"] == 5001 and invoiced[0]["days_outstanding"] == 0
    # an invoiced load cannot move back to Delivered
    fresh = client.get(f"{API}/loads/{load['id']}").json()
    assert "delivered" not in fresh["allowed_moves"]

    assert client.post(f"{API}/invoices/{first['id']}/void").json()["status"] == "void"
    assert client.get(f"{API}/loads/{load['id']}").json()["status"] == "completed"
    second = client.post(f"{API}/invoices", json={"load_ids": [load["id"]]}).json()
    assert second["invoice_number"] == 5002  # 5001 stays with the void invoice

    assert client.post(f"{API}/invoices/{second['id']}/paid").json()["status"] == "paid"
    assert client.get(f"{API}/accounting/receivables?tab=paid").json()[0]["invoice_number"] == 5002
    assert client.post(f"{API}/invoices/{second['id']}/void").status_code == 409  # unpay first
    assert client.post(f"{API}/invoices/{second['id']}/unpaid").json()["status"] == "open"


def test_only_completed_loads_of_one_customer_can_be_invoiced(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    driver, truck = driver_and_truck(client)
    delivered = delivered_driver_load(client, driver, truck)
    r = client.post(f"{API}/invoices", json={"load_ids": [delivered["id"]]})
    assert r.status_code == 409 and "Completed" in r.json()["detail"]
    a = move(client, delivered, "completed")
    b = move(client, delivered_driver_load(client, driver, truck), "completed")
    r = client.post(f"{API}/invoices", json={"load_ids": [a["id"], b["id"]]})
    assert r.status_code == 400  # factories create a new customer per load


def test_carrier_bill_receive_pay_unpay(client: TestClient) -> None:
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    carrier = create(client, "carriers", name="Road Runner LLC", insurance_expiry="2099-01-01")
    load = delivered_load(client, assignment_type="carrier", carrier_id=carrier["id"],
                          carr_rate_cents=180_000)  # fmt: skip
    unbilled = client.get(f"{API}/accounting/carrier-pay?tab=unbilled").json()
    assert unbilled[0]["agreed_cents"] == 180_000 and unbilled[0]["bill"] is None

    bill_body = {"load_id": load["id"], "carrier_invoice_number": "RR-9",
                 "received_date": window()["from"], "amount_cents": 185_000}  # fmt: skip
    r = client.post(f"{API}/carrier-bills", json=bill_body)
    assert r.status_code == 201 and "differs" in r.json()["warning"]
    assert client.post(f"{API}/carrier-bills", json=bill_body).status_code == 409
    received = client.get(f"{API}/accounting/carrier-pay?tab=received").json()
    assert received[0]["aging_days"] == 2

    bill_id = r.json()["id"]
    paid = client.post(f"{API}/carrier-bills/pay",
                       json={"bill_ids": [bill_id], "paid_reference": "ACH 1"})  # fmt: skip
    assert paid.status_code == 200 and paid.json()[0]["status"] == "paid"
    assert (
        client.get(f"{API}/accounting/carrier-pay?tab=paid").json()[0]["bill"]["paid_reference"]
        == "ACH 1"
    )
    twice = client.post(f"{API}/carrier-bills/pay",
                        json={"bill_ids": [bill_id], "paid_reference": "x"})  # fmt: skip
    assert twice.status_code == 409
    assert client.post(f"{API}/carrier-bills/{bill_id}/unpay").json()["status"] == "received"


def test_dispatcher_cannot_use_accounting(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    assert client.get(f"{API}/accounting/receivables").status_code == 403
    assert client.get(f"{API}/accounting/carrier-pay").status_code == 403
    assert client.post(f"{API}/invoices", json={"load_ids": []}).status_code == 403
    assert client.post(f"{API}/carrier-bills/pay", json={}).status_code == 403
