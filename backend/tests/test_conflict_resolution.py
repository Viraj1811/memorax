"""Phase 4 tests: hybrid conflict resolution engine, policy validator, confidence, and review."""

from __future__ import annotations

import hashlib
import math
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.main import create_app
from app.models.conflict import Conflict, ConflictType, ResolutionAction, ResolutionEvent
from app.models.memory import Memory, MemoryVersion
from app.models.memory_relationship import MemoryRelationship
from app.repositories.memories import MemoryRepository
from app.schemas.resolution import (
    ConflictAnalyzeRequest,
    IngestRequest,
    StructuredFactInput,
)
from app.services.confidence import ConfidenceEngine
from app.services.conflict_engine import ConflictResolutionEngine
from app.services.embeddings import EmbeddingResult
from app.services.llm.base import LLMResult
from tests.conftest import BOOTSTRAP_TOKEN, make_settings


def auth(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


class DeterministicTestEmbeddingProvider:
    """Fast deterministic hash-based 384-d unit vectors for conflict-engine unit/API tests."""

    provider_name = "deterministic_test"
    model_name = "deterministic-384"
    dimension = 384

    def embed_text(self, text: str) -> EmbeddingResult:
        return EmbeddingResult(
            vector=self._vec(text),
            provider=self.provider_name,
            model=self.model_name,
            dimension=self.dimension,
            latency_ms=0.5,
        )

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def _vec(self, text: str) -> list[float]:
        # Token-bag projection so shared words yield high cosine similarity deterministically.
        vec = [0.0] * self.dimension
        for tok in text.lower().split():
            digest = hashlib.sha256(tok.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:2], "big") % self.dimension
            sign = 1.0 if digest[2] % 2 == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


class StubLLMProvider:
    provider_name = "gemini"
    model_name = "gemini-2.5-flash"

    def __init__(self, handler: Callable[[str, str, type[Any]], Any]) -> None:
        self._handler = handler

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_content: str,
        schema: type[Any],
        temperature: float = 0.0,
    ) -> LLMResult[Any]:
        raw = self._handler(system_prompt, user_content, schema)
        parsed = schema.model_validate(raw) if isinstance(raw, dict) else raw
        return LLMResult(
            parsed=parsed,
            provider=self.provider_name,
            model=self.model_name,
            latency_ms=10.0,
            prompt_tokens=80,
            completion_tokens=40,
            total_tokens=120,
        )


def _source(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "source_type": "confluence",
        "source_identifier": "ADR-100",
        "original_evidence": "Production server uses Python 3.10.",
        "source_timestamp": "2026-01-10T10:00:00Z",
        "configured_reliability": 0.92,
    }
    data.update(overrides)
    return data


def _fact(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "subject": "production_server",
        "predicate": "python_version",
        "value": "3.10",
        "statement": "Production server uses Python 3.10.",
        "context": {"environment": "production"},
        "scope": "environment:production",
        "valid_from": "2026-01-10T00:00:00Z",
        "evidence_quote": "Production server uses Python 3.10.",
        "evidence_grounded": True,
        "event_type": "assertion",
        "negated": False,
        "is_uncertain": False,
        "uncertainty_level": "certain",
        "confidence": 0.94,
    }
    data.update(overrides)
    return data


@pytest.fixture()
def ctx(engine: Engine) -> tuple[TestClient, Any, dict[str, Any]]:
    app = create_app(make_settings(), engine)
    with TestClient(app) as client:
        app.state.embedding_provider = DeterministicTestEmbeddingProvider()
        ws = client.post(
            "/api/v1/workspaces",
            json={"name": "Conflict Engine Org"},
            headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
        ).json()
        yield client, app, ws


def _ingest(
    client: TestClient,
    secret: str,
    facts: list[dict[str, Any]] | None = None,
    *,
    source: dict[str, Any] | None = None,
    text: str | None = None,
    idempotency_key: str | None = None,
    use_llm_analysis: bool = False,
) -> Any:
    body: dict[str, Any] = {
        "source": source or _source(),
        "use_llm_analysis": use_llm_analysis,
    }
    if facts is not None:
        body["facts"] = facts
    if text is not None:
        body["text"] = text
    if idempotency_key is not None:
        body["idempotency_key"] = idempotency_key
    return client.post("/api/v1/memories/ingest", json=body, headers=auth(secret))


# ---------------------------------------------------------------------------
# Simulator & 7 core decisions
# ---------------------------------------------------------------------------


def test_simulator_new_fact_decides_create(ctx: Any) -> None:
    client, _app, ws = ctx
    res = _ingest(client, ws["api_key"]["secret"], [_fact()])
    assert res.status_code == 201, res.text
    out = res.json()["outcomes"][0]
    assert out["decision"] == "CREATE"
    assert out["detected_conflict_type"] == "NONE"
    assert out["memory"]["status"] == "ACTIVE"
    assert out["memory"]["current_version_number"] == 1


