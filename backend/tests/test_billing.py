"""Stripe subscriptions: self sign-up, activation, renewals, failures and the unpaid lock.

Calls to Stripe's API are replaced with fakes; webhooks are signed exactly as Stripe signs
them (HMAC-SHA256 over "timestamp.payload"), so signature checking is tested for real.
"""

import hashlib
import hmac
import json
import time
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import stripe
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models.company import Company
from tests.conftest import PASSWORD, login, make_company, make_user

API = "/api/v1"
SECRET = "whsec_test_secret"
PERIOD_END = datetime(2027, 1, 28, 12, tzinfo=UTC)


class FakeStripe:
    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []
        self.sessions: dict[str, dict[str, Any]] = {}

    def create(self, **params: Any) -> SimpleNamespace:
        self.created.append(params)
        return SimpleNamespace(url=f"https://checkout.stripe.test/{len(self.created)}")

    def retrieve(self, session_id: str, **_: Any) -> Any:
        return stripe.StripeObject.construct_from(self.sessions[session_id], "sk_test")

    def paid_session(self, session_id: str, company_id: str, customer: str = "cus_1") -> None:
        self.sessions[session_id] = {
            "id": session_id, "payment_status": "paid", "customer": customer,
            "subscription": "sub_1", "metadata": {"company_id": company_id},
            "invoice": invoice(customer),
        }  # fmt: skip


def invoice(customer: str = "cus_1", end: datetime = PERIOD_END) -> dict[str, Any]:
    return {
        "customer": customer,
        "lines": {"data": [{"period": {"start": int(end.timestamp()) - 2_592_000,
                                       "end": int(end.timestamp())}}]},
    }  # fmt: skip


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeStripe:
    f = FakeStripe()
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_123")
    monkeypatch.setattr(settings, "stripe_webhook_secret", SECRET)
    monkeypatch.setattr(stripe.checkout.Session, "create", f.create)
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", f.retrieve)
    monkeypatch.setattr(stripe.billing_portal.Session, "create", f.create)
    return f


def send_webhook(client: TestClient, event: dict[str, Any], secret: str = SECRET) -> Any:
    payload = json.dumps(event)
    ts = int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.{payload}".encode(), hashlib.sha256).hexdigest()
    # Stripe sends no cookie and no X-Requested-With header.
    headers = {"Stripe-Signature": f"t={ts},v1={sig}", "X-Requested-With": "",
               "Content-Type": "application/json"}  # fmt: skip
    return client.post(f"{API}/billing/webhook", content=payload, headers=headers)


def company(name: str) -> Company:
    with SessionLocal() as db:
        c = db.scalar(select(Company).where(Company.name == name))
        assert c is not None
        return c


def signup(client: TestClient, email: str = "boss@desert.ae") -> Any:
    return client.post(f"{API}/public/signup", json={
        "company_name": "Desert Freight", "admin_name": "Boss", "email": email,
        "password": PASSWORD,
    })  # fmt: skip


def test_signup_is_refused_cleanly_without_stripe_keys(client: TestClient) -> None:
    r = signup(client)
    assert r.status_code == 503 and "not set up" in r.json()["detail"]
    with SessionLocal() as db:
        assert db.scalar(select(Company)) is None


def test_signup_creates_a_pending_company_and_a_350_aed_checkout(
    client: TestClient, fake: FakeStripe
) -> None:
    r = signup(client)
    assert r.status_code == 201, r.text
    assert r.json()["url"].startswith("https://checkout.stripe.test/")
    params = fake.created[0]
    price = params["line_items"][0]["price_data"]
    assert (price["currency"], price["unit_amount"], price["recurring"]) == (
        "aed", 35_000, {"interval": "month"},
    )  # fmt: skip
    assert params["mode"] == "subscription" and params["customer_email"] == "boss@desert.ae"
    c = company("Desert Freight")
    assert (c.billing_status, c.plan) == ("pending", "standard")
    assert params["metadata"] == {"company_id": str(c.id)}

    # Unpaid: the admin can sign in, but only reach Billing.
    login(client, "boss@desert.ae")
    me = client.get(f"{API}/auth/me").json()
    assert me["company"]["access"] == "unpaid" and not me["must_change_password"]
    assert client.get(f"{API}/loads").status_code == 403
    assert client.get(f"{API}/billing").json()["access"] == "unpaid"

    assert signup(client).status_code == 409  # same email again
    body = {"company_name": "X", "admin_name": "X", "email": "x@x.ae", "password": "short"}
    weak = client.post(f"{API}/public/signup", json=body)
    assert weak.status_code == 400


