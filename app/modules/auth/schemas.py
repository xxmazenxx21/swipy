from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.modules.users.models import Role
from app.modules.users.schemas import Email, PhoneNumber, UserCreate, UserResponse


class SignupRequest(UserCreate):
    phone: PhoneNumber
    role: Literal[Role.USER, Role.BRAND]  # admins come from scripts/create_admin.py


class LoginRequest(BaseModel):
    email: Email
    password: Annotated[str, Field(min_length=1, max_length=128)]


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserResponse
