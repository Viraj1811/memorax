"""End-to-end verification of SNH-AI-03 Scenarios A, B, and C through the real memory engine."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.main import create_app
from tests.conftest import BOOTSTRAP_TOKEN, make_settings
from tests.test_conflict_resolution import DeterministicTestEmbeddingProvider


def _auth(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


def _ingest(
    client: TestClient,
    secret: str,
    *,
    facts: list[dict[str, Any]],
    source_type: str,
    source_id: str,
    source_ts: str,
    reliability: float,
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/memories/ingest",
        headers=_auth(secret),
        json={
            "facts": facts,
            "source": {
                "source_type": source_type,
                "source_identifier": source_id,
                "original_evidence": facts[0]["statement"],
                "source_timestamp": source_ts,
                "configured_reliability": reliability,
            },
            "use_llm_analysis": False,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_scenario_a_software_engineering_memory(engine: Engine) -> None:
    app = create_app(make_settings(), engine)
    app.state.embedding_provider = DeterministicTestEmbeddingProvider()
    with TestClient(app) as client:
        ws = client.post(
            "/api/v1/workspaces",
            json={"name": "Scenario A SWE"},
            headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
        ).json()
        secret = ws["api_key"]["secret"]

        # Dec 1: Production uses Python 3.10
        r1 = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "platform_api",
                    "predicate": "python_version",
                    "value": "Python 3.10",
                    "statement": "platform_api uses Python 3.10 in production.",
                    "scope": "production",
                    "context": {"environment": "production"},
                    "valid_from": "2026-12-01T00:00:00Z",
                    "evidence_quote": "platform_api uses Python 3.10 in production.",
                    "confidence": 0.94,
                }
            ],
            source_type="architecture_doc",
            source_id="adr-py310",
            source_ts="2026-12-01T09:00:00Z",
            reliability=0.95,
        )
        assert r1["outcomes"][0]["decision"] == "CREATE"
        prod_mem_id = r1["outcomes"][0]["memory"]["id"]

        # Dependent Dockerfile memory linked via DEPENDS_ON
        r_doc = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "platform_dockerfile",
                    "predicate": "base_image",
                    "value": "python:3.10-slim",
                    "statement": "platform_dockerfile builds on platform_api Python runtime.",
                    "scope": "production",
                    "context": {"environment": "production"},
                    "valid_from": "2026-12-01T01:00:00Z",
                    "evidence_quote": "platform_dockerfile builds on platform_api Python runtime.",
                    "confidence": 0.92,
                }
            ],
            source_type="dockerfile",
            source_id="Dockerfile.prod",
            source_ts="2026-12-01T09:30:00Z",
            reliability=0.93,
        )
        doc_mem_id = r_doc["outcomes"][0]["memory"]["id"]
        rel = client.post(
            "/api/v1/graph/relationships",
            headers=_auth(secret),
            json={
                "source_memory_id": doc_mem_id,
                "target_memory_id": prod_mem_id,
                "relationship_type": "DEPENDS_ON",
                "provenance_kind": "VERIFIED",
                "evidence_quote": "Dockerfile FROM python image matches platform_api runtime.",
            },
        )
        assert rel.status_code == 201

        # Dec 2: Verified deployment updates production to Python 3.12 -> REPLACE + impact
        r2 = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "platform_api",
                    "predicate": "python_version",
                    "value": "Python 3.12",
                    "previous_value": "Python 3.10",
                    "statement": (
                        "Verified deployment updated platform_api to Python 3.12 in production."
                    ),
                    "scope": "production",
                    "context": {"environment": "production"},
                    "valid_from": "2026-12-02T00:00:00Z",
                    "evidence_quote": (
                        "Verified deployment updated platform_api to Python 3.12 in production."
                    ),
                    "event_type": "migration",
                    "confidence": 0.96,
                }
            ],
            source_type="deployment_log",
            source_id="deploy-312",
            source_ts="2026-12-02T12:00:00Z",
            reliability=0.97,
        )
        assert r2["outcomes"][0]["decision"] == "REPLACE"

        # Dec 3: Testing environment uses Python 3.13 -> COEXIST
        r3 = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "platform_api",
                    "predicate": "python_version",
                    "value": "Python 3.13",
                    "statement": "platform_api uses Python 3.13 in testing.",
                    "scope": "testing",
                    "context": {"environment": "testing"},
                    "valid_from": "2026-12-03T00:00:00Z",
                    "evidence_quote": "platform_api uses Python 3.13 in testing.",
                    "confidence": 0.92,
                }
            ],
            source_type="ci_config",
            source_id="ci-test-313",
            source_ts="2026-12-03T10:00:00Z",
            reliability=0.92,
        )
        assert r3["outcomes"][0]["decision"] == "COEXIST"

        # Outdated / low-reliability document claims Python 3.9 -> protected & flagged
        r4 = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "platform_api",
                    "predicate": "python_version",
                    "value": "Python 3.9",
                    "statement": "Legacy wiki says platform_api uses Python 3.9 in production.",
                    "scope": "production",
                    "context": {"environment": "production"},
                    "valid_from": "2026-12-03T12:00:00Z",
                    "evidence_quote": (
                        "Legacy wiki says platform_api uses Python 3.9 in production."
                    ),
                    "confidence": 0.4,
                }
            ],
            source_type="stale_wiki",
            source_id="wiki-old-9",
            source_ts="2026-12-03T12:00:00Z",
            reliability=0.35,
        )
        assert r4["outcomes"][0]["decision"] == "FLAG_FOR_REVIEW"

        # Verify current production is still Python 3.12, testing is 3.13, Dec 1 snapshot is 3.10,
        # and Dockerfile dependency was marked needs_revalidation=True.
        cur_prod = client.get(
            "/api/v1/memories",
            params={"scope": "production", "status": "ACTIVE"},
            headers=_auth(secret),
        ).json()["items"]
        py_prod = [m for m in cur_prod if m["subject"] == "platform_api"]
        assert py_prod[0]["structured_value"] == {"value": "Python 3.12"}

        cur_test = client.get(
            "/api/v1/memories",
            params={"scope": "testing", "status": "ACTIVE"},
            headers=_auth(secret),
        ).json()["items"]
        assert cur_test[0]["structured_value"] == {"value": "Python 3.13"}

        snap_dec1 = client.get(
            "/api/v1/memories/snapshot",
            params={"valid_at": "2026-12-01T12:00:00Z", "scope": "production"},
            headers=_auth(secret),
        ).json()["items"]
        assert any(m["structured_value"] == {"value": "Python 3.10"} for m in snap_dec1)

        doc_mem = client.get(f"/api/v1/memories/{doc_mem_id}", headers=_auth(secret)).json()
        assert doc_mem["needs_revalidation"] is True


def test_scenario_b_personal_assistant_memory(engine: Engine) -> None:
    app = create_app(make_settings(), engine)
    app.state.embedding_provider = DeterministicTestEmbeddingProvider()
    with TestClient(app) as client:
        ws = client.post(
            "/api/v1/workspaces",
            json={"name": "Scenario B Assistant"},
            headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
        ).json()
        secret = ws["api_key"]["secret"]

        # Lives in Jamnagar initially
        r1 = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "user_profile",
                    "predicate": "residence",
                    "value": "Jamnagar",
                    "statement": "The user lives in Jamnagar.",
                    "scope": "permanent",
                    "context": {"mode": "permanent"},
                    "valid_from": "2026-01-01T00:00:00Z",
                    "evidence_quote": "The user lives in Jamnagar.",
                    "confidence": 0.95,
                }
            ],
            source_type="user_profile",
            source_id="prof-1",
            source_ts="2026-01-01T10:00:00Z",
            reliability=0.95,
        )
        assert r1["outcomes"][0]["decision"] == "CREATE"
        mem_id = r1["outcomes"][0]["memory"]["id"]

        # Moves to Ahmedabad -> REPLACE
        r2 = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "user_profile",
                    "predicate": "residence",
                    "value": "Ahmedabad",
                    "previous_value": "Jamnagar",
                    "statement": "The user moved permanently to Ahmedabad.",
                    "scope": "permanent",
                    "context": {"mode": "permanent"},
                    "valid_from": "2026-10-01T00:00:00Z",
                    "evidence_quote": "The user moved permanently to Ahmedabad.",
                    "event_type": "migration",
                    "confidence": 0.96,
                }
            ],
            source_type="user_statement",
            source_id="move-1",
            source_ts="2026-10-01T10:00:00Z",
            reliability=0.96,
        )
        assert r2["outcomes"][0]["decision"] == "REPLACE"

        # Temporary travel does not replace permanent residence -> COEXIST
        r3 = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "user_profile",
                    "predicate": "residence",
                    "value": "Bengaluru",
                    "statement": "The user is staying in Bengaluru for a 3-day conference.",
                    "scope": "temporary_travel",
                    "context": {"mode": "temporary_travel"},
                    "valid_from": "2026-11-15T00:00:00Z",
                    "valid_to": "2026-11-18T00:00:00Z",
                    "evidence_quote": "The user is staying in Bengaluru for a 3-day conference.",
                    "confidence": 0.9,
                }
            ],
            source_type="calendar_event",
            source_id="cal-trip-1",
            source_ts="2026-11-14T10:00:00Z",
            reliability=0.9,
        )
        assert r3["outcomes"][0]["decision"] == "COEXIST"

        # Uncertain conflicting claim -> FLAG_FOR_REVIEW
        r4 = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "user_profile",
                    "predicate": "residence",
                    "value": "Surat",
                    "statement": "Maybe the user relocated to Surat.",
                    "scope": "permanent",
                    "context": {"mode": "permanent"},
                    "valid_from": "2026-12-01T00:00:00Z",
                    "evidence_quote": "Maybe the user relocated to Surat.",
                    "is_uncertain": True,
                    "uncertainty_level": "speculative",
                    "confidence": 0.35,
                }
            ],
            source_type="hearsay",
            source_id="msg-uncertain",
            source_ts="2026-12-01T10:00:00Z",
            reliability=0.35,
        )
        assert r4["outcomes"][0]["decision"] == "FLAG_FOR_REVIEW"

        # Verify Jamnagar historically preserved & Ahmedabad remains active permanent residence
        hist = client.get(f"/api/v1/memories/{mem_id}/history", headers=_auth(secret)).json()
        assert len(hist["versions"]) == 2
        snap_feb = client.get(
            "/api/v1/memories/snapshot",
            params={"valid_at": "2026-02-01T00:00:00Z", "scope": "permanent"},
            headers=_auth(secret),
        ).json()["items"]
        assert snap_feb[0]["structured_value"] == {"value": "Jamnagar"}
        cur_perm = client.get(
            "/api/v1/memories",
            params={"scope": "permanent", "status": "ACTIVE"},
            headers=_auth(secret),
        ).json()["items"]
        assert cur_perm[0]["structured_value"] == {"value": "Ahmedabad"}


def test_scenario_c_enterprise_policy_memory(engine: Engine) -> None:
    app = create_app(make_settings(), engine)
    app.state.embedding_provider = DeterministicTestEmbeddingProvider()
    with TestClient(app) as client:
        ws = client.post(
            "/api/v1/workspaces",
            json={"name": "Scenario C Policy"},
            headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
        ).json()
        secret = ws["api_key"]["secret"]

        # Existing engineering expense policy
        r1 = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "expense_policy",
                    "predicate": "approval_rules",
                    "value": {"auto_approve_limit_usd": 250, "receipt_required": True},
                    "statement": (
                        "Engineering expense policy auto-approves up to $250 with receipt required."
                    ),
                    "scope": "department:engineering",
                    "context": {"department": "engineering"},
                    "valid_from": "2026-01-01T00:00:00Z",
                    "evidence_quote": (
                        "Engineering expense policy auto-approves up to $250 with receipt required."
                    ),
                    "confidence": 0.95,
                }
            ],
            source_type="policy_handbook",
            source_id="pol-eng-1",
            source_ts="2026-01-01T09:00:00Z",
            reliability=0.95,
        )
        assert r1["outcomes"][0]["decision"] == "CREATE"

        # Verified partial attribute update -> MODIFY preserves untouched receipt_required
        r2 = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "expense_policy",
                    "predicate": "approval_rules",
                    "value": {"escalation_role": "vp_engineering"},
                    "statement": "Engineering expense policy adds VP engineering escalation.",
                    "scope": "department:engineering",
                    "context": {"department": "engineering"},
                    "valid_from": "2026-06-01T00:00:00Z",
                    "evidence_quote": "Engineering expense policy adds VP engineering escalation.",
                    "confidence": 0.95,
                }
            ],
            source_type="policy_handbook",
            source_id="pol-eng-2",
            source_ts="2026-06-01T09:00:00Z",
            reliability=0.95,
        )
        assert r2["outcomes"][0]["decision"] == "MODIFY"
        merged = r2["outcomes"][0]["memory"]["structured_value"]
        assert merged["auto_approve_limit_usd"] == 250
        assert merged["receipt_required"] is True
        assert merged["escalation_role"] == "vp_engineering"

        # Department-specific finance policy coexists -> COEXIST
        r3 = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "expense_policy",
                    "predicate": "approval_rules",
                    "value": {"auto_approve_limit_usd": 100, "receipt_required": True},
                    "statement": "Finance expense policy auto-approves up to $100.",
                    "scope": "department:finance",
                    "context": {"department": "finance"},
                    "valid_from": "2026-06-01T00:00:00Z",
                    "evidence_quote": "Finance expense policy auto-approves up to $100.",
                    "confidence": 0.95,
                }
            ],
            source_type="policy_handbook",
            source_id="pol-fin-1",
            source_ts="2026-06-01T10:00:00Z",
            reliability=0.95,
        )
        assert r3["outcomes"][0]["decision"] == "COEXIST"

        # Unverified contradictory document -> FLAG_FOR_REVIEW
        r4 = _ingest(
            client,
            secret,
            facts=[
                {
                    "subject": "expense_policy",
                    "predicate": "approval_rules",
                    "value": {"auto_approve_limit_usd": 5000, "receipt_required": False},
                    "statement": (
                        "Draft memo says engineering auto-approves $5000 without receipts."
                    ),
                    "scope": "department:engineering",
                    "context": {"department": "engineering"},
                    "valid_from": "2026-12-01T00:00:00Z",
                    "evidence_quote": (
                        "Draft memo says engineering auto-approves $5000 without receipts."
                    ),
                    "confidence": 0.35,
                }
            ],
            source_type="unverified_draft",
            source_id="draft-99",
            source_ts="2026-12-01T10:00:00Z",
            reliability=0.30,
        )
        assert r4["outcomes"][0]["decision"] == "FLAG_FOR_REVIEW"
