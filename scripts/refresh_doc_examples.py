"""Refill every JSON example in docs/ by calling the real endpoints.

uv run python -m scripts.refresh_doc_examples

Runs the scenario below against the test database. Each captured request or response
replaces the JSON under the matching "Example ...:" line of a docs file, and the text
around it is left alone. To document a new endpoint: write its docs file with empty
"Example ...:" lines, add its call to the scenario, and run this script.

Ids, timestamps and tokens are fixed and do not depend on the other examples, so running
the script again only changes the files whose endpoints really changed.
"""

import asyncio
import hashlib
import json
import re
import sys
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.modules.users import service as users_service
from app.modules.users.models import Role
from app.modules.users.schemas import UserCreate
from tests.database import open_test_engine

DOCS = Path(__file__).resolve().parents[1] / "docs"
CDN = "https://cdn.example.com"
REQUEST = "Example request body:"
CREATED_AT = "2026-01-15T10:00:00.123456Z"
UPDATED_AT = "2026-01-20T16:30:00.654321Z"  # only for rows that were edited

# An "Example ...:" line, then its JSON up to the next blank line.
EXAMPLE = re.compile(r"^(Example [^\n]*:)\n((?:[^\n]+\n)*)", re.MULTILINE)

Examples = dict[tuple[str, str], Any]


class Recorder:
    def __init__(self, client: AsyncClient) -> None:
        self.client = client
        self.examples: Examples = {}

    async def call(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        token: str | None = None,
        status: int = 200,
        doc: str | None = None,
        label: str | None = None,
    ) -> Any:
        """Call the API. With `doc`, record the request and response for that docs file."""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response: Response = await self.client.request(method, path, json=body, headers=headers)
        if response.status_code != status:
            sys.exit(f"{method} {path}: expected {status}, got {response.text}")
        result = response.json() if response.content else None
        if doc:
            if body is not None and status < 400:
                self.examples[doc, REQUEST] = body
            if result is not None:
                self.examples[doc, label or f"Example response ({status}):"] = result
        return result


