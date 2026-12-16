import uuid
from typing import Any

from httpx import AsyncClient, Response
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.brands.models import Brand

PROFILE = {"name": "Cairo Threads", "address": "Zamalek, Cairo"}

Headers = dict[str, str]


async def signup(client: AsyncClient, role: str = "brand", n: int = 1) -> Headers:
    response = await client.post(
        "/auth/signup",
        json={
            "email": f"{role}{n}@example.com",
            "password": "secret123",
            "name": "Mona Ali",
            "phone": f"01{'0' if role == 'brand' else '1'}{n:08}",
            "role": role,
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def create_brand(client: AsyncClient, name: str, n: int) -> dict[str, Any]:
    headers = await signup(client, n=n)
    response = await client.post("/brands/me", json={**PROFILE, "name": name}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def brand_with_profile(client: AsyncClient, n: int = 1) -> tuple[Headers, str]:
    headers = await signup(client, n=n)
    response = await client.post(
        "/brands/me", json={**PROFILE, "name": f"Brand {n}"}, headers=headers
    )
    return headers, response.json()["id"]


async def suspend(db: AsyncSession, brand_id: str) -> None:
    await db.execute(
        update(Brand).where(Brand.id == uuid.UUID(brand_id)).values(is_active=False)
    )
    await db.commit()


def assert_conflict(response: Response, detail: str) -> None:
    assert (response.status_code, response.json()["detail"]) == (409, detail)
