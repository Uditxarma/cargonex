import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

Role = Literal["super_admin", "admin", "dispatcher", "accounts"]
CompanyRole = Literal["admin", "dispatcher", "accounts"]
# A company has exactly one admin (created with the company); everyone else is staff.
StaffRole = Literal["dispatcher", "accounts"]
# ponytail: shape check only; add email-validator once mail goes to these addresses.
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    ),
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class CompanyBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    plan: str
    is_active: bool
    subscription_ends_on: date | None
    billing_status: str
    access: str  # ok | unpaid (admin may only use Billing) | suspended


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    company: CompanyBrief | None  # None for the super admin
    is_active: bool
    must_change_password: bool
    last_login_at: datetime | None
    created_at: datetime


class LoginIn(BaseModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=255)]
    password: Annotated[str, StringConstraints(max_length=1024)]


class ChangePasswordIn(BaseModel):
    current_password: Annotated[str, StringConstraints(max_length=1024)]
    new_password: Annotated[str, StringConstraints(max_length=1024)]
