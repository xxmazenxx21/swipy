"""Database-level rules of the catalog tables. Rows are inserted directly."""

from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, InvalidRequestError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Brand, BrandCategory, Product, ProductImage, ProductVariant, User
from app.modules.brands.models import ShippingMethod
from app.modules.products.models import ALLOWED_SIZES, Gender, MainCategory, Size
from app.modules.users.models import Role

CATALOG = (Brand, BrandCategory, Product, ProductImage, ProductVariant)


async def add[T](db: AsyncSession, row: T) -> T:
    db.add(row)
    await db.flush()
    return row


async def add_user(db: AsyncSession, n: int = 1) -> User:
    return await add(
        db,
        User(
            email=f"brand{n}@example.com",
            password_hash="not-a-real-hash",
            name="Cairo Threads",
            phone=f"+20101234567{n}",
            role=Role.BRAND,
        ),
    )


def new_brand(user: User, **overrides: Any) -> Brand:
    values = {"name": "Cairo Threads", "address": "Zamalek, Cairo"}
    return Brand(user_id=user.id, **(values | overrides))


async def add_category(db: AsyncSession) -> BrandCategory:
    brand = await add(db, new_brand(await add_user(db)))
    return await add(
        db, BrandCategory(brand_id=brand.id, name="Hoodies", image_url="https://x.com/c.png")
    )


def new_product(category: BrandCategory, **overrides: Any) -> Product:
    values = {
        "name": "Black Hoodie",
        "price": Decimal("100"),
        "gender": Gender.UNISEX,
        "main_category": MainCategory.CLOTHES,
    }
    values |= {"brand_id": category.brand_id, "category_id": category.id}
    return Product(**(values | overrides))


async def add_full_catalog(db: AsyncSession) -> Product:
    """One row in every catalog table (two images, two variants)."""
    product = await add(db, new_product(await add_category(db)))
    db.add_all(
        [
            ProductImage(product_id=product.id, url="https://x.com/back.png", position=1),
            ProductImage(product_id=product.id, url="https://x.com/cover.png", position=0),
            ProductVariant(product_id=product.id, size=Size.M, color="Black", stock=3),
            ProductVariant(product_id=product.id, size=Size.L, color="Black"),
        ]
    )
    await db.commit()
    return product


async def counts(db: AsyncSession) -> list[int]:
    return [await db.scalar(select(func.count()).select_from(model)) for model in CATALOG]


async def assert_rejected(db: AsyncSession, row: object, constraint: str) -> None:
    db.add(row)
    with pytest.raises(IntegrityError, match=constraint):
        await db.flush()
    await db.rollback()


# --- Discount ---


@pytest.mark.parametrize(
    ("price", "sale_price", "expected"),
    [("100", "50", 50), ("100", None, 0), ("300", "200", 33), ("300", "100", 67)],
)
async def test_discount_percentage(
    db: AsyncSession, price: str, sale_price: str | None, expected: int
) -> None:
    sale = Decimal(sale_price) if sale_price else None
    product = new_product(await add_category(db), price=Decimal(price), sale_price=sale)
    await add(db, product)
    assert product.discount_percentage == expected


async def test_discount_is_recalculated_on_update(db: AsyncSession) -> None:
    product = await add(db, new_product(await add_category(db), sale_price=Decimal("50")))

    # Readable straight after the flush, without an explicit refresh.
    product.sale_price = Decimal("75")
    await db.flush()
    assert product.discount_percentage == 25
    product.price = Decimal("150")
    await db.flush()
    assert product.discount_percentage == 50
    product.sale_price = None
    await db.flush()
    assert product.discount_percentage == 0


@pytest.mark.parametrize(
    ("prices", "constraint"),
    [
        ({"sale_price": Decimal("100")}, "sale_price_below_price"),
        ({"sale_price": Decimal("120")}, "sale_price_below_price"),
        ({"sale_price": Decimal("0")}, "sale_price_below_price"),
        ({"sale_price": Decimal("-5")}, "sale_price_below_price"),
        ({"price": Decimal("0")}, "price_positive"),
        ({"price": Decimal("-1")}, "price_positive"),
    ],
)
async def test_invalid_prices_rejected(
    db: AsyncSession, prices: dict[str, Decimal], constraint: str
) -> None:
    await assert_rejected(db, new_product(await add_category(db), **prices), constraint)


# --- Uniqueness and value checks ---


@pytest.mark.parametrize("color", ["Black", "black"])
async def test_duplicate_variant_rejected(db: AsyncSession, color: str) -> None:
    product = await add_full_catalog(db)
    product_id = product.id
    await add(db, ProductVariant(product_id=product_id, size=Size.M, color="White"))
    await assert_rejected(
        db,
        ProductVariant(product_id=product_id, size=Size.M, color=color),
        "uq_product_variants_product_id_size_color_lower",
    )


@pytest.mark.parametrize("size", ["XXXL", "m", "25", "47", "One Size", ""])
async def test_invalid_size_rejected_by_database(db: AsyncSession, size: str) -> None:
    product = await add_full_catalog(db)
    insert = text(
        "INSERT INTO product_variants (id, product_id, size, color) "
        f"VALUES (gen_random_uuid(), :product_id, '{size}', 'Black')"
    )
    with pytest.raises(DBAPIError, match="invalid input value for enum size"):
        await db.execute(insert, {"product_id": product.id})


def test_every_category_has_sizes_and_every_size_has_a_category() -> None:
    assert set(ALLOWED_SIZES) == set(MainCategory)
    assert all(ALLOWED_SIZES.values())
    assert frozenset().union(*ALLOWED_SIZES.values()) == set(Size)


def test_allowed_sizes_per_category() -> None:
    assert ALLOWED_SIZES == {
        MainCategory.CLOTHES: {"XS", "S", "M", "L", "XL", "XXL"}
        | {str(number) for number in range(26, 45)},
        MainCategory.SHOES: {str(number) for number in range(32, 47)},
        MainCategory.ACCESSORIES: {"ONE_SIZE"},
    }


async def test_sizes_sort_smallest_to_largest(db: AsyncSession) -> None:
    product = await add(db, new_product(await add_category(db)))
    for size in (Size.N_32, Size.XL, Size.N_26, Size.S, Size.N_31):
        await add(db, ProductVariant(product_id=product.id, size=size, color="Black"))
    sizes = await db.scalars(select(ProductVariant.size).order_by(ProductVariant.size))
    assert sizes.all() == [Size.S, Size.XL, Size.N_26, Size.N_31, Size.N_32]


async def test_negative_stock_rejected(db: AsyncSession) -> None:
    product = await add_full_catalog(db)
    await assert_rejected(
        db,
        ProductVariant(product_id=product.id, size=Size.S, color="Black", stock=-1),
        "stock_not_negative",
    )


async def test_duplicate_image_position_rejected(db: AsyncSession) -> None:
    product = await add_full_catalog(db)
    await assert_rejected(
        db,
        ProductImage(product_id=product.id, url="https://x.com/2.png", position=0),
        "uq_product_images_product_id_position",
    )


@pytest.mark.parametrize("name", ["Hoodies", "hoodies"])
async def test_category_name_is_unique_per_brand(db: AsyncSession, name: str) -> None:
    brand_id = (await add_category(db)).brand_id

    # Another brand can use the same name.
    other = await add(db, new_brand(await add_user(db, 2), name="Other Brand"))
    await add(
        db, BrandCategory(brand_id=other.id, name="Hoodies", image_url="https://x.com/c.png")
    )

    await assert_rejected(
        db,
        BrandCategory(brand_id=brand_id, name=name, image_url="https://x.com/c.png"),
        "uq_brand_categories_brand_id_name_lower",
    )


@pytest.mark.parametrize("through_relationship", [True, False])
async def test_category_of_another_brand_rejected(
    db: AsyncSession, through_relationship: bool
) -> None:
    other_category = await add_category(db)
    brand = await add(db, new_brand(await add_user(db, 2), name="Other Brand"))

    product = new_product(other_category, brand_id=brand.id)
    if through_relationship:
        product.category_id = None
        product.category = other_category
    await assert_rejected(db, product, "fk_products_category_id_brand_id_brand_categories")


async def test_product_cannot_move_to_another_brands_category(db: AsyncSession) -> None:
    other_category = await add_category(db)
    brand = await add(db, new_brand(await add_user(db, 2), name="Other Brand"))
    category = await add(
        db, BrandCategory(brand_id=brand.id, name="Shirts", image_url="https://x.com/c.png")
    )
    product = await add(db, new_product(category))

    product.category_id = other_category.id
    await assert_rejected(db, product, "fk_products_category_id_brand_id_brand_categories")


async def test_user_has_only_one_brand(db: AsyncSession) -> None:
    user = await add_user(db)
    await add(db, new_brand(user))
    await assert_rejected(db, new_brand(user, name="Second Brand"), "uq_brands_user_id")