async def run_scenario(api: Recorder, sessions: async_sessionmaker[AsyncSession]) -> None:
    call = api.call
    await call("GET", "/health", doc="00-start/base-url-and-setup.txt")

    # --- Auth ---
    buyer = {
        "email": "mona@example.com",
        "password": "secret123",
        "name": "Mona Ali",
        "phone": "01012345678",
        "role": "user",
        "address": "12 Tahrir St, Dokki, Giza",
        "latitude": 30.0384,
        "longitude": 31.2109,
    }
    await call("POST", "/auth/signup", buyer, status=201, doc="01-auth/signup.txt")
    login = {"email": "mona@example.com", "password": "secret123"}
    tokens = await call("POST", "/auth/login", login, doc="01-auth/login.txt")
    buyer_token = tokens["access_token"]
    await call("GET", "/auth/me", token=buyer_token, doc="01-auth/me.txt")
    refresh = {"refresh_token": tokens["refresh_token"]}
    tokens = await call("POST", "/auth/refresh", refresh, doc="01-auth/refresh.txt")
    logout = {"refresh_token": tokens["refresh_token"]}
    await call("POST", "/auth/logout", logout, status=204, doc="01-auth/logout.txt")

    # --- Brands ---
    onboarding = "02-brands/brand-onboarding-flow.txt"
    owner = {
        "email": "owner@cairothreads.com",
        "password": "secret123",
        "name": "Omar Hassan",
        "phone": "01112345678",
        "role": "brand",
    }
    token = (await call("POST", "/auth/signup", owner, status=201))["access_token"]
    await call("GET", "/brands/me", token=token, status=404, doc=onboarding)
    profile = {
        "name": "Cairo Threads",
        "address": "5 Brazil St, Zamalek, Cairo",
        "logo_url": f"{CDN}/cairo-threads/logo.png",
        "description": "Everyday basics made in Egypt.",
        "latitude": 30.0626,
        "longitude": 31.2197,
        "return_policy": "Returns accepted within 14 days, unworn.",
        "shipping_method": "platform",
    }
    doc = "02-brands/create-my-brand.txt"
    brand = await call("POST", "/brands/me", profile, token=token, status=201, doc=doc)
    await call("GET", "/brands/me", token=token, doc="02-brands/get-my-brand.txt")
    changes: dict[str, Any] = {"description": "Organic cotton basics.", "shipping_method": "self"}
    doc = "02-brands/update-my-brand.txt"
    await call("PATCH", "/brands/me", changes, token=token, doc=doc)

    other = {**owner, "email": "hi@nilewear.com", "name": "Sara Adel", "phone": "01212345678"}
    other_token = (await call("POST", "/auth/signup", other, status=201))["access_token"]
    other_profile = {"name": "Nile Wear", "address": "20 Corniche Rd, Alexandria"}
    other_brand = await call(
        "POST", "/brands/me", other_profile, token=other_token, status=201
    )
    await call("GET", "/brands", doc="02-brands/list-brands.txt")
    await call("GET", "/brands?limit=1&offset=1", doc="00-start/pagination.txt")
    await call("GET", f"/brands/{brand['id']}", doc="02-brands/get-brand.txt")

    # --- Categories ---
    mine = "/brands/me/categories"
    body: dict[str, Any] = {"name": "Hoodies", "image_url": f"{CDN}/cairo-threads/hoodies.png"}
    doc = "03-categories/create-category.txt"
    hoodies = await call("POST", mine, body, token=token, status=201, doc=doc)
    body = {"name": "Jeans", "image_url": f"{CDN}/cairo-threads/jeans.png"}
    jeans = await call("POST", mine, body, token=token, status=201)

    # --- Products ---
    products = "/brands/me/products"
    body = {
        "category_id": hoodies["id"],
        "name": "Black Hoodie",
        "description": "Heavyweight cotton hoodie.",
        "price": "850.00",
        "sale_price": "680.00",
        "gender": "unisex",
        "main_category": "clothes",
        "is_active": True,
        "images": [f"{CDN}/black-hoodie/front.png", f"{CDN}/black-hoodie/back.png"],
        "variants": [
            {"size": "M", "color": "Black", "stock": 12, "sku": "BH-M-BLK"},
            {"size": "L", "color": "Black", "stock": 0},
        ],
    }
    doc = "04-products/create-product.txt"
    product = await call("POST", products, body, token=token, status=201, doc=doc)
    one = f"{products}/{product['id']}"
    body = {
        "category_id": jeans["id"],
        "name": "Slim Jeans",
        "price": "990.00",
        "gender": "men",
        "main_category": "clothes",
        "images": [f"{CDN}/slim-jeans/front.png"],
        "variants": [{"size": "32", "color": "Blue", "stock": 0}],
    }
    other_product = await call("POST", products, body, token=token, status=201)
    await call("GET", products, token=token, doc="04-products/list-my-products.txt")
    await call("GET", one, token=token, doc="04-products/get-my-product.txt")
    await call(
        "GET", f"/brands/{brand['id']}/products", doc="04-products/list-brand-products.txt"
    )
    await call("GET", f"/products/{product['id']}", doc="04-products/get-product.txt")
    doc = "04-products/update-product.txt"
    await call("PATCH", one, {"price": "900.00", "sale_price": None}, token=token, doc=doc)
    images = {"images": [f"{CDN}/black-hoodie/model.png", f"{CDN}/black-hoodie/front.png"]}
    doc = "04-products/replace-images.txt"
    await call("PUT", f"{one}/images", images, token=token, doc=doc)
    body = {"size": "XL", "color": "Off White", "stock": 5, "sku": "BH-XL-OWH"}
    doc = "04-products/add-variant.txt"
    variant = await call("POST", f"{one}/variants", body, token=token, status=201, doc=doc)
    doc = "04-products/update-variant.txt"
    await call(
        "PATCH", f"{one}/variants/{variant['id']}", {"stock": 20}, token=token, doc=doc
    )

    # --- Categories, now with products in them ---
    await call("GET", mine, token=token, doc="03-categories/list-my-categories.txt")
    doc = "03-categories/get-my-category.txt"
    await call("GET", f"{mine}/{hoodies['id']}", token=token, doc=doc)
    doc = "03-categories/update-category.txt"
    await call(
        "PATCH", f"{mine}/{hoodies['id']}", {"name": "Winter hoodies"}, token=token, doc=doc
    )
    order = {"category_ids": [jeans["id"], hoodies["id"]]}
    doc = "03-categories/reorder-categories.txt"
    await call("PUT", f"{mine}/order", order, token=token, doc=doc)
    await call(
        "GET",
        f"/brands/{brand['id']}/categories",
        doc="03-categories/list-brand-categories.txt",
    )

    # --- Errors ---
    doc = "00-start/errors.txt"
    await call("GET", "/auth/me", status=401, doc=doc)
    await call("GET", "/brands/me", token=buyer_token, status=403, doc=doc)
    await call("GET", f"/brands/{uuid.uuid4()}", status=404, doc=doc)
    await call("POST", "/auth/signup", buyer, status=409, doc=doc)
    label = "Example response (422, one business rule):"
    body = {"size": "45", "color": "Black", "stock": 1}
    await call("POST", f"{one}/variants", body, token=token, status=422, doc=doc, label=label)
    label = "Example response (422, invalid fields):"
    body = {"name": " ", "latitude": 30.05}
    await call("POST", "/brands/me", body, token=token, status=422, doc=doc, label=label)
    label = "Example response (422, fields that conflict with each other):"
    body = {"latitude": 30.05}
    await call("PATCH", "/brands/me", body, token=token, status=422, doc=doc, label=label)

    # --- Admin ---
    async with sessions() as db:
        data = UserCreate(email="admin@example.com", password="secret123", name="Admin")
        await users_service.create_user(db, data, role=Role.ADMIN)
        await db.commit()
    login = {"email": "admin@example.com", "password": "secret123"}
    admin = (await call("POST", "/auth/login", login))["access_token"]
    await call("GET", "/admin/brands", token=admin, doc="05-admin/list-brands.txt")
    body = {"is_active": False, "reason": "Selling counterfeit products"}
    doc = "05-admin/set-brand-status.txt"
    path = f"/admin/brands/{other_brand['id']}/status"
    await call("PATCH", path, body, token=admin, doc=doc)
    label = "Example response (200, suspended brand):"
    await call("GET", "/brands/me", token=other_token, doc=onboarding, label=label)
    body = {"hidden": True, "reason": "Photos contain another brand's logo"}
    doc = "05-admin/set-product-visibility.txt"
    path = f"/admin/products/{other_product['id']}/visibility"
    await call("PATCH", path, body, token=admin, doc=doc)
    await call("GET", "/admin/products", token=admin, doc="05-admin/list-products.txt")
    await call("GET", "/admin/users?role=user", token=admin, doc="05-admin/list-users.txt")
    # A brand owner, to show that their brand is suspended too.
    users = await call("GET", "/admin/users?search=cairothreads", token=admin)
    body = {"is_active": False, "reason": "Repeated fraud reports"}
    doc = "05-admin/set-user-status.txt"
    path = f"/admin/users/{users['items'][0]['id']}/status"
    await call("PATCH", path, body, token=admin, doc=doc)


