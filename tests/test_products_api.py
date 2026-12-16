import asyncio
import uuid
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import Product, ProductImage, ProductVariant
from tests.helpers import Headers, assert_conflict, brand_with_profile, signup, suspend

URL = "/brands/me/products"
COVER = "https://cdn.example.com/cover.png"
BACK = "https://cdn.example.com/back.png"


class Shop:
    """A brand with one category, and shortcuts for its products."""

    def __init__(self, client: AsyncClient, headers: Headers, brand_id: str) -> None:
        self.client = client
        self.headers = headers
        self.brand_id = brand_id
        self.category_id = ""

    async def send(self, method: str, path: str = "", json: Any = None, **kw: Any) -> Response:
        return await self.client.request(
            method, URL + path, json=json, headers=self.headers, **kw
        )

    async def add_category(self, name: str) -> str:
        response = await self.client.post(
            "/brands/me/categories",
            json={"name": name, "image_url": COVER},
            headers=self.headers,
        )
        return response.json()["id"]

    def body(self, **overrides: Any) -> dict[str, Any]:
        return {
            "category_id": self.category_id,
            "name": "Black Hoodie",
            "price": "100",
            "gender": "unisex",
            "main_category": "clothes",
            "images": [COVER, BACK],
            "variants": [
                {"size": "L", "color": "Black", "stock": 2},
                {"size": "M", "color": "Black", "stock": 3, "sku": "BH-M"},
            ],
            **overrides,
        }

    async def create(self, **overrides: Any) -> dict[str, Any]:
        response = await self.send("POST", json=self.body(**overrides))
        assert response.status_code == 201, response.text
        return response.json()

    async def get(self, product_id: str) -> dict[str, Any]:
        response = await self.send("GET", f"/{product_id}")
        assert response.status_code == 200, response.text
        return response.json()


async def open_shop(client: AsyncClient, n: int = 1) -> Shop:
    shop = Shop(client, *await brand_with_profile(client, n))
    shop.category_id = await shop.add_category("Hoodies")
    return shop


@pytest.fixture
async def shop(client: AsyncClient) -> Shop:
    return await open_shop(client)


def assert_unprocessable(response: Response, *texts: str) -> None:
    assert response.status_code == 422, response.text
    for text in texts:
        assert text in response.text


def variant(**overrides: Any) -> dict[str, Any]:
    return {"size": "S", "color": "Black", "stock": 1, **overrides}


# --- Access and ownership ---


def every_endpoint(product: dict[str, Any], body: dict[str, Any]) -> list[tuple[str, str, Any]]:
    one = f"/{product['id']}"
    one_variant = f"{one}/variants/{product['variants'][0]['id']}"
    return [
        ("POST", "", body),
        ("GET", "", None),
        ("GET", one, None),
        ("PATCH", one, {"name": "Stolen"}),
        ("DELETE", one, None),
        ("PUT", f"{one}/images", {"images": [BACK]}),
        ("POST", f"{one}/variants", variant()),
        ("PATCH", one_variant, {"stock": 0}),
        ("DELETE", one_variant, None),
    ]


async def test_dashboard_access(client: AsyncClient, shop: Shop, db: AsyncSession) -> None:
    endpoints = every_endpoint(await shop.create(), shop.body())
    buyer = await signup(client, role="user")
    no_profile = await signup(client, n=2)
    await suspend(db, shop.brand_id)

    for method, path, body in endpoints:
        for headers, status, detail in (
            ({}, 401, "Not authenticated"),
            (buyer, 403, "Insufficient permissions"),
            (no_profile, 403, "Complete your brand profile first"),
            (shop.headers, 403, "Brand is suspended"),
        ):
            response = await client.request(method, URL + path, json=body, headers=headers)
            assert (response.status_code, response.json()["detail"]) == (status, detail)


async def test_other_brands_product_is_not_found(client: AsyncClient, shop: Shop) -> None:
    product = await shop.create()
    other = await open_shop(client, n=2)
    for method, path, body in every_endpoint(product, shop.body())[2:]:
        response = await other.send(method, path, json=body)
        assert (response.status_code, response.json()["detail"]) == (404, "Product not found")
    assert await shop.get(product["id"]) == product
    assert (await other.send("GET")).json()["total"] == 0


