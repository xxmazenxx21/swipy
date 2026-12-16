import uuid
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Computed,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.models import TimestampMixin, UUIDMixin, pg_enum
from app.core.database import Base

if TYPE_CHECKING:
    from app.modules.brands.models import Brand
    from app.modules.categories.models import BrandCategory


class Gender(StrEnum):
    MEN = "men"
    WOMEN = "women"
    UNISEX = "unisex"


class MainCategory(StrEnum):
    CLOTHES = "clothes"
    ACCESSORIES = "accessories"
    SHOES = "shoes"


class Size(StrEnum):
    """Declared smallest to largest: Postgres sorts enum columns in this order.

    Numbers are shared: "32" is both a waist size and a shoe size.
    """

    XS = "XS"
    S = "S"
    M = "M"
    L = "L"
    XL = "XL"
    XXL = "XXL"
    N_26 = "26"
    N_27 = "27"
    N_28 = "28"
    N_29 = "29"
    N_30 = "30"
    N_31 = "31"
    N_32 = "32"
    N_33 = "33"
    N_34 = "34"
    N_35 = "35"
    N_36 = "36"
    N_37 = "37"
    N_38 = "38"
    N_39 = "39"
    N_40 = "40"
    N_41 = "41"
    N_42 = "42"
    N_43 = "43"
    N_44 = "44"
    N_45 = "45"
    N_46 = "46"
    ONE_SIZE = "ONE_SIZE"


def _numeric_sizes(first: int, last: int) -> frozenset[Size]:
    return frozenset(Size(str(number)) for number in range(first, last + 1))


# Spans two tables, so it cannot be a CHECK constraint: the products service enforces it.
ALLOWED_SIZES: dict[MainCategory, frozenset[Size]] = {
    MainCategory.CLOTHES: frozenset({Size.XS, Size.S, Size.M, Size.L, Size.XL, Size.XXL})
    | _numeric_sizes(26, 44),  # waist sizes
    MainCategory.SHOES: _numeric_sizes(32, 46),
    MainCategory.ACCESSORIES: frozenset({Size.ONE_SIZE}),
}


class Product(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        # Including brand_id guarantees that the category belongs to the same brand.
        ForeignKeyConstraint(
            ["category_id", "brand_id"],
            ["brand_categories.id", "brand_categories.brand_id"],
            name="fk_products_category_id_brand_id_brand_categories",
            ondelete="RESTRICT",
        ),
        CheckConstraint("price > 0", name="price_positive"),
        CheckConstraint(
            "sale_price IS NULL OR (sale_price > 0 AND sale_price < price)",
            name="sale_price_below_price",
        ),
        Index("ix_products_swipe_feed", "is_active", "gender", "main_category"),
    )
    # Read discount_percentage back after UPDATEs too. By default it would be left
    # expired, and reloading an expired attribute fails in async sessions.
    __mapper_args__ = {"eager_defaults": True}

    brand_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), index=True
    )
    category_id: Mapped[uuid.UUID] = mapped_column(index=True)  # FK in __table_args__
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # EGP
    sale_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    discount_percentage: Mapped[int] = mapped_column(
        Computed(
            "CASE WHEN sale_price IS NULL THEN 0 "
            "ELSE ROUND((price - sale_price) * 100 / price)::int END",
            persisted=True,
        )
    )
    gender: Mapped[Gender] = mapped_column(pg_enum(Gender, "gender"))
    main_category: Mapped[MainCategory] = mapped_column(pg_enum(MainCategory, "main_category"))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    # `is_active` is the brand's own switch. These two can only be changed by an admin.
    hidden_by_admin: Mapped[bool] = mapped_column(default=False, server_default=false())
    hidden_reason: Mapped[str | None] = mapped_column(Text)

    brand: Mapped["Brand"] = relationship(back_populates="products", lazy="raise")
    # foreign_keys: assigning a category must only set category_id. Without it, a
    # category of another brand would also overwrite the product's brand_id.
    category: Mapped["BrandCategory"] = relationship(
        back_populates="products", foreign_keys=[category_id], lazy="raise"
    )
    images: Mapped[list["ProductImage"]] = relationship(
        back_populates="product",
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ProductImage.position",
    )
    variants: Mapped[list["ProductVariant"]] = relationship(
        back_populates="product",
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="(ProductVariant.size, ProductVariant.color)",
    )


class ProductImage(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "product_images"
    __table_args__ = (
        UniqueConstraint("product_id", "position", name="uq_product_images_product_id_position"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    url: Mapped[str] = mapped_column(Text)
    position: Mapped[int]  # 0 = cover image, shown first in the swipe card

    product: Mapped["Product"] = relationship(back_populates="images", lazy="raise")


class ProductVariant(UUIDMixin, TimestampMixin, Base):
    """One size × color combination. `stock` is the inventory."""

    __tablename__ = "product_variants"
    __table_args__ = (
        Index(
            "uq_product_variants_product_id_size_color_lower",
            "product_id",
            "size",
            text("lower(color)"),
            unique=True,
        ),
        CheckConstraint("stock >= 0", name="stock_not_negative"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    size: Mapped[Size] = mapped_column(pg_enum(Size, "size"))  # see ALLOWED_SIZES
    color: Mapped[str] = mapped_column(String(50))  # free text, unique per size ignoring case
    stock: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    sku: Mapped[str | None] = mapped_column(String(64))

    product: Mapped["Product"] = relationship(back_populates="variants", lazy="raise")

    @property
    def in_stock(self) -> bool:
        return self.stock > 0
