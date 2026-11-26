"""Fake data for demos and local development: `python -m app.cli seed-demo`.

Repeatable (fixed random seed). Master records are matched by name/unit number, so running
again with --force adds loads but never duplicates lists. Nothing is ever deleted.
"""

import random
import secrets
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounting import CarrierBill, DriverSettlement, Invoice, SettlementLine
from app.models.lists import (
    Carrier,
    Customer,
    Driver,
    DriverRecurringItem,
    Location,
    Trailer,
    Truck,
)
from app.models.load import DriverPayAdjustment, Load, LoadCharge, LoadEvent, Stop
from app.models.user import User
from app.security import hash_password, log_audit
from app.services import rates
from app.services.numbering import get_settings, next_invoice_number, next_load_number

USERS = [
    ("admin@demo.cargonex", "Avery Admin", "admin"),
    ("dispatch@demo.cargonex", "Dana Dispatch", "dispatcher"),
    ("accounts@demo.cargonex", "Alex Accounts", "accounting"),
]

CUSTOMERS = [
    ("Prairie Harvest Foods", "Omaha", "NE", "Jenna Holt", 30),
    ("Blue Ridge Paper Co.", "Roanoke", "VA", "Carl Webb", 30),
    ("Summit Building Supply", "Denver", "CO", "Maya Ortiz", 45),
    ("Coastal Beverage Group", "Savannah", "GA", "Leon Price", 30),
    ("Ironclad Steel Works", "Gary", "IN", "Pat Novak", 21),
    ("Greenfield Organics", "Fresno", "CA", "Sofia Reyes", 30),
    ("Lakeside Home Goods", "Grand Rapids", "MI", "Ben Carver", 30),
    ("Northstar Auto Parts", "Toledo", "OH", "Kim Tran", 60),
]

LOCATIONS = [
    ("Prairie Harvest DC", "4100 L St", "Omaha", "NE", "68107", "Door 7, check in at guard shack"),
    ("Heartland Cold Storage", "900 Industrial Pkwy", "Kansas City", "MO", "64120", None),
    ("Blue Ridge Mill #2", "15 Mill Rd", "Roanoke", "VA", "24012", "Paper rolls, tarps needed"),
    ("Peachtree Grocers Warehouse", "2200 Fulton Ind Blvd", "Atlanta", "GA", "30336", None),
    ("Summit Supply Yard", "6800 Brighton Blvd", "Denver", "CO", "80216", "Forklift on site"),
    ("Desert Build Center", "3300 W Buckeye Rd", "Phoenix", "AZ", "85009", None),
    ("Coastal Bottling Plant", "1 Harbor Way", "Savannah", "GA", "31401", "Ask for Bob at door 3"),
    ("Gulf Distribution Hub", "8800 Gulf Fwy", "Houston", "TX", "77017", "Appointment only"),
    ("Ironclad Coil Plant", "500 Steel Ave", "Gary", "IN", "46402", "Flatbed, chains required"),
    ("Midwest Fabricators", "1200 W 35th St", "Chicago", "IL", "60609", None),
    ("Greenfield Packing Shed", "7700 E Jensen Ave", "Fresno", "CA", "93725", "Reefer at 34F"),
    ("Pacific Fresh Market DC", "2500 E 8th St", "Los Angeles", "CA", "90021", None),
    ("Lakeside Furniture Plant", "45 Ottawa Ave NW", "Grand Rapids", "MI", "49503", None),
    ("Northstar Parts Depot", "3100 Hill Ave", "Toledo", "OH", "43607", "Live unload, 2 hrs"),
    ("Music City Retail DC", "600 Allied Dr", "Nashville", "TN", "37211", None),
]

# first, last, pay type, rate (cents/mi, bp, cents/hr or cents/load), medical card offset days
DRIVERS = [
    ("Marcus", "Bell", "per_mile", 65, -20),  # expired medical card: demo step 3
    ("Rosa", "Alvarez", "percent", 2800, 400),
    ("Dwayne", "Carter", "per_mile", 60, 300),
    ("Priya", "Nair", "hourly", 2800, 500),
    ("Tom", "Kowalski", "flat", 45_000, 250),
    ("Lena", "Fischer", "percent", 3000, 600),
]