async def test_variant_of_another_product_is_not_found(shop: Shop) -> None:
    first, second = await shop.create(), await shop.create()
    path = f"/{first['id']}/variants/{second['variants'][0]['id']}"
    for method, body in (("PATCH", {"stock": 9}), ("DELETE", None)):
        response = await shop.send(method, path, json=body)
        assert (response.status_code, response.json()["detail"]) == (404, "Variant not found")


# --- Create ---


async def test_create(shop: Shop) -> None:
    product = await shop.create(name="  Black   Hoodie ", sale_price=50, description="Warm")
    assert product["name"] == "Black Hoodie"
    assert product["category_id"] == shop.category_id
    assert (product["price"], product["sale_price"]) == ("100.00", "50.00")
    assert product["discount_percentage"] == 50
    assert product["is_active"] is True
    assert [(i["url"], i["position"]) for i in product["images"]] == [(COVER, 0), (BACK, 1)]
    # Sorted by size, not by the order in the request.
    assert [(v["size"], v["stock"], v["sku"]) for v in product["variants"]] == [
        ("M", 3, "BH-M"),
        ("L", 2, None),
    ]
    assert await shop.get(product["id"]) == product


async def test_discount_percentage_in_the_body_is_ignored(shop: Shop) -> None:
    product = await shop.create(discount_percentage=90)
    assert product["discount_percentage"] == 0
    response = await shop.send("PATCH", f"/{product['id']}", json={"discount_percentage": 90})
    assert response.json()["discount_percentage"] == 0


@pytest.mark.parametrize("price", ["850", 850, 850.0, "850.0", "850.00"])
async def test_prices_are_strings_with_two_decimals(shop: Shop, price: Any) -> None:
    product = await shop.create(price=price, sale_price="99.9")
    assert (product["price"], product["sale_price"]) == ("850.00", "99.90")


@pytest.mark.parametrize(
    "overrides",
    [
        {"price": "0"},
        {"price": "-1"},
        {"price": "10.999"},
        {"price": "100000000"},
        {"price": None},
        {"sale_price": "0"},
        {"sale_price": "100"},
        {"sale_price": "150"},
        {"name": "  "},
        {"gender": "kids"},
        {"images": []},
        {"images": [COVER] * 11},
        {"images": ["not-a-url"]},
        {"variants": []},
        {"variants": [variant(stock=-1)]},
        {"variants": [variant(size="XXXL")]},
        {"variants": [variant(color="  ")]},
        {"variants": [variant(color="Off White"), variant(color=" Off   White ")]},
    ],
)
async def test_create_invalid_input(
    shop: Shop, db: AsyncSession, overrides: dict[str, Any]
) -> None:
    assert_unprocessable(await shop.send("POST", json=shop.body(**overrides)))
    assert await db.scalar(select(func.count()).select_from(Product)) == 0


async def test_create_allows_ten_images(shop: Shop) -> None:
    assert len((await shop.create(images=[COVER] * 10))["images"]) == 10


async def test_category_must_belong_to_the_brand(client: AsyncClient, shop: Shop) -> None:
    other = await open_shop(client, n=2)
    product = await shop.create()
    for category_id in (other.category_id, str(uuid.uuid4())):
        body = shop.body(category_id=category_id)
        assert_unprocessable(await shop.send("POST", json=body), "Invalid category")
        response = await shop.send(
            "PATCH", f"/{product['id']}", json={"category_id": category_id}
        )
        assert_unprocessable(response, "Invalid category")


@pytest.mark.parametrize(
    ("main_category", "size", "allowed"),
    [
        ("shoes", "M", "Allowed sizes: 32, 33, 34"),
        ("clothes", "45", "Allowed sizes: XS, S, M, L, XL, XXL, 26, 27"),
        ("accessories", "42", "Allowed sizes: ONE_SIZE"),
    ],
)
async def test_size_must_match_main_category(
    shop: Shop, main_category: str, size: str, allowed: str
) -> None:
    body = shop.body(main_category=main_category, variants=[variant(size=size)])
    response = await shop.send("POST", json=body)
    assert_unprocessable(response, f"Size not allowed for {main_category}: {size}", allowed)


