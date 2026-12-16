from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


def violated_constraint(exc: IntegrityError) -> str | None:
    """Name of the constraint or unique index that rejected the statement.

    Compare this instead of searching the error text, which contains user input.
    """
    return getattr(exc.orig.__cause__, "constraint_name", None)


def unprocessable(detail: str) -> HTTPException:
    """422 for rules that a Pydantic schema cannot check on its own."""
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)


@asynccontextmanager
async def conflicts_as_409(db: AsyncSession, details: Mapping[str, str]) -> AsyncIterator[None]:
    """Roll back and raise a 409 if a constraint named in `details` is violated.

        async with conflicts_as_409(db, {"uq_things_name": "Name already taken"}):
            await db.commit()

    Any other violation is a bug, so it is re-raised.
    """
    try:
        yield
    except IntegrityError as exc:
        await db.rollback()
        detail = details.get(violated_constraint(exc))
        if detail is None:
            raise
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
