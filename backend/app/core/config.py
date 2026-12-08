"""Application settings loaded safely from environment variables."""

from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(raw_url: str) -> str:
    """Normalize managed Postgres URLs (`postgres://` / `postgresql://`) to psycopg v3."""
    url = (raw_url or "").strip()
    if not url:
        return ""
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


class Settings(BaseSettings):
    """Runtime settings for MediStock AI backend.

    Values are read from environment variables or `backend/.env`.
    Credentials are never hardcoded in source files.
    """

    app_name: str = "MediStock AI"
    app_version: str = "0.1.0"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"

    database_url: str = Field(
        default="",
        description="SQLAlchemy PostgreSQL connection URL provided via .env.",
    )
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    gemini_api_key: str = Field(
        default="",
        description="Optional Gemini API key for Stage 5 AI Decision Copilot.",
    )
    gemini_model: str = Field(
        default="gemini-2.5-flash",
        description="Gemini model identifier used by REST Copilot adapter.",
    )
    copilot_timeout_seconds: float = Field(
        default=15.0,
        description="HTTP timeout for external LLM provider calls.",
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def normalized_database_url(self) -> str:
        """Return SQLAlchemy URL normalized for the installed psycopg v3 driver."""
        return normalize_database_url(self.database_url)

    @property
    def cors_origin_list(self) -> List[str]:
        """Return parsed list of allowed CORS origins without trailing slashes."""
        return [
            origin.strip().rstrip("/")
            for origin in self.cors_origins.split(",")
            if origin.strip().rstrip("/")
        ]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
