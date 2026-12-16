"""Limit/offset pagination, shared by every list endpoint.

    @router.get("")
    async def list_things(pagination: PageParams, db: DbSession) -> Page[ThingPublic]:
        return await paginate(db, select(Thing).order_by(Thing.name), pagination, ThingPublic)
"""

from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Query
from pydantic import BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

DEFAULT_LIMIT = 20
MAX_LIMIT = 100
MAX_OFFSET = 2**31 - 1  # Postgres receives it as a 32-bit integer


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


@dataclass
class Pagination:
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0


PageParams = Annotated[Pagination, Depends()]


async def paginate[S: BaseModel](
    db: AsyncSession, query: Select[Any], pagination: Pagination, schema: type[S]
) -> Page[S]:
    """Run `query` for one page. It needs a deterministic `order_by`, or pages may overlap.

    The query can select one model, or several columns that match the schema's fields.
    """
    total = await db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    result = await db.execute(query.limit(pagination.limit).offset(pagination.offset))
    rows = result.scalars() if len(query.column_descriptions) == 1 else result
    return Page[schema](
        items=[schema.model_validate(row) for row in rows],
        total=total or 0,
        limit=pagination.limit,
        offset=pagination.offset,
    )
