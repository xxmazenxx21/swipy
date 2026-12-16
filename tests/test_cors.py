import pytest
from httpx import AsyncClient, Response
from pydantic import ValidationError

from app.core.config import Settings, settings


async def preflight(client: AsyncClient, origin: str) -> Response:
    return await client.options(
        "/auth/login",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )


async def test_preflight_from_allowed_origin(client: AsyncClient) -> None:
    origin = settings.cors_origins[0]
    response = await preflight(client, origin)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
    assert "POST" in response.headers["access-control-allow-methods"]
    assert "Authorization" in response.headers["access-control-allow-headers"]


async def test_unknown_origin_is_not_allowed(client: AsyncClient) -> None:
    origin = "https://evil.example.com"

    # Starlette still lists the allowed methods on a refused preflight. Without
    # Access-Control-Allow-Origin, browsers block the request.
    response = await preflight(client, origin)
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
    assert "access-control-allow-credentials" not in response.headers

    response = await client.get("/auth/me", headers={"Origin": origin})
    assert not [name for name in response.headers if name.startswith("access-control-")]


def test_origins_are_parsed_from_a_comma_separated_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000, https://admin.example.com/ ,")
    assert Settings().cors_origins == ["http://localhost:3000", "https://admin.example.com"]


@pytest.mark.parametrize("value", ["*", "https://*.example.com", "dashboard.example.com"])
def test_wildcards_and_bare_hosts_rejected(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("CORS_ORIGINS", value)
    with pytest.raises(ValidationError, match="Wildcards are not allowed"):
        Settings()
