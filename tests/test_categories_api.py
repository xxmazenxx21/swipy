import uuid
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.modules.products.models import Gender, MainCategory, Product
from tests.helpers import Headers, assert_conflict, brand_with_profile, signup, suspend

URL = "/brands/me/categories"
IMAGE = "https://cdn.example.com/c.png"


async def create(
    client: AsyncClient, headers: Headers, name: str, **fields: Any
) -> dict[str, Any]:
    body = {"name": name, "image_url": IMAGE, **fields}
    response = await client.post(URL, json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def names(client: AsyncClient, headers: Headers) -> list[str]:
    return [c["name"] for c in (await client.get(URL, headers=headers)).json()]


async def add_products(db: AsyncSession, brand_id: str, category_id: str, count: int) -> None:
    db.add_all(
        Product(
            brand_id=uuid.UUID(brand_id),
            category_id=uuid.UUID(category_id),
            name=f"Product {n}",
            price=Decimal("100"),
            gender=Gender.UNISEX,
            main_category=MainCategory.CLOTHES,
        )
        for n in range(count)
    )
    await db.commit()


# --- Access ---


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "", {"name": "Hoodies", "image_url": IMAGE}),
        ("GET", "", None),
        ("GET", f"/{uuid.uuid4()}", None),
        ("PATCH", f"/{uuid.uuid4()}", {"name": "Hoodies"}),
        ("DELETE", f"/{uuid.uuid4()}", None),
        ("PUT", "/order", {"category_ids": []}),
    ],
)
async def test_dashboard_requires_an_active_brand(
    client: AsyncClient, db: AsyncSession, method: str, path: str, body: Any
) -> None:
    async def send(headers: Headers | None = None) -> tuple[int, str]:
        response = await client.request(method, URL + path, json=body, headers=headers)
        return response.status_code, response.json()["detail"]

    assert (await send())[0] == 401
    assert (await send(await signup(client, role="user")))[0] == 403
    assert await send(await signup(client, n=2)) == (403, "Complete your brand profile first")
    headers, brand_id = await brand_with_profile(client)
    await suspend(db, brand_id)
    assert await send(headers) == (403, "Brand is suspended")


# --- Create ---


async def test_create(client: AsyncClient) -> None:
    headers, _ = await brand_with_profile(client)
    category = await create(client, headers, "  Summer   collection ")
    assert category["name"] == "Summer collection"
    assert category["image_url"] == IMAGE
    assert category["position"] == 0
    assert category["products_count"] == 0
    response = await client.get(f"{URL}/{category['id']}", headers=headers)
    assert response.json() == category


async def test_default_position_goes_after_the_last(client: AsyncClient) -> None:
    headers, _ = await brand_with_profile(client)
    other_headers, _ = await brand_with_profile(client, n=2)
    await create(client, other_headers, "Other", position=50)  # another brand does not count

    assert (await create(client, headers, "A"))["position"] == 0
    assert (await create(client, headers, "B"))["position"] == 1
    assert (await create(client, headers, "C", position=7))["position"] == 7
    assert (await create(client, headers, "D"))["position"] == 8


async def test_duplicate_name(client: AsyncClient) -> None:
    headers, _ = await brand_with_profile(client)
    await create(client, headers, "Summer collection")
    shirts = await create(client, headers, "Shirts")

    body = {"name": " Summer  collection", "image_url": IMAGE}
    response = await client.post(URL, json=body, headers=headers)
    assert_conflict(response, "Category name already exists")
    response = await client.patch(
        f"{URL}/{shirts['id']}", json={"name": "Summer collection"}, headers=headers
    )
    assert_conflict(response, "Category name already exists")

    other_headers, _ = await brand_with_profile(client, n=2)
    await create(client, other_headers, "Summer collection")  # fine for another brand


async def test_duplicate_name_ignores_case(client: AsyncClient) -> None:
    headers, _ = await brand_with_profile(client)
    hoodies = await create(client, headers, "Hoodies")
    shirts = await create(client, headers, "Shirts")

    body = {"name": "hoodies", "image_url": IMAGE}
    response = await client.post(URL, json=body, headers=headers)
    assert_conflict(response, "Category name already exists")
    response = await client.patch(
        f"{URL}/{shirts['id']}", json={"name": "HOODIES"}, headers=headers
    )
    assert_conflict(response, "Category name already exists")
    # A category can change the case of its own name.
    response = await client.patch(
        f"{URL}/{hoodies['id']}", json={"name": "HOODIES"}, headers=headers
    )
    assert response.json()["name"] == "HOODIES"


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": "   "},
        {"name": None},
        {"name": "a" * 101},
        {"image_url": None},
        {"image_url": "not-a-url"},
        {"position": -1},
        {"position": 10**12},
    ],
)
async def test_invalid_input(client: AsyncClient, overrides: dict[str, Any]) -> None:
    headers, _ = await brand_with_profile(client)
    body = {"name": "Hoodies", "image_url": IMAGE, **overrides}
    assert (await client.post(URL, json=body, headers=headers)).status_code == 422
    category = await create(client, headers, "Hoodies")
    response = await client.patch(f"{URL}/{category['id']}", json=overrides, headers=headers)
    assert response.status_code == 422


async def test_image_is_required(client: AsyncClient) -> None:
    headers, _ = await brand_with_profile(client)
    response = await client.post(URL, json={"name": "Hoodies"}, headers=headers)
    assert response.status_code == 422


