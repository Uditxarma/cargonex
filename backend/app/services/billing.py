"""Stripe: the one subscription price, Checkout, the customer portal and webhook checks.

Every call to Stripe lives here and returns plain dicts, so routers stay simple and tests can
replace these functions. The price is sent inline (price_data), so the Stripe account only
needs API keys and a webhook endpoint, no products set up in the dashboard.
"""

import json
from datetime import UTC, date, datetime
from typing import Any

import stripe
from fastapi import HTTPException, status

from app.config import settings
from app.models.company import Company

PRICE_FILS = 35_000  # AED 350.00
PRICE_LABEL = "AED 350 per month"
PRODUCT_NAME = "CARGONEX subscription"


def enabled() -> bool:
    return bool(settings.stripe_secret_key)


def require_enabled() -> str:
    if not enabled():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Online payment is not set up yet. Contact CARGONEX to activate your account.",
        )
    return settings.stripe_secret_key


def _plain(obj: Any) -> dict[str, Any]:
    data: dict[str, Any] = obj.to_dict() if hasattr(obj, "to_dict") else dict(obj)
    return data


def checkout_url(company: Company, email: str, success_path: str, cancel_path: str) -> str:
    """A Stripe Checkout page that starts the monthly subscription for this company."""
    key = require_enabled()
    origin = settings.frontend_origin.rstrip("/")
    company_meta = {"company_id": str(company.id)}
    params: dict[str, Any] = {
        "mode": "subscription",
        "line_items": [{
            "quantity": 1,
            "price_data": {
                "currency": "aed",
                "unit_amount": PRICE_FILS,
                "recurring": {"interval": "month"},
                "product_data": {"name": PRODUCT_NAME},
            },
        }],
        "client_reference_id": str(company.id),
        "metadata": company_meta,
        "subscription_data": {"metadata": company_meta},
        "success_url": f"{origin}{success_path}?session_id={{CHECKOUT_SESSION_ID}}",
        "cancel_url": f"{origin}{cancel_path}",
    }  # fmt: skip
    if company.stripe_customer_id:
        params["customer"] = company.stripe_customer_id
    else:
        params["customer_email"] = email
    session = stripe.checkout.Session.create(api_key=key, **params)
    if not session.url:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Stripe did not return a payment page.")
    return session.url


def portal_url(company: Company) -> str:
    """Stripe's own page where the client changes their card or cancels."""
    key = require_enabled()
    session = stripe.billing_portal.Session.create(
        api_key=key,
        customer=company.stripe_customer_id or "",
        return_url=f"{settings.frontend_origin.rstrip('/')}/billing",
    )
    url: str = session.url
    return url


def get_checkout_session(session_id: str) -> dict[str, Any]:
    key = require_enabled()
    return _plain(stripe.checkout.Session.retrieve(session_id, api_key=key, expand=["invoice"]))


def get_invoice(invoice_id: str) -> dict[str, Any]:
    return _plain(stripe.Invoice.retrieve(invoice_id, api_key=require_enabled()))


def verify_webhook(payload: bytes, signature: str | None) -> dict[str, Any]:
    """The event, if Stripe really sent it (signed with our webhook secret)."""
    if not settings.stripe_webhook_secret:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Webhooks are not set up.")
    try:
        stripe.WebhookSignature.verify_header(
            payload, signature, settings.stripe_webhook_secret, tolerance=300
        )
    except stripe.SignatureVerificationError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bad signature.") from None
    event: dict[str, Any] = json.loads(payload)
    return event


def paid_through(invoice: dict[str, Any] | None) -> date | None:
    """The last day an invoice pays for: the end of its subscription period."""
    lines = ((invoice or {}).get("lines") or {}).get("data") or []
    ends = [line["period"]["end"] for line in lines if (line.get("period") or {}).get("end")]
    return datetime.fromtimestamp(max(ends), UTC).date() if ends else None
