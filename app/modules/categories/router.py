import uuid
from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.modules.brands.dependencies import get_current_brand
from app.modules.brands.models import Brand
from app.modules.categories import service
from app.modules.categories.models import BrandCategory
from app.modules.categories.schemas import (
    CategoryCreate,
    CategoryOrder,
    CategoryPublic,
    CategoryResponse,
    CategoryUpdate,
)

router = APIRouter(prefix="/brands", tags=["categories"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentBrand = Annotated[Brand, Depends(get_current_brand)]

# --- Dashboard. Must stay above "/{brand_id}/categories", which would match "me". ---


@router.post(
    "/me/categories", status_code=status.HTTP_201_CREATED, response_model=CategoryResponse
)
async def create_category(
    data: CategoryCreate, brand: CurrentBrand, db: DbSession
) -> service.CategoryRow:
    return await service.create_category(db, brand.id, data)


@router.get("/me/categories", response_model=list[CategoryResponse])
async def list_my_categories(
    brand: CurrentBrand, db: DbSession
) -> Sequence[service.CategoryRow]:
    return await service.list_categories(db, brand.id)


@router.put("/me/categories/order", response_model=list[CategoryResponse])
async def reorder_categories(
    data: CategoryOrder, brand: CurrentBrand, db: DbSession
) -> Sequence[service.CategoryRow]:
    return await service.reorder_categories(db, brand.id, data.category_ids)


@router.get("/me/categories/{category_id}", response_model=CategoryResponse)
async def get_my_category(
    category_id: uuid.UUID, brand: CurrentBrand, db: DbSession
) -> service.CategoryRow:
    return await service.get_category(db, brand.id, category_id)


@router.patch("/me/categories/{category_id}", response_model=CategoryResponse)
async def update_category(
    category_id: uuid.UUID, data: CategoryUpdate, brand: CurrentBrand, db: DbSession
) -> service.CategoryRow:
    return await service.update_category(db, brand.id, category_id, data)


@router.delete("/me/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(category_id: uuid.UUID, brand: CurrentBrand, db: DbSession) -> None:
    await service.delete_category(db, brand.id, category_id)


# --- Public ---


@router.get("/{brand_id}/categories", response_model=list[CategoryPublic])
async def list_brand_categories(brand_id: uuid.UUID, db: DbSession) -> Sequence[BrandCategory]:
    return await service.list_public_categories(db, brand_id)
