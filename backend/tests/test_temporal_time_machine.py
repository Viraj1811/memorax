"""Phase 5 tests: bitemporal reasoning, Time Machine snapshots, timeline, compare, NL queries."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.main import create_app
from app.services.temporal import TemporalQueryService
from app.services.temporal_parser import interpret_temporal_query
from tests.conftest import BOOTSTRAP_TOKEN, make_settings


def auth(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


@pytest.fixture()
def ctx(engine: Engine) -> tuple[TestClient, dict[str, Any], datetime]:
    app = create_app(make_settings(), engine)
    # Dynamic anchor per test run (never hardcoded demonstration dates).
    anchor = datetime.now(UTC).replace(microsecond=0)
    with TestClient(app) as client:
        ws = client.post(
            "/api/v1/workspaces",
            json={"name": "Time Machine Org"},
            headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
        ).json()
        yield client, ws, anchor


def _create_memory(
    client: TestClient,
    secret: str,
    *,
    subject: str = "billing_api",
    predicate: str = "rate_limit_rpm",
    value: Any = 1000,
    statement: str = "billing_api rate limit is 1000 rpm.",
    valid_from: datetime,
    valid_to: datetime | None = None,
    recorded_at: datetime,
    source_id: str = "DOC-1",
    context: dict[str, Any] | None = None,
    scope: str = "global",
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "subject": subject,
        "predicate": predicate,
        "structured_value": {"value": value},
        "statement": statement,
        "scope": scope,
        "context": context or {},
        "confidence": 0.95,
        "valid_from": valid_from.isoformat(),
        "recorded_at": recorded_at.isoformat(),
        "source": {
            "source_type": "confluence",
            "source_identifier": source_id,
            "original_evidence": statement,
            "source_timestamp": recorded_at.isoformat(),
            "configured_reliability": 0.95,
        },
    }
    if valid_to is not None:
        body["valid_to"] = valid_to.isoformat()
    res = client.post("/api/v1/memories", json=body, headers=auth(secret))
    assert res.status_code == 201, res.text
    return res.json()


def _append_version(
    client: TestClient,
    secret: str,
    memory_id: str,
    *,
    value: Any,
    statement: str,
    valid_from: datetime,
    valid_to: datetime | None = None,
    recorded_at: datetime,
    source_id: str,
    reason: str = "version_update",
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "structured_value": {"value": value},
        "statement": statement,
        "status": "ACTIVE",
        "confidence": 0.96,
        "valid_from": valid_from.isoformat(),
        "recorded_at": recorded_at.isoformat(),
        "change_reason": reason,
        "action": "REPLACE",
        "source": {
            "source_type": "confluence",
            "source_identifier": source_id,
            "original_evidence": statement,
            "source_timestamp": recorded_at.isoformat(),
            "configured_reliability": 0.96,
        },
    }
    if valid_to is not None:
        body["valid_to"] = valid_to.isoformat()
    res = client.post(f"/api/v1/memories/{memory_id}/versions", json=body, headers=auth(secret))
    assert res.status_code == 201, res.text
    return res.json()


# ---------------------------------------------------------------------------
# Current, future-effective, and expired memories
# ---------------------------------------------------------------------------


def test_current_snapshot_excludes_future_effective_and_expired_memories(ctx: Any) -> None:
    client, ws, now = ctx
    secret = ws["api_key"]["secret"]

    current = _create_memory(
        client,
        secret,
        subject="api_gateway",
        predicate="tls_version",
        value="1.3",
        statement="TLS 1.3 active.",
        valid_from=now - timedelta(days=10),
        recorded_at=now - timedelta(days=10),
        source_id="S-CUR",
    )
    future = _create_memory(
        client,
        secret,
        subject="api_gateway",
        predicate="rate_limit",
        value=5000,
        statement="Rate limit increases to 5000 in 14 days.",
        valid_from=now + timedelta(days=14),
        recorded_at=now - timedelta(days=1),
        source_id="S-FUT",
    )
    expired = _create_memory(
        client,
        secret,
        subject="promo_banner",
        predicate="enabled",
        value=True,
        statement="Holiday promo banner active briefly.",
        valid_from=now - timedelta(days=20),
        valid_to=now - timedelta(days=2),
        recorded_at=now - timedelta(days=20),
        source_id="S-EXP",
    )

    snap_now = client.get(
        "/api/v1/memories/snapshot",
        params={"valid_at": now.isoformat()},
        headers=auth(secret),
    ).json()
    assert [item["memory_id"] for item in snap_now["items"]] == [current["id"]]
    assert snap_now["items"][0]["temporal_state"] == "CURRENTLY_VALID"
    assert snap_now["items"][0]["memory_version_id"] == current["versions"][0]["id"]
    assert snap_now["items"][0]["source"]["source_identifier"] == "S-CUR"

    # Including future and expired surfaces their explicit temporal states
    snap_all = client.get(
        "/api/v1/memories/snapshot",
        params={"valid_at": now.isoformat(), "include_future": True, "include_expired": True},
        headers=auth(secret),
    ).json()
    states = {item["memory_id"]: item["temporal_state"] for item in snap_all["items"]}
    assert states[current["id"]] == "CURRENTLY_VALID"
    assert states[future["id"]] == "FUTURE_EFFECTIVE"
    assert states[expired["id"]] == "EXPIRED"

    # Querying valid_at in the future activates the future-effective change
    snap_future = client.get(
        "/api/v1/memories/snapshot",
        params={"valid_at": (now + timedelta(days=15)).isoformat()},
        headers=auth(secret),
    ).json()
    assert {item["memory_id"] for item in snap_future["items"]} == {current["id"], future["id"]}

    # Querying valid_at during the expired window returns the expired memory
    snap_past = client.get(
        "/api/v1/memories/snapshot",
        params={"valid_at": (now - timedelta(days=10)).isoformat()},
        headers=auth(secret),
    ).json()
    assert {item["memory_id"] for item in snap_past["items"]} == {current["id"], expired["id"]}


# ---------------------------------------------------------------------------
# Transaction-time isolation & half-open interval boundaries
# ---------------------------------------------------------------------------


def test_transaction_time_never_exposes_later_recorded_knowledge_and_boundaries(ctx: Any) -> None:
    client, ws, now = ctx
    secret = ws["api_key"]["secret"]

    effective_date = now - timedelta(days=2)
    recorded_date = now  # e.g., effective T-2, recorded T

    mem = _create_memory(
        client,
        secret,
        subject="cluster",
        predicate="autoscaler",
        value="karpenter",
        statement="Autoscaler switched to karpenter.",
        valid_from=effective_date,
        recorded_at=recorded_date,
        source_id="ADR-LATE",
    )

    # Transaction-time snapshot at effective_date MUST NOT expose later-recorded knowledge
    before_recorded = client.get(
        "/api/v1/memories/snapshot",
        params={
            "valid_at": effective_date.isoformat(),
            "known_at": effective_date.isoformat(),
        },
        headers=auth(secret),
    ).json()
    assert before_recorded["total"] == 0

    # Microsecond before recorded_at -> still invisible
    just_before = client.get(
        "/api/v1/memories/snapshot",
        params={
            "valid_at": effective_date.isoformat(),
            "known_at": (recorded_date - timedelta(seconds=1)).isoformat(),
        },
        headers=auth(secret),
    ).json()
    assert just_before["total"] == 0

    # Exact recorded_at and valid_from boundary -> visible
    at_exact = client.get(
        "/api/v1/memories/snapshot",
        params={
            "valid_at": effective_date.isoformat(),
            "known_at": recorded_date.isoformat(),
        },
        headers=auth(secret),
    ).json()
    assert at_exact["total"] == 1
    assert at_exact["items"][0]["memory_id"] == mem["id"]

    # Timeline at known_at = effective_date also hides the later-recorded version
    tl_before = client.get(
        "/api/v1/memories/timeline",
        params={"known_at": effective_date.isoformat()},
        headers=auth(secret),
    ).json()
    assert tl_before["total"] == 0


def test_half_open_valid_interval_boundaries_across_versions(ctx: Any) -> None:
    client, ws, now = ctx
    secret = ws["api_key"]["secret"]

    t_v1 = now - timedelta(days=20)
    t_v2 = now - timedelta(days=10)
    t_v3 = now - timedelta(days=3)

    mem = _create_memory(
        client,
        secret,
        value="v1",
        statement="Config v1",
        valid_from=t_v1,
        recorded_at=t_v1,
        source_id="S-1",
    )
    _append_version(
        client,
        secret,
        mem["id"],
        value="v2",
        statement="Config v2",
        valid_from=t_v2,
        recorded_at=t_v2,
        source_id="S-2",
    )
    _append_version(
        client,
        secret,
        mem["id"],
        value="v3",
        statement="Config v3",
        valid_from=t_v3,
        recorded_at=t_v3,
        source_id="S-3",
    )

    # Just before t_v2 -> v1; at exact t_v2 -> v2 (half-open [t_v1, t_v2))
    snap_before_v2 = client.get(
        "/api/v1/memories/snapshot",
        params={"valid_at": (t_v2 - timedelta(seconds=1)).isoformat()},
        headers=auth(secret),
    ).json()
    assert snap_before_v2["items"][0]["structured_value"] == {"value": "v1"}

    snap_at_v2 = client.get(
        "/api/v1/memories/snapshot",
        params={"valid_at": t_v2.isoformat()},
        headers=auth(secret),
    ).json()
    assert snap_at_v2["items"][0]["structured_value"] == {"value": "v2"}

    snap_at_v3 = client.get(
        "/api/v1/memories/snapshot",
        params={"valid_at": t_v3.isoformat()},
        headers=auth(secret),
    ).json()
    assert snap_at_v3["items"][0]["structured_value"] == {"value": "v3"}


# ---------------------------------------------------------------------------
# Late-arriving evidence & retroactive corrections
# ---------------------------------------------------------------------------


def test_late_arriving_evidence_preserves_prior_knowledge_snapshot(ctx: Any) -> None:
    client, ws, now = ctx
    secret = ws["api_key"]["secret"]

    t_v1_valid = now - timedelta(days=15)
    t_v1_rec = now - timedelta(days=14)
    t_v2_valid = now - timedelta(days=6)  # Change actually happened 6 days ago
    t_v2_rec = now - timedelta(days=1)    # System only learned about it 1 day ago

    mem = _create_memory(
        client,
        secret,
        subject="payments",
        predicate="processor",
        value="Stripe",
        statement="Payments use Stripe.",
        valid_from=t_v1_valid,
        recorded_at=t_v1_rec,
        source_id="DOC-OLD",
    )
    _append_version(
        client,
        secret,
        mem["id"],
        value="Adyen",
        statement="Payments switched to Adyen 6 days ago.",
        valid_from=t_v2_valid,
        recorded_at=t_v2_rec,
        source_id="DOC-LATE",
        reason="late_arriving_evidence",
    )

    # On D-4 (after change happened in reality, BEFORE system learned on D-1),
    # the system STILL believed Stripe was active (via original_valid_to)!
    query_t = now - timedelta(days=4)
    knew_at_d4 = client.get(
        "/api/v1/memories/snapshot",
        params={"valid_at": query_t.isoformat(), "known_at": query_t.isoformat()},
        headers=auth(secret),
    ).json()
    assert knew_at_d4["total"] == 1
    assert knew_at_d4["items"][0]["structured_value"] == {"value": "Stripe"}
    assert knew_at_d4["items"][0]["status"] == "ACTIVE"
    assert knew_at_d4["items"][0]["valid_to"] is None

    # Today (after D-1), querying what was true on D-4 returns Adyen!
    now_about_d4 = client.get(
        "/api/v1/memories/snapshot",
        params={"valid_at": query_t.isoformat(), "known_at": now.isoformat()},
        headers=auth(secret),
    ).json()
    assert now_about_d4["total"] == 1
    assert now_about_d4["items"][0]["structured_value"] == {"value": "Adyen"}
    assert now_about_d4["items"][0]["source"]["source_identifier"] == "DOC-LATE"


def test_retroactive_correction_same_and_earlier_valid_from(ctx: Any) -> None:
    client, ws, now = ctx
    secret = ws["api_key"]["secret"]

    t_fact = now - timedelta(days=10)
    t_rec_1 = now - timedelta(days=9)
    t_rec_corr = now - timedelta(days=2)

    mem = _create_memory(
        client,
        secret,
        subject="sla_policy",
        predicate="uptime_target",
        value="99.9%",
        statement="Uptime target erroneously logged as 99.9%.",
        valid_from=t_fact,
        recorded_at=t_rec_1,
        source_id="ERR-1",
    )
    # Retroactive correction backdated earlier than t_fact
    _append_version(
        client,
        secret,
        mem["id"],
        value="99.99%",
        statement="Corrected uptime target effective from contract start.",
        valid_from=t_fact - timedelta(days=5),
        recorded_at=t_rec_corr,
        source_id="CORR-1",
        reason="retroactive_correction",
    )

    # Before correction (D-5): system knew 99.9%
    snap_before_corr = client.get(
        "/api/v1/memories/snapshot",
        params={
            "valid_at": (now - timedelta(days=5)).isoformat(),
            "known_at": (now - timedelta(days=5)).isoformat(),
        },
        headers=auth(secret),
    ).json()
    assert snap_before_corr["items"][0]["structured_value"] == {"value": "99.9%"}

    # After correction (today): system knows 99.99% for D-5 AND D-12
    snap_after_corr = client.get(
        "/api/v1/memories/snapshot",
        params={"valid_at": (now - timedelta(days=12)).isoformat()},
        headers=auth(secret),
    ).json()
    assert snap_after_corr["items"][0]["structured_value"] == {"value": "99.99%"}


# ---------------------------------------------------------------------------
# Overlapping intervals, compare, timeline, history, and isolation
# ---------------------------------------------------------------------------


def test_overlapping_intervals_across_contexts_coexist_in_snapshot(ctx: Any) -> None:
    client, ws, now = ctx
    secret = ws["api_key"]["secret"]

    _create_memory(
        client,
        secret,
        subject="api",
        predicate="python_version",
        value="3.11",
        statement="Production runs Python 3.11.",
        scope="environment:production",
        context={"environment": "production"},
        valid_from=now - timedelta(days=10),
        recorded_at=now - timedelta(days=10),
        source_id="PROD-1",
    )
    _create_memory(
        client,
        secret,
        subject="api",
        predicate="python_version",
        value="3.13",
        statement="Staging tests Python 3.13.",
        scope="environment:staging",
        context={"environment": "staging"},
        valid_from=now - timedelta(days=5),
        recorded_at=now - timedelta(days=5),
        source_id="STG-1",
    )

    snap = client.get(
        "/api/v1/memories/snapshot",
        params={"valid_at": now.isoformat(), "subject": "api", "predicate": "python_version"},
        headers=auth(secret),
    ).json()
    assert snap["total"] == 2
    assert {item["structured_value"]["value"] for item in snap["items"]} == {"3.11", "3.13"}


def test_compare_snapshots_across_valid_time_and_knowledge_time(ctx: Any) -> None:
    client, ws, now = ctx
    secret = ws["api_key"]["secret"]

    t1 = now - timedelta(days=20)
    t2 = now - timedelta(days=10)
    t3 = now - timedelta(days=3)

    # Mem A: changed v1 -> v2 at t2
    mem_a = _create_memory(
        client,
        secret,
        subject="db",
        predicate="engine",
        value="MySQL",
        statement="DB is MySQL",
        valid_from=t1,
        recorded_at=t1,
        source_id="A-1",
    )
    _append_version(
        client,
        secret,
        mem_a["id"],
        value="PostgreSQL",
        statement="DB migrated to PostgreSQL",
        valid_from=t2,
        recorded_at=t2,
        source_id="A-2",
    )

    # Mem B: expired at t2 (removed between t1+1d and t3)
    _create_memory(
        client,
        secret,
        subject="legacy_worker",
        predicate="active",
        value=True,
        statement="Legacy worker active",
        valid_from=t1,
        valid_to=t2,
        recorded_at=t1,
        source_id="B-1",
    )

    # Mem C: added at t3
    _create_memory(
        client,
        secret,
        subject="search",
        predicate="backend",
        value="pgvector",
        statement="Search uses pgvector",
        valid_from=t3,
        recorded_at=t3,
        source_id="C-1",
    )

    cmp_valid = client.get(
        "/api/v1/memories/compare",
        params={
            "from_valid_at": (t1 + timedelta(days=1)).isoformat(),
            "to_valid_at": now.isoformat(),
        },
        headers=auth(secret),
    )
    assert cmp_valid.status_code == 200, cmp_valid.text
    diff = cmp_valid.json()
    assert diff["summary"]["added_count"] == 1
    assert diff["summary"]["removed_count"] == 1
    assert diff["summary"]["changed_count"] == 1
    assert diff["added"][0]["subject"] == "search"
    assert diff["removed"][0]["subject"] == "legacy_worker"
    assert diff["changed"][0]["from_entry"]["structured_value"] == {"value": "MySQL"}
    assert diff["changed"][0]["to_entry"]["structured_value"] == {"value": "PostgreSQL"}

    # Knowledge-time diff for valid_at = now - 5d between known_at = t2-1d vs known_at = now
    cmp_known = client.get(
        "/api/v1/memories/compare",
        params={
            "from_valid_at": (t2 + timedelta(days=1)).isoformat(),
            "to_valid_at": (t2 + timedelta(days=1)).isoformat(),
            "from_known_at": (t2 - timedelta(days=1)).isoformat(),
            "to_known_at": now.isoformat(),
        },
        headers=auth(secret),
    ).json()
    assert cmp_known["summary"]["changed_count"] == 1
    assert cmp_known["changed"][0]["from_entry"]["structured_value"] == {"value": "MySQL"}
    assert cmp_known["changed"][0]["to_entry"]["structured_value"] == {"value": "PostgreSQL"}


def test_timeline_and_single_memory_history_with_workspace_isolation(ctx: Any) -> None:
    client, ws_a, now = ctx
    secret_a = ws_a["api_key"]["secret"]
    ws_b = client.post(
        "/api/v1/workspaces",
        json={"name": "Foreign Temporal WS"},
        headers={"X-Bootstrap-Token": BOOTSTRAP_TOKEN},
    ).json()
    secret_b = ws_b["api_key"]["secret"]

    t1 = now - timedelta(days=8)
    t2 = now - timedelta(days=2)
    mem = _create_memory(
        client,
        secret_a,
        value="100",
        statement="Initial 100",
        valid_from=t1,
        recorded_at=t1,
        source_id="HIST-1",
    )
    _append_version(
        client,
        secret_a,
        mem["id"],
        value="200",
        statement="Updated 200",
        valid_from=t2,
        recorded_at=t2,
        source_id="HIST-2",
    )

    tl = client.get(
        "/api/v1/memories/timeline",
        params={"memory_id": mem["id"]},
        headers=auth(secret_a),
    ).json()
    assert tl["total"] == 2
    assert [e["version_number"] for e in tl["entries"]] == [1, 2]
    assert tl["entries"][0]["source"]["source_identifier"] == "HIST-1"
    assert tl["entries"][1]["source"]["source_identifier"] == "HIST-2"

    hist = client.get(
        f"/api/v1/memories/{mem['id']}/history",
        headers=auth(secret_a),
    )
    assert hist.status_code == 200
    assert len(hist.json()["versions"]) == 2
    assert len(hist.json()["resolution_events"]) == 2

    # History reconstructed at t1 + 1d hides v2
    hist_early = client.get(
        f"/api/v1/memories/{mem['id']}/history",
        params={"known_at": (t1 + timedelta(days=1)).isoformat()},
        headers=auth(secret_a),
    ).json()
    assert len(hist_early["versions"]) == 1
    assert hist_early["versions"][0]["version_number"] == 1

    # History before memory was recorded -> 404
    assert (
        client.get(
            f"/api/v1/memories/{mem['id']}/history",
            params={"known_at": (t1 - timedelta(days=1)).isoformat()},
            headers=auth(secret_a),
        ).status_code
        == 404
    )

    # Cross-workspace isolation returns 404 / empty
    assert (
        client.get(f"/api/v1/memories/{mem['id']}/history", headers=auth(secret_b)).status_code
        == 404
    )
    assert (
        client.get("/api/v1/memories/timeline", headers=auth(secret_b)).json()["total"] == 0
    )
    assert (
        client.get("/api/v1/memories/snapshot", headers=auth(secret_b)).json()["total"] == 0
    )


# ---------------------------------------------------------------------------
# Natural-language temporal interpretation & UTC timezone normalization
# ---------------------------------------------------------------------------


def test_natural_language_temporal_query_interpretation(ctx: Any) -> None:
    client, ws, now = ctx
    secret = ws["api_key"]["secret"]

    ref = now.replace(hour=12, minute=0, second=0)
    d_eff = ref - timedelta(days=5)
    d_rec = ref - timedelta(days=1)

    _create_memory(
        client,
        secret,
        subject="deploy",
        predicate="window",
        value="tuesday",
        statement="Deploy window changed to Tuesday.",
        valid_from=d_eff,
        recorded_at=d_rec,
        source_id="NL-1",
    )

    # NL query asking what was known 3 days ago (before d_rec = 1 day ago) -> empty!
    q_before = f"What did the system know {(ref - timedelta(days=3)).date().isoformat()}?"
    res_before = client.get(
        "/api/v1/memories/snapshot",
        params={"query": q_before, "reference_time": ref.isoformat()},
        headers=auth(secret),
    ).json()
    assert res_before["interpreted_query"]["interpretation_mode"] == "transaction_time"
    assert res_before["total"] == 0

    # NL compound bitemporal query: known today, true 4 days ago -> found!
    q_compound = (
        f"What did we know on {ref.date().isoformat()} "
        f"was true on {(ref - timedelta(days=4)).date().isoformat()}?"
    )
    res_found = client.get(
        "/api/v1/memories/snapshot",
        params={"query": q_compound, "reference_time": ref.isoformat()},
        headers=auth(secret),
    ).json()
    assert res_found["interpreted_query"]["interpretation_mode"] == "bitemporal"
    assert res_found["total"] == 1

    # Relative phrasing unit checks anchored dynamically to ref
    p_rel = interpret_temporal_query(
        "What was true 3 days ago?", reference_time=ref
    )
    assert p_rel.interpretation_mode == "valid_time"
    assert p_rel.valid_at == ref - timedelta(days=3)

    p_month = interpret_temporal_query(
        f"What did we know on {ref.strftime('%B')} {ref.day}, {ref.year}?",
        reference_time=ref,
    )
    assert p_month.interpretation_mode == "transaction_time"
    assert p_month.known_at is not None
    assert p_month.known_at.date() == ref.date()


def test_non_utc_timezone_inputs_normalized_to_utc(ctx: Any, engine: Engine) -> None:
    client, ws, now = ctx
    secret = ws["api_key"]["secret"]

    ist = timezone(timedelta(hours=5, minutes=30))
    local_ts = now.astimezone(ist)

    _create_memory(
        client,
        secret,
        subject="tz_svc",
        predicate="status",
        value="ok",
        statement="UTC normalized.",
        valid_from=local_ts,
        recorded_at=local_ts,
        source_id="TZ-1",
    )

    # Reusable TemporalQueryService directly callable by future chat agent
    svc = TemporalQueryService()
    with Session(engine) as session:
        snap = svc.get_snapshot(
            session,
            workspace_id=snap_ws_id(ws),
            valid_at=local_ts + timedelta(seconds=1),
            known_at=local_ts + timedelta(seconds=1),
        )
    assert snap.total == 1
    assert snap.valid_at.tzinfo == UTC
    assert snap.items[0].valid_from.tzinfo == UTC


def snap_ws_id(ws: dict[str, Any]) -> Any:
    import uuid

    return uuid.UUID(ws["workspace"]["id"])