def test_simulator_version_update_migration_decides_replace_and_preserves_history(
    ctx: Any,
) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    r1 = _ingest(client, secret, [_fact()]).json()
    mem_id = r1["outcomes"][0]["memory"]["id"]

    r2 = _ingest(
        client,
        secret,
        [
            _fact(
                value="3.12",
                previous_value="3.10",
                statement="Verified migration to Python 3.12 on December 2.",
                valid_from="2026-12-02T00:00:00Z",
                event_type="migration",
                evidence_quote="migrated from Python 3.10 to Python 3.12",
            )
        ],
        source=_source(
            source_identifier="ADR-200",
            original_evidence="Production migrated from Python 3.10 to Python 3.12 on Dec 2.",
            source_timestamp="2026-12-02T09:00:00Z",
            configured_reliability=0.95,
        ),
    )
    assert r2.status_code == 201, r2.text
    out = r2.json()["outcomes"][0]
    assert out["decision"] == "REPLACE"
    assert out["detected_conflict_type"] == "TEMPORAL_SUPERSESSION"
    assert out["memory"]["id"] == mem_id
    assert out["memory"]["current_version_number"] == 2
    assert out["memory"]["structured_value"] == {"value": "3.12"}

    versions = client.get(f"/api/v1/memories/{mem_id}/versions", headers=auth(secret)).json()[
        "versions"
    ]
    assert len(versions) == 2
    assert versions[0]["structured_value"] == {"value": "3.10"}
    assert versions[0]["status"] == "HISTORICAL"
    assert versions[0]["valid_to"].startswith("2026-12-02")
    assert versions[0]["superseded_at"] is not None
    assert versions[1]["structured_value"] == {"value": "3.12"}
    assert versions[1]["status"] == "ACTIVE"