@pytest.mark.parametrize("name", ["Koton", "koton", "KOTON"])
async def test_brand_name_is_unique_ignoring_case(db: AsyncSession, name: str) -> None:
    await add(db, new_brand(await add_user(db), name="Koton"))
    second_user = await add_user(db, 2)
    await assert_rejected(db, new_brand(second_user, name=name), "uq_brands_name_lower")


async def test_similar_brand_names_are_allowed(db: AsyncSession) -> None:
    await add(db, new_brand(await add_user(db), name="Koton"))
    await add(db, new_brand(await add_user(db, 2), name="Koton Store"))


async def test_brand_defaults(db: AsyncSession) -> None:
    brand = await add(db, new_brand(await add_user(db)))
    assert brand.shipping_method is ShippingMethod.PLATFORM
    assert brand.is_active is True


@pytest.mark.parametrize(
    ("coordinates", "constraint"),
    [
        ({"latitude": Decimal("30")}, "coordinates_paired"),
        ({"latitude": Decimal("90.1"), "longitude": Decimal("31")}, "latitude_range"),
        ({"latitude": Decimal("30"), "longitude": Decimal("-180.1")}, "longitude_range"),
    ],
)
async def test_invalid_brand_coordinates_rejected(
    db: AsyncSession, coordinates: dict[str, Decimal], constraint: str
) -> None:
    await assert_rejected(db, new_brand(await add_user(db), **coordinates), constraint)


# --- Deletes ---


@pytest.mark.parametrize("through_orm", [True, False])
async def test_category_with_products_cannot_be_deleted(
    db: AsyncSession, through_orm: bool
) -> None:
    product = await add_full_catalog(db)
    category = await db.get_one(BrandCategory, product.category_id)

    with pytest.raises(IntegrityError, match="fk_products_category_id_brand_id_brand_categories"):
        if through_orm:
            await db.delete(category)
            await db.flush()
        else:
            await db.execute(delete(BrandCategory))
    await db.rollback()
    assert await counts(db) == [1, 1, 1, 2, 2]


async def test_empty_category_can_be_deleted(db: AsyncSession) -> None:
    category = await add_category(db)
    await db.delete(category)
    await db.flush()
    assert await counts(db) == [1, 0, 0, 0, 0]


@pytest.mark.parametrize("through_orm", [True, False])
@pytest.mark.parametrize("model", [Brand, User])
async def test_deleting_brand_or_user_cascades(
    db: AsyncSession, model: type[Brand] | type[User], through_orm: bool
) -> None:
    await add_full_catalog(db)
    assert await counts(db) == [1, 1, 1, 2, 2]

    if through_orm:
        db.expunge_all()
        await db.delete((await db.scalars(select(model))).one())
    else:
        await db.execute(delete(model))
    await db.commit()

    assert await counts(db) == [0, 0, 0, 0, 0]


async def test_deleting_brand_with_loaded_children_cascades(db: AsyncSession) -> None:
    await add_full_catalog(db)
    db.expunge_all()
    brand = await db.scalar(
        select(Brand).options(
            selectinload(Brand.categories).selectinload(BrandCategory.products),
            selectinload(Brand.products).selectinload(Product.images),
        )
    )
    await db.delete(brand)
    await db.commit()
    assert await counts(db) == [0, 0, 0, 0, 0]


# --- Relationships ---


async def test_relationships_load_only_when_asked(db: AsyncSession) -> None:
    await add_full_catalog(db)
    db.expunge_all()

    product = (await db.scalars(select(Product))).one()
    with pytest.raises(InvalidRequestError, match="lazy='raise'"):
        _ = product.images
    db.expunge_all()

    user = await db.scalar(
        select(User).options(
            selectinload(User.brand).options(
                selectinload(Brand.categories),
                selectinload(Brand.products).options(
                    selectinload(Product.images),
                    selectinload(Product.variants),
                    selectinload(Product.category),
                ),
            )
        )
    )
    product = user.brand.products[0]
    assert user.brand.categories == [product.category]
    assert [image.position for image in product.images] == [0, 1]
    assert {variant.size for variant in product.variants} == {Size.M, Size.L}


async def test_enums_store_values_not_names(db: AsyncSession) -> None:
    await add_full_catalog(db)
    row = await db.execute(text("SELECT gender::text, main_category::text FROM products"))
    assert row.one() == ("unisex", "clothes")