# --- Dashboard list ---


async def test_list_items(shop: Shop, engine: AsyncEngine) -> None:
    for n in range(3):
        await shop.create(name=f"Product {n}")

    statements: list[str] = []

    def record(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        page = (await shop.send("GET", params={"limit": 2})).json()
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)
    # One for the total and one for the page, whatever the number of products.
    assert sum("FROM products" in statement for statement in statements) == 2

    assert (page["total"], page["limit"], page["offset"]) == (3, 2, 0)
    assert [item["name"] for item in page["items"]] == ["Product 2", "Product 1"]
    item = page["items"][0]
    assert item["cover_image"] == COVER
    assert item["total_stock"] == 5
    assert item["price"] == "100.00"
    assert not {"images", "variants"} & item.keys()

    page = (await shop.send("GET", params={"limit": 2, "offset": 2})).json()
    assert [item["name"] for item in page["items"]] == ["Product 0"]


async def test_list_filters(shop: Shop) -> None:
    shoes_category = await shop.add_category("Sneakers")
    await shop.create(name="Black Hoodie", gender="men", sale_price="50")
    await shop.create(
        name="White Sneakers",
        category_id=shoes_category,
        gender="women",
        main_category="shoes",
        is_active=False,
        variants=[variant(size="40", stock=0)],
    )

    async def listed(**params: Any) -> list[str]:
        response = await shop.send("GET", params=params)
        assert response.status_code == 200, response.text
        assert response.json()["total"] == len(response.json()["items"])
        return [item["name"] for item in response.json()["items"]]

    hoodie, sneakers = ["Black Hoodie"], ["White Sneakers"]
    assert await listed() == sneakers + hoodie  # includes inactive, newest first
    assert await listed(category_id=shoes_category) == sneakers
    assert await listed(category_id=str(uuid.uuid4())) == []
    assert await listed(is_active=True) == hoodie
    assert await listed(is_active=False) == sneakers
    assert await listed(gender="men") == hoodie
    assert await listed(main_category="shoes") == sneakers
    assert await listed(search=" black  HOOD") == hoodie
    assert await listed(search="%") == []
    assert await listed(on_sale=True) == hoodie
    assert await listed(on_sale=False) == sneakers
    assert await listed(gender="men", main_category="shoes") == []
    assert (await shop.send("GET", params={"gender": "kids"})).status_code == 422


# --- Update ---


async def test_partial_update(shop: Shop) -> None:
    before = await shop.create(sale_price="50", description="Warm")
    path = f"/{before['id']}"

    async def patch(**body: Any) -> dict[str, Any]:
        response = await shop.send("PATCH", path, json=body)
        assert response.status_code == 200, response.text
        return response.json()

    after = await patch(name="New   name", is_active=False)
    assert after == {
        **before,
        "name": "New name",
        "is_active": False,
        "updated_at": after["updated_at"],
    }
    assert (await patch(price="200"))["discount_percentage"] == 75
    assert (await patch(sale_price="150"))["discount_percentage"] == 25
    after = await patch(sale_price=None, description=None)
    assert (after["sale_price"], after["discount_percentage"]) == (None, 0)
    assert after["description"] is None
    category_id = await shop.add_category("Winter")
    assert (await patch(category_id=category_id))["category_id"] == category_id


async def test_update_checks_the_resulting_prices(shop: Shop) -> None:
    product = await shop.create(sale_price="50")
    path = f"/{product['id']}"
    for body in ({"price": "50"}, {"price": "40"}, {"sale_price": "100"}):
        assert_unprocessable(await shop.send("PATCH", path, json=body), "must be lower than price")
    # Invalid against the old price, valid against the new one.
    response = await shop.send("PATCH", path, json={"price": "300", "sale_price": "200"})
    assert response.json()["discount_percentage"] == 33
    response = await shop.send("PATCH", path, json={"price": "40", "sale_price": None})
    assert response.json()["price"] == "40.00"


