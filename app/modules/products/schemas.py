import uuid
from datetime import datetime
from typing import Annotated, Any, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)

from app.common.schemas import MoneyIn, MoneyOut, NoControlChars
from app.common.text import normalize_name
from app.modules.products.models import Gender, MainCategory, Size

ProductName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    NoControlChars,
    AfterValidator(normalize_name),
]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=5000), NoControlChars
]
Color = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=50),
    NoControlChars,
    AfterValidator(normalize_name),
]
Sku = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64), NoControlChars
]
Stock = Annotated[int, Field(ge=0, le=1_000_000)]
ImageUrls = Annotated[list[HttpUrl], Field(min_length=1, max_length=10)]  # first = cover


def _reject_nulls(data: BaseModel, fields: set[str]) -> None:
    for field in fields & data.model_fields_set:
        if getattr(data, field) is None:
            raise ValueError(f"{field} cannot be null")


# --- Requests ---


class VariantCreate(BaseModel):
    size: Size
    color: Color
    stock: Stock
    sku: Sku | None = None


class VariantUpdate(BaseModel):
    """Only the fields that are sent change. `sku: null` clears it."""

    stock: Stock | None = None
    sku: Sku | None = None
    color: Color | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_size(cls, data: Any) -> Any:
        # Ignoring it, like other unknown fields, would look as if the size had changed.
        if isinstance(data, dict) and "size" in data:
            raise ValueError("size cannot be changed. Delete the variant and add a new one")
        return data

    @model_validator(mode="after")
    def check_sent_fields(self) -> Self:
        _reject_nulls(self, {"stock", "color"})
        return self


class ProductCreate(BaseModel):
    category_id: uuid.UUID
    name: ProductName
    description: Description | None = None
    price: MoneyIn
    sale_price: MoneyIn | None = None
    gender: Gender
    main_category: MainCategory
    is_active: bool = True
    images: ImageUrls
    variants: Annotated[list[VariantCreate], Field(min_length=1)]

    @model_validator(mode="after")
    def check_sale_price(self) -> Self:
        if self.sale_price is not None and self.sale_price >= self.price:
            raise ValueError("sale_price must be lower than price")
        return self

    @model_validator(mode="after")
    def check_duplicate_variants(self) -> Self:
        seen: set[tuple[Size, str]] = set()
        for variant in self.variants:
            key = (variant.size, variant.color.lower())
            if key in seen:
                raise ValueError(f"Duplicate variant: {variant.size} / {variant.color}")
            seen.add(key)
        return self


class ProductUpdate(BaseModel):
    """Only the fields that are sent change. `sale_price: null` removes the discount.

    Images and variants have their own endpoints. `hidden_by_admin` and `hidden_reason`
    are ignored if sent: only an admin can change them.
    """

    category_id: uuid.UUID | None = None
    name: ProductName | None = None
    description: Description | None = None
    price: MoneyIn | None = None
    sale_price: MoneyIn | None = None
    gender: Gender | None = None
    main_category: MainCategory | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def check_sent_fields(self) -> Self:
        _reject_nulls(self, set(type(self).model_fields) - {"description", "sale_price"})
        return self


class ImagesReplace(BaseModel):
    images: ImageUrls


# --- Responses ---


class _Response(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ImageResponse(_Response):
    id: uuid.UUID
    url: str
    position: int


class VariantResponse(_Response):
    id: uuid.UUID
    size: Size
    color: str
    stock: int
    sku: str | None


class _Prices(_Response):
    price: MoneyOut
    sale_price: MoneyOut | None
    discount_percentage: int


class ProductResponse(_Prices):
    """Full product, for the brand that owns it."""

    id: uuid.UUID
    category_id: uuid.UUID
    name: str
    description: str | None
    gender: Gender
    main_category: MainCategory
    is_active: bool
    hidden_by_admin: bool
    hidden_reason: str | None
    images: list[ImageResponse]
    variants: list[VariantResponse]
    created_at: datetime
    updated_at: datetime


class ProductListItem(_Prices):
    """Row of the dashboard's product list."""

    id: uuid.UUID
    category_id: uuid.UUID
    name: str
    gender: Gender
    main_category: MainCategory
    is_active: bool
    hidden_by_admin: bool
    hidden_reason: str | None
    cover_image: str | None
    total_stock: int
    created_at: datetime
    updated_at: datetime


class PublicProductListItem(_Prices):
    id: uuid.UUID
    name: str
    cover_image: str | None
    in_stock: bool
    available_sizes: list[Size]


class PublicVariant(_Response):
    """Says whether there is stock, never how much."""

    id: uuid.UUID
    size: Size
    color: str
    in_stock: bool


class ProductBrand(_Response):
    id: uuid.UUID
    name: str
    logo_url: str | None
    return_policy: str | None


class PublicProduct(_Prices):
    id: uuid.UUID
    category_id: uuid.UUID
    name: str
    description: str | None
    gender: Gender
    main_category: MainCategory
    brand: ProductBrand
    images: list[ImageResponse]
    variants: list[PublicVariant]
