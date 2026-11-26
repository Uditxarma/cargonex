import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.schemas.lists import Opt, OptDate, OptInt, Text, _blank_to_none

Money = Annotated[int, Field(ge=0, le=2_000_000_000)]
RateType = Literal["flat", "per_mile"]
FscType = Literal["flat", "percent"]
PayType = Literal["per_mile", "percent", "hourly", "flat"]
OptTime = Annotated[time | None, BeforeValidator(_blank_to_none)]
OptId = Annotated[uuid.UUID | None, BeforeValidator(_blank_to_none)]


class StopIn(BaseModel):
    stop_type: Literal["pickup", "delivery"]
    location_id: uuid.UUID
    date: OptDate = None
    time_from: OptTime = None
    time_to: OptTime = None
    reference_numbers: Opt = None
    commodity: Opt = None
    pieces: OptInt = None
    weight_lbs: OptInt = None
    notes: Text = None


class ChargeIn(BaseModel):
    side: Literal["customer", "carrier"]
    description: Annotated[str, Field(min_length=1, max_length=255)]
    amount_cents: Money


class LoadIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    customer_id: uuid.UUID
    dispatcher_id: OptId = None
    customer_ref: Opt = None
    equipment_type: Opt = None
    freight_terms: Literal["prepaid", "collect", "third_party"] = "prepaid"

    cust_rate_type: RateType = "flat"
    cust_rate_cents: Money = 0
    cust_pd_cents: Money = 0
    cust_fsc_type: FscType = "flat"
    cust_fsc_value: Money = 0

    assignment_type: Literal["none", "driver", "carrier"] = "none"
    driver_id: OptId = None
    truck_id: OptId = None
    trailer_id: OptId = None
    driver_pay_type: Annotated[PayType | None, BeforeValidator(_blank_to_none)] = None
    driver_pay_rate: Annotated[Money | None, BeforeValidator(_blank_to_none)] = None
    driver_miles: OptInt = None
    driver_hours: Annotated[
        Annotated[Decimal, Field(ge=0, le=10000, decimal_places=2)] | None,
        BeforeValidator(_blank_to_none),
    ] = None

    carrier_id: OptId = None
    carr_rate_type: RateType = "flat"
    carr_rate_cents: Money = 0
    carr_pd_cents: Money = 0
    carr_fsc_type: FscType = "flat"
    carr_fsc_value: Money = 0

    loaded_miles: Annotated[int, Field(ge=0, le=100_000)] = 0
    empty_miles: Annotated[int, Field(ge=0, le=100_000)] = 0

    dispatch_notes: Text = None
    customer_notes: Text = None
    internal_notes: Text = None

    stops: list[StopIn] = []
    charges: list[ChargeIn] = []


class LoadUpdate(LoadIn):
    version: int


class StatusIn(BaseModel):
    to: str
    version: int


class EventIn(BaseModel):
    event_type: Literal["check_call", "note"] = "check_call"
    city: Opt = None
    state: Opt = None
    is_late: bool = False
    note: Text = None


class AdjustmentIn(BaseModel):
    kind: Literal["addition", "deduction", "reimbursement"]
    description: Annotated[str, Field(min_length=1, max_length=255)]
    amount_cents: Annotated[int, Field(gt=0, le=2_000_000_000)]


# ---- Output -------------------------------------------------------------------------------


class Ref(BaseModel):
    id: uuid.UUID
    name: str
    phone: str | None = None


class StopOut(StopIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    sequence: int
    location_name: str
    address: str | None
    city: str | None
    state: str | None
    location_notes: str | None


class ChargeOut(ChargeIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


class AdjustmentOut(AdjustmentIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    created_at: datetime
    event_type: str
    from_status: str | None
    to_status: str | None
    city: str | None
    state: str | None
    is_late: bool
    note: str | None
    user_name: str | None = None


class Place(BaseModel):
    city: str | None
    state: str | None


class LoadRow(BaseModel):
    """One line on the board or in search."""

    id: uuid.UUID
    load_number: int | None
    status: str
    version: int
    customer: Ref
    customer_ref: str | None
    equipment_type: str | None
    origin: Place | None
    destination: Place | None
    pickup_date: date | None
    delivery_date: date | None
    assignment_type: str
    driver: Ref | None
    carrier: Ref | None
    truck_unit: str | None
    trailer_unit: str | None
    customer_total_cents: int
    margin_cents: int
    invoice_status: str | None
    invoice_number: int | None
    recent_check_calls: list[EventOut]
    allowed_moves: list[str]
    created_at: datetime


class LoadOut(LoadIn):
    id: uuid.UUID
    load_number: int | None
    status: str
    previous_status: str | None
    version: int
    created_at: datetime
    updated_at: datetime
    customer: Ref
    dispatcher: Ref | None
    driver: Ref | None
    truck: Ref | None
    trailer: Ref | None
    carrier: Ref | None
    stops: list[StopOut]  # type: ignore[assignment]
    charges: list[ChargeOut]  # type: ignore[assignment]
    pay_adjustments: list[AdjustmentOut]
    money: dict[str, Any]
    allowed_moves: list[str]
    invoice_id: uuid.UUID | None
    invoice_number: int | None
    invoice_status: str | None
    driver_settlement_id: uuid.UUID | None
    delivered_at: datetime | None
    completed_at: datetime | None
    locked_reason: str | None


class LoadPage(BaseModel):
    items: list[LoadRow]
    total: int


class Warning(BaseModel):
    level: Literal["warning", "block"]
    message: str
