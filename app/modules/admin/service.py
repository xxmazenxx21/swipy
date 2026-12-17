import uuid
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import HTTPException, Query, status
from sqlalchemy import Row, Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.errors import unprocessable
from app.common.pagination import Page, Pagination, paginate
from app.common.schemas import SearchText
from app.common.text import normalize_name
from app.modules.admin.schemas import (
    AdminBrand,
    AdminProduct,
    AdminUser,
    StatusUpdate,
    VisibilityUpdate,
)
from app.modules.auth import service as auth_service
from app.modules.brands.models import Brand
from app.modules.products.models import Product
from app.modules.products.service import cover_image
from app.modules.users.models import Role, User


@dataclass
class BrandFilters:
    is_active: Annotated[bool | None, Query()] = None
    search: Annotated[SearchText | None, Query(description="Name contains")] = None


@dataclass
class ProductFilters:
    brand_id: Annotated[uuid.UUID | None, Query()] = None
    is_active: Annotated[bool | None, Query()] = None
    hidden_by_admin: Annotated[bool | None, Query()] = None
    search: Annotated[SearchText | None, Query(description="Name contains")] = None


@dataclass
class UserFilters:
    role: Annotated[Role | None, Query()] = None
    is_active: Annotated[bool | None, Query()] = None
    search: Annotated[
        SearchText | None, Query(description="Email, name or phone contains")
    ] = None


# --- Brands ---


async def list_brands(
    db: AsyncSession, filters: BrandFilters, pagination: Pagination
) -> Page[AdminBrand]:
    query = _brands_query().order_by(Brand.created_at.desc(), Brand.id)
    if filters.is_active is not None:
        query = query.where(Brand.is_active == filters.is_active)
    if filters.search:
        query = query.where(_contains(Brand.name, filters.search))
    return await paginate(db, query, pagination, AdminBrand)


async def set_brand_status(
    db: AsyncSession, brand_id: uuid.UUID, data: StatusUpdate
) -> Row[Any]:
    # The owner is locked first, so they cannot be suspended while this is running.
    owner = await db.scalar(
        select(User)
        .join(User.brand)
        .where(Brand.id == brand_id)
        .with_for_update(read=True, of=User)
    )
    brand = await db.get(Brand, brand_id)
    if owner is None or brand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    if data.is_active and not owner.is_active:
        raise unprocessable("Reactivate the owner account first")
    brand.is_active = data.is_active
    brand.suspension_reason = None if data.is_active else data.reason
    await db.commit()
    return (await db.execute(_brands_query().where(Brand.id == brand_id))).one()


# --- Products ---


async def list_products(
    db: AsyncSession, filters: ProductFilters, pagination: Pagination
) -> Page[AdminProduct]:
    query = _products_query().order_by(Product.created_at.desc(), Product.id)
    if filters.brand_id is not None:
        query = query.where(Product.brand_id == filters.brand_id)
    if filters.is_active is not None:
        query = query.where(Product.is_active == filters.is_active)
    if filters.hidden_by_admin is not None:
        query = query.where(Product.hidden_by_admin == filters.hidden_by_admin)
    if filters.search:
        query = query.where(_contains(Product.name, filters.search))
    return await paginate(db, query, pagination, AdminProduct)


async def set_product_visibility(
    db: AsyncSession, product_id: uuid.UUID, data: VisibilityUpdate
) -> Row[Any]:
    product = await db.get(Product, product_id)
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    product.hidden_by_admin = data.hidden
    product.hidden_reason = data.reason if data.hidden else None
    await db.commit()
    return (await db.execute(_products_query().where(Product.id == product_id))).one()


# --- Users ---


async def list_users(
    db: AsyncSession, filters: UserFilters, pagination: Pagination
) -> Page[AdminUser]:
    query = select(User).order_by(User.created_at.desc(), User.id)
    if filters.role is not None:
        query = query.where(User.role == filters.role)
    if filters.is_active is not None:
        query = query.where(User.is_active == filters.is_active)
    if filters.search:
        columns = (User.email, User.name, User.phone)
        query = query.where(or_(*(_contains(column, filters.search) for column in columns)))
    return await paginate(db, query, pagination, AdminUser)


async def set_user_status(db: AsyncSession, user_id: uuid.UUID, data: StatusUpdate) -> User:
    """Suspending also suspends the user's brand. Reactivating leaves the brand as it is."""
    # Locked like in auth's refresh, so a token refreshed at the same moment is revoked too.
    user = await db.scalar(
        select(User)
        .where(User.id == user_id)
        .options(selectinload(User.brand))
        .with_for_update()
    )
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if user.role is Role.ADMIN and not data.is_active:
        raise unprocessable("Admin accounts cannot be suspended")

    user.is_active = data.is_active
    user.suspension_reason = None if data.is_active else data.reason
    if not data.is_active:
        await auth_service.revoke_all_sessions(db, user.id)
        if user.brand is not None:
            user.brand.is_active = False
            user.brand.suspension_reason = data.reason
    await db.commit()
    return user


# --- Helpers ---


def _contains(column: Any, search: str) -> Any:
    return column.icontains(normalize_name(search), autoescape=True)


def _brands_query() -> Select[Any]:
    products_count = (
        select(func.count())
        .where(Product.brand_id == Brand.id)
        .correlate(Brand)
        .scalar_subquery()
    )
    return select(
        *Brand.__table__.columns,
        User.email.label("owner_email"),
        User.phone.label("owner_phone"),
        products_count.label("products_count"),
    ).join(Brand.user)


def _products_query() -> Select[Any]:
    return select(
        *Product.__table__.columns,
        Brand.name.label("brand_name"),
        cover_image().label("cover_image"),
    ).join(Product.brand)
