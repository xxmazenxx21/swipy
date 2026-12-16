import uuid
from collections.abc import Sequence
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import Row, Select, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.errors import conflicts_as_409, unprocessable
from app.common.text import normalize_name
from app.modules.brands import service as brands_service
from app.modules.categories.models import BrandCategory
from app.modules.categories.schemas import CategoryCreate, CategoryUpdate
from app.modules.products.models import Product

_NAME_CONFLICT = {"uq_brand_categories_brand_id_name_lower": "Category name already exists"}
_HAS_PRODUCTS = {
    "fk_products_category_id_brand_id_brand_categories": (
        "Category has products. Move or delete them first"
    )
}

# Two categories can share a position, so ties need a stable order.
_DISPLAY_ORDER = (BrandCategory.position, BrandCategory.created_at, BrandCategory.id)

# Category columns plus `products_count`, readable as a `CategoryResponse`.
CategoryRow = Row[Any]


async def list_categories(db: AsyncSession, brand_id: uuid.UUID) -> Sequence[CategoryRow]:
    return (await db.execute(_with_products_count(brand_id).order_by(*_DISPLAY_ORDER))).all()


async def get_category(
    db: AsyncSession, brand_id: uuid.UUID, category_id: uuid.UUID
) -> CategoryRow:
    query = _with_products_count(brand_id).where(BrandCategory.id == category_id)
    row = (await db.execute(query)).one_or_none()
    if row is None:
        raise _not_found()
    return row


async def create_category(
    db: AsyncSession, brand_id: uuid.UUID, data: CategoryCreate
) -> CategoryRow:
    position = data.position
    if position is None:
        last = await db.scalar(
            select(func.max(BrandCategory.position)).where(BrandCategory.brand_id == brand_id)
        )
        position = 0 if last is None else last + 1

    category = BrandCategory(
        brand_id=brand_id,
        name=normalize_name(data.name),
        image_url=str(data.image_url),
        position=position,
    )
    db.add(category)
    async with conflicts_as_409(db, _NAME_CONFLICT):
        await db.commit()
    return await get_category(db, brand_id, category.id)


async def update_category(
    db: AsyncSession, brand_id: uuid.UUID, category_id: uuid.UUID, data: CategoryUpdate
) -> CategoryRow:
    category = await db.scalar(
        select(BrandCategory).where(
            BrandCategory.id == category_id, BrandCategory.brand_id == brand_id
        )
    )
    if category is None:
        raise _not_found()

    if data.name is not None:
        category.name = normalize_name(data.name)
    if data.image_url is not None:
        category.image_url = str(data.image_url)
    if data.position is not None:
        category.position = data.position
    async with conflicts_as_409(db, _NAME_CONFLICT):
        await db.commit()
    return await get_category(db, brand_id, category_id)


async def delete_category(db: AsyncSession, brand_id: uuid.UUID, category_id: uuid.UUID) -> None:
    # No check for products first: the foreign key's RESTRICT decides, so a product
    # added at the same moment cannot slip through.
    async with conflicts_as_409(db, _HAS_PRODUCTS):
        result = await db.execute(
            delete(BrandCategory).where(
                BrandCategory.id == category_id, BrandCategory.brand_id == brand_id
            )
        )
        await db.commit()
    if result.rowcount == 0:
        raise _not_found()


async def reorder_categories(
    db: AsyncSession, brand_id: uuid.UUID, category_ids: list[uuid.UUID]
) -> Sequence[CategoryRow]:
    # Locked in a fixed order, so simultaneous reorders wait instead of mixing or deadlocking.
    categories = await db.scalars(
        select(BrandCategory)
        .where(BrandCategory.brand_id == brand_id)
        .order_by(BrandCategory.id)
        .with_for_update()
    )
    by_id = {category.id: category for category in categories}
    if len(category_ids) != len(by_id) or set(category_ids) != by_id.keys():
        raise unprocessable("category_ids must contain every category of the brand exactly once")

    for position, category_id in enumerate(category_ids):
        by_id[category_id].position = position
    await db.commit()
    return await list_categories(db, brand_id)


async def list_public_categories(
    db: AsyncSession, brand_id: uuid.UUID
) -> Sequence[BrandCategory]:
    await brands_service.get_public_brand(db, brand_id)  # 404 if missing or suspended
    query = (
        select(BrandCategory).where(BrandCategory.brand_id == brand_id).order_by(*_DISPLAY_ORDER)
    )
    return (await db.scalars(query)).all()


def _with_products_count(brand_id: uuid.UUID) -> Select[Any]:
    return (
        select(*BrandCategory.__table__.columns, func.count(Product.id).label("products_count"))
        .outerjoin(BrandCategory.products)
        .where(BrandCategory.brand_id == brand_id)
        .group_by(BrandCategory.id)
    )


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
