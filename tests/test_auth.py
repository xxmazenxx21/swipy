import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import jwt
import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import sha256_hex
from app.main import app
from app.modules.auth.dependencies import require_roles
from app.modules.users import service as users_service
from app.modules.users.models import RefreshToken, Role, User
from app.modules.users.schemas import UserCreate

PASSWORD = "secret123"


def signup_body(**overrides: Any) -> dict[str, Any]:
    return {
        "email": "buyer@example.com",
        "password": PASSWORD,
        "name": "Mona Ali",
        "phone": "01012345678",
        "role": "user",
        **overrides,
    }


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def signup(client: AsyncClient, **overrides: Any) -> dict[str, Any]:
    response = await client.post("/auth/signup", json=signup_body(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


async def refresh(client: AsyncClient, token: str):
    return await client.post("/auth/refresh", json={"refresh_token": token})


async def deactivate(db: AsyncSession, email: str = "buyer@example.com") -> None:
    await db.execute(update(User).where(User.email == email).values(is_active=False))
    await db.commit()


# --- Signup ---


async def test_signup_user(client: AsyncClient, db: AsyncSession) -> None:
    body = await signup(
        client,
        email="Buyer@Example.com",
        avatar_url="https://cdn.example.com/a.png",
        address="Zamalek, Cairo",
        latitude=30.04441961234,
        longitude=31.2357,
    )

    assert body["token_type"] == "bearer"
    user = body["user"]
    assert user["email"] == "buyer@example.com"
    assert user["phone"] == "+201012345678"
    assert user["role"] == "user"
    assert user["is_active"] is True
    assert (user["latitude"], user["longitude"]) == (30.04442, 31.2357)
    assert "password" not in str(body)

    stored = await db.scalar(select(User))
    assert stored.password_hash.startswith("$argon2")
    # Logged in right away, and only the hash of the refresh token is stored.
    assert (await client.get("/auth/me", headers=bearer(body["access_token"]))).status_code == 200
    session = await db.scalar(select(RefreshToken))
    assert session.token_hash == sha256_hex(body["refresh_token"])


async def test_signup_brand(client: AsyncClient) -> None:
    body = await signup(client, role="brand", name="Cairo Threads")
    assert body["user"]["role"] == "brand"


async def test_signup_admin_rejected(client: AsyncClient) -> None:
    response = await client.post("/auth/signup", json=signup_body(role="admin"))
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("overrides", "detail"),
    [
        ({"phone": "01112345678", "email": "BUYER@example.com"}, "Email already registered"),
        ({"email": "other@example.com", "phone": "+201012345678"}, "Phone already registered"),
    ],
)
async def test_signup_duplicate(
    client: AsyncClient, overrides: dict[str, str], detail: str
) -> None:
    await signup(client)
    response = await client.post("/auth/signup", json=signup_body(**overrides))
    assert response.status_code == 409
    assert response.json()["detail"] == detail


@pytest.mark.parametrize(
    "overrides",
    [
        {"password": "short1"},
        {"password": "onlyletters"},
        {"password": "1234567890"},
        {"phone": "0212345678"},
        {"phone": "01312345678"},
        {"phone": "٠١٠١٢٣٤٥٦٧٨"},
        {"phone": None},
        {"name": "   "},
        {"name": "a\x00b"},
        {"address": "   "},
        {"email": "not-an-email"},
        {"avatar_url": "javascript:alert(1)"},
        {"latitude": 30.0},
        {"latitude": 91, "longitude": 31},
        {"latitude": 30, "longitude": 181},
    ],
)
async def test_signup_invalid_input(client: AsyncClient, overrides: dict[str, Any]) -> None:
    response = await client.post("/auth/signup", json=signup_body(**overrides))
    assert response.status_code == 422


# --- Login ---


async def test_login_success(client: AsyncClient) -> None:
    await signup(client)
    response = await client.post(
        "/auth/login", json={"email": "BUYER@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200
    body = response.json()
    assert body.keys() == {"access_token", "refresh_token", "token_type", "user"}
    assert body["user"]["email"] == "buyer@example.com"


async def test_login_does_not_reveal_which_part_was_wrong(client: AsyncClient) -> None:
    await signup(client)
    wrong_password = await client.post(
        "/auth/login", json={"email": "buyer@example.com", "password": "wrong1234"}
    )
    unknown_email = await client.post(
        "/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
    )
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


async def test_login_inactive(client: AsyncClient, db: AsyncSession) -> None:
    await signup(client)
    await deactivate(db)

    login = {"email": "buyer@example.com", "password": PASSWORD}
    assert (await client.post("/auth/login", json=login)).status_code == 403
    # Only the real owner learns that the account is suspended.
    login["password"] = "wrong1234"
    assert (await client.post("/auth/login", json=login)).status_code == 401


# --- Tokens ---


async def test_token_types_are_not_interchangeable(client: AsyncClient) -> None:
    body = await signup(client)
    assert (await refresh(client, body["access_token"])).status_code == 401
    response = await client.get("/auth/me", headers=bearer(body["refresh_token"]))
    assert response.status_code == 401


async def test_type_claim_is_checked_even_with_the_right_secret(client: AsyncClient) -> None:
    body = await signup(client)
    claims = {
        "sub": body["user"]["id"],
        "jti": str(uuid.uuid4()),
        "iat": datetime.now(UTC),
        "exp": datetime.now(UTC) + timedelta(minutes=5),
    }
    fake_access = jwt.encode({**claims, "type": "refresh"}, settings.jwt_access_secret)
    assert (await client.get("/auth/me", headers=bearer(fake_access))).status_code == 401
    fake_refresh = jwt.encode({**claims, "type": "access"}, settings.jwt_refresh_secret)
    assert (await refresh(client, fake_refresh)).status_code == 401


async def test_refresh_rotates(client: AsyncClient) -> None:
    first = await signup(client)

    response = await refresh(client, first["refresh_token"])
    assert response.status_code == 200
    second = response.json()
    assert second["refresh_token"] != first["refresh_token"]
    me = await client.get("/auth/me", headers=bearer(second["access_token"]))
    assert me.status_code == 200
    assert (await refresh(client, second["refresh_token"])).status_code == 200


async def test_refresh_reuse_revokes_every_session(client: AsyncClient, db: AsyncSession) -> None:
    first = await signup(client)
    login = {"email": "buyer@example.com", "password": PASSWORD}
    other_device = (await client.post("/auth/login", json=login)).json()
    bystander = await signup(client, email="b@example.com", phone="01112345678")
    second = (await refresh(client, first["refresh_token"])).json()

    assert (await refresh(client, first["refresh_token"])).status_code == 401

    active = (
        await db.scalars(select(RefreshToken.user_id).where(RefreshToken.revoked_at.is_(None)))
    ).all()
    assert active == [uuid.UUID(bystander["user"]["id"])]
    assert (await refresh(client, second["refresh_token"])).status_code == 401
    assert (await refresh(client, other_device["refresh_token"])).status_code == 401
    assert (await refresh(client, bystander["refresh_token"])).status_code == 200


async def test_concurrent_refresh_rotates_only_once(client: AsyncClient) -> None:
    body = await signup(client)
    responses = await asyncio.gather(*(refresh(client, body["refresh_token"]) for _ in range(5)))
    assert sorted(r.status_code for r in responses) == [200, 401, 401, 401, 401]


async def test_refresh_expired_session(client: AsyncClient, db: AsyncSession) -> None:
    body = await signup(client)
    await db.execute(update(RefreshToken).values(expires_at=datetime.now(UTC)))
    await db.commit()
    assert (await refresh(client, body["refresh_token"])).status_code == 401


async def test_refresh_inactive(client: AsyncClient, db: AsyncSession) -> None:
    body = await signup(client)
    await deactivate(db)
    assert (await refresh(client, body["refresh_token"])).status_code == 403


async def test_logout(client: AsyncClient) -> None:
    body = await signup(client)
    login = {"email": "buyer@example.com", "password": PASSWORD}
    other_device = (await client.post("/auth/login", json=login)).json()
    payload = {"refresh_token": body["refresh_token"]}

    response = await client.post("/auth/logout", json=payload)
    assert response.status_code == 204
    assert response.content == b""
    assert (await client.post("/auth/logout", json=payload)).status_code == 204

    # Only that session ended.
    assert (await refresh(client, other_device["refresh_token"])).status_code == 200
    assert (await refresh(client, body["refresh_token"])).status_code == 401


async def test_logout_invalid_token(client: AsyncClient) -> None:
    response = await client.post("/auth/logout", json={"refresh_token": "garbage"})
    assert response.status_code == 401


# --- /me ---


async def test_me(client: AsyncClient) -> None:
    body = await signup(client)
    response = await client.get("/auth/me", headers=bearer(body["access_token"]))
    assert response.status_code == 200
    assert response.json() == body["user"]
    assert "password_hash" not in response.json()


async def test_me_unauthenticated(client: AsyncClient) -> None:
    body = await signup(client)
    expired = jwt.encode(
        {
            "sub": body["user"]["id"],
            "type": "access",
            "iat": datetime.now(UTC) - timedelta(hours=1),
            "exp": datetime.now(UTC) - timedelta(minutes=1),
        },
        settings.jwt_access_secret,
    )
    for headers in ({}, bearer("garbage"), bearer(expired)):
        response = await client.get("/auth/me", headers=headers)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_me_inactive(client: AsyncClient, db: AsyncSession) -> None:
    body = await signup(client)
    await deactivate(db)
    response = await client.get("/auth/me", headers=bearer(body["access_token"]))
    assert response.status_code == 403


# --- Role guard ---


async def test_role_guard(client: AsyncClient, db: AsyncSession) -> None:
    guarded = FastAPI()
    guarded.dependency_overrides[get_db] = app.dependency_overrides[get_db]

    @guarded.get("/brand-only")
    async def brand_only(
        current_user: Annotated[User, Depends(require_roles(Role.BRAND))],
    ) -> str:
        return current_user.role

    @guarded.get("/staff")
    async def staff(
        current_user: Annotated[User, Depends(require_roles(Role.BRAND, Role.ADMIN))],
    ) -> str:
        return current_user.role

    buyer = await signup(client)
    brand = await signup(client, email="brand@example.com", phone="01112345678", role="brand")
    # What scripts/create_admin.py does: no phone needed for admins.
    admin = UserCreate(email="admin@example.com", password=PASSWORD, name="Admin")
    await users_service.create_user(db, admin, role=Role.ADMIN)
    await db.commit()
    login = {"email": "admin@example.com", "password": PASSWORD}
    admin_tokens = (await client.post("/auth/login", json=login)).json()

    async with AsyncClient(
        transport=ASGITransport(app=guarded), base_url="http://test"
    ) as guarded_client:

        async def status(path: str, tokens: dict[str, Any] | None) -> int:
            headers = bearer(tokens["access_token"]) if tokens else {}
            return (await guarded_client.get(path, headers=headers)).status_code

        assert await status("/brand-only", None) == 401
        assert await status("/brand-only", buyer) == 403
        assert await status("/brand-only", admin_tokens) == 403
        assert await status("/brand-only", brand) == 200
        assert await status("/staff", buyer) == 403
        assert await status("/staff", brand) == 200
        assert await status("/staff", admin_tokens) == 200
