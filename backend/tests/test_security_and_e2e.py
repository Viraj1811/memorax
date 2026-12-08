"""Phase 9 security, malformed input, provider error, SQLi, concurrency, and E2E tests."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
from fastapi.testclient import TestClient
from google.genai import errors as genai_errors
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.main import create_app
from app.models.memory import Memory
from app.services.llm.gemini import GeminiLLMProvider
from tests.conftest import BOOTSTRAP_TOKEN, make_settings
from tests.test_agent_chat_and_retrieval import AgentStubLLMProvider
from tests.test_conflict_resolution import DeterministicTestEmbeddingProvider


def auth(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


def _bootstrap(client: TestClient, name: str) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/workspaces",
        json={"name": name},
        headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _create_memory(
    client: TestClient,
    secret: str,
    *,
    subject: str,
    predicate: str,
    value: Any,
    statement: str,
    scope: str = "production",
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/memories",
        headers=auth(secret),
        json={
            "subject": subject,
            "predicate": predicate,
            "structured_value": value,
            "statement": statement,
            "scope": scope,
            "context": {"environment": scope},
            "confidence": 0.94,
            "status": "ACTIVE",
            "valid_from": "2026-11-01T00:00:00Z",
            "recorded_at": "2026-11-01T00:00:00Z",
            "source": {
                "source_type": "architecture_doc",
                "source_identifier": f"ADR-{uuid.uuid4().hex[:8]}",
                "original_evidence": statement,
                "source_timestamp": "2026-11-01T00:00:00Z",
                "configured_reliability": 0.95,
            },
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_authentication_rbac_malformed_inputs_and_sql_injection(
    client: TestClient, engine: Engine
) -> None:
    ws = _bootstrap(client, "Security Org")
    admin_secret = ws["api_key"]["secret"]
    ws_id = uuid.UUID(ws["workspace"]["id"])

    # 1. Missing and invalid auth -> 401
    assert client.get("/api/v1/memories").status_code == 401
    assert client.get("/api/v1/memories", headers=auth("not_a_real_key")).status_code == 401

    # 2. Non-admin agent key blocked from admin endpoints -> 403
    agent_key = client.post(
        "/api/v1/workspaces/current/api-keys",
        headers=auth(admin_secret),
        json={"name": "agent-1", "role": "agent"},
    )
    assert agent_key.status_code == 201
    agent_secret = agent_key.json()["secret"]
    agent_keys_resp = client.get(
        "/api/v1/workspaces/current/api-keys", headers=auth(agent_secret)
    )
    assert agent_keys_resp.status_code == 403

    # Revoked key -> 401
    assert (
        client.delete(
            f"/api/v1/workspaces/current/api-keys/{agent_key.json()['id']}",
            headers=auth(admin_secret),
        ).status_code
        == 204
    )
    assert client.get("/api/v1/memories", headers=auth(agent_secret)).status_code == 401

    # 3. Malformed inputs -> 422
    assert (
        client.post(
            "/api/v1/memories",
            headers=auth(admin_secret),
            json={"unexpected_field": True},
        ).status_code
        == 422
    )
    assert client.get("/api/v1/memories/not-a-uuid", headers=auth(admin_secret)).status_code == 422
    assert (
        client.post(
            "/api/v1/memories",
            headers={**auth(admin_secret), "Content-Type": "application/json"},
            content="{malformed-json",
        ).status_code
        == 422
    )

    # 4. SQL injection protection across search/filter/graph endpoints
    seed = _create_memory(
        client,
        admin_secret,
        subject="sqli_guard_service",
        predicate="db_engine",
        value="PostgreSQL 16",
        statement="sqli_guard_service uses PostgreSQL 16.",
    )
    sqli_payloads = [
        "'; DROP TABLE memories; --",
        "' OR '1'='1",
        "\" UNION SELECT * FROM api_keys --",
    ]
    for sqli in sqli_payloads:
        r_mem = client.get(
            "/api/v1/memories",
            headers=auth(admin_secret),
            params={"search": sqli, "scope": sqli},
        )
        assert r_mem.status_code == 200
        assert r_mem.json()["total"] == 0

        r_graph = client.get(
            "/api/v1/graph",
            headers=auth(admin_secret),
            params={"context": sqli},
        )
        assert r_graph.status_code == 200
        assert r_graph.json()["summary"]["memory_nodes"] == 0

    # Confirm table and seeded record remain completely intact.
    with Session(engine) as session:
        rows = session.scalars(select(Memory).where(Memory.workspace_id == ws_id)).all()
        assert len(rows) == 1
        assert str(rows[0].id) == seed["id"]


def test_provider_failure_modes_and_concurrency_protection(engine: Engine) -> None:
    app = create_app(make_settings(gemini_api_key=None), engine)
    app.state.embedding_provider = DeterministicTestEmbeddingProvider()
    with TestClient(app) as c:
        ws = _bootstrap(c, "Provider & Concurrency")
        secret = ws["api_key"]["secret"]

        # 1. Missing Gemini key on extraction -> 503
        unconfigured = c.post(
            "/api/v1/memories/extract",
            headers=auth(secret),
            json={"text": "checkout_api runs Python 3.12."},
        )
        assert unconfigured.status_code == 503

        # 2. Timeout -> 504, rate-limit -> 429, malformed -> 502
        class _FailClient:
            def __init__(self, exc_or_text: Any) -> None:
                self._exc_or_text = exc_or_text
                self.models = self

            def generate_content(self, **_: Any) -> Any:
                if isinstance(self._exc_or_text, Exception):
                    raise self._exc_or_text
                return type("Resp", (), {"text": self._exc_or_text, "usage_metadata": None})()

        app.state.llm_provider = GeminiLLMProvider(
            api_key="fake-key-for-error-test",
            max_retries=0,
            client=_FailClient(httpx.ReadTimeout("timed out")),
        )
        assert (
            c.post(
                "/api/v1/memories/extract",
                headers=auth(secret),
                json={"text": "checkout_api runs Python 3.12."},
            ).status_code
            == 504
        )

        rate_exc = genai_errors.APIError(429, {"error": {"message": "rate limit"}}, None)
        app.state.llm_provider = GeminiLLMProvider(
            api_key="fake-key-for-error-test",
            max_retries=0,
            client=_FailClient(rate_exc),
        )
        assert (
            c.post(
                "/api/v1/memories/extract",
                headers=auth(secret),
                json={"text": "checkout_api runs Python 3.12."},
            ).status_code
            == 429
        )

        app.state.llm_provider = GeminiLLMProvider(
            api_key="fake-key-for-error-test",
            max_retries=0,
            client=_FailClient("{bad json"),
        )
        assert (
            c.post(
                "/api/v1/memories/extract",
                headers=auth(secret),
                json={"text": "checkout_api runs Python 3.12."},
            ).status_code
            == 502
        )

        # 3. Optimistic concurrency control on append_version -> 409 on stale row_version
        mem = _create_memory(
            c,
            secret,
            subject="concurrent_svc",
            predicate="runtime",
            value="3.10",
            statement="concurrent_svc uses Python 3.10.",
        )
        ok_upd = c.post(
            f"/api/v1/memories/{mem['id']}/versions",
            headers=auth(secret),
            json={
                "structured_value": "3.11",
                "statement": "concurrent_svc uses Python 3.11.",
                "expected_row_version": mem["row_version"],
                "change_reason": "first_writer",
                "action": "REPLACE",
                "source": {
                    "source_type": "release_note",
                    "source_identifier": "REL-1",
                    "original_evidence": "Upgraded to 3.11",
                    "source_timestamp": "2026-11-05T00:00:00Z",
                },
            },
        )
        assert ok_upd.status_code == 201

        stale_upd = c.post(
            f"/api/v1/memories/{mem['id']}/versions",
            headers=auth(secret),
            json={
                "structured_value": "3.12",
                "statement": "concurrent_svc uses Python 3.12.",
                "expected_row_version": mem["row_version"],
                "change_reason": "stale_writer",
                "action": "REPLACE",
                "source": {
                    "source_type": "release_note",
                    "source_identifier": "REL-2",
                    "original_evidence": "Upgraded to 3.12",
                    "source_timestamp": "2026-11-06T00:00:00Z",
                },
            },
        )
        assert stale_upd.status_code == 409


def test_end_to_end_lifecycle_from_ingestion_to_benchmark_analytics(engine: Engine) -> None:
    app = create_app(make_settings(), engine)
    app.state.llm_provider = AgentStubLLMProvider()
    app.state.embedding_provider = DeterministicTestEmbeddingProvider()

    with TestClient(app) as c:
        ws = _bootstrap(c, "E2E Workspace")
        secret = ws["api_key"]["secret"]

        # 1. Create baseline + dependency
        m_root = _create_memory(
            c,
            secret,
            subject="e2e_auth",
            predicate="signing_key",
            value="RS256",
            statement="e2e_auth uses RS256 in production.",
        )
        m_dep = _create_memory(
            c,
            secret,
            subject="e2e_edge",
            predicate="verifier",
            value="e2e_auth_jwks",
            statement="e2e_edge validates e2e_auth RS256 tokens.",
        )
        assert (
            c.post(
                "/api/v1/graph/relationships",
                headers=auth(secret),
                json={
                    "source_memory_id": m_dep["id"],
                    "target_memory_id": m_root["id"],
                    "relationship_type": "DEPENDS_ON",
                    "evidence_quote": "e2e_edge verifies e2e_auth tokens.",
                },
            ).status_code
            == 201
        )

        # 2. Conflicting claim via /agent/memory -> flagged OPEN conflict
        ing = c.post(
            "/api/v1/agent/memory",
            headers=auth(secret),
            json={
                "agent_id": "e2e-bot",
                "use_llm_analysis": False,
                "source": {
                    "source_type": "slack",
                    "source_identifier": "slack://e2e/1",
                    "original_evidence": "e2e_auth switched to HS256?",
                    "source_timestamp": "2026-11-10T00:00:00Z",
                    "configured_reliability": 0.4,
                },
                "facts": [
                    {
                        "subject": "e2e_auth",
                        "predicate": "signing_key",
                        "value": "HS256",
                        "statement": "e2e_auth uses HS256 in production.",
                        "scope": "production",
                        "context": {"environment": "production"},
                        "is_uncertain": True,
                        "uncertainty_level": "uncertain",
                    }
                ],
            },
        )
        assert ing.status_code == 201
        conflicts = c.get("/api/v1/conflicts?status=OPEN", headers=auth(secret)).json()["items"]
        assert len(conflicts) == 1

        # 3. Admin resolves conflict -> triggers ImpactEvent on e2e_edge
        res = c.post(
            f"/api/v1/conflicts/{conflicts[0]['id']}/resolve",
            headers=auth(secret),
            json={
                "resolution_action": "REPLACE",
                "resolution_notes": "Confirmed upgrade to EdDSA.",
                "override_value": "EdDSA",
                "override_statement": "e2e_auth migrated to EdDSA in production.",
            },
        )
        assert res.status_code == 200
        assert c.get(f"/api/v1/memories/{m_dep['id']}", headers=auth(secret)).json()[
            "needs_revalidation"
        ] is True

        # 4. Run real held-out benchmark via API and verify it persists in /analytics
        bench = c.post(
            "/api/v1/analytics/benchmarks/run",
            headers=auth(secret),
            json={"split": "eval", "use_llm": False},
        )
        assert bench.status_code == 200, bench.text
        b_body = bench.json()
        assert b_body["total_scenarios"] == 60
        assert b_body["memorax_accuracy"] > b_body["baseline_accuracy"]

        ana = c.get("/api/v1/analytics", headers=auth(secret)).json()
        assert len(ana["benchmark_results"]) == 2
        variants = {r["system_variant"] for r in ana["benchmark_results"]}
        assert variants == {"memorax", "baseline_append_only_semantic"}
