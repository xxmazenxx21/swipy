import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.pagination import Page, PageParams
from app.core.database import get_db
from app.modules.brands.dependencies import get_current_brand
from app.modules.brands.models import Brand
from app.modules.products import service
from app.modules.products.models import Product, ProductVariant
from app.modules.products.schemas import (
    ImagesReplace,
    ProductCreate,
    ProductListItem,
    ProductResponse,
    ProductUpdate,
    PublicProduct,
    PublicProductListItem,
    VariantCreate,
    VariantResponse,
    VariantUpdate,
)

router = APIRouter(tags=["products"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
CurrentBrand = Annotated[Brand, Depends(get_current_brand)]

MINE = "/brands/me/products"

# --- Dashboard. Must stay above "/brands/{brand_id}/products", which would match "me". ---


@router.post(MINE, status_code=status.HTTP_201_CREATED, response_model=ProductResponse)
async def create_product(data: ProductCreate, brand: CurrentBrand, db: DbSession) -> Product:
    return await service.create_product(db, brand.id, data)


@router.get(MINE)
async def list_my_products(
    brand: CurrentBrand,
    filters: Annotated[service.ProductFilters, Depends()],
    pagination: PageParams,
    db: DbSession,
) -> Page[ProductListItem]:
    return await service.list_products(db, brand.id, filters, pagination)


@router.get(MINE + "/{product_id}", response_model=ProductResponse)
async def get_my_product(product_id: uuid.UUID, brand: CurrentBrand, db: DbSession) -> Product:
    return await service.get_product(db, brand.id, product_id)


@router.patch(MINE + "/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: uuid.UUID, data: ProductUpdate, brand: CurrentBrand, db: DbSession
) -> Product:
    return await service.update_product(db, brand.id, product_id, data)


@router.delete(MINE + "/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(product_id: uuid.UUID, brand: CurrentBrand, db: DbSession) -> None:
    await service.delete_product(db, brand.id, product_id)


@router.put(MINE + "/{product_id}/images", response_model=ProductResponse)
async def replace_images(
    product_id: uuid.UUID, data: ImagesReplace, brand: CurrentBrand, db: DbSession
) -> Product:
    return await service.replace_images(db, brand.id, product_id, data.images)


@router.post(
    MINE + "/{product_id}/variants",
    status_code=status.HTTP_201_CREATED,
    response_model=VariantResponse,
)
async def add_variant(
    product_id: uuid.UUID, data: VariantCreate, brand: CurrentBrand, db: DbSession
) -> ProductVariant:
    return await service.add_variant(db, brand.id, product_id, data)


@router.patch(MINE + "/{product_id}/variants/{variant_id}", response_model=VariantResponse)
async def update_variant(
    product_id: uuid.UUID,
    variant_id: uuid.UUID,
    data: VariantUpdate,
    brand: CurrentBrand,
    db: DbSession,
) -> ProductVariant:
    return await service.update_variant(db, brand.id, product_id, variant_id, data)


@router.delete(
    MINE + "/{product_id}/variants/{variant_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_variant(
    product_id: uuid.UUID, variant_id: uuid.UUID, brand: CurrentBrand, db: DbSession
) -> None:
    await service.delete_variant(db, brand.id, product_id, variant_id)


# --- Public ---


@router.get("/brands/{brand_id}/products")
async def list_brand_products(
    brand_id: uuid.UUID,
    filters: Annotated[service.PublicProductFilters, Depends()],
    pagination: PageParams,
    db: DbSession,
) -> Page[PublicProductListItem]:
    return await service.list_public_products(db, brand_id, filters, pagination)


@router.get("/products/{product_id}", response_model=PublicProduct)
async def get_product(product_id: uuid.UUID, db: DbSession) -> Product:
    return await service.get_public_product(db, product_id)
