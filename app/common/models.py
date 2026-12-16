"""Reusable model building blocks. Usage: `class Thing(UUIDMixin, TimestampMixin, Base)`."""

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, func
from sqlalchemy.orm import Mapped, mapped_column


def pg_enum(enum: type[StrEnum], name: str) -> Enum:
    """Native Postgres enum storing the members' values ("user"), not names ("USER")."""
    return Enum(enum, name=name, values_callable=lambda members: [m.value for m in members])


class UUIDMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)


class CreatedAtMixin:
    """For rows that are never edited. Otherwise use `TimestampMixin`."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class TimestampMixin(CreatedAtMixin):
    # onupdate is computed in Python on purpose: a SQL expression would leave the
    # attribute expired after an UPDATE, and lazy reloads fail in async sessions.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=lambda: datetime.now(UTC),
    )
