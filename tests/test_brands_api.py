import uuid
from typing import Annotated, Any

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.main import app
from app.modules.brands.dependencies import get_current_brand
from app.modules.brands.models import Brand
from tests.helpers import PROFILE, assert_conflict, create_brand, signup, suspend

FULL_PROFILE = {
    **PROFILE,
    "logo_url": "https://cdn.example.com/logo.png",
    "description": "Handmade basics",
    "latitude": 30.0444,
    "longitude": 31.2357,
    "return_policy": "14 days",
    "shipping_method": "self",
}


# --- Access ---


@pytest.mark.parametrize("method", ["POST", "GET", "PATCH"])
async def test_my_brand_requires_the_brand_role(client: AsyncClient, method: str) -> None:
    body = None if method == "GET" else PROFILE
    assert (await client.request(method, "/brands/me", json=body)).status_code == 401
    buyer = await signup(client, role="user")
    response = await client.request(method, "/brands/me", json=body, headers=buyer)
    assert response.status_code == 403


# --- Create ---


async def test_create_profile(client: AsyncClient) -> None:
    headers = await signup(client)
    me = (await client.get("/auth/me", headers=headers)).json()

    response = await client.post("/brands/me", json=FULL_PROFILE, headers=headers)
    assert response.status_code == 201
    brand = response.json()
    assert brand.items() >= FULL_PROFILE.items()
    assert brand["user_id"] == me["id"]
    assert brand["is_active"] is True
    assert (await client.get("/brands/me", headers=headers)).json() == brand


async def test_create_profile_with_required_fields_only(client: AsyncClient) -> None:
    brand = await create_brand(client, "Cairo Threads", 1)
    assert brand["shipping_method"] == "platform"
    assert brand["logo_url"] is None
    assert brand["latitude"] is None


async def test_second_profile_rejected(client: AsyncClient) -> None:
    headers = await signup(client)
    await client.post("/brands/me", json=PROFILE, headers=headers)
    for name in ("Another Name", PROFILE["name"]):
        response = await client.post("/brands/me", json={**PROFILE, "name": name}, headers=headers)
        assert_conflict(response, "Brand profile already exists")


async def test_duplicate_name_rejected(client: AsyncClient) -> None:
    await create_brand(client, "Cairo Threads", 1)
    second = await signup(client, n=2)
    response = await client.post(
        "/brands/me", json={**PROFILE, "name": " cairo   THREADS "}, headers=second
    )
    assert_conflict(response, "Brand name already taken")


async def test_conflict_is_not_confused_by_a_constraint_name_in_the_input(
    client: AsyncClient,
) -> None:
    await create_brand(client, "uq_brands_user_id", 1)
    second = await signup(client, n=2)
    response = await client.post(
        "/brands/me", json={**PROFILE, "name": "uq_brands_user_id"}, headers=second
    )
    assert_conflict(response, "Brand name already taken")


async def test_name_is_normalized(client: AsyncClient) -> None:
    headers = await signup(client)
    response = await client.post(
        "/brands/me", json={**PROFILE, "name": "  Cairo   Threads "}, headers=headers
    )
    assert response.json()["name"] == "Cairo Threads"
    response = await client.patch("/brands/me", json={"name": " Giza \t Wear"}, headers=headers)
    assert response.json()["name"] == "Giza Wear"


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": None},
        {"name": "   "},
        {"name": "a\x00b"},
        {"name": "\x1f"},
        {"address": ""},
        {"latitude": 30.0},
        {"longitude": 31.0},
        {"latitude": 91, "longitude": 31},
        {"shipping_method": "drone"},
        {"logo_url": "javascript:alert(1)"},
    ],
)
async def test_invalid_input(client: AsyncClient, overrides: dict[str, Any]) -> None:
    headers = await signup(client)
    body = {**PROFILE, **overrides}
    assert (await client.post("/brands/me", json=body, headers=headers)).status_code == 422
    # The same values are rejected on update.
    await client.post("/brands/me", json=PROFILE, headers=headers)
    assert (await client.patch("/brands/me", json=overrides, headers=headers)).status_code == 422


# --- Read and update ---


async def test_profile_not_found_before_creating(client: AsyncClient) -> None:
    headers = await signup(client)
    for response in (
        await client.get("/brands/me", headers=headers),
        await client.patch("/brands/me", json={"description": "x"}, headers=headers),
    ):
        assert response.status_code == 404
        assert response.json()["detail"] == "Brand profile not found"


async def test_partial_update(client: AsyncClient) -> None:
    headers = await signup(client)
    before = (await client.post("/brands/me", json=FULL_PROFILE, headers=headers)).json()

    changes = {"description": "New text", "shipping_method": "platform"}
    response = await client.patch("/brands/me", json=changes, headers=headers)
    assert response.status_code == 200
    after = response.json()
    assert after["updated_at"] > before["updated_at"]
    assert after == {**before, **changes, "updated_at": after["updated_at"]}

    # null clears optional fields.
    cleared = {"logo_url": None, "latitude": None, "longitude": None}
    after = (await client.patch("/brands/me", json=cleared, headers=headers)).json()
    assert after.items() >= cleared.items()
    assert after["return_policy"] == "14 days"


async def test_update_rejects_half_of_the_coordinates(client: AsyncClient) -> None:
    headers = await signup(client)
    await client.post("/brands/me", json=FULL_PROFILE, headers=headers)
    for body in ({"latitude": None}, {"latitude": 29.5}, {"latitude": None, "longitude": 31}):
        assert (await client.patch("/brands/me", json=body, headers=headers)).status_code == 422


