import pytest
from pydantic import ValidationError

from app.core.config import INSECURE_DEFAULT_SECRET, Settings

PG_URL = "postgresql+psycopg://user:s3cret@localhost:5432/memorax"


def build(**overrides: object) -> Settings:
    values: dict[str, object] = {"database_url": PG_URL, "app_env": "development"}
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


def test_valid_postgres_configuration() -> None:
    settings = build()
    assert settings.database_url == PG_URL
    assert settings.cors_origin_list == ["http://localhost:3000", "http://127.0.0.1:3000"]


@pytest.mark.parametrize("scheme", ["postgres://", "postgresql://"])
def test_plain_postgres_urls_are_normalised_to_psycopg(scheme: str) -> None:
    settings = build(database_url=f"{scheme}user:pw@db.example.com:5432/postgres")
    assert settings.database_url.startswith("postgresql+psycopg://")


def test_safe_database_url_masks_password() -> None:
    safe = build().safe_database_url
    assert "s3cret" not in safe
    assert "***" in safe


@pytest.mark.parametrize(
    "url",
    [
        "mysql://user:pw@localhost/db",
        "postgresql+psycopg://user:pw@/db",
        "postgresql+psycopg://user:pw@localhost",
        "postgresql+asyncpg://user:pw@localhost/db",
        "not a url",
    ],
)
def test_invalid_database_urls_are_rejected(url: str) -> None:
    with pytest.raises(ValidationError):
        build(database_url=url)


def test_validation_error_does_not_leak_credentials() -> None:
    with pytest.raises(ValidationError) as excinfo:
        build(database_url="mysql://user:topsecretpw@localhost/db")
    assert "topsecretpw" not in str(excinfo.value)


def test_sqlite_is_only_allowed_in_test_environment() -> None:
    with pytest.raises(ValidationError):
        build(database_url="sqlite+pysqlite:///:memory:", app_env="development")
    assert build(database_url="sqlite+pysqlite:///:memory:", app_env="test")


def test_wildcard_cors_origin_is_rejected() -> None:
    with pytest.raises(ValidationError):
        build(cors_origins="*")


@pytest.mark.parametrize("origin", ["localhost:3000", "http://localhost:3000/app", "ftp://x.com"])
def test_malformed_cors_origins_are_rejected(origin: str) -> None:
    with pytest.raises(ValidationError):
        build(cors_origins=origin)


def test_cors_origins_are_normalised() -> None:
    settings = build(cors_origins="http://localhost:3000/, https://app.example.com")
    assert settings.cors_origin_list == ["http://localhost:3000", "https://app.example.com"]


def test_production_rejects_placeholder_secret() -> None:
    with pytest.raises(ValidationError):
        build(app_env="production", secret_key=INSECURE_DEFAULT_SECRET)


def test_short_secret_is_rejected() -> None:
    with pytest.raises(ValidationError):
        build(secret_key="too-short")


def test_blank_bootstrap_token_means_disabled() -> None:
    assert build(admin_bootstrap_token="  ").admin_bootstrap_token is None


def test_short_bootstrap_token_is_rejected() -> None:
    with pytest.raises(ValidationError):
        build(admin_bootstrap_token="short")


def test_embedding_dimension_must_match_known_model() -> None:
    ok = build(embedding_model="sentence-transformers/all-MiniLM-L6-v2", embedding_dimension=384)
    assert ok.embedding_dimension == 384

    with pytest.raises(ValidationError):
        build(embedding_model="sentence-transformers/all-MiniLM-L6-v2", embedding_dimension=768)


def test_custom_embedding_model_allows_configurable_dimension() -> None:
    custom = build(embedding_model="custom/domain-encoder-v1", embedding_dimension=512)
    assert custom.embedding_dimension == 512
