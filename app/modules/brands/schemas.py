import uuid
from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, HttpUrl, StringConstraints, model_validator

from app.common.schemas import NoControlChars
from app.modules.brands.models import ShippingMethod
from app.modules.users.schemas import Address, Latitude, Longitude

BrandName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120), NoControlChars
]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000), NoControlChars]


class _OptionalBrandFields(BaseModel):
    logo_url: HttpUrl | None = None
    description: LongText | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    return_policy: LongText | None = None

    @model_validator(mode="after")
    def check_coordinates(self) -> Self:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        return self


class BrandCreate(_OptionalBrandFields):
    name: BrandName
    address: Address
    shipping_method: ShippingMethod = ShippingMethod.PLATFORM


class BrandUpdate(_OptionalBrandFields):
    """Only the fields that are sent change. `null` clears an optional field."""

    name: BrandName | None = None
    address: Address | None = None
    shipping_method: ShippingMethod | None = None

    @model_validator(mode="after")
    def check_sent_fields(self) -> Self:
        for field in ("name", "address", "shipping_method"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        # Catches {"latitude": null} alone, which would leave only a longitude.
        if ("latitude" in self.model_fields_set) != ("longitude" in self.model_fields_set):
            raise ValueError("latitude and longitude must be provided together")
        return self


class BrandPublic(BaseModel):
    """What anyone can see. The address is private: small brands often work from home."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    logo_url: str | None
    shipping_method: ShippingMethod
    return_policy: str | None


class BrandResponse(BrandPublic):
    """What the brand's owner sees."""

    user_id: uuid.UUID
    address: str
    latitude: float | None
    longitude: float | None
    is_active: bool
    suspension_reason: str | None
    created_at: datetime
    updated_at: datetime
