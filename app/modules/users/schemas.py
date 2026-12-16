import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)

from app.common.schemas import NoControlChars
from app.modules.users.models import Role

# [0-9] rather than \d, which would also match Arabic-Indic digits.
EGYPT_MOBILE = re.compile(r"(?:\+20|0)(1[0125][0-9]{8})")


def _normalize_phone(value: str) -> str:
    match = EGYPT_MOBILE.fullmatch(value.strip())
    if match is None:
        raise ValueError("Must be an Egyptian mobile number, e.g. 01012345678 or +201012345678")
    return f"+20{match.group(1)}"


def _check_password(value: str) -> str:
    if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        raise ValueError("Password must contain at least one letter and one digit")
    return value


def _round_coordinate(value: Decimal) -> Decimal:
    return round(value, 6)  # GPS readings have more digits than Numeric(9, 6) keeps


Email = Annotated[EmailStr, AfterValidator(str.lower)]
PhoneNumber = Annotated[str, AfterValidator(_normalize_phone)]
Password = Annotated[str, Field(min_length=8, max_length=128), AfterValidator(_check_password)]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120), NoControlChars
]
Address = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500), NoControlChars
]
Latitude = Annotated[Decimal, Field(ge=-90, le=90), AfterValidator(_round_coordinate)]
Longitude = Annotated[Decimal, Field(ge=-180, le=180), AfterValidator(_round_coordinate)]


class UserCreate(BaseModel):
    email: Email
    password: Password
    name: Name
    phone: PhoneNumber | None = None
    avatar_url: HttpUrl | None = None
    address: Address | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None

    @model_validator(mode="after")
    def check_coordinates(self) -> Self:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        return self


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str
    phone: str | None
    avatar_url: str | None
    address: str | None
    latitude: float | None
    longitude: float | None
    role: Role
    is_active: bool
    created_at: datetime
    updated_at: datetime
