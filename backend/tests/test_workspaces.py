from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import hash_api_key
from app.main import create_app
from app.models.api_key import ApiKey
from tests.conftest import BOOTSTRAP_TOKEN, SECRET_KEY, make_settings

Bootstrap = Callable[..., dict[str, Any]]


def auth(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


@pytest.fixture()
def bootstrap(client: TestClient) -> Bootstrap:
    def _create(name: str = "Acme Labs", slug: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"name": name}
        if slug:
            body["slug"] = slug
        response = client.post(
            "/api/v1/workspaces", json=body, headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN}
        )
        assert response.status_code == 201, response.text
        return response.json()

    return _create


def test_workspace_creation_is_disabled_without_bootstrap_token(engine: Engine) -> None:
    app = create_app(make_settings(admin_bootstrap_token=None), engine)
    with TestClient(app) as client:
        response = client.post("/api/v1/workspaces", json={"name": "X Labs"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "bootstrap_disabled"


def test_workspace_creation_requires_valid_bootstrap_token(client: TestClient) -> None:
    missing = client.post("/api/v1/workspaces", json={"name": "Acme"})
    wrong = client.post(
        "/api/v1/workspaces", json={"name": "Acme"}, headers={"X-Bootstrap-Token": "nope"}
    )
    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "invalid_bootstrap_token"


def test_workspace_creation_returns_slug_and_one_time_secret(bootstrap: Bootstrap) -> None:
    body = bootstrap("Acme Labs")
    assert body["workspace"]["slug"] == "acme-labs"
    assert body["api_key"]["secret"].startswith("mx_")
    assert body["api_key"]["role"] == "admin"


def test_api_key_secret_is_stored_only_as_hash(
    bootstrap: Bootstrap, engine: Engine, settings: Settings
) -> None:
    secret = bootstrap()["api_key"]["secret"]
    with Session(engine) as session:
        key = session.execute(select(ApiKey)).scalar_one()
    assert key.key_hash != secret
    assert secret not in key.key_hash
    assert key.key_hash == hash_api_key(secret, SECRET_KEY)
    assert settings.secret_key == SECRET_KEY


def test_duplicate_explicit_slug_conflicts(bootstrap: Bootstrap, client: TestClient) -> None:
    bootstrap("First", slug="shared-slug")
    response = client.post(
        "/api/v1/workspaces",
        json={"name": "Second", "slug": "shared-slug"},
        headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "slug_taken"


def test_generated_slug_gets_suffix_on_collision(bootstrap: Bootstrap) -> None:
    first = bootstrap("Same Name")["workspace"]["slug"]
    second = bootstrap("Same Name")["workspace"]["slug"]
    assert first == "same-name"
    assert second != first
    assert second.startswith("same-name-")


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"name": ""},
        {"name": "   "},
        {"name": "ok", "slug": "Bad Slug"},
        {"name": "ok", "slug": "ab"},
        {"name": "ok", "unexpected": True},
    ],
)
def test_invalid_workspace_payload_returns_validation_error(
    client: TestClient, payload: dict[str, Any]
) -> None:
    response = client.post(
        "/api/v1/workspaces", json=payload, headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN}
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert isinstance(error["details"], list)


def test_current_workspace_requires_api_key(client: TestClient) -> None:
    assert client.get("/api/v1/workspaces/current").status_code == 401
    bad = client.get("/api/v1/workspaces/current", headers=auth("mx_invalid"))
    assert bad.status_code == 401
    wrong_scheme = client.get(
        "/api/v1/workspaces/current", headers={"Authorization": "Basic abc"}
    )
    assert wrong_scheme.status_code == 401
    assert bad.headers["www-authenticate"] == "Bearer"


def test_current_workspace_returns_callers_workspace(
    bootstrap: Bootstrap, client: TestClient
) -> None:
    body = bootstrap("Acme Labs")
    response = client.get("/api/v1/workspaces/current", headers=auth(body["api_key"]["secret"]))
    assert response.status_code == 200
    assert response.json()["slug"] == "acme-labs"


