from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, EmailStr, Field

Role = Literal["admin", "reviewer", "operator"]

class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # allows ORM objects as responses
    id: UUID; email: EmailStr; full_name: str; role: Role
    is_active: bool; created_at: datetime | None = None; last_login_at: datetime | None = None

class LoginIn(BaseModel):
    email: EmailStr; password: str = Field(min_length=1)

class TokenOut(BaseModel):
    access_token: str; token_type: str = "bearer"; user: UserOut

class UserCreateIn(BaseModel):
    email: EmailStr; full_name: str = Field(min_length=1, max_length=255)
    role: Role; password: str = Field(min_length=10, max_length=128)

class UserUpdateIn(BaseModel):
    role: Role | None = None; is_active: bool | None = None
    password: str | None = Field(default=None, min_length=10, max_length=128)