def use_fixed_ids() -> None:
    """Derive each new row's id from what the row is, such as "users" + its email."""
    seen: Counter[str] = Counter()

    @event.listens_for(Base, "before_insert", propagate=True)
    def set_id(_mapper: Any, _connection: Any, row: Any) -> None:
        if row.id is not None:
            return
        fields = ("email", "brand_id", "product_id", "name", "url", "size", "color")
        values = [str(getattr(row, field)) for field in fields if hasattr(row, field)]
        key = "|".join([row.__tablename__, *values])
        seen[key] += 1  # the same row again, after it was deleted, gets another id
        digest = hashlib.sha256(f"{key}|{seen[key]}".encode()).digest()
        row.id = uuid.UUID(bytes=digest[:16], version=4)


def stabilize(value: Any) -> Any:
    """Replace timestamps and tokens with fixed values."""
    if isinstance(value, list):
        return [stabilize(item) for item in value]
    if isinstance(value, dict):
        fixed = {key: stabilize(item) for key, item in value.items()}
        if "created_at" in value:
            fixed["created_at"] = CREATED_AT
        if "updated_at" in value:
            edited = value["updated_at"] != value.get("created_at")
            fixed["updated_at"] = UPDATED_AT if edited else CREATED_AT
        return fixed
    if isinstance(value, str):
        return re.sub(r"^(eyJ[\w-]{17})[\w-]*\.[\w-]+\.[\w-]+$", r"\1...", value)
    return value


def write_examples(examples: Examples) -> None:
    unused = set(examples)
    for path in sorted(DOCS.rglob("*.txt")):
        doc = str(path.relative_to(DOCS))

        def fill(match: re.Match[str], doc: str = doc) -> str:
            key = (doc, match[1])
            if key not in examples:
                sys.exit(f'docs/{doc}: the scenario has nothing for "{match[1]}"')
            unused.discard(key)
            body = json.dumps(examples[key], indent=2, ensure_ascii=False)
            return f"{match[1]}\n{body}\n"

        path.write_text(EXAMPLE.sub(fill, path.read_text("utf-8")), encoding="utf-8")
    if unused:
        missing = "\n".join(f'  docs/{doc}: "{label}"' for doc, label in sorted(unused))
        sys.exit(f"Captured, but the docs have no such example line:\n{missing}")


async def main() -> None:
    use_fixed_ids()
    async with open_test_engine() as engine:
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        async def get_test_db() -> Any:
            async with sessions() as session:
                yield session

        app.dependency_overrides[get_db] = get_test_db
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test/api/v1"
        ) as client:
            api = Recorder(client)
            await run_scenario(api, sessions)
    write_examples({key: stabilize(value) for key, value in api.examples.items()})
    print(f"Refreshed {len(api.examples)} examples in {DOCS}")


if __name__ == "__main__":
    asyncio.run(main())