def test_agent_keys_cannot_manage_keys(bootstrap: Bootstrap, client: TestClient) -> None:
    admin = bootstrap()["api_key"]["secret"]
    created = client.post(
        "/api/v1/workspaces/current/api-keys",
        json={"name": "bot", "role": "agent"},
        headers=auth(admin),
    )
    assert created.status_code == 201
    agent = created.json()["secret"]

    assert client.get("/api/v1/workspaces/current", headers=auth(agent)).status_code == 200
    forbidden_list = client.get("/api/v1/workspaces/current/api-keys", headers=auth(agent))
    forbidden_create = client.post(
        "/api/v1/workspaces/current/api-keys", json={"name": "x"}, headers=auth(agent)
    )
    assert forbidden_list.status_code == 403
    assert forbidden_create.status_code == 403


def test_list_keys_never_exposes_secrets(bootstrap: Bootstrap, client: TestClient) -> None:
    admin = bootstrap()["api_key"]["secret"]
    response = client.get("/api/v1/workspaces/current/api-keys", headers=auth(admin))
    assert response.status_code == 200
    keys = response.json()
    assert len(keys) == 1
    assert "secret" not in keys[0]
    assert "key_hash" not in keys[0]
    assert admin not in response.text


def test_revoked_key_stops_working(bootstrap: Bootstrap, client: TestClient) -> None:
    admin = bootstrap()["api_key"]["secret"]
    created = client.post(
        "/api/v1/workspaces/current/api-keys", json={"name": "temp"}, headers=auth(admin)
    ).json()
    revoke = client.delete(
        f"/api/v1/workspaces/current/api-keys/{created['id']}", headers=auth(admin)
    )
    assert revoke.status_code == 204
    resp = client.get("/api/v1/workspaces/current", headers=auth(created["secret"]))
    assert resp.status_code == 401


def test_last_admin_key_cannot_be_revoked(bootstrap: Bootstrap, client: TestClient) -> None:
    body = bootstrap()
    admin_secret = body["api_key"]["secret"]
    admin_id = body["api_key"]["id"]

    blocked = client.delete(
        f"/api/v1/workspaces/current/api-keys/{admin_id}", headers=auth(admin_secret)
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "last_admin_key"

    second = client.post(
        "/api/v1/workspaces/current/api-keys",
        json={"name": "backup admin", "role": "admin"},
        headers=auth(admin_secret),
    ).json()
    allowed = client.delete(
        f"/api/v1/workspaces/current/api-keys/{admin_id}", headers=auth(second["secret"])
    )
    assert allowed.status_code == 204
    assert client.get("/api/v1/workspaces/current", headers=auth(admin_secret)).status_code == 401


def test_workspaces_are_isolated(bootstrap: Bootstrap, client: TestClient) -> None:
    first = bootstrap("Workspace One")
    second = bootstrap("Workspace Two")
    first_key_id = first["api_key"]["id"]

    # Workspace two's admin cannot touch workspace one's key.
    response = client.delete(
        f"/api/v1/workspaces/current/api-keys/{first_key_id}",
        headers=auth(second["api_key"]["secret"]),
    )
    assert response.status_code == 404

    # Listings only show the caller's own keys.
    listing = client.get(
        "/api/v1/workspaces/current/api-keys", headers=auth(second["api_key"]["secret"])
    ).json()
    assert [item["id"] for item in listing] == [second["api_key"]["id"]]

    # The first key is still valid.
    still_valid = client.get(
        "/api/v1/workspaces/current", headers=auth(first["api_key"]["secret"])
    )
    assert still_valid.status_code == 200
    assert still_valid.json()["slug"] == "workspace-one"


def test_invalid_key_id_returns_validation_error(bootstrap: Bootstrap, client: TestClient) -> None:
    admin = bootstrap()["api_key"]["secret"]
    response = client.delete("/api/v1/workspaces/current/api-keys/not-a-uuid", headers=auth(admin))
    assert response.status_code == 422
