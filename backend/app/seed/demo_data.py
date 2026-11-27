"""Fake data for demos and local development: `python -m app.cli seed-demo`.

Creates one client company with an admin, two dispatchers and an accounts user, its master
lists, and loads in every stage: on the board, delivered, waiting for Accounts, invoiced
(sent and not sent) and paid. Repeatable (fixed random seed). Master records are matched by
name, so running again with --force adds loads but never duplicates lists.
"""

import random
import secrets
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounting import Invoice
from app.models.company import Company
from app.models.lists import Carrier, Customer, Driver, Location, Trailer, Truck
from app.models.load import Load, LoadEvent, Stop
from app.models.user import User
from app.security import hash_password, log_audit
from app.services import rates
from app.services.numbering import next_invoice_number, next_load_number

DEMO_COMPANY = "Gulf Star Logistics (Demo)"

USERS = [  # email, name, role
    ("admin@demo.cargonex", "Aisha Admin", "admin"),
    ("dispatch1@demo.cargonex", "Omar Dispatch", "dispatcher"),
    ("dispatch2@demo.cargonex", "Priya Dispatch", "dispatcher"),
    ("accounts@demo.cargonex", "Khalid Accounts", "accounts"),
]

CUSTOMERS = [  # name, city, contact, terms days, dispatcher index (0 or 1)
    ("Emirates Fresh Foods", "Dubai", "Sara Haddad", 30, 0),
    ("Al Noor Building Materials", "Sharjah", "Faisal Karim", 45, 0),
    ("Desert Rose Retail", "Abu Dhabi", "Mina Joseph", 30, 1),
    ("Gulf Coast Beverages", "Ras Al Khaimah", "Hassan Ali", 30, 1),
    ("Falcon Steel Trading", "Ajman", "Ravi Menon", 60, 0),
]

LOCATIONS = [  # name, address, city, emirate code, note
    ("Jebel Ali Port Gate 5", "Jebel Ali Free Zone", "Dubai", "DU", "Bring port pass"),
    ("Al Quoz Cold Store", "Street 18, Al Quoz 3", "Dubai", "DU", None),
    ("Mussafah Warehouse 12", "M-40, Mussafah Industrial", "Abu Dhabi", "AZ", None),
    ("KIZAD Logistics Park", "Khalifa Industrial Zone", "Abu Dhabi", "AZ", "Appointment only"),
    ("Sharjah Industrial Area 6", "Industrial Area 6", "Sharjah", "SH", "Forklift on site"),
    ("Hamriyah Free Zone DC", "Hamriyah Free Zone", "Sharjah", "SH", None),
    ("Al Ghail Industrial", "Al Ghail", "Ras Al Khaimah", "RK", None),
    ("Al Ain Distribution", "Industrial Area, Sanaiya", "Al Ain", "AZ", "Live unload"),
]

DRIVERS = [  # first, last, pay type, rate, medical card offset days
    ("Imran", "Khan", "flat", 25_000, -20),  # expired medical card: shows a warning
    ("Joseph", "Mathew", "percent", 2500, 400),
    ("Bilal", "Ahmed", "flat", 30_000, 300),
    ("Suresh", "Nair", "hourly", 4_000, 500),
]

TRUCKS = [("DXB-101", "Volvo", "FH16"), ("DXB-102", "Mercedes-Benz", "Actros"),
          ("DXB-103", "MAN", "TGX"), ("DXB-104", "Scania", "R500")]  # fmt: skip
TRAILERS = [("TR-301", "Flatbed 40'"), ("TR-302", "Reefer 40'"), ("TR-303", "Curtainsider")]
CARRIERS = [("Sahara Haulage LLC", "Dubai", 220), ("Oasis Transport", "Sharjah", 180),
            ("Liwa Movers", "Abu Dhabi", -15)]  # expired insurance  # fmt: skip

EQUIPMENT = ["Flatbed", "Reefer", "Curtainsider", "Box"]

# (days ago of pickup, status, dispatcher index)
PLAN: list[tuple[int, str, int]] = (
    [(d, "paid", d % 2) for d in (40, 36, 32)]
    + [(d, "sent", d % 2) for d in (28, 25, 22)]
    + [(d, "not_sent", d % 2) for d in (19, 17)]
    + [(d, "to_invoice", d % 2) for d in (14, 12, 10, 9)]
    + [(d, "delivered", d % 2) for d in (7, 5, 3)]
    + [(2, "on_route", 0), (1, "on_route", 1), (1, "unloading", 0), (0, "loading", 1),
       (0, "dispatched", 0), (-1, "covered", 1), (-2, "open", 0), (-3, "open", 1),
       (-3, "pending", 0), (-1, "refused", 1)]
)  # fmt: skip

