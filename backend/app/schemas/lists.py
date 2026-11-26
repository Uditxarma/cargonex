"""Input and output shapes for the six master lists. One In model per list, used by POST, PATCH
(merged over the stored row) and CSV import, so the three can never disagree."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints


def _blank_to_none(v: object) -> object:
    return None if isinstance(v, str) and not v.strip() else v


Req = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Opt = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None,
    BeforeValidator(_blank_to_none),
]
Text = Annotated[str | None, BeforeValidator(_blank_to_none)]
OptDate = Annotated[date | None, BeforeValidator(_blank_to_none)]
OptInt = Annotated[Annotated[int, Field(ge=0)] | None, BeforeValidator(_blank_to_none)]
Money = Annotated[int, Field(ge=0, le=2_000_000_000)]
PayType = Literal["per_mile", "percent", "hourly", "flat"]


class _In(BaseModel):
    model_config = ConfigDict(extra="ignore")
    is_active: bool = True


class _Address(BaseModel):
    address1: Opt = None
    address2: Opt = None
    city: Opt = None
    state: Opt = None
    postal_code: Opt = None
    country: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True)] = "US"


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class CustomerIn(_In, _Address):
    name: Req
    contact_name: Opt = None
    phone: Opt = None
    email: Opt = None
    payment_terms_days: Annotated[int, Field(ge=0, le=365)] = 30
    credit_limit_cents: Annotated[Money | None, BeforeValidator(_blank_to_none)] = None
    notes: Text = None


class LocationIn(_In, _Address):
    name: Req
    contact_name: Opt = None
    phone: Opt = None
    hours: Opt = None
    appointment_required: bool = False
    notes: Text = None


class DriverIn(_In):
    first_name: Req
    last_name: Req
    phone: Opt = None
    email: Opt = None
    default_pay_type: PayType = "per_mile"
    default_pay_rate: Money = 0
    cdl_number: Opt = None
    cdl_expiry: OptDate = None
    medical_card_expiry: OptDate = None
    drug_test_date: OptDate = None


class TruckIn(_In):
    unit_number: Req
    make: Opt = None
    model: Opt = None
    year: Annotated[
        Annotated[int, Field(ge=1950, le=2100)] | None, BeforeValidator(_blank_to_none)
    ] = None
    vin: Opt = None
    plate: Opt = None
    plate_state: Opt = None
    plate_expiry: OptDate = None
    inspection_expiry: OptDate = None
    insurance_expiry: OptDate = None


class TrailerIn(_In):
    unit_number: Req
    trailer_type: Opt = None
    plate: Opt = None
    plate_expiry: OptDate = None
    inspection_expiry: OptDate = None


class CarrierIn(_In, _Address):
    name: Req
    contact_name: Opt = None
    phone: Opt = None
    email: Opt = None
    mc_number: Opt = None
    dot_number: Opt = None
    tax_id: Opt = None
    payment_terms_days: Annotated[int, Field(ge=0, le=365)] = 30
    insurance_provider: Opt = None
    insurance_expiry: OptDate = None


class CustomerOut(CustomerIn, _Out):
    pass


class LocationOut(LocationIn, _Out):
    pass


class DriverOut(DriverIn, _Out):
    name: str


class TruckOut(TruckIn, _Out):
    pass


class TrailerOut(TrailerIn, _Out):
    pass


class CarrierOut(CarrierIn, _Out):
    pass


class RecurringItemIn(BaseModel):
    kind: Literal["addition", "deduction"]
    description: Req
    amount_cents: Annotated[int, Field(gt=0, le=2_000_000_000)]
    is_active: bool = True


class RecurringItemOut(RecurringItemIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    driver_id: uuid.UUID


class ImportResult(BaseModel):
    imported: int
    rejected: int
    errors: list[dict[str, object]]  # {"row": 3, "message": "..."}
