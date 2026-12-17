import asyncio
import uuid
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RefreshToken, User
from tests.helpers import COVER, Headers, admin, open_shop, signup

LOGIN = {"email": "user1@example.com", "password": "secret123"}


@pytest.fixture
async def admin_headers(client: AsyncClient, db: AsyncSession) -> Headers:
    return await admin(client, db)


async def patch(client: AsyncClient, path: str, body: Any, headers: Headers) -> dict[str, Any]:
    response = await client.patch(f"/admin{path}", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def listed(
    client: AsyncClient, path: str, headers: Headers, field: str = "name", **params: Any
) -> list[Any]:
    response = await client.get(f"/admin{path}", params=params, headers=headers)
    assert response.status_code == 200, response.text
    page = response.json()
    assert page.keys() == {"items", "total", "limit", "offset"}
    return [item[field] for item in page["items"]]


def assert_error(response: Response, status: int, text: str) -> None:
    assert response.status_code == status, response.text
    assert text in response.text


# --- Access ---


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/brands", None),
        ("PATCH", f"/brands/{uuid.uuid4()}/status", {"is_active": True}),
        ("GET", "/products", None),
        ("PATCH", f"/products/{uuid.uuid4()}/visibility", {"hidden": False}),
        ("GET", "/users", None),
        ("PATCH", f"/users/{uuid.uuid4()}/status", {"is_active": True}),
    ],
)
async def test_admin_only(
    client: AsyncClient, admin_headers: Headers, method: str, path: str, body: Any
) -> None:
    async def send(headers: Headers) -> int:
        url = f"/admin{path}"
        return (await client.request(method, url, json=body, headers=headers)).status_code

    assert await send({}) == 401
    assert await send(await signup(client, role="user")) == 403
    assert await send(await signup(client, role="brand")) == 403
    assert await send(admin_headers) == (200 if method == "GET" else 404)


# --- Brands ---


async def test_list_brands(client: AsyncClient, admin_headers: Headers) -> None:
    first, second = await open_shop(client, 1), await open_shop(client, 2)
    await first.create()
    await first.create(is_active=False)
    await patch(
        client,
        f"/brands/{second.brand_id}/status",
        {"is_active": False, "reason": "Fake products"},
        admin_headers,
    )

    response = await client.get("/admin/brands", headers=admin_headers)
    page = response.json()
    assert page["total"] == 2
    item = page["items"][1]
    assert item["id"] == first.brand_id
    assert item["owner_email"] == "brand1@example.com"
    assert item["owner_phone"] == "+201000000001"
    assert item["address"] == "Zamalek, Cairo"
    assert {"latitude", "longitude"} <= item.keys()
    assert item["products_count"] == 2

    assert await listed(client, "/brands", admin_headers) == ["Brand 2", "Brand 1"]
    assert await listed(client, "/brands", admin_headers, is_active=True) == ["Brand 1"]
    assert await listed(client, "/brands", admin_headers, is_active=False) == ["Brand 2"]
    assert await listed(client, "/brands", admin_headers, search="BRAND  1") == ["Brand 1"]
    assert await listed(client, "/brands", admin_headers, limit=1, offset=1) == ["Brand 1"]


async def test_suspend_and_reactivate_brand(client: AsyncClient, admin_headers: Headers) -> None:
    shop = await open_shop(client)
    product = await shop.create()
    path = f"/brands/{shop.brand_id}/status"
    public_urls = [
        f"/brands/{shop.brand_id}",
        f"/brands/{shop.brand_id}/categories",
        f"/brands/{shop.brand_id}/products",
        f"/products/{product['id']}",
    ]

    suspended = await patch(
        client, path, {"is_active": False, "reason": " Fake products "}, admin_headers
    )
    assert suspended["is_active"] is False
    assert suspended["suspension_reason"] == "Fake products"
    assert suspended["products_count"] == 1
    assert (await client.get("/brands")).json()["items"] == []
    for url in public_urls:
        assert (await client.get(url)).status_code == 404

    # The dashboard can show why, and nothing else works.
    mine = (await client.get("/brands/me", headers=shop.headers)).json()
    assert (mine["is_active"], mine["suspension_reason"]) == (False, "Fake products")
    assert_error(await shop.send("GET"), 403, "Brand is suspended")

    active = await patch(client, path, {"is_active": True, "reason": "ignored"}, admin_headers)
    assert (active["is_active"], active["suspension_reason"]) == (True, None)
    for url in public_urls:
        assert (await client.get(url)).status_code == 200


