"""Application settings, loaded from environment variables and validated at startup."""

from __future__ import annotations

import os
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent

DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_EMBEDDING_DIMENSION = 384

KNOWN_EMBEDDING_DIMENSIONS: dict[str, int] = {
    "all-MiniLM-L6-v2": 384,
    "sentence-transformers/all-MiniLM-L6-v2": 384,
    "BAAI/bge-small-en-v1.5": 384,
    "all-mpnet-base-v2": 768,
    "sentence-transformers/all-mpnet-base-v2": 768,
    "BAAI/bge-base-en-v1.5": 768,
    "text-embedding-004": 768,
    "gemini-embedding-001": 3072,
    "text-embedding-3-small": 1536,
    "text-embedding-3-large": 3072,
}


def get_configured_embedding_dimension() -> int:
    """Read EMBEDDING_DIMENSION from the environment without requiring full Settings."""
    raw = os.getenv("EMBEDDING_DIMENSION", "").strip()
    if not raw:
        return DEFAULT_EMBEDDING_DIMENSION
    try:
        dim = int(raw)
    except ValueError:
        return DEFAULT_EMBEDDING_DIMENSION
    if 1 <= dim <= 4096:
        return dim
    return DEFAULT_EMBEDDING_DIMENSION

INSECURE_DEFAULT_SECRET = "dev-only-insecure-secret-do-not-use-in-production"
PLACEHOLDER_SECRETS = frozenset(
    {
        INSECURE_DEFAULT_SECRET,
        "replace-with-a-long-random-string-of-at-least-32-characters",
    }
)


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    """Typed configuration. Invalid configuration stops the application at startup."""

    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        # Validation errors must never echo secrets such as DATABASE_URL.
        hide_input_in_errors=True,
    )

    app_name: str = "MemoraX API"
    app_version: str = "0.1.0"
    app_env: Environment = Environment.DEVELOPMENT
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_json: bool = True

    database_url: str
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout_seconds: int = Field(default=30, ge=1, le=300)
    db_connect_timeout_seconds: int = Field(default=5, ge=1, le=60)
    db_echo: bool = False

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    secret_key: str = Field(default=INSECURE_DEFAULT_SECRET, min_length=32)
    admin_bootstrap_token: str | None = Field(default=None, min_length=16)

    embedding_model: str = Field(default=DEFAULT_EMBEDDING_MODEL, min_length=1, max_length=200)
    embedding_dimension: int = Field(default=DEFAULT_EMBEDDING_DIMENSION, ge=1, le=4096)
    embedding_local_files_only: bool = False

    llm_provider: Literal["gemini"] = "gemini"
    gemini_api_key: str | None = Field(default=None, min_length=10)
    gemini_model: str = Field(default="gemini-2.5-flash", min_length=1, max_length=120)
    llm_timeout_seconds: int = Field(default=30, ge=1, le=300)
    llm_max_retries: int = Field(default=2, ge=0, le=5)

    # --- Security & Hardening --------------------------------------------------
    rate_limit_per_minute: int = Field(default=0, ge=0, le=10000)
    max_request_bytes: int = Field(default=1_048_576, ge=1024, le=10_485_760)
    session_ttl_seconds: int = Field(default=28_800, ge=300, le=604_800)

    # ------------------------------------------------------------------ validators
    @field_validator("admin_bootstrap_token", "gemini_api_key", mode="before")
    @classmethod
    def _blank_token_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        value = value.strip()
        if value.startswith("postgres://"):
            value = "postgresql://" + value[len("postgres://") :]
        if value.startswith("postgresql://"):
            value = "postgresql+psycopg://" + value[len("postgresql://") :]
        try:
            url = make_url(value)
        except Exception as exc:  # noqa: BLE001 - message must not contain the URL
            raise ValueError("DATABASE_URL is not a valid SQLAlchemy database URL") from exc

        backend = url.get_backend_name()
        if backend not in {"postgresql", "sqlite"}:
            raise ValueError("DATABASE_URL must be a PostgreSQL URL (postgresql+psycopg://...)")
        if backend == "postgresql":
            if url.drivername != "postgresql+psycopg":
                raise ValueError("DATABASE_URL must use the psycopg v3 driver (postgresql+psycopg)")
            if not url.host:
                raise ValueError("DATABASE_URL must include a host name")
            if not url.database:
                raise ValueError("DATABASE_URL must include a database name")
        return value

    @field_validator("cors_origins")
    @classmethod
    def _validate_cors_origins(cls, value: str) -> str:
        origins = [item.strip().rstrip("/") for item in value.split(",") if item.strip()]
        if not origins:
            raise ValueError("CORS_ORIGINS must list at least one frontend origin")
        for origin in origins:
            if origin == "*":
                raise ValueError("CORS_ORIGINS must not contain a wildcard")
            parsed = urlparse(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or parsed.path
                or parsed.params
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError(f"Invalid CORS origin {origin!r}; expected scheme://host[:port]")
        return ",".join(origins)

    @model_validator(mode="after")
    def _validate_environment_rules(self) -> Settings:
        backend = make_url(self.database_url).get_backend_name()
        if backend == "sqlite" and self.app_env != Environment.TEST:
            raise ValueError("SQLite is only permitted when APP_ENV=test")
        if self.app_env == Environment.PRODUCTION and self.secret_key in PLACEHOLDER_SECRETS:
            raise ValueError("SECRET_KEY must be changed from the placeholder in production")
        expected_dim = KNOWN_EMBEDDING_DIMENSIONS.get(self.embedding_model)
        if expected_dim is not None and self.embedding_dimension != expected_dim:
            raise ValueError(
                f"EMBEDDING_DIMENSION={self.embedding_dimension} does not match "
                f"model {self.embedding_model!r} (expected {expected_dim})"
            )
        return self

    # ------------------------------------------------------------------ helpers
    @property
    def cors_origin_list(self) -> list[str]:
        return [item for item in self.cors_origins.split(",") if item]

    @property
    def safe_database_url(self) -> str:
        """Database URL with the password masked, safe to log."""
        return make_url(self.database_url).render_as_string(hide_password=True)

    @property
    def docs_enabled(self) -> bool:
        return self.app_env != Environment.PRODUCTION


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
