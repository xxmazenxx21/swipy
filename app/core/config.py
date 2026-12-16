from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]

# RFC 7518: an HS256 key must be at least as long as its 256-bit output.
JwtSecret = Annotated[str, Field(min_length=32)]


class Settings(BaseSettings):
    """Application config, read from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",  # .env also holds the POSTGRES_* values used by docker-compose
        hide_input_in_errors=True,  # keep secrets out of startup error messages
    )

    app_env: Literal["local", "staging", "production"] = "local"
    debug: bool = False
    database_url: str

    # Web clients allowed to call the API from a browser. Comma-separated in .env
    # (NoDecode stops pydantic-settings from expecting JSON).
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    jwt_access_secret: JwtSecret
    jwt_refresh_secret: JwtSecret
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_expire_minutes: int = Field(default=15, gt=0)
    refresh_token_expire_days: int = Field(default=30, gt=0)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_cors_origins(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        # Browsers send origins without a trailing slash, so one here would never match.
        return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]

    @field_validator("cors_origins")
    @classmethod
    def check_cors_origins(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            if "*" in origin or not origin.startswith(("http://", "https://")):
                raise ValueError(
                    "CORS_ORIGINS must list full origins such as https://dashboard.example.com. "
                    "Wildcards are not allowed"
                )
        return origins

    @model_validator(mode="after")
    def check_secrets_differ(self) -> Self:
        if self.jwt_access_secret == self.jwt_refresh_secret:
            raise ValueError("JWT_ACCESS_SECRET and JWT_REFRESH_SECRET must be different")
        return self


settings = Settings()
