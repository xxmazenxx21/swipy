import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import HTTPException, Query, status
from sqlalchemy import ColumnElement, ScalarSelect, Select, Text, and_, cast, delete, func, select
from sqlalchemy.dialects.postgresql import ARRAY, aggregate_order_by, array
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.errors import conflicts_as_409, unprocessable
from app.common.pagination import Page, Pagination, paginate
from app.common.schemas import SearchText
from app.common.text import normalize_name
from app.modules.brands import service as brands_service
from app.modules.brands.models import Brand
from app.modules.categories.models import BrandCategory
from app.modules.products.models import (
    ALLOWED_SIZES,
    Gender,
    MainCategory,
    Product,
    ProductImage,
    ProductVariant,
    Size,
)
from app.modules.products.schemas import (
    ProductCreate,
    ProductListItem,
    ProductUpdate,
    PublicProductListItem,
    VariantCreate,
    VariantUpdate,
)

_VARIANT_CONFLICT = {
    "uq_product_variants_product_id_size_color_lower": (
        "A variant with this size and color already exists"
    )
}


@dataclass
class _CommonFilters:
    category_id: Annotated[uuid.UUID | None, Query()] = None
    gender: Annotated[Gender | None, Query()] = None
    main_category: Annotated[MainCategory | None, Query()] = None
    on_sale: Annotated[bool | None, Query()] = None


@dataclass
class PublicProductFilters(_CommonFilters):
    """Query parameters of the public list."""

    in_stock: Annotated[bool | None, Query()] = None


@dataclass
class ProductFilters(_CommonFilters):
    """Query parameters of the dashboard list."""

    is_active: Annotated[bool | None, Query()] = None
    search: Annotated[SearchText | None, Query(description="Name contains")] = None


# --- Dashboard: products ---


async def create_product(db: AsyncSession, brand_id: uuid.UUID, data: ProductCreate) -> Product:
    _check_sizes(data.main_category, (variant.size for variant in data.variants))
    await _check_category(db, brand_id, data.category_id)

    product = Product(
        brand_id=brand_id,
        **data.model_dump(exclude={"images", "variants"}),
        images=_new_images(data.images),
        variants=[ProductVariant(**variant.model_dump()) for variant in data.variants],
    )
    db.add(product)
    await db.commit()
    return await get_product(db, brand_id, product.id)


async def list_products(
    db: AsyncSession, brand_id: uuid.UUID, filters: ProductFilters, pagination: Pagination
) -> Page[ProductListItem]:
    query = select(
        *Product.__table__.columns,
        cover_image().label("cover_image"),
        _total_stock().label("total_stock"),
    ).where(Product.brand_id == brand_id)
    query = _apply_filters(query, filters)
    if filters.is_active is not None:
        query = query.where(Product.is_active == filters.is_active)
    if filters.search:
        query = query.where(
            Product.name.icontains(normalize_name(filters.search), autoescape=True)
        )
    return await paginate(db, _newest_first(query), pagination, ProductListItem)


