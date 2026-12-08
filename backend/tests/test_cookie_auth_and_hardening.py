"""Tests for server-managed HttpOnly cookie sessions, CSRF, size/rate guards, and scope matching."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.main import create_app
from app.schemas.extraction import LLMExtractionResult
from app.services.llm.gemini import GeminiLLMProvider
from app.services.normalization import scope_matches, scope_variants
from tests.conftest import BOOTSTRAP_TOKEN, make_settings


def _bootstrap(client: TestClient, name: str = "Security Hardening WS") -> dict:
    resp = client.post(
        "/api/v1/workspaces",
        json={"name": name},
        headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_http_only_cookie_session_csrf_and_revocation(engine: Engine) -> None:
    app = create_app(make_settings(), engine)
    with TestClient(app) as client:
        ws = _bootstrap(client, "Cookie Auth WS")
        secret = ws["api_key"]["secret"]
        key_id = ws["api_key"]["id"]

        # Unauthenticated session lookup returns 401.
        assert client.get("/api/v1/auth/session").status_code == 401

        # Exchange API key for server-signed HttpOnly session cookie + CSRF token.
        login = client.post("/api/v1/auth/session", json={"api_key": secret})
        assert login.status_code == 200, login.text
        body = login.json()
        assert body["workspace"]["id"] == ws["workspace"]["id"]
        assert body["key_prefix"] == ws["api_key"]["key_prefix"]
        assert body["csrf_token"]
        assert secret not in login.text
        assert "memorax_session" in login.cookies
        assert "HttpOnly" in (login.headers.get("set-cookie") or "")

        # Cookie-authenticated GET succeeds without Authorization header.
        me = client.get("/api/v1/auth/session")
        assert me.status_code == 200
        assert client.get("/api/v1/workspaces/current").status_code == 200

        # State-changing POST via cookie MUST fail without X-CSRF-Token.
        no_csrf = client.post(
            "/api/v1/memories",
            json={
                "subject": "csrf_probe",
                "predicate": "check",
                "structured_value": "blocked",
                "statement": "Should not write without CSRF token.",
                "scope": "production",
                "source": {
                    "source_type": "test",
                    "source_identifier": "csrf-1",
                    "original_evidence": "Should not write without CSRF token.",
                    "source_timestamp": "2026-12-01T00:00:00Z",
                    "configured_reliability": 0.9,
                },
            },
        )
        assert no_csrf.status_code == 403
        assert no_csrf.json()["error"]["code"] == "csrf_failed"

        # Untrusted Origin header on cookie POST is rejected.
        bad_origin = client.post(
            "/api/v1/memories",
            headers={"X-CSRF-Token": body["csrf_token"], "Origin": "https://evil.example"},
            json={
                "subject": "csrf_probe",
                "predicate": "check",
                "structured_value": "blocked",
                "statement": "Cross-origin attack blocked.",
                "scope": "production",
                "source": {
                    "source_type": "test",
                    "source_identifier": "csrf-2",
                    "original_evidence": "Cross-origin attack blocked.",
                    "source_timestamp": "2026-12-01T00:00:00Z",
                    "configured_reliability": 0.9,
                },
            },
        )
        assert bad_origin.status_code == 403

        # Valid CSRF token + allowed Origin succeeds via HttpOnly cookie alone.
        ok_post = client.post(
            "/api/v1/memories",
            headers={
                "X-CSRF-Token": body["csrf_token"],
                "Origin": "http://localhost:3000",
            },
            json={
                "subject": "cookie_auth_service",
                "predicate": "status",
                "structured_value": "ok",
                "statement": "Created via HttpOnly cookie session.",
                "scope": "production",
                "confidence": 0.95,
                "source": {
                    "source_type": "test",
                    "source_identifier": "cookie-1",
                    "original_evidence": "Created via HttpOnly cookie session.",
                    "source_timestamp": "2026-12-01T00:00:00Z",
                    "configured_reliability": 0.95,
                },
            },
        )
        assert ok_post.status_code == 201, ok_post.text

        # Create second admin key to revoke the first key, verifying immediate session invalidation.
        second_key = client.post(
            "/api/v1/workspaces/current/api-keys",
            headers={"X-CSRF-Token": body["csrf_token"]},
            json={"name": "Secondary Admin", "role": "admin"},
        ).json()
        revoke = client.delete(
            f"/api/v1/workspaces/current/api-keys/{key_id}",
            headers={"Authorization": f"Bearer {second_key['secret']}"},
        )
        assert revoke.status_code == 204
        assert client.get("/api/v1/workspaces/current").status_code == 401

        # Sign out clears cookies cleanly.
        logout = client.delete("/api/v1/auth/session")
        assert logout.status_code == 200


def test_request_size_limit_rate_limit_and_provider_network_error(engine: Engine) -> None:
    app = create_app(
        make_settings(max_request_bytes=1024, rate_limit_per_minute=4),
        engine,
    )
    with TestClient(app) as client:
        # Health endpoints exempt from rate limits and carry security headers.
        for _ in range(6):
            h = client.get("/api/v1/health")
            assert h.status_code == 200
            assert h.headers.get("permissions-policy") == "camera=(), microphone=(), geolocation=()"

        # Oversized request rejected with 413 in standard error envelope.
        oversized = client.post(
            "/api/v1/workspaces",
            headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
            json={"name": "A" * 2048},
        )
        assert oversized.status_code == 413
        assert oversized.json()["error"]["code"] == "payload_too_large"

        # Rate limiter triggers 429 after 4 non-health requests.
        statuses = [client.get("/api/v1/auth/session").status_code for _ in range(5)]
        assert 429 in statuses

    # Network error handling in GeminiLLMProvider raises ProviderError (502), never unhandled 500.
    class NetworkFailingClient:
        class _Models:
            @staticmethod
            def generate_content(**kwargs):
                raise httpx.ConnectError("DNS lookup failed")

        models = _Models()

    provider = GeminiLLMProvider(
        api_key="dummy", model_name="gemini-2.5-flash", client=NetworkFailingClient()
    )
    with pytest.raises(Exception) as exc_info:
        provider.generate_structured(
            system_prompt="test", user_content="test", schema=LLMExtractionResult
        )
    assert getattr(exc_info.value, "status_code", None) == 502


def test_canonical_scope_matching() -> None:
    assert "environment:production" in scope_variants("production")
    assert scope_matches("environment:production", "production") is True
    assert scope_matches("production", "environment:production") is True
    assert scope_matches("environment:staging", "production") is False
    assert scope_matches("environment:testing", "production") is False
