from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application config, read from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",  # .env also holds the POSTGRES_* values used by docker-compose
    )

    app_env: Literal["local", "staging", "production"] = "local"
    debug: bool = False
    database_url: str


settings = Settings()
