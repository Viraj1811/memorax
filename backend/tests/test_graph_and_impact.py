"""Phase 6 tests: graph structure, dependency impact, cycle handling, and isolation."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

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


def _create_memory(
    client: TestClient,
    secret: str,
    *,
    subject: str,
    predicate: str,
    value: Any,
    statement: str,
    scope: str = "production",
    context: dict[str, Any] | None = None,
    confidence: float = 0.92,
    status: str = "ACTIVE",
    valid_from: str = "2026-01-01T00:00:00Z",
    recorded_at: str = "2026-01-01T00:00:00Z",
    source_id: str | None = None,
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
            "context": context or {"environment": scope},
            "confidence": confidence,
            "status": status,
            "valid_from": valid_from,
            "recorded_at": recorded_at,
            "source": {
                "source_type": "architecture_doc",
                "source_identifier": source_id or f"doc-{uuid.uuid4().hex[:8]}",
                "title": f"{subject} doc",
                "original_evidence": statement,
                "source_timestamp": valid_from,
                "configured_reliability": 0.95,
            },
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_relationship_lifecycle_validation_and_provenance(
    client: TestClient, bootstrap: Bootstrap
) -> None:
    ws = bootstrap("Graph Rel Lifecycle")
    secret = ws["api_key"]["secret"]

    m_auth = _create_memory(
        client,
        secret,
        subject="auth_service",
        predicate="token_format",
        value="JWT-RS256",
        statement="auth_service issues JWT-RS256 tokens.",
    )
    m_gateway = _create_memory(
        client,
        secret,
        subject="api_gateway",
        predicate="auth_verification",
        value="verify JWT-RS256",
        statement="api_gateway verifies JWT-RS256 tokens.",
    )

    # Do not invent dependencies without evidence -> 422.
    no_ev = client.post(
        "/api/v1/graph/relationships",
        headers=auth(secret),
        json={
            "source_memory_id": m_gateway["id"],
            "target_memory_id": m_auth["id"],
            "relationship_type": "DEPENDS_ON",
            "confidence": 0.9,
        },
    )
    assert no_ev.status_code == 422

    # Self-loop -> 422.
    self_loop = client.post(
        "/api/v1/graph/relationships",
        headers=auth(secret),
        json={
            "source_memory_id": m_auth["id"],
            "target_memory_id": m_auth["id"],
            "relationship_type": "DEPENDS_ON",
            "evidence_quote": "invalid self reference",
        },
    )
    assert self_loop.status_code == 422

    # Create all required relationship types across verified & AI-suggested provenance.
    all_types = [
        ("DEPENDS_ON", "VERIFIED"),
        ("SUPPORTS", "VERIFIED"),
        ("CONTRADICTS", "AI_SUGGESTED"),
        ("SUPERSEDES", "VERIFIED"),
        ("DERIVED_FROM", "AI_SUGGESTED"),
        ("RELATED_TO", "VERIFIED"),
        ("BELONGS_TO_CONTEXT", "VERIFIED"),
    ]
    created_ids: list[str] = []
    for rel_type, prov in all_types:
        r = client.post(
            "/api/v1/graph/relationships",
            headers=auth(secret),
            json={
                "source_memory_id": m_gateway["id"],
                "target_memory_id": m_auth["id"],
                "relationship_type": rel_type,
                "provenance_kind": prov,
                "confidence": 0.88,
                "evidence_quote": f"Evidence linking gateway to auth ({rel_type}).",
            },
        )
        assert r.status_code == 201, r.text
        data = r.json()
        assert data["relationship_type"] == rel_type
        assert data["provenance_kind"] == prov
        created_ids.append(data["id"])

    # Duplicate relationship -> 409.
    dup = client.post(
        "/api/v1/graph/relationships",
        headers=auth(secret),
        json={
            "source_memory_id": m_gateway["id"],
            "target_memory_id": m_auth["id"],
            "relationship_type": "DEPENDS_ON",
            "evidence_quote": "duplicate edge",
        },
    )
    assert dup.status_code == 409

    # Retrieve and delete one relationship cleanly.
    target_rel_id = created_ids[0]
    fetched = client.get(f"/api/v1/graph/relationships/{target_rel_id}", headers=auth(secret))
    assert fetched.status_code == 200
    assert fetched.json()["id"] == target_rel_id

    deleted = client.delete(
        f"/api/v1/graph/relationships/{target_rel_id}", headers=auth(secret)
    )
    assert deleted.status_code == 204

    after_del = client.get(
        f"/api/v1/graph/relationships/{target_rel_id}", headers=auth(secret)
    )
    assert after_del.status_code == 404


def test_react_flow_graph_nodes_isolated_and_filters(
    client: TestClient, bootstrap: Bootstrap
) -> None:
    ws = bootstrap("Graph Filters")
    secret = ws["api_key"]["secret"]

    m_prod = _create_memory(
        client,
        secret,
        subject="checkout_api",
        predicate="runtime",
        value="python 3.12",
        statement="checkout_api runs python 3.12 in production.",
        scope="production",
        context={"environment": "production", "region": "us-east-1"},
        valid_from="2026-01-01T00:00:00Z",
        recorded_at="2026-01-01T00:00:00Z",
    )
    m_cache = _create_memory(
        client,
        secret,
        subject="redis_cache",
        predicate="protocol",
        value="resp3",
        statement="redis_cache uses RESP3 in production.",
        scope="production",
        context={"environment": "production"},
        valid_from="2026-01-01T00:00:00Z",
        recorded_at="2026-01-01T00:00:00Z",
    )
    # Isolated staging node recorded later (Dec 3) for bitemporal filtering + isolated check.
    m_isolated = _create_memory(
        client,
        secret,
        subject="staging_worker",
        predicate="queue_driver",
        value="celery",
        statement="staging_worker uses celery in staging.",
        scope="staging",
        context={"environment": "staging"},
        valid_from="2026-12-03T00:00:00Z",
        recorded_at="2026-12-03T00:00:00Z",
    )
    # Historical memory.
    m_old = _create_memory(
        client,
        secret,
        subject="legacy_cron",
        predicate="status_flag",
        value="deprecated",
        statement="legacy_cron is historical.",
        scope="staging",
        status="HISTORICAL",
        valid_from="2026-01-01T00:00:00Z",
        recorded_at="2026-01-01T00:00:00Z",
    )

    rel_resp = client.post(
        "/api/v1/graph/relationships",
        headers=auth(secret),
        json={
            "source_memory_id": m_prod["id"],
            "target_memory_id": m_cache["id"],
            "relationship_type": "DEPENDS_ON",
            "provenance_kind": "AI_SUGGESTED",
            "confidence": 0.77,
            "evidence_quote": "checkout_api session cache depends on redis_cache.",
        },
    )
    assert rel_resp.status_code == 201

    full = client.get("/api/v1/graph", headers=auth(secret))
    assert full.status_code == 200
    body = full.json()
    node_types = {n["type"] for n in body["nodes"]}
    assert {"memoryNode", "entityNode", "versionNode", "sourceNode", "contextNode"} <= node_types
    assert body["summary"]["memory_nodes"] == 4
    assert body["summary"]["ai_suggested_edges"] == 1
    assert body["summary"]["verified_edges"] == 0

    # Isolated node is present in the graph even with zero relationships.
    memory_ids_in_graph = {
        n["data"]["memory_id"] for n in body["nodes"] if n["type"] == "memoryNode"
    }
    assert m_isolated["id"] in memory_ids_in_graph
    assert m_old["id"] in memory_ids_in_graph

    # Context filter.
    prod_only = client.get("/api/v1/graph?context=production", headers=auth(secret))
    assert prod_only.status_code == 200
    prod_mem_ids = {
        n["data"]["memory_id"] for n in prod_only.json()["nodes"] if n["type"] == "memoryNode"
    }
    assert prod_mem_ids == {m_prod["id"], m_cache["id"]}

    # Status filter.
    hist_only = client.get("/api/v1/graph?status=HISTORICAL", headers=auth(secret))
    assert hist_only.status_code == 200
    hist_ids = {
        n["data"]["memory_id"] for n in hist_only.json()["nodes"] if n["type"] == "memoryNode"
    }
    assert hist_ids == {m_old["id"]}

    # Relationship type filter.
    dep_only = client.get("/api/v1/graph?relationship_type=DEPENDS_ON", headers=auth(secret))
    assert dep_only.status_code == 200
    edges = dep_only.json()["edges"]
    assert len(edges) == 1
    assert edges[0]["data"]["relationship_type"] == "DEPENDS_ON"
    assert edges[0]["animated"] is True
    assert edges[0]["data"]["is_ai_suggested"] is True

    # Transaction-time filter: Dec 3 memory must NOT appear in Dec 1 graph.
    dec1_graph = client.get(
        "/api/v1/graph?known_at=2026-12-01T00:00:00Z", headers=auth(secret)
    )
    assert dec1_graph.status_code == 200
    dec1_mem_ids = {
        n["data"]["memory_id"] for n in dec1_graph.json()["nodes"] if n["type"] == "memoryNode"
    }
    assert m_isolated["id"] not in dec1_mem_ids
    assert m_prod["id"] in dec1_mem_ids


def test_direct_and_indirect_dependency_impact_and_automatic_revalidation(
    client: TestClient, bootstrap: Bootstrap
) -> None:
    ws = bootstrap("Impact Propagation")
    secret = ws["api_key"]["secret"]

    # Build chain: m_leaf --(DEPENDS_ON)--> m_mid --(DEPENDS_ON)--> m_root
    # Plus support link: m_root --(SUPPORTS)--> m_doc
    m_root = _create_memory(
        client,
        secret,
        subject="identity_provider",
        predicate="signing_alg",
        value="RS256",
        statement="identity_provider uses RS256 signing.",
        scope="production",
        confidence=0.95,
    )
    m_mid = _create_memory(
        client,
        secret,
        subject="orders_service",
        predicate="jwt_validator",
        value="rs256_jwks",
        statement="orders_service validates JWTs via RS256 JWKS.",
        scope="production",
        confidence=0.90,
    )
    m_leaf = _create_memory(
        client,
        secret,
        subject="mobile_checkout",
        predicate="auth_flow",
        value="orders_token",
        statement="mobile_checkout depends on orders_service token validation.",
        scope="mobile",
        confidence=0.65,
    )
    m_doc = _create_memory(
        client,
        secret,
        subject="security_compliance",
        predicate="token_policy",
        value="approved",
        statement="security_compliance token policy is supported by identity_provider.",
        scope="production",
        confidence=0.88,
    )

    for src, tgt, rel_type, quote in [
        (
            m_mid["id"],
            m_root["id"],
            "DEPENDS_ON",
            "orders_service verifies identity_provider tokens.",
        ),
        (
            m_leaf["id"],
            m_mid["id"],
            "DERIVED_FROM",
            "mobile_checkout derives session from orders_service.",
        ),
        (
            m_root["id"],
            m_doc["id"],
            "SUPPORTS",
            "identity_provider supports security_compliance policy.",
        ),
    ]:
        r = client.post(
            "/api/v1/graph/relationships",
            headers=auth(secret),
            json={
                "source_memory_id": src,
                "target_memory_id": tgt,
                "relationship_type": rel_type,
                "provenance_kind": "VERIFIED",
                "confidence": 0.92,
                "evidence_quote": quote,
            },
        )
        assert r.status_code == 201, r.text

    # 1. Read-only neighbor check (incoming dependents of m_root at depth 2).
    nbrs = client.get(
        f"/api/v1/graph/neighbors/{m_root['id']}?depth=2&direction=both",
        headers=auth(secret),
    )
    assert nbrs.status_code == 200
    assert set(nbrs.json()["neighbor_memory_ids"]) == {m_mid["id"], m_leaf["id"], m_doc["id"]}

    # 2. Read-only impact preview for INVALIDATE.
    preview = client.get(
        f"/api/v1/graph/impact/{m_root['id']}?trigger_action=INVALIDATE",
        headers=auth(secret),
    )
    assert preview.status_code == 200
    p_data = preview.json()
    assert p_data["cycle_detected"] is False
    assert p_data["direct_impact_count"] == 2  # m_mid (DEPENDS_ON) & m_doc (SUPPORTS)
    assert p_data["indirect_impact_count"] == 1  # m_leaf (depth=2)
    by_id = {item["affected_memory_id"]: item for item in p_data["impacted_memories"]}
    assert by_id[m_mid["id"]]["priority"] == "CRITICAL"
    assert by_id[m_mid["id"]]["is_direct"] is True
    assert by_id[m_leaf["id"]]["is_direct"] is False
    assert by_id[m_leaf["id"]]["impact_depth"] == 2
    assert "Indirect 2-hop impact" in by_id[m_leaf["id"]]["explanation"]

    # 3. Actual REPLACE on m_root propagates impact and persists ImpactEvents.
    replace_resp = client.post(
        f"/api/v1/memories/{m_root['id']}/versions",
        headers=auth(secret),
        json={
            "structured_value": "EdDSA",
            "statement": "identity_provider rotated signing algorithm to EdDSA.",
            "expected_row_version": m_root["row_version"],
            "change_reason": "signing_key_rotation",
            "action": "REPLACE",
            "source": {
                "source_type": "incident_ticket",
                "source_identifier": "SEC-401",
                "original_evidence": "Rotated signing key to EdDSA.",
                "source_timestamp": "2026-02-01T00:00:00Z",
                "configured_reliability": 0.96,
            },
        },
    )
    assert replace_resp.status_code == 201, replace_resp.text

    # Affected memories stay ACTIVE while being marked needs_revalidation=True.
    for dep_id in (m_mid["id"], m_leaf["id"], m_doc["id"]):
        dep_mem = client.get(f"/api/v1/memories/{dep_id}", headers=auth(secret)).json()
        assert dep_mem["needs_revalidation"] is True
        assert dep_mem["status"] == "ACTIVE"
        assert dep_mem["revalidation_reason"]

    # Auditable ImpactEvent list reflects persisted events.
    events_resp = client.get(
        f"/api/v1/graph/impacts?trigger_memory_id={m_root['id']}",
        headers=auth(secret),
    )
    assert events_resp.status_code == 200
    events_body = events_resp.json()
    assert events_body["total"] == 3
    assert {e["affected_memory_id"] for e in events_body["items"]} == {
        m_mid["id"],
        m_leaf["id"],
        m_doc["id"],
    }


def test_cyclic_dependency_graph_terminates_and_reports_cycles(
    client: TestClient, bootstrap: Bootstrap
) -> None:
    ws = bootstrap("Cycle Safety")
    secret = ws["api_key"]["secret"]

    m_a = _create_memory(
        client,
        secret,
        subject="svc_a",
        predicate="config",
        value="v1",
        statement="svc_a config v1",
    )
    m_b = _create_memory(
        client,
        secret,
        subject="svc_b",
        predicate="config",
        value="v1",
        statement="svc_b config v1",
    )
    m_c = _create_memory(
        client,
        secret,
        subject="svc_c",
        predicate="config",
        value="v1",
        statement="svc_c config v1",
    )

    # Create cycle: A <- B <- C <- A via DEPENDS_ON
    for src, tgt in [
        (m_b["id"], m_a["id"]),
        (m_c["id"], m_b["id"]),
        (m_a["id"], m_c["id"]),
    ]:
        resp = client.post(
            "/api/v1/graph/relationships",
            headers=auth(secret),
            json={
                "source_memory_id": src,
                "target_memory_id": tgt,
                "relationship_type": "DEPENDS_ON",
                "evidence_quote": "cyclic service dependency",
            },
        )
        assert resp.status_code == 201

    impact = client.get(
        f"/api/v1/graph/impact/{m_a['id']}?trigger_action=MODIFY",
        headers=auth(secret),
    )
    assert impact.status_code == 200
    data = impact.json()
    assert data["cycle_detected"] is True
    assert len(data["cycle_paths"]) >= 1
    # Only B and C are impacted; trigger A does not duplicate or loop endlessly.
    affected_ids = [item["affected_memory_id"] for item in data["impacted_memories"]]
    assert set(affected_ids) == {m_b["id"], m_c["id"]}
    assert len(affected_ids) == 2

    # Invalidate m_a and verify update completes cleanly without infinite recursion.
    inv = client.post(
        f"/api/v1/memories/{m_a['id']}/versions",
        headers=auth(secret),
        json={
            "status": "INVALIDATED",
            "expected_row_version": m_a["row_version"],
            "change_reason": "config_retracted",
            "action": "INVALIDATE",
            "source": {
                "source_type": "manual_audit",
                "source_identifier": "AUDIT-99",
                "original_evidence": "svc_a config invalidated",
                "source_timestamp": "2026-02-05T00:00:00Z",
                "configured_reliability": 1.0,
            },
        },
    )
    assert inv.status_code == 201


def test_graph_and_impact_workspace_isolation(
    client: TestClient, bootstrap: Bootstrap
) -> None:
    ws_a = bootstrap("Workspace Alpha")
    ws_b = bootstrap("Workspace Beta")

    m_a1 = _create_memory(
        client,
        ws_a["api_key"]["secret"],
        subject="alpha_db",
        predicate="host",
        value="db-a",
        statement="alpha_db host is db-a.",
    )
    m_a2 = _create_memory(
        client,
        ws_a["api_key"]["secret"],
        subject="alpha_api",
        predicate="db_target",
        value="db-a",
        statement="alpha_api points to db-a.",
    )
    m_b1 = _create_memory(
        client,
        ws_b["api_key"]["secret"],
        subject="beta_api",
        predicate="db_target",
        value="db-b",
        statement="beta_api points to db-b.",
    )

    rel_a = client.post(
        "/api/v1/graph/relationships",
        headers=auth(ws_a["api_key"]["secret"]),
        json={
            "source_memory_id": m_a2["id"],
            "target_memory_id": m_a1["id"],
            "relationship_type": "DEPENDS_ON",
            "evidence_quote": "alpha_api depends on alpha_db",
        },
    )
    assert rel_a.status_code == 201
    rel_a_id = rel_a.json()["id"]

    # Cross-workspace relationship creation is rejected with 404.
    cross_create = client.post(
        "/api/v1/graph/relationships",
        headers=auth(ws_b["api_key"]["secret"]),
        json={
            "source_memory_id": m_b1["id"],
            "target_memory_id": m_a1["id"],
            "relationship_type": "DEPENDS_ON",
            "evidence_quote": "cross-tenant attempt",
        },
    )
    assert cross_create.status_code == 404

    # Cross-workspace graph reads/deletes/impacts return 404 or exclude foreign records.
    assert (
        client.get(
            f"/api/v1/graph/neighbors/{m_a1['id']}", headers=auth(ws_b["api_key"]["secret"])
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/graph/impact/{m_a1['id']}", headers=auth(ws_b["api_key"]["secret"])
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/graph/relationships/{rel_a_id}", headers=auth(ws_b["api_key"]["secret"])
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/v1/graph/relationships/{rel_a_id}", headers=auth(ws_b["api_key"]["secret"])
        ).status_code
        == 404
    )

    ws_b_graph = client.get("/api/v1/graph", headers=auth(ws_b["api_key"]["secret"])).json()
    ws_b_mem_ids = {
        n["data"]["memory_id"] for n in ws_b_graph["nodes"] if n["type"] == "memoryNode"
    }
    assert ws_b_mem_ids == {m_b1["id"]}
    ws_b_impacts = client.get("/api/v1/graph/impacts", headers=auth(ws_b["api_key"]["secret"]))
    assert ws_b_impacts.json()["total"] == 0


def test_configurable_priority_rules_and_unit_analysis(
    client: TestClient, bootstrap: Bootstrap, engine: Any
) -> None:
    from sqlalchemy.orm import Session

    from app.models.memory_relationship import ImpactPriority
    from app.services.impact_analysis import ImpactAnalysisService, ImpactPriorityConfig

    ws = bootstrap("Priority Rules")
    secret = ws["api_key"]["secret"]
    ws_id = uuid.UUID(ws["workspace"]["id"])

    m_base = _create_memory(
        client,
        secret,
        subject="cache_tier",
        predicate="backend",
        value="redis-6",
        statement="cache_tier runs redis-6.",
        scope="dev",
        confidence=0.60,
    )
    m_dep = _create_memory(
        client,
        secret,
        subject="session_mgr",
        predicate="store",
        value="redis-6",
        statement="session_mgr stores sessions in redis-6.",
        scope="dev",
        confidence=0.60,
    )
    r = client.post(
        "/api/v1/graph/relationships",
        headers=auth(secret),
        json={
            "source_memory_id": m_dep["id"],
            "target_memory_id": m_base["id"],
            "relationship_type": "DEPENDS_ON",
            "evidence_quote": "session_mgr depends on cache_tier.",
        },
    )
    assert r.status_code == 201

    with Session(engine) as session:
        default_svc = ImpactAnalysisService()
        default_res = default_svc.analyze_impact(
            session,
            workspace_id=ws_id,
            memory_id=uuid.UUID(m_base["id"]),
            trigger_action="MODIFY",
        )
        assert default_res.impacted_memories[0].priority == ImpactPriority.HIGH

        relaxed_svc = ImpactAnalysisService(
            ImpactPriorityConfig(
                critical_score_threshold=10,
                high_score_threshold=8,
                medium_score_threshold=3,
            )
        )
        relaxed_res = relaxed_svc.analyze_impact(
            session,
            workspace_id=ws_id,
            memory_id=uuid.UUID(m_base["id"]),
            trigger_action="MODIFY",
        )
        assert relaxed_res.impacted_memories[0].priority == ImpactPriority.MEDIUM