# --- Products ---


async def test_list_products(client: AsyncClient, admin_headers: Headers) -> None:
    first, second = await open_shop(client, 1), await open_shop(client, 2)
    await first.create(name="Hoodie", sale_price="50")
    await first.create(name="Jeans", is_active=False)
    cap = await second.create(name="Cap")
    await patch(
        client,
        f"/products/{cap['id']}/visibility",
        {"hidden": True, "reason": "Bad photos"},
        admin_headers,
    )

    page = (await client.get("/admin/products", headers=admin_headers)).json()
    assert page["total"] == 3
    item = page["items"][2]
    assert item["brand_name"] == "Brand 1"
    assert item["cover_image"] == COVER
    assert (item["price"], item["sale_price"]) == ("100.00", "50.00")
    assert (item["hidden_by_admin"], item["hidden_reason"]) == (False, None)

    for params, names in (
        ({}, ["Cap", "Jeans", "Hoodie"]),
        ({"brand_id": first.brand_id}, ["Jeans", "Hoodie"]),
        ({"is_active": True}, ["Cap", "Hoodie"]),
        ({"is_active": False}, ["Jeans"]),
        ({"hidden_by_admin": True}, ["Cap"]),
        ({"hidden_by_admin": False}, ["Jeans", "Hoodie"]),
        ({"search": "hood"}, ["Hoodie"]),
    ):
        assert await listed(client, "/products", admin_headers, **params) == names


async def test_hide_and_unhide_product(client: AsyncClient, admin_headers: Headers) -> None:
    shop = await open_shop(client)
    product = await shop.create()
    path = f"/products/{product['id']}/visibility"
    detail_url, list_url = f"/products/{product['id']}", f"/brands/{shop.brand_id}/products"

    hidden = await patch(client, path, {"hidden": True, "reason": "Copyright"}, admin_headers)
    assert (hidden["hidden_by_admin"], hidden["hidden_reason"]) == (True, "Copyright")
    assert hidden["is_active"] is True  # the brand's own switch does not move

    assert (await client.get(detail_url)).status_code == 404
    assert (await client.get(list_url)).json()["total"] == 0

    # The brand still sees it, with the reason, and cannot undo it.
    [item] = (await shop.send("GET")).json()["items"]
    mine = await shop.get(product["id"])
    for seen in (item, mine):
        assert (seen["hidden_by_admin"], seen["hidden_reason"]) == (True, "Copyright")
    body = {"hidden_by_admin": False, "hidden_reason": None, "is_active": True}
    response = await shop.send("PATCH", f"/{product['id']}", json=body)
    assert response.json()["hidden_by_admin"] is True
    assert response.json()["hidden_reason"] == "Copyright"
    assert (await client.get(detail_url)).status_code == 404

    shown = await patch(client, path, {"hidden": False}, admin_headers)
    assert (shown["hidden_by_admin"], shown["hidden_reason"]) == (False, None)
    assert (await client.get(detail_url)).status_code == 200
    assert (await client.get(list_url)).json()["total"] == 1


async def test_brand_cannot_create_a_product_already_hidden_or_approved(
    client: AsyncClient,
) -> None:
    shop = await open_shop(client)
    product = await shop.create(hidden_by_admin=True, hidden_reason="x")
    assert (product["hidden_by_admin"], product["hidden_reason"]) == (False, None)


# --- Users ---


