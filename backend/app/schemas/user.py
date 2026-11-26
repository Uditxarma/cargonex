from pydantic import BaseModel

from app.schemas.auth import Email, Name, Role, UserOut


class UserCreate(BaseModel):
    email: Email
    full_name: Name
    role: Role = "dispatcher"


class UserUpdate(BaseModel):
    full_name: Name | None = None
    role: Role | None = None
    is_active: bool | None = None


class UserWithPassword(UserOut):
    temporary_password: str  # shown once in the UI, never stored in plain text
