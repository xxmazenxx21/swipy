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
    """Declared smallest to largest: Postgres sorts enum columns in this order."""

    XS = "XS"
    S = "S"
    M = "M"
    L = "L"
    XL = "XL"
    XXL = "XXL"
    EU_32 = "32"
    EU_33 = "33"
    EU_34 = "34"
    EU_35 = "35"
    EU_36 = "36"
    EU_37 = "37"
    EU_38 = "38"
    EU_39 = "39"
    EU_40 = "40"
    EU_41 = "41"
    EU_42 = "42"
    EU_43 = "43"
    EU_44 = "44"
    EU_45 = "45"
    EU_46 = "46"
    ONE_SIZE = "ONE_SIZE"


# Spans two tables, so it cannot be a CHECK constraint: the products service enforces it.
ALLOWED_SIZES: dict[MainCategory, frozenset[Size]] = {
    MainCategory.CLOTHES: frozenset({Size.XS, Size.S, Size.M, Size.L, Size.XL, Size.XXL}),
    MainCategory.SHOES: frozenset(size for size in Size if size.name.startswith("EU_")),
    MainCategory.ACCESSORIES: frozenset({Size.ONE_SIZE}),
}


class Product(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("brand_id", "slug", name="uq_products_brand_id_slug"),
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
    slug: Mapped[str] = mapped_column(String(220))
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
        back_populates="product", lazy="raise", cascade="all, delete-orphan", passive_deletes=True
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
        UniqueConstraint(
            "product_id", "size", "color", name="uq_product_variants_product_id_size_color"
        ),
        CheckConstraint("stock >= 0", name="stock_not_negative"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    size: Mapped[Size] = mapped_column(pg_enum(Size, "size"))  # see ALLOWED_SIZES
    color: Mapped[str] = mapped_column(String(50))  # free text
    stock: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    sku: Mapped[str | None] = mapped_column(String(64))

    product: Mapped["Product"] = relationship(back_populates="variants", lazy="raise")
