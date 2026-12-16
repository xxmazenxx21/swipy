import uuid
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String, Text, text, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.models import TimestampMixin, UUIDMixin, pg_enum
from app.core.database import Base

if TYPE_CHECKING:
    from app.modules.categories.models import BrandCategory
    from app.modules.products.models import Product
    from app.modules.users.models import User


class ShippingMethod(StrEnum):
    SELF = "self"  # the brand ships its own orders
    PLATFORM = "platform"  # via the platform's shipping company


class Brand(UUIDMixin, TimestampMixin, Base):
    """Brand profile, one-to-one with a `users` row that has role=brand."""

    __tablename__ = "brands"
    __table_args__ = (
        CheckConstraint("(latitude IS NULL) = (longitude IS NULL)", name="coordinates_paired"),
        CheckConstraint("latitude BETWEEN -90 AND 90", name="latitude_range"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="longitude_range"),
        Index("uq_brands_name_lower", text("lower(name)"), unique=True),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    name: Mapped[str] = mapped_column(String(120))  # unique, ignoring case
    description: Mapped[str | None] = mapped_column(Text)
    logo_url: Mapped[str | None] = mapped_column(Text)
    # Business location. `users.address` is the account's own address.
    address: Mapped[str] = mapped_column(Text)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    shipping_method: Mapped[ShippingMethod] = mapped_column(
        pg_enum(ShippingMethod, "shipping_method"),
        default=ShippingMethod.PLATFORM,
        server_default=ShippingMethod.PLATFORM.value,
    )
    return_policy: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    suspension_reason: Mapped[str | None] = mapped_column(Text)  # set by an admin

    user: Mapped["User"] = relationship(back_populates="brand", lazy="raise")
    categories: Mapped[list["BrandCategory"]] = relationship(
        back_populates="brand",
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="BrandCategory.position",
    )
    products: Mapped[list["Product"]] = relationship(
        back_populates="brand", lazy="raise", cascade="all, delete-orphan", passive_deletes=True
    )