def test_success_page_activates_until_the_end_of_the_paid_month(
    client: TestClient, fake: FakeStripe
) -> None:
    signup(client)
    c = company("Desert Freight")
    fake.paid_session("cs_test_1", str(c.id))
    r = client.get(f"{API}/public/signup/status?session_id=cs_test_1")
    assert r.json() == {"paid": True, "company_name": "Desert Freight"}
    c = company("Desert Freight")
    assert (c.billing_status, c.subscription_ends_on, c.stripe_customer_id) == (
        "active", PERIOD_END.date(), "cus_1",
    )  # fmt: skip
    login(client, "boss@desert.ae")
    assert client.get(f"{API}/loads").status_code == 200
    assert client.get(f"{API}/public/signup/status?session_id=bad").status_code == 400


def test_webhooks_activate_renew_fail_and_cancel(client: TestClient, fake: FakeStripe) -> None:
    signup(client)
    c = company("Desert Freight")
    session = {"id": "cs_1", "payment_status": "paid", "customer": "cus_9",
               "subscription": "sub_9", "metadata": {"company_id": str(c.id)},
               "invoice": invoice("cus_9")}  # fmt: skip
    r = send_webhook(client, {"type": "checkout.session.completed", "data": {"object": session}})
    assert r.status_code == 200, r.text
    assert company("Desert Freight").billing_status == "active"

    next_month = PERIOD_END + timedelta(days=31)
    send_webhook(client, {"type": "invoice.paid",
                          "data": {"object": invoice("cus_9", next_month)}})  # fmt: skip
    assert company("Desert Freight").subscription_ends_on == next_month.date()

    send_webhook(client, {"type": "invoice.payment_failed", "data": {"object": invoice("cus_9")}})
    c = company("Desert Freight")
    assert c.billing_status == "past_due" and c.access == "ok"  # runs to the paid date

    send_webhook(client, {"type": "customer.subscription.deleted",
                          "data": {"object": {"customer": "cus_9"}}})  # fmt: skip
    assert company("Desert Freight").billing_status == "canceled"

    # Unknown customers and events are ignored, not errors.
    unknown = {"type": "invoice.paid", "data": {"object": invoice("cus_x")}}
    assert send_webhook(client, unknown).status_code == 200
    other = {"type": "charge.refunded", "data": {"object": {}}}
    assert send_webhook(client, other).status_code == 200


def test_webhook_rejects_a_bad_signature(client: TestClient, fake: FakeStripe) -> None:
    event = {"type": "invoice.paid", "data": {"object": invoice()}}
    assert send_webhook(client, event, secret="whsec_wrong").status_code == 400
    r = client.post(f"{API}/billing/webhook", content="{}", headers={"X-Requested-With": ""})
    assert r.status_code == 400


def test_expired_subscription_locks_staff_and_admin_renews(
    client: TestClient, fake: FakeStripe
) -> None:
    yesterday = date.today() - timedelta(days=1)
    c = make_company("Old Co", subscription_ends_on=yesterday)
    make_user("a@old.ae", "admin", company=c)
    make_user("d@old.ae", "dispatcher", company=c)
    r = client.post(f"{API}/auth/login", json={"email": "d@old.ae", "password": PASSWORD})
    assert r.status_code == 403 and "Ask your admin" in r.json()["detail"]

    login(client, "a@old.ae")
    info = client.get(f"{API}/billing").json()
    assert (info["access"], info["price_label"], info["can_manage"]) == (
        "unpaid", "AED 350 per month", False,
    )  # fmt: skip
    assert client.post(f"{API}/billing/portal").status_code == 409  # never paid online
    r = client.post(f"{API}/billing/checkout")
    assert r.status_code == 200 and fake.created[-1]["customer_email"] == "a@old.ae"

    fake.paid_session("cs_renew", str(c.id), customer="cus_old")
    info = client.get(f"{API}/billing/return?session_id=cs_renew").json()
    assert info["access"] == "ok" and info["paid_through"] == PERIOD_END.date().isoformat()
    assert client.get(f"{API}/loads").status_code == 200
    login(client, "d@old.ae")  # staff are back in

    login(client, "a@old.ae")
    assert client.post(f"{API}/billing/checkout").status_code == 409  # already running
    assert client.post(f"{API}/billing/portal").json()["url"].startswith("https://")
    # Another company's session cannot be applied here.
    other = make_company("Other Co")
    fake.paid_session("cs_other", str(other.id))
    assert client.get(f"{API}/billing/return?session_id=cs_other").status_code == 404


def test_billing_is_for_admins_and_shown_to_the_super_admin(
    client: TestClient, fake: FakeStripe
) -> None:
    make_user("d@x.com", "dispatcher")
    login(client, "d@x.com")
    assert client.get(f"{API}/billing").status_code == 403
    signup(client)
    make_user("owner@cargonex.com", "super_admin")
    login(client, "owner@cargonex.com")
    listed = {c["name"]: c for c in client.get(f"{API}/platform/companies").json()}
    assert listed["Desert Freight"]["billing_status"] == "pending"
    assert listed["Desert Freight"]["status"] == "unpaid"
