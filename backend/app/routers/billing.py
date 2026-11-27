"""Subscriptions paid through Stripe: AED 350 per company per month, one plan.

Self sign-up: a client fills in /public/signup, which creates their company (pending) and
admin, then pays on Stripe Checkout. Stripe tells us it was paid (webhook, or the success
page asking /public/signup/status), and the company becomes active until the end of the paid
month. Each monthly payment moves that date on; a failed payment or a cancellation lets the
company run until the date and then locks it. Its admin can always reach /billing to pay.
"""

import uuid
from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.company import Company
from app.models.user import User
from app.schemas.auth import Email, Name
from app.security import Ctx, hash_password, log_audit, password_problem, require_role
from app.services import billing

router = APIRouter(tags=["billing"])
BILLING_ADMIN = require_role("admin", allow_unpaid=True)


# ---- Applying what Stripe tells us --------------------------------------------------------


def _activate(
    db: Session,
    company: Company,
    *,
    customer: str | None,
    subscription: str | None,
    invoice: dict[str, Any] | None,
    source: str,
) -> None:
    """Payment received: the company is active until the end of the paid period."""
    until = billing.paid_through(invoice) or date.today() + timedelta(days=31)
    if company.subscription_ends_on and company.subscription_ends_on > until:
        until = company.subscription_ends_on  # never shorten a date we already gave
    changed = (company.billing_status, company.subscription_ends_on) != ("active", until)
    company.stripe_customer_id = customer or company.stripe_customer_id
    company.stripe_subscription_id = subscription or company.stripe_subscription_id
    company.billing_status = "active"
    company.plan = "standard"
    company.subscription_ends_on = until
    if changed:
        log_audit(db, None, "subscription_paid", actor_id=None, company_id=company.id,
                  entity_type="company", entity_id=company.id,
                  details={"paid_through": until.isoformat(), "source": source})  # fmt: skip


def _by_customer(db: Session, customer: str | None) -> Company | None:
    if not customer:
        return None
    return db.scalar(select(Company).where(Company.stripe_customer_id == customer))


def _from_session(db: Session, session: dict[str, Any], source: str) -> Company | None:
    """Activate the company a Checkout session belongs to, if it is paid."""
    ref = (session.get("metadata") or {}).get("company_id") or session.get("client_reference_id")
    company_id = _uuid(ref) if ref else None  # ref is the metadata we sent to Stripe
    company = db.get(Company, company_id) if company_id else None
    if company is None:
        return None
    if session.get("payment_status") == "paid":
        invoice = session.get("invoice")
        if isinstance(invoice, str):
            invoice = billing.get_invoice(invoice)
        _activate(db, company, customer=session.get("customer"),
                  subscription=session.get("subscription"), invoice=invoice,
                  source=source)  # fmt: skip
    return company


def _uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


# ---- Self sign-up -------------------------------------------------------------------------


class SignupIn(BaseModel):
    company_name: Annotated[str, Field(min_length=1, max_length=255)]
    admin_name: Name
    email: Email
    password: Annotated[str, Field(max_length=1024)]
    phone: Annotated[str, Field(max_length=50)] | None = None


class CheckoutOut(BaseModel):
    url: str


@router.post("/public/signup", response_model=CheckoutOut, status_code=201)
def signup(body: SignupIn, request: Request, db: Session = Depends(get_db)) -> CheckoutOut:
    billing.require_enabled()  # say so before creating anything
    if problem := password_problem(body.password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, problem)
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This email is already registered. Sign in to finish payment or use the app.",
        )
    company = Company(name=body.company_name.strip(), plan="standard", billing_status="pending",
                      email=body.email, phone=body.phone)  # fmt: skip
    db.add(company)
    db.flush()
    admin = User(company_id=company.id, email=body.email, full_name=body.admin_name,
                 role="admin", password_hash=hash_password(body.password),
                 must_change_password=False)  # fmt: skip
    db.add(admin)
    db.flush()
    url = billing.checkout_url(company, body.email, "/signup/success", "/signup?canceled=1")
    log_audit(db, request, "company_signed_up", actor_id=admin.id, company_id=company.id,
              entity_type="company", entity_id=company.id,
              details={"name": company.name, "email": body.email})  # fmt: skip
    db.commit()
    return CheckoutOut(url=url)