async def test_update_cannot_change_owner_or_status(client: AsyncClient) -> None:
    headers = await signup(client)
    before = (await client.post("/brands/me", json=PROFILE, headers=headers)).json()
    body = {"user_id": str(uuid.uuid4()), "is_active": False, "id": str(uuid.uuid4())}
    after = (await client.patch("/brands/me", json=body, headers=headers)).json()
    for field in body:
        assert after[field] == before[field]


async def test_update_name_conflict(client: AsyncClient) -> None:
    await create_brand(client, "Koton", 1)
    headers = await signup(client, n=2)
    await client.post("/brands/me", json=PROFILE, headers=headers)

    response = await client.patch("/brands/me", json={"name": "KOTON"}, headers=headers)
    assert_conflict(response, "Brand name already taken")
    # A brand can change the case of its own name.
    response = await client.patch("/brands/me", json={"name": "CAIRO threads"}, headers=headers)
    assert response.json()["name"] == "CAIRO threads"


async def test_suspended_brand_can_read_but_not_edit_its_profile(
    client: AsyncClient, db: AsyncSession
) -> None:
    headers = await signup(client)
    brand = (await client.post("/brands/me", json=PROFILE, headers=headers)).json()
    await suspend(db, brand["id"])
    response = await client.get("/brands/me", headers=headers)
    assert (response.status_code, response.json()["is_active"]) == (200, False)
    response = await client.patch("/brands/me", json={"name": "New"}, headers=headers)
    assert (response.status_code, response.json()["detail"]) == (403, "Brand is suspended")


# --- get_current_brand ---


async def test_get_current_brand(client: AsyncClient, db: AsyncSession) -> None:
    guarded = FastAPI()
    guarded.dependency_overrides[get_db] = app.dependency_overrides[get_db]

    @guarded.get("/needs-brand")
    async def needs_brand(brand: Annotated[Brand, Depends(get_current_brand)]) -> str:
        return str(brand.id)

    async with AsyncClient(
        transport=ASGITransport(app=guarded), base_url="http://test"
    ) as guarded_client:
        assert (await guarded_client.get("/needs-brand")).status_code == 401
        buyer = await signup(client, role="user")
        assert (await guarded_client.get("/needs-brand", headers=buyer)).status_code == 403

        headers = await signup(client)
        response = await guarded_client.get("/needs-brand", headers=headers)
        assert response.status_code == 403
        assert response.json()["detail"] == "Complete your brand profile first"

        brand = (await client.post("/brands/me", json=PROFILE, headers=headers)).json()
        response = await guarded_client.get("/needs-brand", headers=headers)
        assert (response.status_code, response.json()) == (200, brand["id"])

        await suspend(db, brand["id"])
        response = await guarded_client.get("/needs-brand", headers=headers)
        assert response.status_code == 403
        assert response.json()["detail"] == "Brand is suspended"


# --- Public ---


async def test_public_list(client: AsyncClient, db: AsyncSession) -> None:
    names = ["Koton", "Alex Wear", "100% Cotton", "Cairo Threads"]
    brands = [await create_brand(client, name, n) for n, name in enumerate(names, start=1)]
    await suspend(db, brands[0]["id"])

    async def listed(**params: Any) -> list[str]:
        response = await client.get("/brands", params=params)
        assert response.status_code == 200
        return [brand["name"] for brand in response.json()["items"]]

    page = (await client.get("/brands")).json()
    assert page.keys() == {"items", "total", "limit", "offset"}
    assert (page["total"], page["limit"], page["offset"]) == (3, 20, 0)
    assert await listed() == ["100% Cotton", "Alex Wear", "Cairo Threads"]

    page = (await client.get("/brands", params={"limit": 1, "offset": 1})).json()
    assert (page["total"], page["limit"], page["offset"]) == (3, 1, 1)
    assert [brand["name"] for brand in page["items"]] == ["Alex Wear"]
    assert await listed(offset=10) == []

    assert await listed(search="THREADS") == ["Cairo Threads"]
    assert await listed(search="  cairo  threads ") == ["Cairo Threads"]
    assert await listed(search="koton") == []  # suspended
    assert await listed(search="%") == ["100% Cotton"]  # not a wildcard
    page = (await client.get("/brands", params={"search": "c", "limit": 1})).json()
    assert (page["total"], len(page["items"])) == (2, 1)


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"offset": 10**30},
        {"search": "\x00"},
        {"search": "a" * 121},
    ],
)
async def test_public_list_invalid_params(client: AsyncClient, params: dict[str, Any]) -> None:
    assert (await client.get("/brands", params=params)).status_code == 422


async def test_public_detail(client: AsyncClient, db: AsyncSession) -> None:
    brand = await create_brand(client, "Koton", 1)
    response = await client.get(f"/brands/{brand['id']}")
    assert response.status_code == 200
    assert response.json()["name"] == "Koton"

    await suspend(db, brand["id"])
    assert (await client.get(f"/brands/{brand['id']}")).status_code == 404
    assert (await client.get(f"/brands/{uuid.uuid4()}")).status_code == 404


async def test_public_responses_hide_private_fields(client: AsyncClient) -> None:
    headers = await signup(client)
    brand = (await client.post("/brands/me", json=FULL_PROFILE, headers=headers)).json()
    private = {"user_id", "is_active", "suspension_reason", "address", "latitude", "longitude"}
    assert private <= brand.keys()  # the owner sees them

    detail = (await client.get(f"/brands/{brand['id']}")).json()
    listed = (await client.get("/brands")).json()["items"][0]
    assert detail == listed
    assert not private & detail.keys()