# --- List ---


async def test_list_order_and_products_count(
    client: AsyncClient, db: AsyncSession, engine: AsyncEngine
) -> None:
    headers, brand_id = await brand_with_profile(client)
    last = await create(client, headers, "Last", position=5)
    await create(client, headers, "First", position=1)
    middle = await create(client, headers, "Middle", position=3)
    await add_products(db, brand_id, last["id"], 2)
    await add_products(db, brand_id, middle["id"], 1)
    other_headers, other_id = await brand_with_profile(client, n=2)
    other = await create(client, other_headers, "Other")
    await add_products(db, other_id, other["id"], 4)

    statements: list[str] = []

    def record(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        response = await client.get(URL, headers=headers)
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)

    assert [(c["name"], c["products_count"]) for c in response.json()] == [
        ("First", 0),
        ("Middle", 1),
        ("Last", 2),
    ]
    assert sum("brand_categories" in statement for statement in statements) == 1  # no N+1
    detail = await client.get(f"{URL}/{last['id']}", headers=headers)
    assert detail.json()["products_count"] == 2


# --- Update ---


async def test_update(client: AsyncClient, db: AsyncSession) -> None:
    headers, brand_id = await brand_with_profile(client)
    before = await create(client, headers, "Hoodies")
    await add_products(db, brand_id, before["id"], 1)

    response = await client.patch(
        f"{URL}/{before['id']}", json={"name": " Warm   hoodies "}, headers=headers
    )
    assert response.status_code == 200
    after = response.json()
    assert after == {
        **before,
        "name": "Warm hoodies",
        "products_count": 1,
        "updated_at": after["updated_at"],
    }

    changes = {"image_url": "https://cdn.example.com/new.png", "position": 4}
    response = await client.patch(f"{URL}/{before['id']}", json=changes, headers=headers)
    assert response.json().items() >= changes.items()
    assert response.json()["name"] == "Warm hoodies"


# --- Ownership ---


async def test_other_brands_category_is_not_found(client: AsyncClient) -> None:
    headers_a, _ = await brand_with_profile(client, n=1)
    headers_b, _ = await brand_with_profile(client, n=2)
    category = await create(client, headers_b, "Hoodies")

    for category_id in (category["id"], uuid.uuid4()):  # same answer as a missing one
        for method, body in (("GET", None), ("PATCH", {"name": "Stolen"}), ("DELETE", None)):
            response = await client.request(
                method, f"{URL}/{category_id}", json=body, headers=headers_a
            )
            assert response.status_code == 404
            assert response.json()["detail"] == "Category not found"

    response = await client.get(f"{URL}/{category['id']}", headers=headers_b)
    assert response.json() == category


# --- Delete ---


async def test_delete(client: AsyncClient, db: AsyncSession) -> None:
    headers, brand_id = await brand_with_profile(client)
    empty = await create(client, headers, "Empty")
    used = await create(client, headers, "Used")
    await add_products(db, brand_id, used["id"], 1)

    response = await client.delete(f"{URL}/{used['id']}", headers=headers)
    assert_conflict(response, "Category has products. Move or delete them first")
    response = await client.delete(f"{URL}/{empty['id']}", headers=headers)
    assert (response.status_code, response.content) == (204, b"")
    assert await names(client, headers) == ["Used"]


# --- Reorder ---


async def test_reorder(client: AsyncClient) -> None:
    headers, _ = await brand_with_profile(client)
    ids = {name: (await create(client, headers, name))["id"] for name in "ABC"}

    order = [ids["C"], ids["A"], ids["B"]]
    response = await client.put(f"{URL}/order", json={"category_ids": order}, headers=headers)
    assert response.status_code == 200
    assert [(c["name"], c["position"]) for c in response.json()] == [("C", 0), ("A", 1), ("B", 2)]
    assert await names(client, headers) == ["C", "A", "B"]


async def test_reorder_needs_exactly_the_brands_categories(client: AsyncClient) -> None:
    headers, _ = await brand_with_profile(client)
    a, b = [(await create(client, headers, name))["id"] for name in "AB"]
    other_headers, _ = await brand_with_profile(client, n=2)
    foreign = (await create(client, other_headers, "Other"))["id"]

    for order in (
        [b],  # missing
        [],
        [b, a, str(uuid.uuid4())],  # extra
        [b, a, a],  # duplicate
        [b, b],  # duplicate hiding a missing one
        [b, a, foreign],
        [b, foreign],
    ):
        response = await client.put(
            f"{URL}/order", json={"category_ids": order}, headers=headers
        )
        assert response.status_code == 422, order
    assert await names(client, headers) == ["A", "B"]


# --- Public ---


async def test_public_list(client: AsyncClient, db: AsyncSession) -> None:
    headers, brand_id = await brand_with_profile(client)
    second = await create(client, headers, "Second", position=2)
    first = await create(client, headers, "First", position=1)

    response = await client.get(f"/brands/{brand_id}/categories")
    assert response.status_code == 200
    assert response.json() == [
        {"id": c["id"], "name": c["name"], "image_url": IMAGE, "position": c["position"]}
        for c in (first, second)
    ]

    await suspend(db, brand_id)
    assert (await client.get(f"/brands/{brand_id}/categories")).status_code == 404
    assert (await client.get(f"/brands/{uuid.uuid4()}/categories")).status_code == 404