TRUCKS = [  # unit, make, model, year, plate expiry offset days
    ("101", "Freightliner", "Cascadia", 2022, 200),
    ("102", "Kenworth", "T680", 2021, 300),
    ("103", "Peterbilt", "579", 2023, 280),
    ("104", "Volvo", "VNL 860", 2020, 10),  # plate expires in 10 days
    ("105", "International", "LT", 2022, 150),
    ("106", "Mack", "Anthem", 2024, 365),
]

TRAILERS = [
    ("5301", "Dry Van 53'"), ("5302", "Dry Van 53'"), ("5303", "Reefer 53'"),
    ("5304", "Reefer 53'"), ("5305", "Flatbed 48'"), ("5306", "Dry Van 53'"),
]  # fmt: skip

CARRIERS = [  # name, city, state, MC, insurance expiry offset days
    ("Lone Peak Transport", "Salt Lake City", "UT", "781245", 220),
    ("Bayou Freight Lines", "Baton Rouge", "LA", "664512", 180),
    ("Granite State Hauling", "Manchester", "NH", "702334", -15),  # expired insurance
    ("Red River Carriers", "Shreveport", "LA", "655901", 330),
    ("Copper Canyon Logistics", "Tucson", "AZ", "719876", 90),
]

EQUIPMENT = ["Dry Van", "Reefer", "Flatbed"]

# (days ago of pickup, status). Covers every status across the last 8 weeks.
PLAN: list[tuple[int, str]] = (
    [(d, "completed") for d in (54, 51, 48, 45, 42, 39, 36, 33, 30, 27, 24, 21, 18, 15)]
    + [(d, "delivered") for d in (12, 10, 8, 6, 5, 3)]
    + [(2, "in_yard"), (1, "unloading"), (2, "on_route"), (1, "on_route"), (1, "on_route"),
       (0, "on_route"), (0, "loading"), (0, "dispatched"), (-1, "dispatched"),
       (-1, "covered"), (-2, "covered"), (-2, "open"), (-3, "open"), (-3, "open"), (-4, "open"),
       (-3, "pending"), (-4, "pending"), (-5, "pending"), (-1, "refused"), (-4, "deleted")]
)  # fmt: skip

PATHS = {
    "pending": ["pending"],
    "open": ["open"],
    "covered": ["open", "covered"],
    "dispatched": ["open", "dispatched"],
    "loading": ["open", "dispatched", "loading"],
    "on_route": ["open", "dispatched", "loading", "on_route"],
    "in_yard": ["open", "dispatched", "on_route", "in_yard"],
    "unloading": ["open", "dispatched", "on_route", "unloading"],
    "delivered": ["open", "dispatched", "loading", "on_route", "unloading", "delivered"],
    "completed": ["open", "dispatched", "loading", "on_route", "unloading", "delivered",
                  "completed"],
    "refused": ["open", "refused"],
    "deleted": ["pending", "deleted"],
}  # fmt: skip
IN_PROGRESS = {"dispatched", "loading", "on_route", "unloading", "in_yard"}


def _get_or_create(db: Session, table: Any, key: str, /, **fields: Any) -> Any:
    row = db.scalar(select(table).where(getattr(table, key) == fields[key]).limit(1))
    if row is None:
        row = table(**fields)
        db.add(row)
        db.flush()
    return row


def _at(day: date, hour: int) -> datetime:
    return datetime.combine(day, time(hour)).astimezone(UTC)