@pytest.mark.parametrize(
    "field", ["category_id", "name", "price", "gender", "main_category", "is_active"]
)
async def test_update_rejects_null(shop: Shop, field: str) -> None:
    product = await shop.create()
    response = await shop.send("PATCH", f"/{product['id']}", json={field: None})
    assert_unprocessable(response, f"{field} cannot be null")


async def test_main_category_change_is_blocked_by_existing_variants(shop: Shop) -> None:
    product = await shop.create(
        variants=[variant(size="M"), variant(size="36"), variant(size="30", color="Blue")]
    )
    path = f"/{product['id']}"
    response = await shop.send("PATCH", path, json={"main_category": "shoes"})
    assert_unprocessable(response, "not allowed for shoes: M / Black, 30 / Blue.")
    assert "36 / Black" not in response.text

    jeans = await shop.create(variants=[variant(size="36")])  # valid for both
    response = await shop.send("PATCH", f"/{jeans['id']}", json={"main_category": "shoes"})
    assert response.json()["main_category"] == "shoes"


# --- Images ---


async def test_replace_images(shop: Shop) -> None:
    product = await shop.create()
    path = f"/{product['id']}/images"
    new = "https://cdn.example.com/new.png"

    response = await shop.send("PUT", path, json={"images": [BACK, new, COVER]})
    assert response.status_code == 200
    images = [(image["url"], image["position"]) for image in response.json()["images"]]
    assert images == [(BACK, 0), (new, 1), (COVER, 2)]
    assert (await shop.send("GET")).json()["items"][0]["cover_image"] == BACK

    for urls in ([], [COVER] * 11, ["nope"]):
        assert_unprocessable(await shop.send("PUT", path, json={"images": urls}))
    assert len((await shop.get(product["id"]))["images"]) == 3


# --- Variants ---


async def test_add_variant(shop: Shop) -> None:
    product = await shop.create()
    path = f"/{product['id']}/variants"
    body = variant(color="  Off   White ", sku="X")
    response = await shop.send("POST", path, json=body)
    assert response.status_code == 201
    added = response.json()
    assert added == {"id": added["id"], **body, "color": "Off White"}
    assert added in (await shop.get(product["id"]))["variants"]

    response = await shop.send("POST", path, json=body)
    assert_conflict(response, "A variant with this size and color already exists")
    response = await shop.send("POST", path, json=variant(size="45"))
    assert_unprocessable(response, "Size not allowed for clothes: 45")


async def test_update_variant(shop: Shop) -> None:
    product = await shop.create()
    medium = product["variants"][0]
    await shop.send("POST", f"/{product['id']}/variants", json=variant(size="M", color="Red"))
    path = f"/{product['id']}/variants/{medium['id']}"

    response = await shop.send("PATCH", path, json={"stock": 0})
    assert response.json() == {**medium, "stock": 0}
    response = await shop.send("PATCH", path, json={"sku": None, "color": " Dark  Blue"})
    assert response.json() == {**medium, "stock": 0, "sku": None, "color": "Dark Blue"}

    response = await shop.send("PATCH", path, json={"color": "Red"})
    assert_conflict(response, "A variant with this size and color already exists")
    response = await shop.send("PATCH", path, json={"size": "L"})
    assert_unprocessable(response, "size cannot be changed")
    for body in ({"stock": -1}, {"stock": None}, {"color": None}):
        assert_unprocessable(await shop.send("PATCH", path, json=body))


async def test_last_variant_cannot_be_deleted(shop: Shop) -> None:
    product = await shop.create()
    first, last = [f"/{product['id']}/variants/{v['id']}" for v in product["variants"]]
    assert (await shop.send("DELETE", first)).status_code == 204
    response = await shop.send("DELETE", last)
    assert_unprocessable(response, "A product must keep at least one variant")
    assert len((await shop.get(product["id"]))["variants"]) == 1


