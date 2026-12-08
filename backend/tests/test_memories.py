"""Phase 2 tests: memory CRUD, isolation, version preservation, bitemporal queries,
transactions, concurrency protection, idempotency, relationships, conflicts, and seed."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.seed import SEED_WORKSPACE_SLUG, seed_synthetic_company_data
from app.models.conflict import (
    ConflictSeverity,
    ConflictStatus,
    ConflictType,
    ResolutionAction,
)
from app.models.conversation import MessageRole
from app.models.memory import Memory, MemoryStatus, MemoryVersion
from app.models.memory_relationship import RelationshipType
from app.models.source import Source
from app.repositories.conflicts import ConflictRepository
from app.repositories.conversations import ConversationRepository
from app.repositories.memories import MemoryRepository
from app.repositories.telemetry import TelemetryRepository
from app.schemas.memory import (
    BenchmarkResultCreate,
    ConflictCreate,
    ConversationCreate,
    InferenceMetricCreate,
    MemoryCreate,
    MessageCreate,
    SourceInput,
)
from tests.conftest import BOOTSTRAP_TOKEN

Bootstrap = Callable[..., dict[str, Any]]


def auth(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


@pytest.fixture()
def bootstrap(client: TestClient) -> Bootstrap:
    def _create(name: str = "Acme Cloud") -> dict[str, Any]:
        response = client.post(
            "/api/v1/workspaces",
            json={"name": name},
            headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
        )
        assert response.status_code == 201, response.text
        return response.json()

    return _create


def _memory_payload(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "subject": "billing-service",
        "predicate": "primary_database",
        "structured_value": {"engine": "PostgreSQL", "version": "16"},
        "statement": "billing-service uses PostgreSQL 16 as its primary database.",
        "scope": "service:billing-service",
        "context": {"environment": "production", "region": "us-east-1"},
        "confidence": 0.94,
        "status": "ACTIVE",
        "source": {
            "source_type": "confluence",
            "source_identifier": "ADR-101",
            "title": "Billing DB Migration",
            "original_evidence": "Billing service moved to PostgreSQL 16 on Jan 1.",
            "source_timestamp": "2026-01-05T10:00:00Z",
            "configured_reliability": 0.92,
            "metadata_json": {"author": "eng-lead"},
        },
        "valid_from": "2026-01-01T00:00:00Z",
    }
    data.update(overrides)
    return data


def test_create_get_and_filter_memories(bootstrap: Bootstrap, client: TestClient) -> None:
    ws = bootstrap("Alpha Org")
    headers = auth(ws["api_key"]["secret"])

    embedding = [0.01] * 384
    r1 = client.post(
        "/api/v1/memories",
        json=_memory_payload(embedding=embedding),
        headers=headers,
    )
    assert r1.status_code == 201, r1.text
    m1 = r1.json()
    assert m1["workspace_id"] == ws["workspace"]["id"]
    assert m1["subject"] == "billing-service"
    assert m1["predicate"] == "primary_database"
    assert m1["structured_value"] == {"engine": "PostgreSQL", "version": "16"}
    assert m1["status"] == "ACTIVE"
    assert m1["current_version_number"] == 1
    assert m1["row_version"] == 1
    assert len(m1["versions"]) == 1
    assert m1["latest_source"]["source_identifier"] == "ADR-101"

    # Create a second memory with DISPUTED status and lower confidence
    r2 = client.post(
        "/api/v1/memories",
        json=_memory_payload(
            subject="auth-service",
            predicate="session_ttl_minutes",
            structured_value={"minutes": 60},
            statement="auth-service session TTL is 60 minutes.",
            scope="service:auth-service",
            confidence=0.55,
            status="DISPUTED",
            source={
                "source_type": "slack",
                "source_identifier": "slack://auth/1234",
                "original_evidence": "Session TTL might be 60m.",
                "source_timestamp": "2026-02-01T12:00:00Z",
                "configured_reliability": 0.55,
            },
        ),
        headers=headers,
    )
    assert r2.status_code == 201, r2.text

    # Get by ID
    fetched = client.get(f"/api/v1/memories/{m1['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == m1["id"]

    # Filter by status, subject, scope, source_type, min_confidence, search
    by_status = client.get("/api/v1/memories?status=DISPUTED", headers=headers).json()
    assert by_status["total"] == 1
    assert by_status["items"][0]["subject"] == "auth-service"

    by_source = client.get("/api/v1/memories?source_type=confluence", headers=headers).json()
    assert by_source["total"] == 1
    assert by_source["items"][0]["id"] == m1["id"]

    by_conf = client.get("/api/v1/memories?min_confidence=0.9", headers=headers).json()
    assert by_conf["total"] == 1

    by_search = client.get("/api/v1/memories?search=PostgreSQL", headers=headers).json()
    assert by_search["total"] == 1


@pytest.mark.parametrize("status_value", [s.value for s in MemoryStatus])
def test_all_memory_statuses_are_supported(
    bootstrap: Bootstrap, client: TestClient, status_value: str
) -> None:
    ws = bootstrap(f"Status-{status_value}")
    headers = auth(ws["api_key"]["secret"])
    response = client.post(
        "/api/v1/memories",
        json=_memory_payload(status=status_value, idempotency_key=f"status-{status_value}"),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == status_value


def test_version_preservation_never_destroys_previous_versions(
    bootstrap: Bootstrap, client: TestClient, engine: Engine
) -> None:
    ws = bootstrap("Versioning Org")
    headers = auth(ws["api_key"]["secret"])

    created = client.post(
        "/api/v1/memories",
        json=_memory_payload(
            structured_value={"engine": "MySQL", "version": "8.0"},
            statement="billing-service uses MySQL 8.0.",
            valid_from="2026-01-01T00:00:00Z",
            recorded_at="2026-01-05T10:00:00Z",
        ),
        headers=headers,
    ).json()
    memory_id = created["id"]

    # Append v2
    updated = client.post(
        f"/api/v1/memories/{memory_id}/versions",
        json={
            "structured_value": {"engine": "PostgreSQL", "version": "16"},
            "statement": "billing-service migrated to PostgreSQL 16.",
            "confidence": 0.98,
            "status": "ACTIVE",
            "valid_from": "2026-02-01T00:00:00Z",
            "recorded_at": "2026-02-02T09:00:00Z",
            "expected_row_version": 1,
            "change_reason": "db_migration",
            "action": "REPLACE",
            "source": {
                "source_type": "confluence",
                "source_identifier": "ADR-202",
                "original_evidence": "Cutover to PostgreSQL 16 completed Feb 1.",
                "source_timestamp": "2026-02-02T09:00:00Z",
                "configured_reliability": 0.97,
            },
        },
        headers=headers,
    )
    assert updated.status_code == 201, updated.text
    body = updated.json()
    assert body["current_version_number"] == 2
    assert body["row_version"] == 2
    assert body["structured_value"] == {"engine": "PostgreSQL", "version": "16"}

    versions = client.get(f"/api/v1/memories/{memory_id}/versions", headers=headers).json()[
        "versions"
    ]
    assert len(versions) == 2
    v1, v2 = versions
    assert v1["version_number"] == 1
    assert v1["structured_value"] == {"engine": "MySQL", "version": "8.0"}
    assert v1["statement"] == "billing-service uses MySQL 8.0."
    assert v1["status"] == "HISTORICAL"
    assert v1["valid_to"].startswith("2026-02-01")
    assert v1["superseded_at"].startswith("2026-02-02")

    assert v2["version_number"] == 2
    assert v2["structured_value"] == {"engine": "PostgreSQL", "version": "16"}
    assert v2["status"] == "ACTIVE"
    assert v2["valid_to"] is None
    assert v2["superseded_at"] is None

    # Provenance endpoint returns both sources, both lineage entries, and audit events
    prov = client.get(f"/api/v1/memories/{memory_id}/provenance", headers=headers).json()
    assert len(prov["sources"]) == 2
    assert [entry["version"]["version_number"] for entry in prov["lineage"]] == [1, 2]
    assert [ev["action"] for ev in prov["resolution_events"]] == ["CREATE", "REPLACE"]

    with Session(engine) as session:
        count = session.execute(
            select(func.count())
            .select_from(MemoryVersion)
            .where(MemoryVersion.memory_id == uuid.UUID(memory_id))
        ).scalar_one()
        assert count == 2


def test_bitemporal_queries_distinguish_valid_time_and_recorded_time(
    bootstrap: Bootstrap, client: TestClient
) -> None:
    ws = bootstrap("Temporal Org")
    headers = auth(ws["api_key"]["secret"])

    # Fact was true from Jan 1, but system only learned it on Feb 1
    created = client.post(
        "/api/v1/memories",
        json=_memory_payload(
            structured_value={"tier": "silver"},
            statement="Customer tier was silver starting Jan 1.",
            valid_from="2026-01-01T00:00:00Z",
            recorded_at="2026-02-01T12:00:00Z",
        ),
        headers=headers,
    ).json()
    memory_id = created["id"]

    # Upgrade to gold effective Mar 1, recorded Mar 2
    client.post(
        f"/api/v1/memories/{memory_id}/versions",
        json={
            "structured_value": {"tier": "gold"},
            "statement": "Customer tier upgraded to gold on Mar 1.",
            "valid_from": "2026-03-01T00:00:00Z",
            "recorded_at": "2026-03-02T09:00:00Z",
            "action": "REPLACE",
            "change_reason": "tier_upgrade",
            "source": {
                "source_type": "api",
                "source_identifier": "crm-sync-2",
                "original_evidence": "Tier updated to gold.",
                "source_timestamp": "2026-03-02T09:00:00Z",
                "configured_reliability": 0.95,
            },
        },
        headers=headers,
    )

    # 1. Valid on Jan 15, known on Jan 20 -> empty (system did not know until Feb 1!)
    before_learned = client.get(
        "/api/v1/memories",
        params={"valid_at": "2026-01-15T00:00:00Z", "recorded_at": "2026-01-20T00:00:00Z"},
        headers=headers,
    ).json()
    assert before_learned["total"] == 0

    # 2. Valid on Jan 15, known on Feb 10 -> returns v1 (silver)
    after_learned = client.get(
        "/api/v1/memories",
        params={"valid_at": "2026-01-15T00:00:00Z", "recorded_at": "2026-02-10T00:00:00Z"},
        headers=headers,
    ).json()
    assert after_learned["total"] == 1
    assert after_learned["items"][0]["structured_value"] == {"tier": "silver"}
    assert after_learned["items"][0]["current_version_number"] == 1

    # 3. Valid on Feb 15, known now -> returns v1 (silver)
    feb_state = client.get(
        "/api/v1/memories",
        params={"valid_at": "2026-02-15T00:00:00Z"},
        headers=headers,
    ).json()
    assert feb_state["total"] == 1
    assert feb_state["items"][0]["structured_value"] == {"tier": "silver"}

    # 4. Valid on Mar 10, known on Feb 20 -> v2 (gold) not exposed; system still believes v1
    mar_before_rec = client.get(
        "/api/v1/memories",
        params={"valid_at": "2026-03-10T00:00:00Z", "recorded_at": "2026-02-20T00:00:00Z"},
        headers=headers,
    ).json()
    assert mar_before_rec["total"] == 1
    assert mar_before_rec["items"][0]["structured_value"] == {"tier": "silver"}
    assert mar_before_rec["items"][0]["current_version_number"] == 1

    # 5. Valid on Mar 10, known on Mar 10 -> returns v2 (gold)
    mar_after_rec = client.get(
        "/api/v1/memories",
        params={"valid_at": "2026-03-10T00:00:00Z", "recorded_at": "2026-03-10T00:00:00Z"},
        headers=headers,
    ).json()
    assert mar_after_rec["total"] == 1
    assert mar_after_rec["items"][0]["structured_value"] == {"tier": "gold"}
    assert mar_after_rec["items"][0]["current_version_number"] == 2


def test_workspace_isolation_returns_404_and_hides_foreign_data(
    bootstrap: Bootstrap, client: TestClient, engine: Engine
) -> None:
    ws_a = bootstrap("Workspace A")
    ws_b = bootstrap("Workspace B")
    headers_a = auth(ws_a["api_key"]["secret"])
    headers_b = auth(ws_b["api_key"]["secret"])

    m_a = client.post("/api/v1/memories", json=_memory_payload(), headers=headers_a).json()
    m_b = client.post(
        "/api/v1/memories",
        json=_memory_payload(subject="ws-b-service"),
        headers=headers_b,
    ).json()

    # Cross-workspace reads and writes all return 404
    assert client.get(f"/api/v1/memories/{m_a['id']}", headers=headers_b).status_code == 404
    assert (
        client.get(f"/api/v1/memories/{m_a['id']}/versions", headers=headers_b).status_code == 404
    )
    assert (
        client.get(f"/api/v1/memories/{m_a['id']}/provenance", headers=headers_b).status_code == 404
    )
    assert (
        client.get(f"/api/v1/memories/{m_a['id']}/relationships", headers=headers_b).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/memories/{m_a['id']}/versions",
            json={
                "statement": "hijack attempt",
                "source": {
                    "source_type": "api",
                    "source_identifier": "x",
                    "original_evidence": "x",
                    "source_timestamp": "2026-02-01T00:00:00Z",
                },
            },
            headers=headers_b,
        ).status_code
        == 404
    )

    # Cross-workspace relationship linking returns 404
    cross_rel = client.post(
        "/api/v1/memories/relationships",
        json={
            "source_memory_id": m_b["id"],
            "target_memory_id": m_a["id"],
            "relationship_type": "DEPENDS_ON",
        },
        headers=headers_b,
    )
    assert cross_rel.status_code == 404

    # Listing only shows caller's workspace
    list_b = client.get("/api/v1/memories", headers=headers_b).json()
    assert [item["id"] for item in list_b["items"]] == [m_b["id"]]

    # Conflict in workspace A is hidden (404) from workspace B
    with Session(engine) as session:
        conflict_repo = ConflictRepository()
        c_a = conflict_repo.create_conflict(
            session,
            workspace_id=uuid.UUID(ws_a["workspace"]["id"]),
            payload=ConflictCreate(
                existing_memory_id=uuid.UUID(m_a["id"]),
                incoming_statement="billing-service uses SQLite.",
                incoming_value={"engine": "SQLite"},
                conflict_type=ConflictType.VALUE_CONTRADICTION,
                severity=ConflictSeverity.HIGH,
                status=ConflictStatus.OPEN,
                reason="Contradicts PostgreSQL 16.",
                proposed_action=ResolutionAction.FLAG_FOR_REVIEW,
            ),
        )
        c_a_id = str(c_a.id)

    assert client.get("/api/v1/conflicts", headers=headers_b).json()["total"] == 0
    assert client.get(f"/api/v1/conflicts/{c_a_id}", headers=headers_b).status_code == 404
    assert client.get("/api/v1/conflicts", headers=headers_a).json()["total"] == 1
    assert client.get(f"/api/v1/conflicts/{c_a_id}", headers=headers_a).status_code == 200


def test_duplicate_and_idempotent_ingestion(
    bootstrap: Bootstrap, client: TestClient, engine: Engine
) -> None:
    ws = bootstrap("Idempotent Org")
    headers = auth(ws["api_key"]["secret"])

    payload = _memory_payload(idempotency_key="ingest-adr-101-db")
    first = client.post("/api/v1/memories", json=payload, headers=headers)
    assert first.status_code == 201
    assert "x-idempotent-replay" not in first.headers

    # Exact replay -> 200, same ID, no duplicate versions
    replay = client.post("/api/v1/memories", json=payload, headers=headers)
    assert replay.status_code == 200
    assert replay.headers["x-idempotent-replay"] == "true"
    assert replay.json()["id"] == first.json()["id"]
    assert len(replay.json()["versions"]) == 1

    # Different payload with same idempotency key -> 409 conflict
    different = _memory_payload(
        idempotency_key="ingest-adr-101-db",
        statement="Different statement with same key",
    )
    conflict = client.post("/api/v1/memories", json=different, headers=headers)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    # Two distinct memories sharing identical source metadata reuse one Source row
    second = client.post(
        "/api/v1/memories",
        json=_memory_payload(
            subject="payments-worker",
            predicate="primary_database",
            statement="payments-worker shares PostgreSQL 16.",
            idempotency_key="ingest-adr-101-worker",
        ),
        headers=headers,
    )
    assert second.status_code == 201
    assert second.json()["latest_source_id"] == first.json()["latest_source_id"]

    with Session(engine) as session:
        src_count = session.execute(
            select(func.count())
            .select_from(Source)
            .where(Source.workspace_id == uuid.UUID(ws["workspace"]["id"]))
        ).scalar_one()
        assert src_count == 1


def test_concurrency_protection_and_transaction_rollback(
    bootstrap: Bootstrap, client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = bootstrap("Concurrency Org")
    headers = auth(ws["api_key"]["secret"])

    created = client.post("/api/v1/memories", json=_memory_payload(), headers=headers).json()
    memory_id = created["id"]

    # First update advances row_version from 1 -> 2
    ok_update = client.post(
        f"/api/v1/memories/{memory_id}/versions",
        json={
            "confidence": 0.97,
            "expected_row_version": 1,
            "source": _memory_payload()["source"],
        },
        headers=headers,
    )
    assert ok_update.status_code == 201
    assert ok_update.json()["row_version"] == 2

    # Stale writer passing expected_row_version=1 is rejected with 409
    stale_update = client.post(
        f"/api/v1/memories/{memory_id}/versions",
        json={
            "confidence": 0.60,
            "expected_row_version": 1,
            "source": _memory_payload()["source"],
        },
        headers=headers,
    )
    assert stale_update.status_code == 409
    assert stale_update.json()["error"]["code"] == "concurrent_modification"

    # Invalid embedding dimension is rejected cleanly
    bad_emb = client.post(
        "/api/v1/memories",
        json=_memory_payload(embedding=[0.1, 0.2, 0.3]),
        headers=headers,
    )
    assert bad_emb.status_code == 422
    assert bad_emb.json()["error"]["code"] == "invalid_embedding_dimension"

    # Simulated failure mid-transaction rolls back Source, Memory, and MemoryVersion atomically
    repo = MemoryRepository()

    def _boom(*args: object, **kwargs: object) -> object:
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr(repo._conflicts, "record_resolution_event", _boom)
    ws_id = uuid.UUID(ws["workspace"]["id"])
    with Session(engine) as session:
        before_mem = session.execute(select(func.count()).select_from(Memory)).scalar_one()
        before_ver = session.execute(select(func.count()).select_from(MemoryVersion)).scalar_one()

        with pytest.raises(RuntimeError, match="simulated audit failure"):
            repo.create_memory(
                session,
                workspace_id=ws_id,
                payload=MemoryCreate(
                    subject="rollback-svc",
                    predicate="owner",
                    structured_value={"team": "infra"},
                    statement="rollback-svc is owned by infra.",
                    confidence=0.9,
                    source=SourceInput(
                        source_type="api",
                        source_identifier="rollback-src-1",
                        original_evidence="Owned by infra.",
                        source_timestamp=datetime(2026, 2, 1, tzinfo=UTC),
                    ),
                ),
                expected_embedding_dim=384,
            )

        after_mem = session.execute(select(func.count()).select_from(Memory)).scalar_one()
        after_ver = session.execute(select(func.count()).select_from(MemoryVersion)).scalar_one()
        assert after_mem == before_mem
        assert after_ver == before_ver


def test_memory_relationships_and_conflicts_listing(
    bootstrap: Bootstrap, client: TestClient
) -> None:
    ws = bootstrap("Graph Org")
    headers = auth(ws["api_key"]["secret"])

    m1 = client.post(
        "/api/v1/memories",
        json=_memory_payload(subject="api-gateway", predicate="auth_provider"),
        headers=headers,
    ).json()
    m2 = client.post(
        "/api/v1/memories",
        json=_memory_payload(subject="auth-service", predicate="oidc_issuer"),
        headers=headers,
    ).json()

    rel = client.post(
        "/api/v1/memories/relationships",
        json={
            "source_memory_id": m1["id"],
            "target_memory_id": m2["id"],
            "relationship_type": RelationshipType.DEPENDS_ON.value,
            "confidence": 0.95,
            "description": "api-gateway validates JWTs against auth-service.",
        },
        headers=headers,
    )
    assert rel.status_code == 201, rel.text
    assert rel.json()["relationship_type"] == "DEPENDS_ON"

    # Duplicate relationship -> 409
    dup = client.post(
        "/api/v1/memories/relationships",
        json={
            "source_memory_id": m1["id"],
            "target_memory_id": m2["id"],
            "relationship_type": RelationshipType.DEPENDS_ON.value,
        },
        headers=headers,
    )
    assert dup.status_code == 409

    # Self-loop -> 422
    self_loop = client.post(
        "/api/v1/memories/relationships",
        json={
            "source_memory_id": m1["id"],
            "target_memory_id": m1["id"],
            "relationship_type": "SUPPORTS",
        },
        headers=headers,
    )
    assert self_loop.status_code == 422

    # List relationships from either side returns the edge
    rels_m1 = client.get(f"/api/v1/memories/{m1['id']}/relationships", headers=headers).json()
    rels_m2 = client.get(f"/api/v1/memories/{m2['id']}/relationships", headers=headers).json()
    assert len(rels_m1) == 1
    assert len(rels_m2) == 1


def test_seed_script_is_deterministic_and_idempotent(engine: Engine) -> None:
    with Session(engine) as session:
        first = seed_synthetic_company_data(session, embedding_dimension=384)
        assert first.created_workspace is True
        assert first.workspace_slug == SEED_WORKSPACE_SLUG
        assert first.memories == 8
        assert first.memory_versions == 9
        assert first.sources == 6
        assert first.relationships == 4
        assert first.conflicts == 1
        assert first.resolution_events == 4
        assert first.conversations == 1
        assert first.messages == 2
        assert first.inference_metrics == 1
        assert first.benchmark_results == 1

        second = seed_synthetic_company_data(session, embedding_dimension=384)
        assert second.created_workspace is False
        assert second.workspace_id == first.workspace_id


def test_conversations_and_telemetry_repositories_workspace_isolated(
    bootstrap: Bootstrap, engine: Engine
) -> None:
    ws_a = uuid.UUID(bootstrap("Conv A")["workspace"]["id"])
    ws_b = uuid.UUID(bootstrap("Conv B")["workspace"]["id"])

    conv_repo = ConversationRepository()
    tel_repo = TelemetryRepository()

    with Session(engine) as session:
        conv = conv_repo.create_conversation(
            session,
            workspace_id=ws_a,
            payload=ConversationCreate(title="Architecture Q&A", model_name="gemini-2.5-flash"),
        )
        msg = conv_repo.append_message(
            session,
            workspace_id=ws_a,
            conversation_id=conv.id,
            payload=MessageCreate(role=MessageRole.USER, content="Which database do we use?"),
        )
        assert msg.sequence_number == 1

        metric = tel_repo.record_inference_metric(
            session,
            workspace_id=ws_a,
            payload=InferenceMetricCreate(
                conversation_id=conv.id,
                message_id=msg.id,
                operation="retrieval",
                provider="local",
                model_name="all-MiniLM-L6-v2",
                latency_ms=12.4,
                prompt_tokens=10,
                completion_tokens=0,
                total_tokens=10,
            ),
        )
        assert metric.latency_ms == 12.4

        bench = tel_repo.record_benchmark_result(
            session,
            workspace_id=ws_a,
            payload=BenchmarkResultCreate(
                run_name="unit-test-run",
                system_variant="memorax",
                dataset_name="synthetic-unit",
                dataset_size=10,
                conflict_precision=0.9,
                conflict_recall=0.85,
                stale_memory_rate=0.05,
                answer_accuracy=0.92,
                avg_latency_ms=42.0,
                started_at=datetime(2026, 3, 1, tzinfo=UTC),
            ),
        )
        assert bench.answer_accuracy == 0.92

        assert len(conv_repo.list_conversations(session, workspace_id=ws_b)) == 0
        assert len(tel_repo.list_inference_metrics(session, workspace_id=ws_b)) == 0
        assert len(tel_repo.list_benchmark_results(session, workspace_id=ws_b)) == 0
        with pytest.raises(NotFoundError):
            conv_repo.get_conversation(session, workspace_id=ws_b, conversation_id=conv.id)
