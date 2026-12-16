"""Reusable model mixins. Usage: `class Thing(UUIDMixin, TimestampMixin, Base)`."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, func
from sqlalchemy.orm import Mapped, mapped_column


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
