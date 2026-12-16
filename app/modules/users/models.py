import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String, Text, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.models import CreatedAtMixin, TimestampMixin, UUIDMixin, pg_enum
from app.core.database import Base

if TYPE_CHECKING:
    from app.modules.brands.models import Brand


class Role(StrEnum):
    USER = "user"  # buyer
    BRAND = "brand"
    ADMIN = "admin"


class User(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("(latitude IS NULL) = (longitude IS NULL)", name="coordinates_paired"),
        # Admins are created from the CLI with just an email and a password.
        CheckConstraint("phone IS NOT NULL OR role = 'admin'", name="phone_required"),
    )

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)  # lowercase
    password_hash: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(13), unique=True)  # +20XXXXXXXXXX
    avatar_url: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    role: Mapped[Role] = mapped_column(pg_enum(Role, "user_role"))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    suspension_reason: Mapped[str | None] = mapped_column(Text)  # set by an admin

    brand: Mapped["Brand | None"] = relationship(  # only for role=brand
        back_populates="user",
        uselist=False,
        lazy="raise",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class RefreshToken(UUIDMixin, CreatedAtMixin, Base):
    """One row per device/session. The raw token is never stored."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    jti: Mapped[uuid.UUID] = mapped_column(unique=True, index=True)
    token_hash: Mapped[str] = mapped_column(String(64))  # SHA-256 hex of the refresh JWT
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