async def test_list_users(client: AsyncClient, admin_headers: Headers) -> None:
    await signup(client, role="user")
    await signup(client, role="brand")
    users = (await client.get("/admin/users", headers=admin_headers)).json()["items"]
    buyer = next(user for user in users if user["role"] == "user")
    assert "password_hash" not in buyer
    await patch(
        client, f"/users/{buyer['id']}/status", {"is_active": False, "reason": "x"}, admin_headers
    )

    for params, emails in (
        ({}, ["brand1@example.com", "user1@example.com", "admin1@example.com"]),
        ({"role": "brand"}, ["brand1@example.com"]),
        ({"is_active": False}, ["user1@example.com"]),
        ({"is_active": True}, ["brand1@example.com", "admin1@example.com"]),
        ({"search": "USER1@"}, ["user1@example.com"]),
        ({"search": "mona  ali"}, ["brand1@example.com", "user1@example.com"]),
        ({"search": "01100000001"}, ["user1@example.com"]),  # as people type it
        ({"search": "+201000000001"}, ["brand1@example.com"]),
        ({"role": "user", "is_active": True}, []),
    ):
        assert await listed(client, "/users", admin_headers, "email", **params) == emails


async def test_suspend_and_reactivate_user(
    client: AsyncClient, db: AsyncSession, admin_headers: Headers
) -> None:
    headers = await signup(client, role="user")
    user = (await client.get("/auth/me", headers=headers)).json()
    tokens = (await client.post("/auth/login", json=LOGIN)).json()
    path = f"/users/{user['id']}/status"

    suspended = await patch(client, path, {"is_active": False, "reason": "Spam"}, admin_headers)
    assert (suspended["is_active"], suspended["suspension_reason"]) == (False, "Spam")
    assert suspended["brand"] is None

    sessions = await db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == uuid.UUID(user["id"]))
    )
    assert [session.revoked_at is not None for session in sessions] == [True, True]
    assert_error(await client.post("/auth/login", json=LOGIN), 403, "Account is inactive")
    assert (await client.get("/auth/me", headers=headers)).status_code == 403
    refresh = {"refresh_token": tokens["refresh_token"]}
    assert (await client.post("/auth/refresh", json=refresh)).status_code == 401

    active = await patch(client, path, {"is_active": True}, admin_headers)
    assert (active["is_active"], active["suspension_reason"]) == (True, None)
    assert (await client.post("/auth/login", json=LOGIN)).status_code == 200
    # The old sessions stay closed.
    assert (await client.post("/auth/refresh", json=refresh)).status_code == 401


async def test_suspending_a_user_suspends_their_brand(
    client: AsyncClient, admin_headers: Headers
) -> None:
    shop, other = await open_shop(client, 1), await open_shop(client, 2)
    product = await shop.create()
    user = (await client.get("/auth/me", headers=shop.headers)).json()
    path = f"/users/{user['id']}/status"

    body = {"is_active": False, "reason": "Fraud"}
    suspended = await patch(client, path, body, admin_headers)
    brand = {"id": shop.brand_id, "name": "Brand 1"}
    closed = {**brand, "is_active": False, "suspension_reason": "Fraud"}
    assert suspended["is_active"] is False
    assert suspended["brand"] == closed
    for url in (f"/brands/{shop.brand_id}", f"/products/{product['id']}"):
        assert (await client.get(url)).status_code == 404
    assert (await client.get(f"/brands/{other.brand_id}")).status_code == 200

    # Reactivating the user leaves the brand suspended, until the admin decides.
    active = await patch(client, path, {"is_active": True}, admin_headers)
    assert (active["is_active"], active["suspension_reason"]) == (True, None)
    assert active["brand"] == closed
    login = {"email": user["email"], "password": "secret123"}
    token = (await client.post("/auth/login", json=login)).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    mine = (await client.get("/brands/me", headers=headers)).json()
    assert (mine["is_active"], mine["suspension_reason"]) == (False, "Fraud")
    assert (await client.get(f"/brands/{shop.brand_id}")).status_code == 404

    await patch(client, f"/brands/{shop.brand_id}/status", {"is_active": True}, admin_headers)
    assert (await client.get(f"/brands/{shop.brand_id}")).status_code == 200