def test_simulator_different_context_decides_coexist(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    m1 = _ingest(client, secret, [_fact()]).json()["outcomes"][0]["memory"]

    r2 = _ingest(
        client,
        secret,
        [
            _fact(
                value="3.13",
                statement="Staging server uses Python 3.13.",
                context={"environment": "staging"},
                scope="environment:staging",
                evidence_quote="Staging server uses Python 3.13.",
            )
        ],
        source=_source(source_identifier="ADR-101"),
    )
    assert r2.status_code == 201, r2.text
    out = r2.json()["outcomes"][0]
    assert out["decision"] == "COEXIST"
    assert out["detected_conflict_type"] == "CONTEXTUAL_DIFFERENCE"
    assert out["memory"]["id"] != m1["id"]
    assert out["memory"]["status"] == "ACTIVE"

    rels = client.get(f"/api/v1/memories/{out['memory']['id']}/relationships", headers=auth(secret))
    assert len(rels.json()) == 1
    assert rels.json()[0]["relationship_type"] == "RELATES_TO"


def test_simulator_duplicate_decides_merge_without_duplicating_memories(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    m1 = _ingest(client, secret, [_fact()]).json()["outcomes"][0]["memory"]

    r2 = _ingest(
        client,
        secret,
        [_fact(statement="Production server continues running Python 3.10.")],
        source=_source(source_identifier="GH-PR-55", source_type="github"),
    )
    assert r2.status_code == 201
    out = r2.json()["outcomes"][0]
    assert out["decision"] == "MERGE"
    assert out["detected_conflict_type"] == "DUPLICATE_INFORMATION"
    assert out["memory"]["id"] == m1["id"]
    assert out["memory"]["current_version_number"] == 1
    assert client.get("/api/v1/memories", headers=auth(secret)).json()["total"] == 1


def test_simulator_uncertain_conflict_decides_flag_for_review(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    m1 = _ingest(client, secret, [_fact()]).json()["outcomes"][0]["memory"]

    r2 = _ingest(
        client,
        secret,
        [
            _fact(
                value="3.11",
                statement="Someone thought production might be on Python 3.11.",
                is_uncertain=True,
                uncertainty_level="ambiguous",
                confidence=0.45,
                evidence_quote="might be on Python 3.11",
            )
        ],
        source=_source(
            source_type="slack",
            source_identifier="slack://general/1",
            configured_reliability=0.50,
        ),
    )
    assert r2.status_code == 201
    out = r2.json()["outcomes"][0]
    assert out["decision"] == "FLAG_FOR_REVIEW"
    assert out["conflict"] is not None
    assert out["conflict"]["status"] == "OPEN"
    # Existing verified memory stays ACTIVE and unmutated
    still_active = client.get(f"/api/v1/memories/{m1['id']}", headers=auth(secret)).json()
    assert still_active["status"] == "ACTIVE"
    assert still_active["structured_value"] == {"value": "3.10"}


def test_partial_modification_merges_structured_fields_and_preserves_version(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    r1 = _ingest(
        client,
        secret,
        [
            _fact(
                subject="northstar_api",
                predicate="primary_database",
                value={"engine": "PostgreSQL", "version": "16"},
                statement="northstar_api uses PostgreSQL 16.",
            )
        ],
    ).json()
    mem_id = r1["outcomes"][0]["memory"]["id"]

    r2 = _ingest(
        client,
        secret,
        [
            _fact(
                subject="northstar_api",
                predicate="primary_database",
                value={"engine": "PostgreSQL", "version": "16", "deployment": "RDS Multi-AZ"},
                statement="northstar_api PostgreSQL 16 runs on RDS Multi-AZ.",
                valid_from="2026-01-15T00:00:00Z",
                event_type="update",
            )
        ],
        source=_source(source_identifier="ADR-105", configured_reliability=0.95),
    )
    assert r2.status_code == 201
    out = r2.json()["outcomes"][0]
    assert out["decision"] == "MODIFY"
    assert out["detected_conflict_type"] == "PARTIAL_MODIFICATION"
    assert out["memory"]["id"] == mem_id
    assert out["memory"]["current_version_number"] == 2
    assert out["memory"]["structured_value"] == {
        "engine": "PostgreSQL",
        "version": "16",
        "deployment": "RDS Multi-AZ",
    }


def test_reject_ungrounded_contradiction_against_verified_memory(ctx: Any) -> None:
    client, app, ws = ctx
    secret = ws["api_key"]["secret"]
    _ingest(client, secret, [_fact()])

    app.state.llm_provider = StubLLMProvider(
        lambda _s, _u, _sc: {
            "proposed_decision": "REJECT",
            "detected_conflict_type": "DIRECT_CONTRADICTION",
            "severity": "HIGH",
            "semantic_assessment": 0.1,
            "rationale": "Claim is ungrounded and contradicts verified fact.",
        }
    )
    r2 = _ingest(
        client,
        secret,
        [
            _fact(
                value="2.7",
                statement="Production uses Python 2.7.",
                evidence_grounded=False,
                confidence=0.2,
            )
        ],
        source=_source(source_identifier="unverified-1", configured_reliability=0.80),
        use_llm_analysis=True,
    )
    assert r2.status_code == 201
    out = r2.json()["outcomes"][0]
    assert out["decision"] == "REJECT"
    assert out["memory"]["status"] == "REJECTED"


# ---------------------------------------------------------------------------
# Policy guardrails & edge cases
# ---------------------------------------------------------------------------


def test_reject_impossible_temporal_interval(ctx: Any) -> None:
    client, _app, ws = ctx
    r = _ingest(
        client,
        ws["api_key"]["secret"],
        [
            _fact(
                valid_from="2026-05-01T00:00:00Z",
                valid_to="2026-01-01T00:00:00Z",
            )
        ],
    )
    assert r.status_code == 201
    out = r.json()["outcomes"][0]
    assert out["decision"] == "REJECT"
    assert "R10_IMPOSSIBLE_TEMPORAL_REJECT" in out["applicable_rules"]


def test_do_not_reject_solely_for_low_reliability_standalone(ctx: Any) -> None:
    client, _app, ws = ctx
    res = _ingest(
        client,
        ws["api_key"]["secret"],
        [_fact(subject="cache_service", predicate="eviction_policy", value="allkeys-lru")],
        source=_source(
            source_type="slack",
            source_identifier="slack://random/2",
            configured_reliability=0.30,
        ),
    )
    assert res.status_code == 201
    out = res.json()["outcomes"][0]
    assert out["decision"] == "FLAG_FOR_REVIEW"
    assert out["memory"]["status"] == "PENDING_REVIEW"
    assert "R4_NO_REJECT_SOLELY_FOR_LOW_RELIABILITY" in out["applicable_rules"]


def test_do_not_reject_solely_for_low_reliability_when_llm_proposes_reject(ctx: Any) -> None:
    client, app, ws = ctx
    secret = ws["api_key"]["secret"]
    _ingest(client, secret, [_fact()])

    app.state.llm_provider = StubLLMProvider(
        lambda _s, _u, _sc: {
            "proposed_decision": "REJECT",
            "detected_conflict_type": "UNVERIFIED_SOURCE_CONFLICT",
            "severity": "MEDIUM",
            "semantic_assessment": 0.4,
            "rationale": "Source reliability is low.",
        }
    )
    r2 = _ingest(
        client,
        secret,
        [_fact(value="3.11", statement="Production might use Python 3.11.")],
        source=_source(source_type="slack", source_identifier="s2", configured_reliability=0.40),
        use_llm_analysis=True,
    )
    assert r2.status_code == 201
    out = r2.json()["outcomes"][0]
    assert out["proposed_decision"] == "REJECT"
    assert out["decision"] == "FLAG_FOR_REVIEW"
    assert out["validator_verdict"] == "DOWNGRADED_TO_REVIEW"
    assert "R4_NO_REJECT_SOLELY_FOR_LOW_RELIABILITY" in out["applicable_rules"]


def test_newer_timestamp_alone_does_not_auto_replace_verified_memory(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    m1 = _ingest(client, secret, [_fact()]).json()["outcomes"][0]["memory"]

    r2 = _ingest(
        client,
        secret,
        [
            _fact(
                value="3.11",
                statement="Production uses Python 3.11.",
                valid_from="2026-06-01T00:00:00Z",
                event_type="assertion",
            )
        ],
        source=_source(
            source_identifier="EMAIL-99",
            source_timestamp="2026-06-01T00:00:00Z",
            configured_reliability=0.90,
        ),
    )
    assert r2.status_code == 201
    out = r2.json()["outcomes"][0]
    assert out["decision"] == "FLAG_FOR_REVIEW"
    assert out["detected_conflict_type"] == "DIRECT_CONTRADICTION"
    assert "R3B_NEWER_NOT_AUTOMATICALLY_CORRECT" in out["applicable_rules"]
    assert (
        client.get(f"/api/v1/memories/{m1['id']}", headers=auth(secret)).json()["structured_value"]
        == {"value": "3.10"}
    )


def test_llm_unsafe_replace_proposal_overridden_by_policy_validator(ctx: Any) -> None:
    client, app, ws = ctx
    secret = ws["api_key"]["secret"]
    m1 = _ingest(client, secret, [_fact()]).json()["outcomes"][0]["memory"]

    app.state.llm_provider = StubLLMProvider(
        lambda _s, _u, _sc: {
            "proposed_decision": "REPLACE",
            "detected_conflict_type": "DIRECT_CONTRADICTION",
            "severity": "HIGH",
            "semantic_assessment": 0.9,
            "rationale": "Replace with incoming claim.",
        }
    )
    r2 = _ingest(
        client,
        secret,
        [_fact(value="3.9", statement="Production uses Python 3.9.")],
        source=_source(
            source_type="slack", source_identifier="s-weak", configured_reliability=0.45
        ),
        use_llm_analysis=True,
    )
    assert r2.status_code == 201
    out = r2.json()["outcomes"][0]
    assert out["proposed_decision"] == "REPLACE"
    assert out["decision"] == "FLAG_FOR_REVIEW"
    assert out["validator_verdict"] == "DOWNGRADED_TO_REVIEW"
    assert "R1_NO_OVERWRITE_TRUSTED_WITH_UNCERTAIN" in out["applicable_rules"]
    assert (
        client.get(f"/api/v1/memories/{m1['id']}", headers=auth(secret)).json()["structured_value"]
        == {"value": "3.10"}
    )


def test_ambiguous_unknown_value_always_flagged_for_review(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    _ingest(client, secret, [_fact()])

    r2 = _ingest(
        client,
        secret,
        [
            _fact(
                value="unknown",
                statement="Production Python version is currently unknown.",
                uncertainty_level="unknown",
            )
        ],
        source=_source(source_identifier="DOC-2"),
    )
    assert r2.status_code == 201
    out = r2.json()["outcomes"][0]
    assert out["decision"] == "FLAG_FOR_REVIEW"
    assert out["detected_conflict_type"] == "AMBIGUOUS_INFORMATION"
    assert "R2_AMBIGUOUS_REQUIRES_REVIEW" in out["applicable_rules"]


def test_unverified_source_conflict_flagged_and_existing_remains_active(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    m1 = _ingest(client, secret, [_fact()]).json()["outcomes"][0]["memory"]

    r2 = _ingest(
        client,
        secret,
        [_fact(value="3.8", statement="Production runs Python 3.8.")],
        source=_source(source_type="chat", source_identifier="c-1", configured_reliability=0.50),
    )
    assert r2.status_code == 201
    out = r2.json()["outcomes"][0]
    assert out["decision"] == "FLAG_FOR_REVIEW"
    assert out["detected_conflict_type"] == "UNVERIFIED_SOURCE_CONFLICT"
    mem_after = client.get(f"/api/v1/memories/{m1['id']}", headers=auth(secret)).json()
    assert mem_after["status"] == "ACTIVE"


def test_direct_contradiction_creates_conflict_and_contradicts_relationship(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    m1 = _ingest(client, secret, [_fact()]).json()["outcomes"][0]["memory"]

    r2 = _ingest(
        client,
        secret,
        [_fact(value="3.9", statement="Production server actually uses Python 3.9.")],
        source=_source(source_identifier="ADR-102", configured_reliability=0.90),
    )
    assert r2.status_code == 201
    out = r2.json()["outcomes"][0]
    assert out["decision"] == "FLAG_FOR_REVIEW"
    assert out["detected_conflict_type"] == "DIRECT_CONTRADICTION"
    assert out["conflict"]["existing_memory_id"] == m1["id"]
    rels = client.get(f"/api/v1/memories/{m1['id']}/relationships", headers=auth(secret)).json()
    assert any(r["relationship_type"] == "CONTRADICTS" for r in rels)


def test_dependency_inconsistency_detected_when_dependents_exist(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    m_db = _ingest(
        client,
        secret,
        [
            _fact(
                subject="core_db",
                predicate="primary_database",
                value="PostgreSQL 16",
                statement="core_db runs PostgreSQL 16.",
            )
        ],
    ).json()["outcomes"][0]["memory"]

    m_auth = _ingest(
        client,
        secret,
        [
            _fact(
                subject="auth_service",
                predicate="session_store",
                value="core_db",
                statement="auth_service depends on core_db.",
            )
        ],
        source=_source(source_identifier="ADR-103"),
    ).json()["outcomes"][0]["memory"]

    client.post(
        "/api/v1/memories/relationships",
        json={
            "source_memory_id": m_auth["id"],
            "target_memory_id": m_db["id"],
            "relationship_type": "DEPENDS_ON",
        },
        headers=auth(secret),
    )

    r3 = _ingest(
        client,
        secret,
        [
            _fact(
                subject="core_db",
                predicate="primary_database",
                value="PostgreSQL 16",
                statement="core_db is no longer PostgreSQL 16.",
                negated=True,
                event_type="negation",
            )
        ],
        source=_source(source_identifier="ADR-104", configured_reliability=0.95),
    )
    assert r3.status_code == 201
    out = r3.json()["outcomes"][0]
    assert out["decision"] == "FLAG_FOR_REVIEW"
    assert out["detected_conflict_type"] == "DEPENDENCY_INCONSISTENCY"
    assert "R9_DEPENDENCY_IMPACT_CHECK" in out["applicable_rules"]


def test_historical_non_overlapping_interval_coexists(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    _ingest(
        client,
        secret,
        [_fact(valid_from="2026-06-01T00:00:00Z")],
    )

    r2 = _ingest(
        client,
        secret,
        [
            _fact(
                value="3.8",
                statement="In 2025 the production server ran Python 3.8.",
                valid_from="2025-01-01T00:00:00Z",
                valid_to="2025-12-31T00:00:00Z",
            )
        ],
        source=_source(source_identifier="ARCHIVE-2025"),
    )
    assert r2.status_code == 201
    assert r2.json()["outcomes"][0]["decision"] == "COEXIST"


def test_explicit_negation_conflicts_with_active_affirmative_memory(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    _ingest(client, secret, [_fact()])

    r2 = _ingest(
        client,
        secret,
        [
            _fact(
                value="3.10",
                statement="Production server does not use Python 3.10.",
                negated=True,
                event_type="negation",
            )
        ],
        source=_source(source_identifier="ADR-111", configured_reliability=0.92),
    )
    assert r2.status_code == 201
    out = r2.json()["outcomes"][0]
    assert out["decision"] == "FLAG_FOR_REVIEW"
    assert out["detected_conflict_type"] == "DIRECT_CONTRADICTION"


# ---------------------------------------------------------------------------
# Natural language ingest, dry-run analyze, confidence, audit & idempotency
# ---------------------------------------------------------------------------


def test_natural_language_ingest_with_llm_extraction_and_multi_fact(ctx: Any) -> None:
    client, app, ws = ctx
    secret = ws["api_key"]["secret"]

    def _handler(_sys: str, user: str, schema: type[Any]) -> dict[str, Any]:
        if schema.__name__ == "LLMExtractionResult":
            return {
                "facts": [
                    {
                        "subject": "billing_api",
                        "predicate": "language",
                        "value": "Go",
                        "statement": "billing_api is written in Go.",
                        "evidence_quote": "billing_api is written in Go",
                        "confidence": 0.94,
                    },
                    {
                        "subject": "billing_api",
                        "predicate": "cloud_region",
                        "value": "us-east-1",
                        "statement": "billing_api runs in us-east-1.",
                        "evidence_quote": "runs in us-east-1",
                        "confidence": 0.93,
                    },
                ]
            }
        return {
            "proposed_decision": "CREATE",
            "detected_conflict_type": "NONE",
            "severity": "LOW",
            "semantic_assessment": 0.9,
            "rationale": "Clean extraction.",
        }

    app.state.llm_provider = StubLLMProvider(_handler)
    res = _ingest(
        client,
        secret,
        text="billing_api is written in Go and runs in us-east-1.",
        source=_source(
            source_identifier="DOC-NL-1",
            original_evidence="billing_api is written in Go and runs in us-east-1.",
        ),
        use_llm_analysis=True,
    )
    assert res.status_code == 201, res.text
    outcomes = res.json()["outcomes"]
    assert len(outcomes) == 2
    assert [o["decision"] for o in outcomes] == ["CREATE", "CREATE"]


def test_dry_run_analyze_endpoint_does_not_mutate_database(ctx: Any, engine: Engine) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    _ingest(client, secret, [_fact()])

    with Session(engine) as session:
        before_mem = session.execute(select(func.count()).select_from(Memory)).scalar_one()
        before_ver = session.execute(select(func.count()).select_from(MemoryVersion)).scalar_one()
        before_conf = session.execute(select(func.count()).select_from(Conflict)).scalar_one()
        before_ev = session.execute(select(func.count()).select_from(ResolutionEvent)).scalar_one()

    res = client.post(
        "/api/v1/conflicts/analyze",
        json={
            "facts": [
                _fact(
                    value="3.12",
                    previous_value="3.10",
                    statement="Migrated to Python 3.12.",
                    valid_from="2026-12-02T00:00:00Z",
                    event_type="migration",
                )
            ],
            "source": _source(source_identifier="DRY-1"),
            "use_llm_analysis": False,
        },
        headers=auth(secret),
    )
    assert res.status_code == 200, res.text
    analysis = res.json()["analyses"][0]
    assert analysis["validated_decision"] == "REPLACE"
    assert analysis["detected_conflict_type"] == "TEMPORAL_SUPERSESSION"
    assert analysis["confidence_estimate"]["is_calibrated_probability"] is False

    with Session(engine) as session:
        assert session.execute(select(func.count()).select_from(Memory)).scalar_one() == before_mem
        assert (
            session.execute(select(func.count()).select_from(MemoryVersion)).scalar_one()
            == before_ver
        )
        assert (
            session.execute(select(func.count()).select_from(Conflict)).scalar_one() == before_conf
        )
        assert (
            session.execute(select(func.count()).select_from(ResolutionEvent)).scalar_one()
            == before_ev
        )


def test_confidence_engine_is_transparent_and_not_calibrated_probability() -> None:
    ce = ConfidenceEngine()
    from app.schemas.extraction import UncertaintyDetails

    est = ce.estimate(
        source_reliability=0.9,
        evidence_grounded=True,
        evidence_quote="exact quote",
        context={"environment": "production"},
        scope="environment:production",
        valid_from=None,
        valid_to=None,
        raw_confidence=0.9,
        uncertainty=UncertaintyDetails(is_uncertain=False, level="certain", markers=[]),
        value="3.12",
    )
    assert est.is_calibrated_probability is False
    assert "not a calibrated probability" in est.scoring_note.lower()
    assert set(est.components) == {
        "source_reliability",
        "supporting_evidence",
        "context_certainty",
        "temporal_certainty",
        "semantic_assessment",
    }
    assert pytest.approx(sum(est.weights.values()), abs=1e-3) == 1.0


def test_resolution_event_contains_all_required_audit_fields(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    _ingest(client, secret, [_fact()])
    _ingest(
        client,
        secret,
        [_fact(value="3.9", statement="Production runs Python 3.9.")],
        source=_source(source_identifier="ADR-AUDIT"),
    )

    res = client.get("/api/v1/resolutions", headers=auth(secret))
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) == 2
    latest = items[0]
    assert latest["incoming_fact"]["subject"] == "production_server"
    assert len(latest["existing_memory_ids"]) >= 1
    assert latest["detected_conflict_type"] == "DIRECT_CONTRADICTION"
    assert latest["action"] == "FLAG_FOR_REVIEW"
    assert latest["confidence_after"] is not None
    assert latest["confidence_breakdown"]["is_calibrated_probability"] is False
    assert len(latest["supporting_evidence"]) >= 1
    assert len(latest["conflicting_evidence"]) >= 1
    assert len(latest["applicable_rules"]) >= 1
    assert latest["explanation"]
    assert len(latest["affected_memory_ids"]) >= 1
    assert latest["created_at"]


def test_resolutions_endpoint_filtering_and_workspace_isolation(ctx: Any) -> None:
    client, _app, ws_a = ctx
    ws_b = client.post(
        "/api/v1/workspaces",
        json={"name": "Isolated WS"},
        headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
    ).json()

    _ingest(client, ws_a["api_key"]["secret"], [_fact()])
    only_create = client.get(
        "/api/v1/resolutions?action=CREATE", headers=auth(ws_a["api_key"]["secret"])
    ).json()
    assert only_create["total"] == 1
    assert (
        client.get("/api/v1/resolutions", headers=auth(ws_b["api_key"]["secret"])).json()["total"]
        == 0
    )


def test_idempotent_ingest_replay_does_not_duplicate_memories_or_events(
    ctx: Any, engine: Engine
) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]

    first = _ingest(client, secret, [_fact()], idempotency_key="batch-001")
    assert first.status_code == 201
    assert first.json()["idempotent_replay"] is False

    replay = _ingest(client, secret, [_fact()], idempotency_key="batch-001")
    assert replay.status_code == 200
    assert replay.headers["x-idempotent-replay"] == "true"
    assert replay.json()["idempotent_replay"] is True
    assert (
        replay.json()["outcomes"][0]["memory"]["id"]
        == first.json()["outcomes"][0]["memory"]["id"]
    )

    with Session(engine) as session:
        assert session.execute(select(func.count()).select_from(Memory)).scalar_one() == 1
        assert session.execute(select(func.count()).select_from(ResolutionEvent)).scalar_one() == 1


def test_idempotent_ingest_conflicting_payload_returns_409(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    _ingest(client, secret, [_fact()], idempotency_key="batch-conflict")
    conflict = _ingest(
        client,
        secret,
        [_fact(value="3.12", statement="Different payload.")],
        idempotency_key="batch-conflict",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"


# ---------------------------------------------------------------------------
# Manual review actions, authorization, and concurrency
# ---------------------------------------------------------------------------


def _create_flagged_conflict(client: TestClient, secret: str) -> tuple[str, str]:
    m1 = _ingest(client, secret, [_fact()]).json()["outcomes"][0]["memory"]["id"]
    c1 = _ingest(
        client,
        secret,
        [_fact(value="3.9", statement="Production runs Python 3.9.")],
        source=_source(source_identifier="ADR-CONFLICT"),
    ).json()["outcomes"][0]["conflict"]["id"]
    return m1, c1


def test_manual_review_requires_admin_key_agent_forbidden(ctx: Any) -> None:
    client, _app, ws = ctx
    admin_secret = ws["api_key"]["secret"]
    _m1, conflict_id = _create_flagged_conflict(client, admin_secret)

    agent_key = client.post(
        "/api/v1/workspaces/current/api-keys",
        json={"name": "worker-agent", "role": "agent"},
        headers=auth(admin_secret),
    ).json()["secret"]

    res = client.post(
        f"/api/v1/conflicts/{conflict_id}/resolve",
        json={"resolution_action": "REJECT", "resolution_notes": "Agent attempt"},
        headers=auth(agent_key),
    )
    assert res.status_code == 403


def test_manual_review_cross_workspace_returns_404(ctx: Any) -> None:
    client, _app, ws_a = ctx
    _m1, conflict_id = _create_flagged_conflict(client, ws_a["api_key"]["secret"])

    ws_b = client.post(
        "/api/v1/workspaces",
        json={"name": "Other Admin WS"},
        headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
    ).json()

    res = client.post(
        f"/api/v1/conflicts/{conflict_id}/resolve",
        json={"resolution_action": "REJECT", "resolution_notes": "Cross-tenant attempt"},
        headers=auth(ws_b["api_key"]["secret"]),
    )
    assert res.status_code == 404


def test_manual_review_replace_updates_memory_preserves_version_and_audits(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    m1, conflict_id = _create_flagged_conflict(client, secret)

    res = client.post(
        f"/api/v1/conflicts/{conflict_id}/resolve",
        json={
            "resolution_action": "REPLACE",
            "resolution_notes": "Confirmed rollback to Python 3.9 by SRE.",
            "reviewer_id": "sre-lead",
        },
        headers=auth(secret),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["conflict"]["status"] == "RESOLVED"
    assert body["conflict"]["resolved_action"] == "REPLACE"
    assert body["affected_memory"]["id"] == m1
    assert body["affected_memory"]["current_version_number"] == 2
    assert body["affected_memory"]["structured_value"] == {"value": "3.9"}
    assert body["resolution_event"]["actor_type"] == "HUMAN"
    assert body["resolution_event"]["actor_id"] == "sre-lead"


def test_manual_review_modify_merges_value_and_resolves_conflict(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    m1 = _ingest(
        client,
        secret,
        [
            _fact(
                subject="api",
                predicate="config",
                value={"timeout": 30, "retries": 2},
                statement="api timeout 30 retries 2",
            )
        ],
    ).json()["outcomes"][0]["memory"]["id"]

    c1 = _ingest(
        client,
        secret,
        [
            _fact(
                subject="api",
                predicate="config",
                value={"timeout": 60},
                statement="api timeout might be 60",
                is_uncertain=True,
                uncertainty_level="uncertain",
            )
        ],
        source=_source(source_identifier="SLACK-MOD", configured_reliability=0.5),
    ).json()["outcomes"][0]["conflict"]["id"]

    res = client.post(
        f"/api/v1/conflicts/{c1}/resolve",
        json={"resolution_action": "MODIFY", "resolution_notes": "Confirmed timeout=60."},
        headers=auth(secret),
    )
    assert res.status_code == 200
    assert res.json()["affected_memory"]["structured_value"] == {"timeout": 60, "retries": 2}
    assert (
        len(client.get(f"/api/v1/memories/{m1}/versions", headers=auth(secret)).json()["versions"])
        == 2
    )


def test_manual_review_coexist_activates_both_memories(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    m1, conflict_id = _create_flagged_conflict(client, secret)

    res = client.post(
        f"/api/v1/conflicts/{conflict_id}/resolve",
        json={"resolution_action": "COEXIST", "resolution_notes": "Legacy cluster stays 3.9."},
        headers=auth(secret),
    )
    assert res.status_code == 200
    assert res.json()["affected_memory"]["status"] == "ACTIVE"
    assert client.get(f"/api/v1/memories/{m1}", headers=auth(secret)).json()["status"] == "ACTIVE"


def test_manual_review_reject_keeps_existing_active_and_rejects_incoming(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    m1, conflict_id = _create_flagged_conflict(client, secret)

    res = client.post(
        f"/api/v1/conflicts/{conflict_id}/resolve",
        json={"resolution_action": "REJECT", "resolution_notes": "False alarm."},
        headers=auth(secret),
    )
    assert res.status_code == 200
    assert res.json()["conflict"]["status"] == "RESOLVED"
    assert (
        client.get(f"/api/v1/memories/{m1}", headers=auth(secret)).json()["structured_value"]
        == {"value": "3.10"}
    )


def test_manual_review_dismiss_marks_conflict_dismissed(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    _m1, conflict_id = _create_flagged_conflict(client, secret)

    res = client.post(
        f"/api/v1/conflicts/{conflict_id}/resolve",
        json={"resolution_action": "DISMISS", "resolution_notes": "Noise."},
        headers=auth(secret),
    )
    assert res.status_code == 200
    assert res.json()["conflict"]["status"] == "DISMISSED"


def test_manual_review_double_resolve_returns_409_conflict(ctx: Any) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    _m1, conflict_id = _create_flagged_conflict(client, secret)

    r1 = client.post(
        f"/api/v1/conflicts/{conflict_id}/resolve",
        json={"resolution_action": "REJECT", "resolution_notes": "First decision."},
        headers=auth(secret),
    )
    assert r1.status_code == 200
    r2 = client.post(
        f"/api/v1/conflicts/{conflict_id}/resolve",
        json={"resolution_action": "REPLACE", "resolution_notes": "Second decision."},
        headers=auth(secret),
    )
    assert r2.status_code == 409
    assert r2.json()["error"]["code"] == "conflict_already_resolved"


def test_concurrent_update_protection_on_merge_and_replace(
    ctx: Any, engine: Engine
) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]
    ws_id = uuid.UUID(ws["workspace"]["id"])
    m1 = _ingest(client, secret, [_fact()]).json()["outcomes"][0]["memory"]["id"]

    repo = MemoryRepository()
    with Session(engine) as session:
        repo.merge_memory(
            session, workspace_id=ws_id, memory_id=uuid.UUID(m1), expected_row_version=1
        )
        with pytest.raises(ConflictError):
            repo.merge_memory(
                session, workspace_id=ws_id, memory_id=uuid.UUID(m1), expected_row_version=1
            )


def test_atomic_rollback_when_second_fact_in_ingest_fails(
    ctx: Any, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _app, ws = ctx
    secret = ws["api_key"]["secret"]

    from app.api.v1.endpoints import memories as memories_endpoint

    orig_apply = memories_endpoint._resolution_engine._apply_evaluated_fact
    call_count = 0

    def _fail_on_second(*args: Any, **kwargs: Any) -> Any:
        nonlocal call_count
        call_count += 1
        if call_count == 2:
            raise RuntimeError("simulated mid-batch failure")
        return orig_apply(*args, **kwargs)

    monkeypatch.setattr(
        memories_endpoint._resolution_engine, "_apply_evaluated_fact", _fail_on_second
    )
    res = _ingest(
        client,
        secret,
        [
            _fact(subject="svc_a", predicate="lang", value="Python"),
            _fact(subject="svc_b", predicate="lang", value="Rust"),
        ],
    )
    assert res.status_code == 500

    with Session(engine) as session:
        assert session.execute(select(func.count()).select_from(Memory)).scalar_one() == 0
        assert session.execute(select(func.count()).select_from(ResolutionEvent)).scalar_one() == 0


def test_direct_service_analyze_and_ingest_unit(engine: Engine) -> None:
    """Verify ConflictResolutionEngine can be invoked directly as a service."""
    ws_id = uuid.uuid4()
    from app.models.workspace import Workspace

    with Session(engine) as session:
        session.add(Workspace(id=ws_id, name="Direct Engine WS", slug="direct-engine-ws"))
        session.commit()

    eng = ConflictResolutionEngine()
    emb = DeterministicTestEmbeddingProvider()
    llm = StubLLMProvider(
        lambda _s, _u, _sc: {
            "proposed_decision": "CREATE",
            "detected_conflict_type": "NONE",
            "severity": "LOW",
            "semantic_assessment": 0.9,
            "rationale": "ok",
        }
    )

    from app.schemas.memory import SourceInput

    with Session(engine) as session:
        analysis = eng.analyze(
            session,
            workspace_id=ws_id,
            payload=ConflictAnalyzeRequest(
                facts=[StructuredFactInput(**_fact())],
                source=SourceInput(**_source()),
                use_llm_analysis=False,
            ),
            llm_provider=llm,
            embedding_provider=emb,
        )
        assert analysis.analyses[0].validated_decision == ResolutionAction.CREATE
        assert analysis.analyses[0].detected_conflict_type == ConflictType.NONE

        ingested = eng.ingest(
            session,
            workspace_id=ws_id,
            payload=IngestRequest(
                facts=[StructuredFactInput(**_fact())],
                source=SourceInput(**_source()),
                use_llm_analysis=False,
            ),
            llm_provider=llm,
            embedding_provider=emb,
        )
        assert len(ingested.outcomes) == 1
        assert ingested.outcomes[0].decision == ResolutionAction.CREATE
        assert (
            session.execute(select(func.count()).select_from(MemoryRelationship)).scalar_one()
            == 0
        )