async def get_product(db: AsyncSession, brand_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    product = await db.scalar(
        select(Product)
        .where(Product.id == product_id, Product.brand_id == brand_id)
        .options(selectinload(Product.images), selectinload(Product.variants))
        # Also refresh rows this session has just written, e.g. to sort the variants.
        .execution_options(populate_existing=True)
    )
    if product is None:
        raise _product_not_found()
    return product


async def update_product(
    db: AsyncSession, brand_id: uuid.UUID, product_id: uuid.UUID, data: ProductUpdate
) -> Product:
    product = await _lock_product(db, brand_id, product_id)
    values = data.model_dump(exclude_unset=True)

    if "category_id" in values:
        await _check_category(db, brand_id, values["category_id"])
    if "main_category" in values:
        await _check_existing_variants(db, product_id, values["main_category"])
    # Either price may come from the request or from the current product.
    price = values.get("price", product.price)
    sale_price = values.get("sale_price", product.sale_price)
    if sale_price is not None and sale_price >= price:
        raise unprocessable(
            f"sale_price ({sale_price:.2f}) must be lower than price ({price:.2f})"
        )

    for field, value in values.items():
        setattr(product, field, value)
    await db.commit()
    return await get_product(db, brand_id, product_id)


async def delete_product(db: AsyncSession, brand_id: uuid.UUID, product_id: uuid.UUID) -> None:
    result = await db.execute(
        delete(Product).where(Product.id == product_id, Product.brand_id == brand_id)
    )
    await db.commit()
    if result.rowcount == 0:
        raise _product_not_found()


async def replace_images(
    db: AsyncSession, brand_id: uuid.UUID, product_id: uuid.UUID, urls: Iterable[Any]
) -> Product:
    await _lock_product(db, brand_id, product_id)
    # Deleted before inserting, because positions are unique per product.
    await db.execute(delete(ProductImage).where(ProductImage.product_id == product_id))
    for image in _new_images(urls):
        image.product_id = product_id
        db.add(image)
    await db.commit()
    return await get_product(db, brand_id, product_id)


# --- Dashboard: variants ---


async def add_variant(
    db: AsyncSession, brand_id: uuid.UUID, product_id: uuid.UUID, data: VariantCreate
) -> ProductVariant:
    product = await _lock_product(db, brand_id, product_id)
    _check_sizes(product.main_category, [data.size])
    variant = ProductVariant(product_id=product_id, **data.model_dump())
    db.add(variant)
    async with conflicts_as_409(db, _VARIANT_CONFLICT):
        await db.commit()
    return variant


async def update_variant(
    db: AsyncSession,
    brand_id: uuid.UUID,
    product_id: uuid.UUID,
    variant_id: uuid.UUID,
    data: VariantUpdate,
) -> ProductVariant:
    await _lock_product(db, brand_id, product_id)
    variant = await _get_variant(db, product_id, variant_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(variant, field, value)
    async with conflicts_as_409(db, _VARIANT_CONFLICT):
        await db.commit()
    return variant


async def delete_variant(
    db: AsyncSession, brand_id: uuid.UUID, product_id: uuid.UUID, variant_id: uuid.UUID
) -> None:
    await _lock_product(db, brand_id, product_id)
    variant = await _get_variant(db, product_id, variant_id)
    count = await db.scalar(
        select(func.count()).where(ProductVariant.product_id == product_id)
    )
    if count == 1:
        raise unprocessable("A product must keep at least one variant")
    await db.delete(variant)
    await db.commit()


# --- Public ---


def publicly_visible() -> ColumnElement[bool]:
    """The visibility rule. Every query that shows products to buyers must join
    `Product.brand` and use this.
    """
    return and_(Product.is_active, Product.hidden_by_admin.is_(False), Brand.is_active)


async def list_public_products(
    db: AsyncSession,
    brand_id: uuid.UUID,
    filters: PublicProductFilters,
    pagination: Pagination,
) -> Page[PublicProductListItem]:
    await brands_service.get_public_brand(db, brand_id)  # 404 if missing or suspended
    query = (
        select(
            *Product.__table__.columns,
            cover_image().label("cover_image"),
            _in_stock().label("in_stock"),
            _available_sizes().label("available_sizes"),
        )
        .join(Product.brand)
        .where(Product.brand_id == brand_id, publicly_visible())
    )
    query = _apply_filters(query, filters)
    if filters.in_stock is not None:
        query = query.where(_in_stock() == filters.in_stock)
    return await paginate(db, _newest_first(query), pagination, PublicProductListItem)


async def get_public_product(db: AsyncSession, product_id: uuid.UUID) -> Product:
    product = await db.scalar(
        select(Product)
        .join(Product.brand)
        .where(Product.id == product_id, publicly_visible())
        .options(
            selectinload(Product.brand),
            selectinload(Product.images),
            selectinload(Product.variants),
        )
    )
    if product is None:
        raise _product_not_found()
    return product


# --- Rules ---


def _check_sizes(main_category: MainCategory, sizes: Iterable[Size]) -> None:
    allowed = ALLOWED_SIZES[main_category]
    wrong = [size for size in sizes if size not in allowed]
    if wrong:
        raise unprocessable(
            f"Size not allowed for {main_category}: {', '.join(wrong)}. "
            f"{_allowed_sizes_text(main_category)}"
        )


async def _check_existing_variants(
    db: AsyncSession, product_id: uuid.UUID, main_category: MainCategory
) -> None:
    conflicts = await db.scalars(
        select(ProductVariant)
        .where(
            ProductVariant.product_id == product_id,
            ProductVariant.size.not_in(ALLOWED_SIZES[main_category]),
        )
        .order_by(ProductVariant.size, ProductVariant.color)
    )
    names = [f"{variant.size} / {variant.color}" for variant in conflicts]
    if names:
        raise unprocessable(
            f"These variants have sizes not allowed for {main_category}: {', '.join(names)}. "
            f"{_allowed_sizes_text(main_category)}"
        )


def _allowed_sizes_text(main_category: MainCategory) -> str:
    allowed = ALLOWED_SIZES[main_category]
    return f"Allowed sizes: {', '.join(size for size in Size if size in allowed)}"


async def _check_category(
    db: AsyncSession, brand_id: uuid.UUID, category_id: uuid.UUID
) -> None:
    category = await db.scalar(
        select(BrandCategory.id)
        .where(BrandCategory.id == category_id, BrandCategory.brand_id == brand_id)
        # Keeps the category from being deleted until this transaction commits.
        .with_for_update(read=True, key_share=True)
    )
    if category is None:
        raise unprocessable("Invalid category")


# --- Helpers ---


async def _lock_product(
    db: AsyncSession, brand_id: uuid.UUID, product_id: uuid.UUID
) -> Product:
    """Load the product, making other changes to it wait until this one commits.

    Several rules compare rows (sale price with price, sizes with main_category, "at
    least one variant"), and two simultaneous requests could break them together.
    """
    product = await db.scalar(
        select(Product)
        .where(Product.id == product_id, Product.brand_id == brand_id)
        .with_for_update()
    )
    if product is None:
        raise _product_not_found()
    return product


async def _get_variant(
    db: AsyncSession, product_id: uuid.UUID, variant_id: uuid.UUID
) -> ProductVariant:
    variant = await db.scalar(
        select(ProductVariant).where(
            ProductVariant.id == variant_id, ProductVariant.product_id == product_id
        )
    )
    if variant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variant not found")
    return variant


def _new_images(urls: Iterable[Any]) -> list[ProductImage]:
    return [ProductImage(url=str(url), position=n) for n, url in enumerate(urls)]


def _apply_filters(query: Select[Any], filters: _CommonFilters) -> Select[Any]:
    if filters.category_id is not None:
        query = query.where(Product.category_id == filters.category_id)
    if filters.gender is not None:
        query = query.where(Product.gender == filters.gender)
    if filters.main_category is not None:
        query = query.where(Product.main_category == filters.main_category)
    if filters.on_sale is not None:
        query = query.where(Product.sale_price.is_not(None) == filters.on_sale)
    return query


def _newest_first(query: Select[Any]) -> Select[Any]:
    return query.order_by(Product.created_at.desc(), Product.id)


# Correlated subqueries, so that a list of products needs a single query.


def cover_image() -> ScalarSelect[Any]:
    return (
        select(ProductImage.url)
        .where(ProductImage.product_id == Product.id, ProductImage.position == 0)
        .correlate(Product)
        .scalar_subquery()
    )


def _total_stock() -> ScalarSelect[Any]:
    return (
        select(func.coalesce(func.sum(ProductVariant.stock), 0))
        .where(ProductVariant.product_id == Product.id)
        .correlate(Product)
        .scalar_subquery()
    )


def _in_stock() -> ColumnElement[bool]:
    return (
        select(ProductVariant.id)
        .where(ProductVariant.product_id == Product.id, ProductVariant.stock > 0)
        .correlate(Product)
        .exists()
    )


def _available_sizes() -> ScalarSelect[Any]:
    sizes = func.array_agg(
        aggregate_order_by(ProductVariant.size.distinct(), ProductVariant.size)
    )
    return (
        select(func.coalesce(cast(sizes, ARRAY(Text)), array([], type_=Text)))
        .where(ProductVariant.product_id == Product.id, ProductVariant.stock > 0)
        .correlate(Product)
        .scalar_subquery()
    )


def _product_not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