async def test_simultaneous_deletes_keep_one_variant(shop: Shop, db: AsyncSession) -> None:
    product = await shop.create()

    # Hold the product's row lock, so that both requests are in progress together.
    await db.execute(
        select(Product).where(Product.id == uuid.UUID(product["id"])).with_for_update()
    )
    requests = [
        asyncio.create_task(shop.send("DELETE", f"/{product['id']}/variants/{v['id']}"))
        for v in product["variants"]
    ]
    finished, _ = await asyncio.wait(requests, timeout=0.5)
    assert not finished, "deleting a variant must wait for the product's lock"

    await db.rollback()
    responses = await asyncio.gather(*requests)
    assert sorted(response.status_code for response in responses) == [204, 422]


# --- Delete ---


async def test_delete_cascades(shop: Shop, db: AsyncSession) -> None:
    product = await shop.create()
    response = await shop.send("DELETE", f"/{product['id']}")
    assert (response.status_code, response.content) == (204, b"")
    assert (await shop.send("GET", f"/{product['id']}")).status_code == 404
    assert (await shop.send("DELETE", f"/{product['id']}")).status_code == 404
    for model in (Product, ProductImage, ProductVariant):
        assert await db.scalar(select(func.count()).select_from(model)) == 0


# --- Public ---


async def test_public_list(client: AsyncClient, shop: Shop, db: AsyncSession) -> None:
    await shop.create(name="Hidden", is_active=False)
    await shop.create(name="Sold out", gender="women", variants=[variant(stock=0)])
    product = await shop.create(
        name="Jeans",
        gender="men",
        sale_price="75",
        variants=[
            variant(size="32", color="Blue"),
            variant(size="XL"),
            variant(size="S"),
            variant(size="32", color="Black"),
            variant(size="28"),
            variant(size="M", stock=0),
        ],
    )
    url = f"/brands/{shop.brand_id}/products"

    page = (await client.get(url)).json()
    assert page["total"] == 2
    assert page["items"][0] == {
        "id": product["id"],
        "name": "Jeans",
        "cover_image": COVER,
        "price": "100.00",
        "sale_price": "75.00",
        "discount_percentage": 25,
        "available_sizes": ["S", "XL", "28", "32"],  # in stock, unique, smallest first
    }
    assert page["items"][1]["available_sizes"] == []

    async def listed(**params: Any) -> list[str]:
        response = await client.get(url, params=params)
        return [item["name"] for item in response.json()["items"]]

    assert await listed(limit=1, offset=1) == ["Sold out"]
    assert await listed(gender="men") == ["Jeans"]
    assert await listed(on_sale=False) == ["Sold out"]
    assert await listed(main_category="shoes") == []
    assert await listed(category_id=shop.category_id) == ["Jeans", "Sold out"]

    await suspend(db, shop.brand_id)
    assert (await client.get(url)).status_code == 404
    assert (await client.get(f"/brands/{uuid.uuid4()}/products")).status_code == 404


async def test_public_detail(client: AsyncClient, shop: Shop, db: AsyncSession) -> None:
    await client.patch("/brands/me", json={"return_policy": "14 days"}, headers=shop.headers)
    variants = [variant(size="M", stock=7, sku="SECRET"), variant(size="L", stock=0)]
    product = await shop.create(variants=variants, sale_price="50")
    url = f"/products/{product['id']}"

    body = (await client.get(url)).json()
    assert body["brand"] == {
        "id": shop.brand_id,
        "name": "Brand 1",
        "logo_url": None,
        "return_policy": "14 days",
    }
    assert (body["price"], body["discount_percentage"]) == ("100.00", 50)
    assert [image["url"] for image in body["images"]] == [COVER, BACK]
    assert [(v["size"], v["in_stock"]) for v in body["variants"]] == [("M", True), ("L", False)]
    assert all(v.keys() == {"id", "size", "color", "in_stock"} for v in body["variants"])
    assert not {"is_active", "brand_id", "created_at"} & body.keys()

    await shop.send("PATCH", f"/{product['id']}", json={"is_active": False})
    assert (await client.get(url)).status_code == 404
    await shop.send("PATCH", f"/{product['id']}", json={"is_active": True})
    assert (await client.get(url)).status_code == 200
    await suspend(db, shop.brand_id)
    assert (await client.get(url)).status_code == 404
    assert (await client.get(f"/products/{uuid.uuid4()}")).status_code == 404