class SignupStatus(BaseModel):
    paid: bool
    company_name: str | None


@router.get("/public/signup/status", response_model=SignupStatus)
def signup_status(session_id: str, db: Session = Depends(get_db)) -> SignupStatus:
    """Called by the success page: activates the company even if the webhook is late."""
    if not session_id.startswith("cs_"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown payment session.")
    company = _from_session(db, billing.get_checkout_session(session_id), "checkout_return")
    db.commit()
    return SignupStatus(
        paid=bool(company and company.billing_status == "active"),
        company_name=company.name if company else None,
    )


# ---- The admin's Billing page -------------------------------------------------------------


class BillingOut(BaseModel):
    access: str  # ok | unpaid | suspended
    billing_status: str
    plan: str
    paid_through: date | None
    price_fils: int
    price_label: str
    online_payment: bool  # Stripe keys configured
    can_manage: bool  # has a Stripe customer: card change / cancel in Stripe's portal


@router.get("/billing", response_model=BillingOut)
def billing_info(ctx: Ctx = Depends(BILLING_ADMIN)) -> BillingOut:
    c = ctx.company
    return BillingOut(
        access=c.access, billing_status=c.billing_status, plan=c.plan,
        paid_through=c.subscription_ends_on, price_fils=billing.PRICE_FILS,
        price_label=billing.PRICE_LABEL, online_payment=billing.enabled(),
        can_manage=bool(c.stripe_customer_id),
    )  # fmt: skip


@router.post("/billing/checkout", response_model=CheckoutOut)
def start_checkout(ctx: Ctx = Depends(BILLING_ADMIN)) -> CheckoutOut:
    """Pay or renew (also for companies first set up by hand)."""
    running = ctx.company.billing_status in ("active", "past_due")
    if running and ctx.company.stripe_subscription_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Your subscription is already running. Use Manage billing to change it.",
        )
    return CheckoutOut(
        url=billing.checkout_url(ctx.company, ctx.user.email, "/billing", "/billing")
    )


@router.get("/billing/return", response_model=BillingOut)
def checkout_return(
    session_id: str, ctx: Ctx = Depends(BILLING_ADMIN), db: Session = Depends(get_db)
) -> BillingOut:
    """Back from Stripe Checkout on the Billing page: apply the payment straight away."""
    session = billing.get_checkout_session(session_id)
    ref = (session.get("metadata") or {}).get("company_id") or session.get("client_reference_id")
    if ref != str(ctx.company_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown payment session.")
    _from_session(db, session, "checkout_return")
    db.commit()
    return billing_info(ctx)


@router.post("/billing/portal", response_model=CheckoutOut)
def open_portal(ctx: Ctx = Depends(BILLING_ADMIN)) -> CheckoutOut:
    if not ctx.company.stripe_customer_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Pay once first; then you can manage it.")
    return CheckoutOut(url=billing.portal_url(ctx.company))


# ---- Stripe webhook -----------------------------------------------------------------------


@router.post("/billing/webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)) -> dict[str, bool]:
    """Stripe calls this (no cookie, no CSRF header; the signature is the proof)."""
    event = billing.verify_webhook(await request.body(), request.headers.get("stripe-signature"))
    kind, obj = event.get("type"), (event.get("data") or {}).get("object") or {}
    if kind == "checkout.session.completed":
        _from_session(db, obj, "webhook")
    elif kind == "invoice.paid":
        company = _by_customer(db, obj.get("customer"))
        if company:
            _activate(db, company, customer=obj.get("customer"), subscription=None,
                      invoice=obj, source="webhook")  # fmt: skip
    elif kind in ("invoice.payment_failed", "customer.subscription.deleted"):
        company = _by_customer(db, obj.get("customer"))
        if company:
            new = "past_due" if kind == "invoice.payment_failed" else "canceled"
            if company.billing_status != new:
                company.billing_status = new
                log_audit(db, None, f"subscription_{new}", actor_id=None,
                          company_id=company.id, entity_type="company",
                          entity_id=company.id)  # fmt: skip
    db.commit()
    return {"received": True}
