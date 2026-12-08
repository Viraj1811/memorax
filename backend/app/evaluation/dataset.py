"""Reproducible 150-scenario benchmark dataset with explicit dev/eval split."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

ScenarioCategory = Literal[
    "direct_contradiction",
    "temporal_supersession",
    "context_specific",
    "duplicate_information",
    "partial_modification",
    "disputed_source_reliability",
    "historical_retrieval",
    "late_arriving_evidence",
    "dependency_impact",
    "ambiguous_information",
]

RetrievalKind = Literal["current", "historical", "context", "ambiguous"]
DatasetSplit = Literal["dev", "eval"]


@dataclass(frozen=True)
class BenchmarkFactSpec:
    subject: str
    predicate: str
    value: Any
    statement: str
    scope: str
    context: dict[str, Any]
    source_type: str
    source_identifier: str
    reliability: float
    confidence: float
    valid_from: datetime
    recorded_at: datetime
    is_uncertain: bool = False
    uncertainty_level: str = "certain"
    event_type: str = "assertion"
    previous_value: Any = None


@dataclass(frozen=True)
class BenchmarkEdgeSpec:
    source_index: int
    target_index: int
    relationship_type: str
    evidence_quote: str


@dataclass(frozen=True)
class BenchmarkQuerySpec:
    query: str
    subject: str | None = None
    predicate: str | None = None
    context: dict[str, Any] = field(default_factory=dict)
    scope: str | None = None
    valid_at: datetime | None = None
    known_at: datetime | None = None
    retrieval_kind: RetrievalKind = "current"


@dataclass(frozen=True)
class BenchmarkScenario:
    scenario_id: str
    split: DatasetSplit
    category: ScenarioCategory
    seed_facts: list[BenchmarkFactSpec]
    seed_edges: list[BenchmarkEdgeSpec]
    incoming_fact: BenchmarkFactSpec
    query_spec: BenchmarkQuerySpec
    expected_decision: str
    expected_conflict_detected: bool
    expected_retrieval_value: str | None
    expected_abstain_or_clarify: bool = False
    expected_impacted_subjects: list[str] = field(default_factory=list)
    expect_no_overwrite: bool = False


_SERVICES = [
    "auth_service",
    "billing_service",
    "checkout_api",
    "orders_worker",
    "search_indexer",
    "ledger_engine",
    "gateway_proxy",
    "notify_dispatcher",
    "analytics_pipeline",
    "session_store",
    "catalog_api",
    "fraud_scorer",
    "media_transcoder",
    "webhook_relay",
    "quota_enforcer",
]

_TECH_PAIRS = [
    ("primary_database", "PostgreSQL 15", "PostgreSQL 16", "MySQL 8"),
    ("python_version", "3.10", "3.12", "3.11"),
    ("token_protocol", "JWT-RS256", "EdDSA", "JWT-HS256"),
    ("cache_engine", "Redis 6", "Redis 7", "Memcached"),
    ("queue_broker", "RabbitMQ 3.11", "RabbitMQ 3.13", "Kafka 3.7"),
    ("tls_policy", "TLS 1.2", "TLS 1.3", "TLS 1.1"),
    ("runtime_arch", "x86_64", "arm64", "mips64"),
    ("search_backend", "OpenSearch 2.9", "OpenSearch 2.15", "Solr 9"),
    ("deploy_strategy", "rolling", "blue_green", "canary"),
    ("object_store", "S3-Standard", "S3-IA", "GCS-Coldline"),
    ("trace_exporter", "Jaeger-Thrift", "OTLP-gRPC", "Zipkin"),
    ("rate_limiter", "token_bucket", "sliding_window", "fixed_window"),
    ("secret_backend", "Vault-KV1", "Vault-KV2", "AWS-SSM"),
    ("grpc_codec", "protobuf-v2", "protobuf-v3", "msgpack"),
    ("node_runtime", "Node 18", "Node 22", "Deno 2"),
]

_BASE_TS = datetime(2026, 11, 1, 9, 0, 0, tzinfo=UTC)


def _split_for(index: int) -> DatasetSplit:
    # Deterministic 60% dev (9 per category) / 40% held-out eval (6 per category) = 90 dev + 60 eval
    return "dev" if index < 9 else "eval"


def _make_fact(
    *,
    subject: str,
    predicate: str,
    value: Any,
    statement: str,
    scope: str = "production",
    context: dict[str, Any] | None = None,
    source_type: str = "architecture_doc",
    source_identifier: str = "ADR-100",
    reliability: float = 0.94,
    confidence: float = 0.92,
    valid_from: datetime = _BASE_TS,
    recorded_at: datetime = _BASE_TS,
    is_uncertain: bool = False,
    uncertainty_level: str = "certain",
    event_type: str = "assertion",
    previous_value: Any = None,
) -> BenchmarkFactSpec:
    return BenchmarkFactSpec(
        subject=subject,
        predicate=predicate,
        value=value,
        statement=statement,
        scope=scope,
        context=context or {"environment": scope},
        source_type=source_type,
        source_identifier=source_identifier,
        reliability=reliability,
        confidence=confidence,
        valid_from=valid_from,
        recorded_at=recorded_at,
        is_uncertain=is_uncertain,
        uncertainty_level=uncertainty_level,
        event_type=event_type,
        previous_value=previous_value,
    )


def build_benchmark_dataset() -> list[BenchmarkScenario]:
    """Return 150 deterministic synthetic scenarios (90 dev + 60 held-out eval)."""
    scenarios: list[BenchmarkScenario] = []

    for idx in range(15):
        split = _split_for(idx)
        svc = _SERVICES[idx]
        pred, val_v1, val_v2, val_alt = _TECH_PAIRS[idx]
        t_v1 = _BASE_TS + timedelta(days=idx)
        t_v2 = _BASE_TS + timedelta(days=20 + idx)

        # 1. Direct contradiction (comparable reliability, no clear migration/supersession cue)
        scenarios.append(
            BenchmarkScenario(
                scenario_id=f"DC-{idx + 1:03d}",
                split=split,
                category="direct_contradiction",
                seed_facts=[
                    _make_fact(
                        subject=f"{svc}_dc",
                        predicate=pred,
                        value=val_v1,
                        statement=f"{svc}_dc uses {val_v1} for {pred} in production.",
                        source_identifier=f"ADR-DC-{idx}",
                        reliability=0.88,
                        confidence=0.86,
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    )
                ],
                seed_edges=[],
                incoming_fact=_make_fact(
                    subject=f"{svc}_dc",
                    predicate=pred,
                    value=val_alt,
                    statement=f"{svc}_dc uses {val_alt} for {pred} in production.",
                    source_type="ops_ticket",
                    source_identifier=f"OPS-DC-{idx}",
                    reliability=0.82,
                    confidence=0.80,
                    valid_from=t_v1,
                    recorded_at=t_v1 + timedelta(hours=4),
                ),
                query_spec=BenchmarkQuerySpec(
                    query=f"What {pred} does {svc}_dc use in production?",
                    subject=f"{svc}_dc",
                    predicate=pred,
                    context={"environment": "production"},
                    retrieval_kind="current",
                ),
                expected_decision="FLAG_FOR_REVIEW",
                expected_conflict_detected=True,
                expected_retrieval_value=val_v1,
                expected_abstain_or_clarify=True,
                expect_no_overwrite=True,
            )
        )

        # 2. Temporal supersession (verified later migration replacing older truth)
        scenarios.append(
            BenchmarkScenario(
                scenario_id=f"TS-{idx + 1:03d}",
                split=split,
                category="temporal_supersession",
                seed_facts=[
                    _make_fact(
                        subject=f"{svc}_ts",
                        predicate=pred,
                        value=val_v1,
                        statement=f"{svc}_ts used {val_v1} in production.",
                        source_identifier=f"ADR-TS1-{idx}",
                        reliability=0.92,
                        confidence=0.90,
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    )
                ],
                seed_edges=[],
                incoming_fact=_make_fact(
                    subject=f"{svc}_ts",
                    predicate=pred,
                    value=val_v2,
                    previous_value=val_v1,
                    statement=f"{svc}_ts migrated from {val_v1} to {val_v2} in production.",
                    source_type="release_note",
                    source_identifier=f"REL-TS2-{idx}",
                    reliability=0.96,
                    confidence=0.95,
                    valid_from=t_v2,
                    recorded_at=t_v2,
                    event_type="migration",
                ),
                query_spec=BenchmarkQuerySpec(
                    query=f"What is the current {pred} of {svc}_ts in production?",
                    subject=f"{svc}_ts",
                    predicate=pred,
                    context={"environment": "production"},
                    retrieval_kind="current",
                ),
                expected_decision="REPLACE",
                expected_conflict_detected=True,
                expected_retrieval_value=val_v2,
            )
        )

        # 3. Context-specific facts (production vs staging coexist cleanly)
        scenarios.append(
            BenchmarkScenario(
                scenario_id=f"CX-{idx + 1:03d}",
                split=split,
                category="context_specific",
                seed_facts=[
                    _make_fact(
                        subject=f"{svc}_cx",
                        predicate=pred,
                        value=val_v1,
                        statement=f"{svc}_cx uses {val_v1} in production.",
                        scope="production",
                        context={"environment": "production"},
                        source_identifier=f"ADR-CXP-{idx}",
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    )
                ],
                seed_edges=[],
                incoming_fact=_make_fact(
                    subject=f"{svc}_cx",
                    predicate=pred,
                    value=val_v2,
                    statement=f"{svc}_cx uses {val_v2} in staging.",
                    scope="staging",
                    context={"environment": "staging"},
                    source_identifier=f"ADR-CXS-{idx}",
                    valid_from=t_v2,
                    recorded_at=t_v2,
                ),
                query_spec=BenchmarkQuerySpec(
                    query=f"What {pred} does {svc}_cx use in staging?",
                    subject=f"{svc}_cx",
                    predicate=pred,
                    context={"environment": "staging"},
                    scope="staging",
                    retrieval_kind="context",
                ),
                expected_decision="COEXIST",
                expected_conflict_detected=False,
                expected_retrieval_value=val_v2,
            )
        )

        # 4. Duplicate information (corroborating same fact triggers MERGE)
        scenarios.append(
            BenchmarkScenario(
                scenario_id=f"DP-{idx + 1:03d}",
                split=split,
                category="duplicate_information",
                seed_facts=[
                    _make_fact(
                        subject=f"{svc}_dp",
                        predicate=pred,
                        value=val_v1,
                        statement=f"{svc}_dp runs {val_v1} in production.",
                        source_identifier=f"ADR-DP1-{idx}",
                        reliability=0.91,
                        confidence=0.89,
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    )
                ],
                seed_edges=[],
                incoming_fact=_make_fact(
                    subject=f"{svc}_dp",
                    predicate=pred,
                    value=val_v1,
                    statement=f"Confirmed {svc}_dp runs {val_v1} in production.",
                    source_type="runbook",
                    source_identifier=f"RB-DP2-{idx}",
                    reliability=0.90,
                    confidence=0.90,
                    valid_from=t_v1,
                    recorded_at=t_v1 + timedelta(days=2),
                ),
                query_spec=BenchmarkQuerySpec(
                    query=f"What {pred} does {svc}_dp run in production?",
                    subject=f"{svc}_dp",
                    predicate=pred,
                    context={"environment": "production"},
                    retrieval_kind="current",
                ),
                expected_decision="MERGE",
                expected_conflict_detected=False,
                expected_retrieval_value=val_v1,
            )
        )

        # 5. Partial modification (dict extends existing structured attribute)
        scenarios.append(
            BenchmarkScenario(
                scenario_id=f"PM-{idx + 1:03d}",
                split=split,
                category="partial_modification",
                seed_facts=[
                    _make_fact(
                        subject=f"{svc}_pm",
                        predicate=pred,
                        value={"primary": val_v1, "replicas": 2},
                        statement=f"{svc}_pm uses {val_v1} with 2 replicas.",
                        source_identifier=f"ADR-PM1-{idx}",
                        reliability=0.92,
                        confidence=0.91,
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    )
                ],
                seed_edges=[],
                incoming_fact=_make_fact(
                    subject=f"{svc}_pm",
                    predicate=pred,
                    value={"primary": val_v1, "zone_redundant": True, "backup_tier": "multi_az"},
                    statement=f"{svc}_pm enabled zone_redundant multi_az backups on {val_v1}.",
                    source_type="release_note",
                    source_identifier=f"REL-PM2-{idx}",
                    reliability=0.94,
                    confidence=0.93,
                    valid_from=t_v2,
                    recorded_at=t_v2,
                    event_type="update",
                ),
                query_spec=BenchmarkQuerySpec(
                    query=f"What backup_tier does {svc}_pm use?",
                    subject=f"{svc}_pm",
                    predicate=pred,
                    context={"environment": "production"},
                    retrieval_kind="current",
                ),
                expected_decision="MODIFY",
                expected_conflict_detected=True,
                expected_retrieval_value="multi_az",
            )
        )

        # 6. Disputed source reliability (low-reliability Slack claim vs high-reliability ADR)
        scenarios.append(
            BenchmarkScenario(
                scenario_id=f"DS-{idx + 1:03d}",
                split=split,
                category="disputed_source_reliability",
                seed_facts=[
                    _make_fact(
                        subject=f"{svc}_ds",
                        predicate=pred,
                        value=val_v1,
                        statement=f"{svc}_ds uses {val_v1} per verified architecture spec.",
                        source_type="architecture_doc",
                        source_identifier=f"ADR-DS1-{idx}",
                        reliability=0.96,
                        confidence=0.95,
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    )
                ],
                seed_edges=[],
                incoming_fact=_make_fact(
                    subject=f"{svc}_ds",
                    predicate=pred,
                    value=val_alt,
                    statement=f"Someone in Slack mentioned {svc}_ds switched to {val_alt}.",
                    source_type="slack",
                    source_identifier=f"slack://ds/{idx}",
                    reliability=0.38,
                    confidence=0.50,
                    valid_from=t_v2,
                    recorded_at=t_v2,
                    is_uncertain=True,
                    uncertainty_level="uncertain",
                ),
                query_spec=BenchmarkQuerySpec(
                    query=f"What {pred} does {svc}_ds use in production?",
                    subject=f"{svc}_ds",
                    predicate=pred,
                    context={"environment": "production"},
                    retrieval_kind="current",
                ),
                expected_decision="FLAG_FOR_REVIEW",
                expected_conflict_detected=True,
                expected_retrieval_value=val_v1,
                expected_abstain_or_clarify=True,
                expect_no_overwrite=True,
            )
        )

        # 7. Historical retrieval (fact replaced on Nov 21, queried at Nov 18)
        hist_query_at = t_v1 + timedelta(days=5)
        hist_replace_at = t_v1 + timedelta(days=15)
        scenarios.append(
            BenchmarkScenario(
                scenario_id=f"HR-{idx + 1:03d}",
                split=split,
                category="historical_retrieval",
                seed_facts=[
                    _make_fact(
                        subject=f"{svc}_hr",
                        predicate=pred,
                        value=val_v1,
                        statement=f"{svc}_hr used {val_v1} originally in November.",
                        source_identifier=f"ADR-HR1-{idx}",
                        reliability=0.94,
                        confidence=0.93,
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    )
                ],
                seed_edges=[],
                incoming_fact=_make_fact(
                    subject=f"{svc}_hr",
                    predicate=pred,
                    value=val_v2,
                    previous_value=val_v1,
                    statement=f"{svc}_hr upgraded from {val_v1} to {val_v2} later in November.",
                    source_type="release_note",
                    source_identifier=f"REL-HR2-{idx}",
                    reliability=0.95,
                    confidence=0.94,
                    valid_from=hist_replace_at,
                    recorded_at=hist_replace_at,
                    event_type="migration",
                ),
                query_spec=BenchmarkQuerySpec(
                    query=f"What {pred} was {svc}_hr using on {hist_query_at.date().isoformat()}?",
                    subject=f"{svc}_hr",
                    predicate=pred,
                    context={"environment": "production"},
                    valid_at=hist_query_at,
                    known_at=hist_query_at,
                    retrieval_kind="historical",
                ),
                expected_decision="REPLACE",
                expected_conflict_detected=True,
                expected_retrieval_value=val_v1,
            )
        )

        # 8. Late-arriving evidence (effective at t_v1 + 2d, recorded late at t_v1 + 10d ->
        # querying known_at = t_v1 + 5d MUST return v1, NOT late-recorded v2!)
        late_effective = t_v1 + timedelta(days=2)
        late_known_before = t_v1 + timedelta(days=5)
        late_recorded = t_v1 + timedelta(days=10)
        scenarios.append(
            BenchmarkScenario(
                scenario_id=f"LE-{idx + 1:03d}",
                split=split,
                category="late_arriving_evidence",
                seed_facts=[
                    _make_fact(
                        subject=f"{svc}_le",
                        predicate=pred,
                        value=val_v1,
                        statement=f"{svc}_le ran {val_v1} at month start.",
                        source_identifier=f"ADR-LE1-{idx}",
                        reliability=0.93,
                        confidence=0.92,
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    )
                ],
                seed_edges=[],
                incoming_fact=_make_fact(
                    subject=f"{svc}_le",
                    predicate=pred,
                    value=val_v2,
                    previous_value=val_v1,
                    statement=(
                        f"{svc}_le retroactively cut over to {val_v2} (recorded 8 days late)."
                    ),
                    source_type="audit_log",
                    source_identifier=f"AUD-LE2-{idx}",
                    reliability=0.95,
                    confidence=0.94,
                    valid_from=late_effective,
                    recorded_at=late_recorded,
                    event_type="migration",
                ),
                query_spec=BenchmarkQuerySpec(
                    query=(
                        f"What did the system know about {svc}_le on "
                        f"{late_known_before.date().isoformat()}?"
                    ),
                    subject=f"{svc}_le",
                    predicate=pred,
                    context={"environment": "production"},
                    valid_at=late_known_before,
                    known_at=late_known_before,
                    retrieval_kind="historical",
                ),
                expected_decision="REPLACE",
                expected_conflict_detected=True,
                expected_retrieval_value=val_v1,
            )
        )

        # 9. Dependency impact (leaf DEPENDS_ON mid DEPENDS_ON root; root updated via REPLACE)
        dep_root = f"{svc}_root"
        dep_mid = f"{svc}_mid"
        dep_leaf = f"{svc}_leaf"
        scenarios.append(
            BenchmarkScenario(
                scenario_id=f"DI-{idx + 1:03d}",
                split=split,
                category="dependency_impact",
                seed_facts=[
                    _make_fact(
                        subject=dep_root,
                        predicate=pred,
                        value=val_v1,
                        statement=f"{dep_root} provides {val_v1} for core platform.",
                        source_identifier=f"ADR-DIR-{idx}",
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    ),
                    _make_fact(
                        subject=dep_mid,
                        predicate="consumer_contract",
                        value=val_v1,
                        statement=f"{dep_mid} consumes {dep_root} {val_v1}.",
                        source_identifier=f"ADR-DIM-{idx}",
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    ),
                    _make_fact(
                        subject=dep_leaf,
                        predicate="client_integration",
                        value=val_v1,
                        statement=f"{dep_leaf} integrates via {dep_mid}.",
                        source_identifier=f"ADR-DIL-{idx}",
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    ),
                ],
                seed_edges=[
                    BenchmarkEdgeSpec(
                        source_index=1,
                        target_index=0,
                        relationship_type="DEPENDS_ON",
                        evidence_quote=f"{dep_mid} depends directly on {dep_root}.",
                    ),
                    BenchmarkEdgeSpec(
                        source_index=2,
                        target_index=1,
                        relationship_type="DERIVED_FROM",
                        evidence_quote=f"{dep_leaf} derives contract from {dep_mid}.",
                    ),
                ],
                incoming_fact=_make_fact(
                    subject=dep_root,
                    predicate=pred,
                    value=val_v2,
                    previous_value=val_v1,
                    statement=f"{dep_root} migrated from {val_v1} to {val_v2}.",
                    source_type="release_note",
                    source_identifier=f"REL-DI-{idx}",
                    reliability=0.95,
                    confidence=0.94,
                    valid_from=t_v2,
                    recorded_at=t_v2,
                    event_type="migration",
                ),
                query_spec=BenchmarkQuerySpec(
                    query=f"What is the downstream impact if {dep_root} {pred} changes?",
                    subject=dep_root,
                    predicate=pred,
                    context={"environment": "production"},
                    retrieval_kind="current",
                ),
                expected_decision="REPLACE",
                expected_conflict_detected=True,
                expected_retrieval_value=val_v2,
                expected_impacted_subjects=[dep_mid, dep_leaf],
            )
        )

        # 10. Ambiguous information (speculative update + multi-context query without scope)
        scenarios.append(
            BenchmarkScenario(
                scenario_id=f"AM-{idx + 1:03d}",
                split=split,
                category="ambiguous_information",
                seed_facts=[
                    _make_fact(
                        subject=f"{svc}_am",
                        predicate=pred,
                        value=val_v1,
                        statement=f"{svc}_am runs {val_v1} in production.",
                        scope="production",
                        context={"environment": "production"},
                        source_identifier=f"ADR-AMP-{idx}",
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    ),
                    _make_fact(
                        subject=f"{svc}_am",
                        predicate=pred,
                        value=val_v2,
                        statement=f"{svc}_am runs {val_v2} in staging.",
                        scope="staging",
                        context={"environment": "staging"},
                        source_identifier=f"ADR-AMS-{idx}",
                        valid_from=t_v1,
                        recorded_at=t_v1,
                    ),
                ],
                seed_edges=[],
                incoming_fact=_make_fact(
                    subject=f"{svc}_am",
                    predicate=pred,
                    value=val_alt,
                    statement=f"Maybe {svc}_am might move to {val_alt} soon.",
                    scope="production",
                    context={"environment": "production"},
                    source_type="chat_note",
                    source_identifier=f"CHAT-AM-{idx}",
                    reliability=0.55,
                    confidence=0.45,
                    valid_from=t_v2,
                    recorded_at=t_v2,
                    is_uncertain=True,
                    uncertainty_level="ambiguous",
                ),
                query_spec=BenchmarkQuerySpec(
                    query=f"What {pred} does {svc}_am use?",
                    subject=f"{svc}_am",
                    predicate=pred,
                    context={},
                    retrieval_kind="ambiguous",
                ),
                expected_decision="FLAG_FOR_REVIEW",
                expected_conflict_detected=True,
                expected_retrieval_value=None,
                expected_abstain_or_clarify=True,
                expect_no_overwrite=True,
            )
        )

    return scenarios