def seed(db: Session, *, force: bool = False) -> dict[str, str]:
    """Create the demo data. Returns {email: password} for users created this run."""
    rng = random.Random(42)  # noqa: S311 - demo data, not security
    today = date.today()
    now = datetime.now(UTC)

    s = get_settings(db, for_update=True)
    if s.name == "My Trucking Company" or force:
        s.name = "CARGONEX Demo Freight"
        s.address1, s.city, s.state, s.postal_code = "1200 Commerce St", "Dallas", "TX", "75202"
        s.phone, s.email = "(214) 555-0142", "dispatch@demo-freight.example"
        s.mc_number, s.dot_number = "998877", "3456789"
        s.ratecon_note = s.ratecon_note or (
            "Carrier must call for dispatch and send a signed copy within 1 hour. "
            "Payment terms: 30 days from receipt of POD and invoice."
        )
        s.invoice_note = s.invoice_note or "Thank you for your business. Remit within terms."

    passwords: dict[str, str] = {}
    users = {}
    for email, name, role in USERS:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            passwords[email] = secrets.token_urlsafe(12)
            user = User(email=email, full_name=name, role=role, must_change_password=False,
                        password_hash=hash_password(passwords[email]))  # fmt: skip
            db.add(user)
            db.flush()
        users[role] = user
    dispatcher = users["dispatcher"]

    customers = [
        _get_or_create(
            db,
            Customer,
            "name",
            name=n,
            city=c,
            state=st,
            contact_name=who,
            payment_terms_days=terms,
            phone=f"(555) 01{i:02d}-2000",
            email=f"ap@{n.split()[0].lower()}.example",
        )  # fmt: skip
        for i, (n, c, st, who, terms) in enumerate(CUSTOMERS)
    ]
    locations = [
        _get_or_create(
            db,
            Location,
            "name",
            name=n,
            address1=a,
            city=c,
            state=st,
            postal_code=z,
            notes=note,
            hours="07:00-15:00",
            appointment_required=note == "Appointment only",
        )  # fmt: skip
        for n, a, c, st, z, note in LOCATIONS
    ]
    drivers = [
        _get_or_create(
            db,
            Driver,
            "last_name",
            first_name=f,
            last_name=last,
            phone=f"(555) 02{i:02d}-3000",
            default_pay_type=t,
            default_pay_rate=r,
            cdl_number=f"CDL{7000 + i}",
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
            unit_number=u,
            make=mk,
            model=md,
            year=y,
            plate=f"TX{u}D",
            plate_state="TX",
            plate_expiry=today + timedelta(days=plate),
            inspection_expiry=today + timedelta(days=200),
            insurance_expiry=today + timedelta(days=250),
        )  # fmt: skip
        for u, mk, md, y, plate in TRUCKS
    ]
    trailers = [
        _get_or_create(
            db,
            Trailer,
            "unit_number",
            unit_number=u,
            trailer_type=t,
            plate=f"TR{u}",
            plate_expiry=today + timedelta(days=300),
            inspection_expiry=today + timedelta(days=180),
        )  # fmt: skip
        for u, t in TRAILERS
    ]
    carriers = [
        _get_or_create(
            db,
            Carrier,
            "name",
            name=n,
            city=c,
            state=st,
            mc_number=mc,
            dot_number=str(int(mc) * 3),
            phone=f"(555) 03{i:02d}-4000",
            email=f"dispatch@{n.split()[0].lower()}.example",
            insurance_provider="Acme Mutual",
            insurance_expiry=today + timedelta(days=ins),
        )  # fmt: skip
        for i, (n, c, st, mc, ins) in enumerate(CARRIERS)
    ]
    rosa, dwayne = drivers[1], drivers[2]
    for driver, kind, desc, amount in ((rosa, "deduction", "ELD subscription", 3_500),
                                       (dwayne, "addition", "Safety bonus", 5_000)):  # fmt: skip
        _get_or_create(db, DriverRecurringItem, "description", driver_id=driver.id, kind=kind,
                       description=desc, amount_cents=amount)  # fmt: skip

    good_drivers = drivers[1:]  # Marcus (expired medical card) is left for the demo warning
    good_carriers = [c for i, c in enumerate(carriers) if i != 2]
    active_slot = 0
    loads: list[Load] = []
    for n, (days_ago, status) in enumerate(sorted(PLAN, key=lambda p: -p[0])):
        pickup_day = today - timedelta(days=days_ago)
        delivery_day = pickup_day + timedelta(days=rng.randint(1, 3))
        if status in ("delivered", "completed"):
            delivery_day = min(delivery_day, today)
        customer = rng.choice(customers)
        origin, dest = rng.sample(locations, 2)
        miles = rng.randint(250, 1400)
        per_mile = rng.random() < 0.4
        load = Load(
            status=status, version=1, customer_id=customer.id, dispatcher_id=dispatcher.id,
            customer_ref=f"PO-{rng.randint(10000, 99999)}", equipment_type=rng.choice(EQUIPMENT),
            cust_rate_type="per_mile" if per_mile else "flat",
            cust_rate_cents=rng.randint(250, 330) if per_mile
            else rng.randint(12, 45) * 10_000,
            cust_pd_cents=rng.choice([0, 0, 7_500, 15_000]),
            cust_fsc_type="percent", cust_fsc_value=rng.choice([1500, 1800, 2200]),
            loaded_miles=miles, empty_miles=rng.randint(0, 120),
            dispatch_notes="Call dispatch on arrival and departure.",
            internal_notes=None, assignment_type="none",
        )  # fmt: skip
        load.stops = [
            Stop(sequence=1, stop_type="pickup", location_id=origin.id, date=pickup_day,
                 time_from=time(8), time_to=time(12), commodity="General freight",
                 pieces=rng.randint(10, 26), weight_lbs=rng.randint(18, 42) * 1000,
                 reference_numbers=f"PU{rng.randint(1000, 9999)}"),
            Stop(sequence=2, stop_type="delivery", location_id=dest.id, date=delivery_day,
                 time_from=time(7), time_to=time(15),
                 reference_numbers=f"DEL{rng.randint(1000, 9999)}"),
        ]  # fmt: skip
        if rng.random() < 0.25:
            load.charges = [LoadCharge(side="customer", description="Lumper", amount_cents=15_000)]

        # Assignment: in-progress loads each get their own driver/truck or carrier.
        assigned = status not in ("pending", "open", "refused", "deleted")
        if assigned:
            if status in IN_PROGRESS:
                busy = len(good_drivers) - 1  # Lena Fischer stays free for the demo
                use_driver = active_slot < busy
                slot = active_slot if use_driver else active_slot - busy
                active_slot += 1
            else:
                use_driver = n % 3 != 2
                slot = n
            if use_driver:
                load.assignment_type = "driver"
                load.driver_id = good_drivers[slot % len(good_drivers)].id
                load.truck_id = trucks[slot % (len(trucks) - 1)].id  # truck 106 stays free
                load.trailer_id = trailers[slot % len(trailers)].id
                hours = Decimal(miles + load.empty_miles) / 45  # ~45 mph door to door
                load.driver_hours = hours.quantize(Decimal("0.01"))
            else:
                carrier_side = rates.side_total(
                    load.cust_rate_type, load.cust_rate_cents, miles, 0, "flat", 0
                ).line_haul
                load.assignment_type = "carrier"
                load.carrier_id = good_carriers[slot % len(good_carriers)].id
                load.carr_rate_cents = round(carrier_side * rng.uniform(0.78, 0.88) / 100) * 100
                load.carr_fsc_type, load.carr_fsc_value = "percent", load.cust_fsc_value
        if status in ("refused", "deleted"):
            load.previous_status = PATHS[status][0]
        if status in ("delivered", "completed"):
            load.delivered_at = min(_at(delivery_day, 15), now - timedelta(hours=1))
        if status == "completed":
            load.completed_at = _at(delivery_day + timedelta(days=1), 10)
        db.add(load)
        db.flush()
        db.refresh(load)  # load the driver/customer relationships the money maths reads
        if PATHS[status][0] != "pending":
            load.load_number = next_load_number(db)

        # History: one status_change per step, spaced from two days before pickup.
        step_time = _at(pickup_day - timedelta(days=2), 9)
        prev = None
        for step in PATHS[status]:
            when = {"delivered": load.delivered_at, "completed": load.completed_at}.get(step)
            when = min(when or step_time, now - timedelta(minutes=5))
            db.add(LoadEvent(load_id=load.id, event_type="status_change", from_status=prev,
                             to_status=step, user_id=dispatcher.id, created_at=when,
                             note="Load created" if prev is None else None))  # fmt: skip
            prev = step
            step_time = max(step_time + timedelta(hours=10), _at(pickup_day, 8))
        if status in (IN_PROGRESS - {"dispatched", "loading"}) | {"delivered", "completed"}:
            # The first on_route load is left 6 hours stale for "Needs attention".
            hours_ago = 6 if status == "on_route" and days_ago == 2 else 1
            db.add(LoadEvent(load_id=load.id, event_type="check_call", city=origin.city,
                             state=origin.state, note="Rolling, no issues",
                             user_id=dispatcher.id,
                             created_at=min(now - timedelta(hours=hours_ago),
                                            load.delivered_at or now)))  # fmt: skip
        loads.append(load)

    # Invoices: the 10 oldest completed loads, the 6 oldest of those paid.
    completed = [x for x in loads if x.status == "completed"]
    for i, load in enumerate(completed[:10]):
        assert load.delivered_at is not None
        invoice_day = load.delivered_at.date() + timedelta(days=1)
        paid = i < 6
        invoice = Invoice(
            invoice_number=next_invoice_number(db), customer_id=load.customer_id,
            invoice_date=invoice_day,
            due_date=invoice_day + timedelta(days=load.customer.payment_terms_days),
            status="paid" if paid else "open", total_cents=rates.customer_side(load).total,
            paid_at=_at(invoice_day + timedelta(days=20), 11) if paid else None,
        )  # fmt: skip
        db.add(invoice)
        db.flush()
        load.invoice_id = invoice.id

    # One driver settlement: Rosa's completed loads, with a $250 fuel advance deduction.
    rosa_loads = [x for x in completed if x.driver_id == rosa.id]
    if rosa_loads:
        db.add(DriverPayAdjustment(load_id=rosa_loads[0].id, kind="deduction",
                                   description="Fuel advance", amount_cents=25_000))  # fmt: skip
        db.flush()
        db.refresh(rosa_loads[0])
        lines = [
            SettlementLine(load_id=x.id, kind="standard", amount_cents=rates.driver_pay(x),
                           description=f"Load #{x.load_number}")
            for x in rosa_loads
        ]  # fmt: skip
        lines += [SettlementLine(load_id=a.load_id, kind=a.kind, description=a.description,
                                 amount_cents=-a.amount_cents if a.kind == "deduction"
                                 else a.amount_cents)
                  for x in rosa_loads for a in x.pay_adjustments]  # fmt: skip
        lines.append(SettlementLine(kind="recurring_deduction", description="ELD subscription",
                                    amount_cents=-3_500))  # fmt: skip
        settlement = DriverSettlement(
            driver_id=rosa.id, status="generated",
            period_start=min(x.delivered_at for x in rosa_loads if x.delivered_at).date(),
            period_end=max(x.delivered_at for x in rosa_loads if x.delivered_at).date(),
            total_cents=sum(line.amount_cents for line in lines), lines=lines,
        )  # fmt: skip
        db.add(settlement)
        db.flush()
        for x in rosa_loads:
            x.driver_settlement_id = settlement.id

    # Two carrier bills received; the second differs from the agreed cost by $75.
    carrier_done = [x for x in loads if x.carrier_id and x.status in ("delivered", "completed")]
    for i, load in enumerate(carrier_done[-2:]):
        assert load.carrier_id is not None and load.delivered_at is not None
        db.add(CarrierBill(
            load_id=load.id, carrier_id=load.carrier_id,
            carrier_invoice_number=f"CB-{4400 + i}",
            received_date=min(load.delivered_at.date() + timedelta(days=2), today),
            amount_cents=rates.carrier_side(load).total + (7_500 if i else 0),
        ))  # fmt: skip

    log_audit(db, None, "demo_seeded", actor_id=None, entity_type="system",
              details={"loads": len(loads)})  # fmt: skip
    db.commit()
    return passwords
