from pydantic import BaseModel

from app.schemas.auth import CompanyRole, Email, Name, UserOut


class UserCreate(BaseModel):
    email: Email
    full_name: Name
    role: CompanyRole = "dispatcher"


class UserUpdate(BaseModel):
    full_name: Name | None = None
    role: CompanyRole | None = None
    is_active: bool | None = None


class UserWithPassword(UserOut):
    temporary_password: str  # shown once in the UI, never stored in plain text