async def test_brand_stays_suspended_while_its_owner_is(
    client: AsyncClient, admin_headers: Headers
) -> None:
    shop = await open_shop(client)
    user = (await client.get("/auth/me", headers=shop.headers)).json()
    user_path, brand_path = f"/users/{user['id']}/status", f"/brands/{shop.brand_id}/status"
    await patch(client, user_path, {"is_active": False, "reason": "Fraud"}, admin_headers)

    response = await client.patch(
        f"/admin{brand_path}", json={"is_active": True}, headers=admin_headers
    )
    assert response.status_code == 422
    assert response.json() == {"detail": "Reactivate the owner account first"}
    brand = (await client.get("/admin/brands", headers=admin_headers)).json()["items"][0]
    assert (brand["is_active"], brand["suspension_reason"]) == (False, "Fraud")

    # Suspending is still allowed, for example to change the reason.
    body = {"is_active": False, "reason": "Fake products"}
    brand = await patch(client, brand_path, body, admin_headers)
    assert brand["suspension_reason"] == "Fake products"

    await patch(client, user_path, {"is_active": True}, admin_headers)
    brand = await patch(client, brand_path, {"is_active": True}, admin_headers)
    assert (brand["is_active"], brand["suspension_reason"]) == (True, None)


async def test_brand_reactivation_waits_for_owner_suspension(
    client: AsyncClient, db: AsyncSession, admin_headers: Headers
) -> None:
    shop = await open_shop(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=shop.headers)).json()["id"])

    # The owner is being suspended, but that is not committed yet.
    owner = await db.scalar(select(User).where(User.id == user_id).with_for_update())
    assert owner is not None
    owner.is_active = False
    await db.flush()
    url = f"/admin/brands/{shop.brand_id}/status"
    request = asyncio.create_task(
        client.patch(url, json={"is_active": True}, headers=admin_headers)
    )
    finished, _ = await asyncio.wait([request], timeout=0.5)
    assert not finished, "reactivating a brand must wait for the owner's lock"

    await db.commit()
    assert_error(await request, 422, "Reactivate the owner account first")


async def test_suspending_a_brand_does_not_suspend_its_owner(
    client: AsyncClient, admin_headers: Headers
) -> None:
    shop = await open_shop(client)
    body = {"is_active": False, "reason": "Fake products"}
    await patch(client, f"/brands/{shop.brand_id}/status", body, admin_headers)
    assert (await client.get("/auth/me", headers=shop.headers)).json()["is_active"] is True


async def test_admins_cannot_be_suspended(
    client: AsyncClient, db: AsyncSession, admin_headers: Headers
) -> None:
    other = await admin(client, db, n=2)
    for headers in (admin_headers, other):  # themselves, and another admin
        target = (await client.get("/auth/me", headers=headers)).json()["id"]
        response = await client.patch(
            f"/admin/users/{target}/status",
            json={"is_active": False, "reason": "x"},
            headers=admin_headers,
        )
        assert_error(response, 422, "Admin accounts cannot be suspended")
        assert (await client.get("/auth/me", headers=headers)).status_code == 200


# --- Reason ---


@pytest.mark.parametrize("reason", [{}, {"reason": None}, {"reason": "   "}])
async def test_reason_is_required(
    client: AsyncClient, admin_headers: Headers, reason: dict[str, Any]
) -> None:
    shop = await open_shop(client)
    product = await shop.create()
    owner = (await client.get("/auth/me", headers=shop.headers)).json()["id"]
    for path, body in (
        (f"/brands/{shop.brand_id}/status", {"is_active": False}),
        (f"/products/{product['id']}/visibility", {"hidden": True}),
        (f"/users/{owner}/status", {"is_active": False}),
    ):
        response = await client.patch(
            f"/admin{path}", json={**body, **reason}, headers=admin_headers
        )
        assert response.status_code == 422
    assert (await client.get(f"/products/{product['id']}")).status_code == 200
