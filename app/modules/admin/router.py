import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.pagination import Page, PageParams
from app.core.database import get_db
from app.modules.admin import service
from app.modules.admin.schemas import (
    AdminBrand,
    AdminProduct,
    AdminUser,
    AdminUserWithBrand,
    StatusUpdate,
    VisibilityUpdate,
)
from app.modules.auth.dependencies import require_roles
from app.modules.users.models import Role, User

# The role check is on the router, so no endpoint here can forget it.
router = APIRouter(
    prefix="/admin", tags=["admin"], dependencies=[Depends(require_roles(Role.ADMIN))]
)

DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.get("/brands")
async def list_brands(
    filters: Annotated[service.BrandFilters, Depends()], pagination: PageParams, db: DbSession
) -> Page[AdminBrand]:
    return await service.list_brands(db, filters, pagination)


@router.patch("/brands/{brand_id}/status", response_model=AdminBrand)
async def set_brand_status(brand_id: uuid.UUID, data: StatusUpdate, db: DbSession) -> Row[Any]:
    return await service.set_brand_status(db, brand_id, data)


@router.get("/products")
async def list_products(
    filters: Annotated[service.ProductFilters, Depends()], pagination: PageParams, db: DbSession
) -> Page[AdminProduct]:
    return await service.list_products(db, filters, pagination)


@router.patch("/products/{product_id}/visibility", response_model=AdminProduct)
async def set_product_visibility(
    product_id: uuid.UUID, data: VisibilityUpdate, db: DbSession
) -> Row[Any]:
    return await service.set_product_visibility(db, product_id, data)


@router.get("/users")
async def list_users(
    filters: Annotated[service.UserFilters, Depends()], pagination: PageParams, db: DbSession
) -> Page[AdminUser]:
    return await service.list_users(db, filters, pagination)


@router.patch("/users/{user_id}/status", response_model=AdminUserWithBrand)
async def set_user_status(user_id: uuid.UUID, data: StatusUpdate, db: DbSession) -> User:
    return await service.set_user_status(db, user_id, data)
