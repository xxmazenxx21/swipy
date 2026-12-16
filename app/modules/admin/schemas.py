import uuid
from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.common.schemas import MoneyOut, NoControlChars
from app.modules.brands.schemas import BrandResponse
from app.modules.products.models import Gender, MainCategory
from app.modules.users.schemas import UserResponse

Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000), NoControlChars
]


class StatusUpdate(BaseModel):
    """Suspend or reactivate a brand or a user."""

    is_active: bool
    reason: Reason | None = None  # cleared when reactivating

    @model_validator(mode="after")
    def check_reason(self) -> Self:
        if not self.is_active and self.reason is None:
            raise ValueError("reason is required when suspending")
        return self


class VisibilityUpdate(BaseModel):
    """Hide or unhide a product."""

    hidden: bool
    reason: Reason | None = None  # cleared when unhiding

    @model_validator(mode="after")
    def check_reason(self) -> Self:
        if self.hidden and self.reason is None:
            raise ValueError("reason is required when hiding")
        return self


class AdminBrand(BrandResponse):
    owner_email: str
    owner_phone: str | None
    products_count: int


class AdminProduct(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    brand_id: uuid.UUID
    brand_name: str
    name: str
    cover_image: str | None
    price: MoneyOut
    sale_price: MoneyOut | None
    discount_percentage: int
    gender: Gender
    main_category: MainCategory
    is_active: bool
    hidden_by_admin: bool
    hidden_reason: str | None
    created_at: datetime
    updated_at: datetime


class AdminUser(UserResponse):
    suspension_reason: str | None


class UserBrandStatus(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    is_active: bool
    suspension_reason: str | None


class AdminUserWithBrand(AdminUser):
    """Response of a status change, which can also affect the user's brand."""

    brand: UserBrandStatus | None
