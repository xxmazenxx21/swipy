import uuid
from typing import Any

from httpx import AsyncClient, Response
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.brands.models import Brand
from app.modules.users import service as users_service
from app.modules.users.models import Role
from app.modules.users.schemas import UserCreate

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


async def admin(client: AsyncClient, db: AsyncSession, n: int = 1) -> Headers:
    """Create an admin the way scripts/create_admin.py does, and log in."""
    data = UserCreate(email=f"admin{n}@example.com", password="secret123", name="Admin")
    await users_service.create_user(db, data, role=Role.ADMIN)
    await db.commit()
    response = await client.post(
        "/auth/login", json={"email": data.email, "password": "secret123"}
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def suspend(db: AsyncSession, brand_id: str) -> None:
    await db.execute(
        update(Brand).where(Brand.id == uuid.UUID(brand_id)).values(is_active=False)
    )
    await db.commit()


def assert_conflict(response: Response, detail: str) -> None:
    assert (response.status_code, response.json()["detail"]) == (409, detail)


PRODUCTS_URL = "/brands/me/products"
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
            method, PRODUCTS_URL + path, json=json, headers=self.headers, **kw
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


def variant(**overrides: Any) -> dict[str, Any]:
    return {"size": "S", "color": "Black", "stock": 1, **overrides}
