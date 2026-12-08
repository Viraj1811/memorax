from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text

from app.main import create_app
from app.services.health import get_head_revision
from tests.conftest import make_settings


def test_health_is_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"
    assert body["version"]
    assert body["timestamp"]


def test_ready_reports_uninitialised_migrations(client: TestClient) -> None:
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["migrations"]["status"] == "not_initialized"
    assert body["checks"]["migrations"]["head_revision"] == get_head_revision()


def _stamp(engine: Engine, revision: str) -> None:
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(
            text("INSERT INTO alembic_version (version_num) VALUES (:rev)"), {"rev": revision}
        )


def test_ready_when_migrations_are_current(client: TestClient, engine: Engine) -> None:
    head = get_head_revision()
    assert head is not None
    _stamp(engine, head)
    response = client.get("/api/v1/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["migrations"]["status"] == "ok"
    assert body["checks"]["migrations"]["current_revision"] == head


def test_ready_reports_pending_migrations(client: TestClient, engine: Engine) -> None:
    _stamp(engine, "0000_old")
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["migrations"]["status"] == "pending"


def test_ready_reports_unreachable_database() -> None:
    broken = create_engine("sqlite+pysqlite:////nonexistent-memorax-dir/db.sqlite")
    with TestClient(create_app(make_settings(), broken)) as client:
        response = client.get("/api/v1/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["checks"]["database"]["status"] == "error"
    assert body["checks"]["migrations"]["status"] == "skipped"
    assert "nonexistent" not in response.text  # no internal details leaked
    broken.dispose()


def test_head_revision_matches_migration_script() -> None:
    assert get_head_revision() == "0005"
