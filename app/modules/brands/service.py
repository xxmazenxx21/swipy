import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.errors import conflicts_as_409
from app.common.pagination import Page, Pagination, paginate
from app.common.text import normalize_name
from app.modules.brands.models import Brand
from app.modules.brands.schemas import BrandCreate, BrandPublic, BrandUpdate

_CONFLICTS = {
    "uq_brands_user_id": "Brand profile already exists",
    "uq_brands_name_lower": "Brand name already taken",
}


async def get_by_user_id(db: AsyncSession, user_id: uuid.UUID) -> Brand | None:
    return await db.scalar(select(Brand).where(Brand.user_id == user_id))


async def get_own_brand(db: AsyncSession, user_id: uuid.UUID) -> Brand:
    brand = await get_by_user_id(db, user_id)
    if brand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand profile not found")
    return brand


def ensure_active(brand: Brand) -> None:
    if not brand.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Brand is suspended")


async def create_brand(db: AsyncSession, user_id: uuid.UUID, data: BrandCreate) -> Brand:
    brand = Brand(user_id=user_id, **_column_values(data.model_dump()))
    db.add(brand)
    async with conflicts_as_409(db, _CONFLICTS):
        await db.commit()
    return brand


async def update_brand(db: AsyncSession, user_id: uuid.UUID, data: BrandUpdate) -> Brand:
    brand = await get_own_brand(db, user_id)
    ensure_active(brand)
    for field, value in _column_values(data.model_dump(exclude_unset=True)).items():
        setattr(brand, field, value)
    async with conflicts_as_409(db, _CONFLICTS):
        await db.commit()
    return brand


async def list_public_brands(
    db: AsyncSession, pagination: Pagination, search: str | None
) -> Page[BrandPublic]:
    query = select(Brand).where(Brand.is_active).order_by(Brand.name, Brand.id)
    if search:
        # autoescape: "%" and "_" typed by a user are plain characters, not wildcards.
        query = query.where(Brand.name.icontains(normalize_name(search), autoescape=True))
    return await paginate(db, query, pagination, BrandPublic)


async def get_public_brand(db: AsyncSession, brand_id: uuid.UUID) -> Brand:
    brand = await db.scalar(select(Brand).where(Brand.id == brand_id, Brand.is_active))
    if brand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    return brand


def _column_values(values: dict[str, Any]) -> dict[str, Any]:
    if "name" in values:
        values["name"] = normalize_name(values["name"])
    if values.get("logo_url") is not None:
        values["logo_url"] = str(values["logo_url"])
    return values
