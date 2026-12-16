import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.models import TimestampMixin, UUIDMixin
from app.core.database import Base

if TYPE_CHECKING:
    from app.modules.brands.models import Brand
    from app.modules.products.models import Product


class BrandCategory(UUIDMixin, TimestampMixin, Base):
    """A brand's own category, e.g. "Hoodies". Not the platform-wide `MainCategory`."""

    __tablename__ = "brand_categories"
    __table_args__ = (
        Index(
            "uq_brand_categories_brand_id_name_lower",
            "brand_id",
            text("lower(name)"),
            unique=True,
        ),
        # Target of the composite foreign key on products.
        UniqueConstraint("id", "brand_id", name="uq_brand_categories_id_brand_id"),
    )

    brand_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("brands.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))  # unique per brand, ignoring case
    image_url: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(default=0, server_default=text("0"))  # display order

    brand: Mapped["Brand"] = relationship(back_populates="categories", lazy="raise")
    # "all" = never touch the products when a category is deleted, so that the
    # database's ON DELETE RESTRICT decides.
    products: Mapped[list["Product"]] = relationship(
        back_populates="category",
        foreign_keys="Product.category_id",
        lazy="raise",
        passive_deletes="all",
    )