PATHS = {
    "pending": ["pending"],
    "open": ["open"],
    "covered": ["open", "covered"],
    "dispatched": ["open", "dispatched"],
    "loading": ["open", "dispatched", "loading"],
    "on_route": ["open", "dispatched", "loading", "on_route"],
    "unloading": ["open", "dispatched", "on_route", "unloading"],
    "delivered": ["open", "dispatched", "on_route", "delivered"],
    "to_invoice": ["open", "dispatched", "on_route", "delivered", "to_invoice"],
    "refused": ["open", "refused"],
}
ACCOUNTS_STAGES = {"to_invoice", "not_sent", "sent", "paid"}


def _get_or_create(db: Session, table: Any, key: str, /, **fields: Any) -> Any:
    row = db.scalar(
        select(table)
        .where(table.company_id == fields["company_id"], getattr(table, key) == fields[key])
        .limit(1)
    )
    if row is None:
        row = table(**fields)
        db.add(row)
        db.flush()
    return row


def _at(day: date, hour: int) -> datetime:
    return datetime.combine(day, time(hour), UTC)


def seed(db: Session) -> dict[str, str]:  # noqa: C901 - one linear script
    """Create the demo company. Returns {email: password} for users created this run."""
    rng = random.Random(42)  # noqa: S311 - demo data, not security
    today = date.today()
    now = datetime.now(UTC)

    company = db.scalar(select(Company).where(Company.name == DEMO_COMPANY))
    if company is None:
        company = Company(
            name=DEMO_COMPANY, plan="standard", max_users=10,
            subscription_ends_on=today + timedelta(days=365),
            address1="Office 1204, Business Bay Tower", city="Dubai", state="DU", country="AE",
            phone="+971 4 555 0142", email="ops@gulfstar.example",
            ratecon_note="Carrier must confirm within 1 hour. Payment 30 days from POD.",
            invoice_note="Thank you for your business. Please pay within terms.",
        )  # fmt: skip
        db.add(company)
        db.flush()
    cid = company.id

    passwords: dict[str, str] = {}
    users: list[User] = []
    for email, name, role in USERS:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            passwords[email] = secrets.token_urlsafe(12)
            user = User(company_id=cid, email=email, full_name=name, role=role,
                        must_change_password=False,
                        password_hash=hash_password(passwords[email]))  # fmt: skip
            db.add(user)
            db.flush()
        users.append(user)
    admin, dispatchers, accounts = users[0], users[1:3], users[3]

    customers = [
        _get_or_create(
            db,
            Customer,
            "name",
            company_id=cid,
            name=n,
            city=c,
            country="AE",
            contact_name=who,
            payment_terms_days=terms,
            dispatcher_id=dispatchers[d].id,
            phone=f"+971 50 555 01{i:02d}",
            email=f"accounts@{n.split()[0].lower()}.example",
        )  # fmt: skip
        for i, (n, c, who, terms, d) in enumerate(CUSTOMERS)
    ]
    locations = [
        _get_or_create(
            db,
            Location,
            "name",
            company_id=cid,
            name=n,
            address1=a,
            city=c,
            state=st,
            country="AE",
            notes=note,
            hours="08:00-17:00",
            appointment_required=note == "Appointment only",
        )  # fmt: skip
        for n, a, c, st, note in LOCATIONS
    ]
    drivers = [
        _get_or_create(
            db,
            Driver,
            "last_name",
            company_id=cid,
            first_name=f,
            last_name=last,
            phone=f"+971 55 555 02{i:02d}",
            default_pay_type=t,
            default_pay_rate=r,
            cdl_number=f"DL{7000 + i}",
            cdl_expiry=today + timedelta(days=700),
            medical_card_expiry=today + timedelta(days=med),
        )  # fmt: skip
        for i, (f, last, t, r, med) in enumerate(DRIVERS)
    ]
    trucks = [
        _get_or_create(
            db,
            Truck,
            "unit_number",
            company_id=cid,
            unit_number=u,
            make=mk,
            model=md,
            year=2022,
            plate=f"D {50000 + i}",
            plate_state="DU",
            plate_expiry=today + timedelta(days=200 if i else 10),
            inspection_expiry=today + timedelta(days=200),
            insurance_expiry=today + timedelta(days=250),
        )  # fmt: skip
        for i, (u, mk, md) in enumerate(TRUCKS)
    ]
    trailers = [
        _get_or_create(
            db,
            Trailer,
            "unit_number",
            company_id=cid,
            unit_number=u,
            trailer_type=t,
            plate_expiry=today + timedelta(days=300),
        )  # fmt: skip
        for u, t in TRAILERS
    ]
    carriers = [
        _get_or_create(
            db,
            Carrier,
            "name",
            company_id=cid,
            name=n,
            city=c,
            country="AE",
            phone=f"+971 4 555 03{i:02d}",
            insurance_provider="Gulf Insurance",
            insurance_expiry=today + timedelta(days=ins),
        )  # fmt: skip
        for i, (n, c, ins) in enumerate(CARRIERS)
    ]

    good_drivers, good_carriers = drivers[1:], carriers[:2]
    loads_by_stage: dict[str, list[Load]] = {}
    for n, (days_ago, stage, d) in enumerate(sorted(PLAN, key=lambda p: -p[0])):
        dispatcher = dispatchers[d]
        status = "to_invoice" if stage in ACCOUNTS_STAGES else stage
        pickup_day = today - timedelta(days=days_ago)
        delivery_day = min(pickup_day + timedelta(days=rng.randint(0, 1)), today)
        customer = rng.choice([c for c in customers if c.dispatcher_id == dispatcher.id])
        origin, dest = rng.sample(locations, 2)
        load = Load(
            company_id=cid, status=status, version=1, customer_id=customer.id,
            dispatcher_id=dispatcher.id, customer_ref=f"PO-{rng.randint(10000, 99999)}",
            equipment_type=rng.choice(EQUIPMENT), cust_rate_type="flat",
            cust_rate_cents=rng.randint(12, 45) * 10_000,
            cust_fsc_type="percent", cust_fsc_value=rng.choice([0, 500, 1000]),
            loaded_miles=rng.randint(20, 160), dispatch_notes="Call dispatch on arrival.",
            assignment_type="none",
        )  # fmt: skip
        load.stops = [
            Stop(sequence=1, stop_type="pickup", location_id=origin.id, date=pickup_day,
                 time_from=time(8), time_to=time(12), commodity="General cargo",
                 pieces=rng.randint(5, 26), weight_lbs=rng.randint(8, 40) * 1000),
            Stop(sequence=2, stop_type="delivery", location_id=dest.id, date=delivery_day,
                 time_from=time(9), time_to=time(17)),
        ]  # fmt: skip
        if status not in ("pending", "open", "refused"):
            if n % 3 != 2:
                load.assignment_type = "driver"
                load.driver_id = good_drivers[n % len(good_drivers)].id
                load.truck_id = trucks[1 + n % (len(trucks) - 1)].id
                load.trailer_id = trailers[n % len(trailers)].id
            else:
                load.assignment_type = "carrier"
                load.carrier_id = good_carriers[n % len(good_carriers)].id
                load.carr_rate_cents = round(load.cust_rate_cents * 0.82 / 100) * 100
        if status == "refused":
            load.previous_status = "open"
        if status in ("delivered", "to_invoice"):
            load.delivered_at = min(_at(delivery_day, 15), now - timedelta(hours=2))
        if status == "to_invoice":
            load.sent_to_accounts_at = min(_at(delivery_day + timedelta(days=1), 10), now)
        db.add(load)
        db.flush()
        db.refresh(load)  # load the relationships the money maths reads
        if status != "pending":
            load.load_number = next_load_number(db, cid)

        step_time = _at(pickup_day - timedelta(days=2), 9)
        prev = None
        for step in PATHS[status]:
            when = min(step_time, now - timedelta(minutes=5))
            db.add(LoadEvent(load_id=load.id, event_type="status_change", from_status=prev,
                             to_status=step, user_id=dispatcher.id, created_at=when,
                             note="Load created" if prev is None else None))  # fmt: skip
            prev = step
            step_time = max(step_time + timedelta(hours=10), _at(pickup_day, 8))
        if status in ("on_route", "unloading"):
            hours_ago = 6 if days_ago == 2 else 1  # one stale load for "Needs attention"
            db.add(LoadEvent(load_id=load.id, event_type="check_call", city=origin.city,
                             note="Moving, no issues", user_id=dispatcher.id,
                             created_at=now - timedelta(hours=hours_ago)))  # fmt: skip
        loads_by_stage.setdefault(stage, []).append(load)

    # Accounts work: invoice the not_sent / sent / paid loads, one invoice each.
    for stage in ("paid", "sent", "not_sent"):
        for load in loads_by_stage.get(stage, []):
            assert load.delivered_at is not None
            invoice_date = load.delivered_at.date() + timedelta(days=1)
            inv = Invoice(
                company_id=cid, invoice_number=next_invoice_number(db, cid),
                customer_id=load.customer_id, invoice_date=invoice_date,
                due_date=invoice_date + timedelta(days=load.customer.payment_terms_days),
                status="paid" if stage == "paid" else "open",
                total_cents=rates.customer_side(load).total, note=company.invoice_note,
                sent_at=_at(invoice_date, 11) if stage != "not_sent" else None,
                paid_at=_at(invoice_date + timedelta(days=10), 12) if stage == "paid" else None,
            )  # fmt: skip
            db.add(inv)
            db.flush()
            load.invoice_id, load.status = inv.id, "invoiced"
            db.add(LoadEvent(load_id=load.id, event_type="status_change",
                             from_status="to_invoice", to_status="invoiced",
                             user_id=accounts.id, created_at=_at(invoice_date, 10),
                             note=f"Invoice #{inv.invoice_number} created"))  # fmt: skip

    log_audit(db, None, "demo_seeded", actor_id=admin.id, company_id=cid, entity_type="company",
              entity_id=cid, details={"loads": sum(map(len, loads_by_stage.values()))})  # fmt: skip
    db.commit()
    return passwords
