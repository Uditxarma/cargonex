"""The Accounts portal: waiting to invoice → invoiced (not sent / sent) → paid, and reopen."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.models.company import Company
from tests.conftest import login, make_company, make_user
from tests.factories import API, Lists, deliver, make_lists, move

ACC = f"{API}/accounting"


@pytest.fixture(autouse=True)
def _no_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    # Emailing renders the invoice PDF; WeasyPrint is not needed to test the workflow.
    monkeypatch.setattr("app.services.pdf.to_pdf", lambda html: b"%PDF-test")


def _handed_over(client: TestClient, count: int = 1) -> tuple[Company, Lists, list[dict[str, Any]]]:
    """`count` loads delivered by dispatcher d@x.com and sent to Accounts."""
    company = make_company()
    dispatcher = make_user("d@x.com", "dispatcher", company=company)
    make_user("acc@x.com", "accounts", company=company)
    lists = make_lists(company, dispatcher)
    login(client, "d@x.com")
    loads = [move(client, deliver(client, company, lists), "to_invoice") for _ in range(count)]
    login(client, "acc@x.com")
    return company, lists, loads


def _tab(client: TestClient, tab: str) -> list[dict[str, Any]]:
    r = client.get(f"{ACC}/loads?tab={tab}")
    assert r.status_code == 200, r.text
    rows: list[dict[str, Any]] = r.json()
    return rows


def test_only_admin_and_accounts_reach_the_portal(client: TestClient) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    assert client.get(f"{ACC}/loads").status_code == 403
    assert client.post(f"{API}/invoices", json={"load_ids": []}).status_code in (403, 422)
    make_user("a@x.com", "admin")
    login(client, "a@x.com")
    assert client.get(f"{ACC}/loads").status_code == 200


def test_full_invoice_workflow(client: TestClient) -> None:
    _, _, loads = _handed_over(client, count=2)
    waiting = _tab(client, "to_invoice")
    assert [r["load_number"] for r in waiting] == [1001, 1002]
    assert waiting[0]["dispatcher_name"] == "D" and waiting[0]["total_cents"] == 1_240_000

    r = client.post(f"{API}/invoices", json={"load_ids": [x["id"] for x in loads]})
    assert r.status_code == 201, r.text
    inv = r.json()
    assert (inv["invoice_number"], inv["total_cents"], inv["sent_at"]) == (5001, 2_480_000, None)
    assert _tab(client, "to_invoice") == []
    assert {x["invoice_status"] for x in _tab(client, "not_sent")} == {"open"}
    load = client.get(f"{API}/loads/{loads[0]['id']}").json()
    assert (load["status"], load["invoice_number"]) == ("invoiced", 5001)

    # Billing the same loads twice is refused.
    again = client.post(f"{API}/invoices", json={"load_ids": [loads[0]["id"]]})
    assert again.status_code == 409

    r = client.post(f"{API}/invoices/{inv['id']}/sent")
    assert r.status_code == 200 and r.json()["sent_at"]
    assert _tab(client, "not_sent") == [] and len(_tab(client, "sent")) == 2
    assert client.post(f"{API}/invoices/{inv['id']}/unsent").json()["sent_at"] is None

    r = client.post(f"{API}/invoices/{inv['id']}/paid")
    assert r.json()["status"] == "paid" and r.json()["sent_at"]  # paid implies it was sent
    assert len(_tab(client, "paid")) == 2
    summary = client.get(f"{ACC}/summary").json()
    assert summary["paid"] == {"count": 2, "total_cents": 2_480_000}
    assert client.post(f"{API}/invoices/{inv['id']}/void").status_code == 409  # paid
    assert client.post(f"{API}/invoices/{inv['id']}/unpaid").json()["status"] == "open"


def test_emailing_an_invoice_marks_it_sent(client: TestClient) -> None:
    _, _, loads = _handed_over(client)
    inv = client.post(f"{API}/invoices", json={"load_ids": [loads[0]["id"]]}).json()
    r = client.post(f"{API}/invoices/{inv['id']}/email",
                    json={"to": ["ap@acme.test"], "message": "Please pay."})  # fmt: skip
    assert r.status_code == 200, r.text
    assert r.json()["sent"] is False  # SMTP not configured in tests: logged only
    assert r.json()["invoice"]["sent_at"]
    events = client.get(f"{API}/loads/{loads[0]['id']}/events").json()
    assert any("ap@acme.test" in (e["note"] or "") for e in events)


def test_one_customer_per_invoice(client: TestClient) -> None:
    company, _, loads = _handed_over(client)
    dispatcher2 = make_user("d2@x.com", "dispatcher", company=company)
    other = make_lists(company, dispatcher2, name="Other Customer")
    login(client, "d2@x.com")
    second = move(client, deliver(client, company, other), "to_invoice")
    login(client, "acc@x.com")
    r = client.post(f"{API}/invoices", json={"load_ids": [loads[0]["id"], second["id"]]})
    assert r.status_code == 400


def test_void_puts_loads_back_in_the_queue(client: TestClient) -> None:
    _, _, loads = _handed_over(client)
    inv = client.post(f"{API}/invoices", json={"load_ids": [loads[0]["id"]]}).json()
    r = client.post(f"{API}/invoices/{inv['id']}/void")
    assert r.status_code == 200 and r.json()["status"] == "void"
    assert [x["load_id"] for x in _tab(client, "to_invoice")] == [loads[0]["id"]]
    # Numbers are never reused.
    again = client.post(f"{API}/invoices", json={"load_ids": [loads[0]["id"]]}).json()
    assert again["invoice_number"] == 5002


def test_reopen_sends_the_load_back_to_its_dispatcher(client: TestClient) -> None:
    _, _, loads = _handed_over(client)
    load = client.get(f"{API}/loads/{loads[0]['id']}").json()
    r = client.post(f"{API}/loads/{load['id']}/reopen",
                    json={"version": load["version"], "reason": "Wrong rate"})  # fmt: skip
    assert r.status_code == 204, r.text
    assert _tab(client, "to_invoice") == []
    assert client.get(f"{API}/loads/{load['id']}").status_code == 404  # no longer with Accounts

    login(client, "d@x.com")
    back = client.get(f"{API}/loads/{load['id']}").json()
    assert back["status"] == "delivered" and back["locked_reason"] is None
    events = client.get(f"{API}/loads/{load['id']}/events").json()
    assert "Wrong rate" in events[0]["note"]
    # The dispatcher can fix it and send it again.
    assert move(client, back, "to_invoice")["status"] == "to_invoice"


def test_reopening_an_invoiced_load_voids_its_invoice(client: TestClient) -> None:
    _, _, loads = _handed_over(client, count=2)
    inv = client.post(f"{API}/invoices", json={"load_ids": [x["id"] for x in loads]}).json()
    first = client.get(f"{API}/loads/{loads[0]['id']}").json()

    client.post(f"{API}/invoices/{inv['id']}/paid")
    r = client.post(f"{API}/loads/{first['id']}/reopen",
                    json={"version": first["version"], "reason": "x"})  # fmt: skip
    assert r.status_code == 409 and "paid" in r.json()["detail"]
    client.post(f"{API}/invoices/{inv['id']}/unpaid")

    r = client.post(f"{API}/loads/{first['id']}/reopen",
                    json={"version": first["version"], "reason": "Customer disputes"})  # fmt: skip
    assert r.status_code == 204, r.text
    # The other load on that invoice waits to be invoiced again.
    assert [x["load_id"] for x in _tab(client, "to_invoice")] == [loads[1]["id"]]
    assert _tab(client, "not_sent") == []

    make_user("a@x.com", "admin")
    login(client, "a@x.com")  # the admin can reopen too
    second = client.get(f"{API}/loads/{loads[1]['id']}").json()
    r = client.post(f"{API}/loads/{second['id']}/reopen",
                    json={"version": second["version"], "reason": "Recheck"})  # fmt: skip
    assert r.status_code == 204


def test_dispatcher_cannot_reopen(client: TestClient) -> None:
    _, _, loads = _handed_over(client)
    login(client, "d@x.com")
    r = client.post(f"{API}/loads/{loads[0]['id']}/reopen", json={"version": 1, "reason": "x"})
    assert r.status_code == 403


def test_all_accounts_users_share_one_portal_but_not_other_companies(client: TestClient) -> None:
    company, _, loads = _handed_over(client, count=2)
    make_user("acc2@x.com", "accounts", company=company)
    client.post(f"{API}/invoices", json={"load_ids": [loads[0]["id"]]})
    seen = {}
    for email in ("acc@x.com", "acc2@x.com"):
        login(client, email)
        seen[email] = (
            [r["load_id"] for r in _tab(client, "to_invoice")],
            [r["load_id"] for r in _tab(client, "not_sent")],
            client.get(f"{ACC}/summary").json(),
        )
    assert seen["acc@x.com"] == seen["acc2@x.com"]
    assert seen["acc@x.com"][0] == [loads[1]["id"]]

    make_user("acc@other.com", "accounts", company=make_company("Other Co"))
    login(client, "acc@other.com")
    assert _tab(client, "to_invoice") == [] and _tab(client, "not_sent") == []
    assert client.get(f"{API}/loads/{loads[0]['id']}").status_code == 404
