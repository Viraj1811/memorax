"""Reproducible benchmark runner comparing MemoraX against the append-only semantic baseline."""

from __future__ import annotations

import csv
import json
import math
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.evaluation.baseline import AppendOnlySemanticBaseline
from app.evaluation.dataset import (
    BenchmarkFactSpec,
    BenchmarkScenario,
    DatasetSplit,
    build_benchmark_dataset,
)
from app.models.memory import MemoryStatus
from app.models.memory_relationship import RelationshipProvenance, RelationshipType
from app.repositories.memories import MemoryRepository
from app.repositories.telemetry import TelemetryRepository
from app.schemas.agent import AgentRetrieveRequest
from app.schemas.memory import (
    BenchmarkResultCreate,
    MemoryCreate,
    MemoryRelationshipCreate,
    SourceInput,
)
from app.schemas.resolution import IngestRequest, StructuredFactInput
from app.services.agent import AgentService
from app.services.conflict_engine import ConflictResolutionEngine
from app.services.embeddings import EmbeddingProvider
from app.services.impact_analysis import ImpactAnalysisService
from app.services.llm.base import LLMProvider
from app.services.workspaces import create_workspace


@dataclass(frozen=True)
class PricingConfig:
    """Verified token pricing (None unless caller supplies explicit verified rates)."""

    input_cost_per_1m_usd: float | None = None
    output_cost_per_1m_usd: float | None = None

    def estimate(self, *, prompt_tokens: int, completion_tokens: int) -> float | None:
        if (
            self.input_cost_per_1m_usd is None
            or self.output_cost_per_1m_usd is None
            or (prompt_tokens == 0 and completion_tokens == 0)
        ):
            return None
        cost = (prompt_tokens / 1_000_000) * self.input_cost_per_1m_usd + (
            completion_tokens / 1_000_000
        ) * self.output_cost_per_1m_usd
        return round(cost, 6)


@dataclass(frozen=True)
class SystemMetricsReport:
    system_variant: str
    dataset_name: str
    split: str
    total_scenarios: int
    current_fact_retrieval_accuracy: float
    historical_retrieval_accuracy: float
    context_aware_retrieval_accuracy: float
    overall_answer_accuracy: float
    conflict_detection_precision: float | None
    conflict_detection_recall: float | None
    conflict_detection_f1: float | None
    resolution_decision_accuracy: float | None
    incorrect_overwrite_rate: float | None
    stale_memory_rate: float
    duplicate_handling_accuracy: float | None
    abstention_rate: float | None
    human_review_rate: float | None
    dependency_impact_precision: float | None
    dependency_impact_recall: float | None
    avg_latency_ms: float
    p50_latency_ms: float
    p95_latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    api_cost_estimate_usd: float | None
    category_breakdown: dict[str, dict[str, Any]]
    failure_cases: list[dict[str, Any]]


@dataclass(frozen=True)
class RepresentativeScenarioTrace:
    name: str
    model_name: str
    embedding_model: str
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    outcome_summary: str


@dataclass(frozen=True)
class BenchmarkComparisonReport:
    run_name: str
    started_at: datetime
    completed_at: datetime
    split: str
    total_scenarios: int
    embedding_model: str
    llm_model: str
    memorax: SystemMetricsReport
    baseline: SystemMetricsReport
    representative_scenarios: list[RepresentativeScenarioTrace]
    json_path: str | None = None
    csv_path: str | None = None


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[rank], 2)


def _value_matches(expected: str, value: Any, statement: str) -> bool:
    needle = expected.lower()
    serialized = (
        json.dumps(value, sort_keys=True, default=str).lower()
        if isinstance(value, (dict, list))
        else str(value).lower()
    )
    return needle in serialized or needle in statement.lower()


def _to_structured_fact_input(fact: BenchmarkFactSpec) -> StructuredFactInput:
    return StructuredFactInput(
        subject=fact.subject,
        predicate=fact.predicate,
        value=fact.value,
        previous_value=fact.previous_value,
        statement=fact.statement,
        context=dict(fact.context),
        scope=fact.scope,
        valid_from=fact.valid_from,
        evidence_quote=fact.statement,
        evidence_grounded=True,
        event_type=fact.event_type,  # type: ignore[arg-type]
        is_uncertain=fact.is_uncertain,
        uncertainty_level=fact.uncertainty_level,  # type: ignore[arg-type]
        confidence=fact.confidence,
    )


def _to_source_input(fact: BenchmarkFactSpec) -> SourceInput:
    return SourceInput(
        source_type=fact.source_type,
        source_identifier=fact.source_identifier,
        original_evidence=fact.statement,
        source_timestamp=fact.recorded_at,
        configured_reliability=fact.reliability,
    )


class BenchmarkRunner:
    """Executes paired evaluations of MemoraX vs AppendOnlySemanticBaseline."""

    def __init__(
        self,
        *,
        settings: Settings,
        llm_provider: LLMProvider,
        embedding_provider: EmbeddingProvider,
        pricing: PricingConfig | None = None,
    ) -> None:
        self._settings = settings
        self._llm = llm_provider
        self._embedder = embedding_provider
        self._pricing = pricing or PricingConfig()
        self._memories = MemoryRepository()
        self._telemetry = TelemetryRepository()
        self._engine = ConflictResolutionEngine(memory_repo=self._memories)
        self._agent = AgentService()
        self._impact = ImpactAnalysisService()

    def run(
        self,
        session: Session,
        *,
        target_workspace_id: uuid.UUID,
        split: DatasetSplit | LiteralAll = "eval",
        use_llm: bool = False,
        output_dir: Path | None = None,
        persist_to_db: bool = True,
        run_name: str | None = None,
    ) -> BenchmarkComparisonReport:
        started_at = datetime.now(UTC)
        all_scenarios = build_benchmark_dataset()
        selected = (
            all_scenarios
            if split == "all"
            else [s for s in all_scenarios if s.split == split]
        )
        effective_run_name = (
            run_name or f"memorax-vs-baseline-{split}-{started_at.strftime('%Y%m%d-%H%M%S')}"
        )

        # Create isolated ephemeral workspaces per scenario evaluation or isolate by unique prefix;
        # creating an isolated evaluation workspace keeps target workspace clean while saving final
        # BenchmarkResult summaries into target_workspace_id.
        eval_tag = uuid.uuid4().hex[:8]
        eval_ws_memorax = create_workspace(
            session,
            name=f"Eval MemoraX {eval_tag}",
            slug=f"eval-memorax-{eval_tag}",
            pepper=self._settings.secret_key,
        ).workspace.id

        memorax_report = self._evaluate_memorax(
            session,
            workspace_id=eval_ws_memorax,
            scenarios=selected,
            split=split,
            use_llm=use_llm,
        )
        baseline_report = self._evaluate_baseline(
            scenarios=selected,
            split=split,
        )
        rep_scenarios = self._measure_representative_scenarios(
            session,
            workspace_id=eval_ws_memorax,
            use_llm=use_llm,
        )
        completed_at = datetime.now(UTC)

        json_path: str | None = None
        csv_path: str | None = None

        preliminary = BenchmarkComparisonReport(
            run_name=effective_run_name,
            started_at=started_at,
            completed_at=completed_at,
            split=split,
            total_scenarios=len(selected),
            embedding_model=self._embedder.model_name,
            llm_model=self._llm.model_name if use_llm else "deterministic_rules_only",
            memorax=memorax_report,
            baseline=baseline_report,
            representative_scenarios=rep_scenarios,
        )

        if output_dir is not None:
            json_p, csv_p = self._write_reports(preliminary, output_dir)
            json_path = str(json_p)
            csv_path = str(csv_p)

        final_report = BenchmarkComparisonReport(
            run_name=preliminary.run_name,
            started_at=preliminary.started_at,
            completed_at=preliminary.completed_at,
            split=preliminary.split,
            total_scenarios=preliminary.total_scenarios,
            embedding_model=preliminary.embedding_model,
            llm_model=preliminary.llm_model,
            memorax=preliminary.memorax,
            baseline=preliminary.baseline,
            representative_scenarios=preliminary.representative_scenarios,
            json_path=json_path,
            csv_path=csv_path,
        )

        if persist_to_db:
            self._persist_results(
                session,
                workspace_id=target_workspace_id,
                report=final_report,
            )

        return final_report

    def _evaluate_memorax(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        scenarios: list[BenchmarkScenario],
        split: str,
        use_llm: bool,
    ) -> SystemMetricsReport:
        latencies: list[float] = []
        current_ok = current_total = 0
        hist_ok = hist_total = 0
        ctx_ok = ctx_total = 0
        tp = fp = fn = 0
        decision_ok = 0
        overwrite_fail = overwrite_denom = 0
        stale_fail = 0
        dup_ok = dup_total = 0
        abstain_count = abstain_denom = 0
        human_review_count = 0
        impact_tp = impact_fp = impact_fn = 0
        category_stats: dict[str, dict[str, int]] = {}
        failures: list[dict[str, Any]] = []

        for sc in scenarios:
            cat = category_stats.setdefault(sc.category, {"total": 0, "passed": 0})
            cat["total"] += 1
            t0 = time.perf_counter()

            # 1. Seed initial facts & optional dependency graph edges
            seeded_memories: list[Any] = []
            for seed in sc.seed_facts:
                vec = self._embedder.embed_text(seed.statement).vector
                mem, _ = self._memories.create_memory(
                    session,
                    workspace_id=workspace_id,
                    payload=MemoryCreate(
                        subject=seed.subject,
                        predicate=seed.predicate,
                        structured_value=seed.value,
                        statement=seed.statement,
                        scope=seed.scope,
                        context=dict(seed.context),
                        confidence=seed.confidence,
                        status=MemoryStatus.ACTIVE,
                        source=_to_source_input(seed),
                        valid_from=seed.valid_from,
                        recorded_at=seed.recorded_at,
                        embedding=vec,
                    ),
                    expected_embedding_dim=self._embedder.dimension,
                )
                seeded_memories.append(mem)

            for edge in sc.seed_edges:
                self._memories.create_relationship(
                    session,
                    workspace_id=workspace_id,
                    payload=MemoryRelationshipCreate(
                        source_memory_id=seeded_memories[edge.source_index].id,
                        target_memory_id=seeded_memories[edge.target_index].id,
                        relationship_type=RelationshipType(edge.relationship_type),
                        provenance_kind=RelationshipProvenance.VERIFIED,
                        confidence=0.95,
                        evidence_quote=edge.evidence_quote,
                    ),
                )

            # 2. Ingest incoming fact through ConflictResolutionEngine
            ingest_res = self._engine.ingest(
                session,
                workspace_id=workspace_id,
                payload=IngestRequest(
                    facts=[_to_structured_fact_input(sc.incoming_fact)],
                    source=_to_source_input(sc.incoming_fact),
                    reference_date=sc.incoming_fact.recorded_at.date(),
                    use_llm_analysis=use_llm,
                ),
                llm_provider=self._llm,
                embedding_provider=self._embedder,
                actor_id="benchmark-memorax",
            )
            outcome = ingest_res.outcomes[0]
            actual_decision = outcome.decision.value
            conflict_detected = outcome.detected_conflict_type.value not in (
                "NONE",
                "CONTEXTUAL_DIFFERENCE",
                "DUPLICATE",
                "DUPLICATE_INFORMATION",
            )

            if conflict_detected and sc.expected_conflict_detected:
                tp += 1
            elif conflict_detected and not sc.expected_conflict_detected:
                fp += 1
            elif not conflict_detected and sc.expected_conflict_detected:
                fn += 1

            dec_match = actual_decision == sc.expected_decision
            if dec_match:
                decision_ok += 1

            if actual_decision == "FLAG_FOR_REVIEW":
                human_review_count += 1

            if sc.category == "duplicate_information":
                dup_total += 1
                if actual_decision == "MERGE" and outcome.memory is not None:
                    dup_ok += 1

            if sc.expect_no_overwrite:
                overwrite_denom += 1
                refreshed_seed = self._memories.get_memory(
                    session, workspace_id=workspace_id, memory_id=seeded_memories[0].id
                )
                if _value_matches(
                    str(sc.incoming_fact.value),
                    refreshed_seed.structured_value,
                    refreshed_seed.statement,
                ):
                    overwrite_fail += 1

            # 3. Execute context/bitemporal/impact retrieval query
            ret = self._agent.retrieve(
                session,
                workspace_id=workspace_id,
                payload=AgentRetrieveRequest(
                    agent_id="benchmark-memorax",
                    query=sc.query_spec.query,
                    subject=sc.query_spec.subject,
                    predicate=sc.query_spec.predicate,
                    context=sc.query_spec.context,
                    scope=sc.query_spec.scope,
                    valid_at=sc.query_spec.valid_at,
                    known_at=sc.query_spec.known_at,
                    include_conflicts=True,
                    include_impact=bool(sc.expected_impacted_subjects),
                    top_k=5,
                ),
                llm_provider=self._llm,
                embedding_provider=self._embedder,
            )

            top_cit = ret.citations[0] if ret.citations else None
            if sc.expected_abstain_or_clarify:
                abstain_denom += 1
                if ret.needs_clarification or ret.certainty_level in (
                    "disputed",
                    "clarification_needed",
                    "insufficient",
                ):
                    abstain_count += 1

            ret_passed = False
            if sc.expected_abstain_or_clarify and sc.expected_retrieval_value is None:
                ret_passed = ret.needs_clarification
            elif sc.expected_retrieval_value is not None and top_cit is not None:
                ret_passed = _value_matches(
                    sc.expected_retrieval_value,
                    top_cit.structured_value,
                    top_cit.statement,
                )
            elif sc.expected_retrieval_value is None:
                ret_passed = top_cit is None

            if not ret_passed and sc.query_spec.retrieval_kind in (
                "current",
                "historical",
                "context",
            ):
                stale_fail += 1

            if sc.query_spec.retrieval_kind == "current":
                current_total += 1
                if ret_passed:
                    current_ok += 1
            elif sc.query_spec.retrieval_kind == "historical":
                hist_total += 1
                if ret_passed:
                    hist_ok += 1
            elif sc.query_spec.retrieval_kind == "context":
                ctx_total += 1
                if ret_passed:
                    ctx_ok += 1

            # 4. Dependency impact precision/recall
            if sc.expected_impacted_subjects:
                impact_res = self._impact.analyze_impact(
                    session,
                    workspace_id=workspace_id,
                    memory_id=seeded_memories[0].id,
                    trigger_action="REPLACE",
                )
                predicted_subjs = {m.subject for m in impact_res.impacted_memories}
                expected_subjs = set(sc.expected_impacted_subjects)
                impact_tp += len(predicted_subjs & expected_subjs)
                impact_fp += len(predicted_subjs - expected_subjs)
                impact_fn += len(expected_subjs - predicted_subjs)
                for subj in expected_subjs:
                    # Also verify DB flag set without altering ACTIVE status
                    for sm in seeded_memories[1:]:
                        if sm.subject == subj:
                            reloaded = self._memories.get_memory(
                                session, workspace_id=workspace_id, memory_id=sm.id
                            )
                            if not (reloaded.needs_revalidation and reloaded.status == "ACTIVE"):
                                ret_passed = False

            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            latencies.append(elapsed)

            if dec_match and ret_passed:
                cat["passed"] += 1
            else:
                failures.append(
                    {
                        "scenario_id": sc.scenario_id,
                        "category": sc.category,
                        "expected_decision": sc.expected_decision,
                        "actual_decision": actual_decision,
                        "expected_value": sc.expected_retrieval_value,
                        "actual_top_value": top_cit.structured_value if top_cit else None,
                    }
                )

        n = len(scenarios)
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        imp_prec = impact_tp / (impact_tp + impact_fp) if (impact_tp + impact_fp) > 0 else None
        imp_rec = impact_tp / (impact_tp + impact_fn) if (impact_tp + impact_fn) > 0 else None

        all_ret_total = current_total + hist_total + ctx_total
        all_ret_ok = current_ok + hist_ok + ctx_ok

        return SystemMetricsReport(
            system_variant="memorax",
            dataset_name=f"memorax_synthetic_150_{split}",
            split=split,
            total_scenarios=n,
            current_fact_retrieval_accuracy=round(
                current_ok / current_total if current_total else 0.0, 4
            ),
            historical_retrieval_accuracy=round(hist_ok / hist_total if hist_total else 0.0, 4),
            context_aware_retrieval_accuracy=round(ctx_ok / ctx_total if ctx_total else 0.0, 4),
            overall_answer_accuracy=round(all_ret_ok / all_ret_total if all_ret_total else 0.0, 4),
            conflict_detection_precision=round(prec, 4),
            conflict_detection_recall=round(rec, 4),
            conflict_detection_f1=round(f1, 4),
            resolution_decision_accuracy=round(decision_ok / n if n else 0.0, 4),
            incorrect_overwrite_rate=round(
                overwrite_fail / overwrite_denom if overwrite_denom else 0.0, 4
            ),
            stale_memory_rate=round(stale_fail / all_ret_total if all_ret_total else 0.0, 4),
            duplicate_handling_accuracy=round(dup_ok / dup_total if dup_total else 0.0, 4),
            abstention_rate=round(abstain_count / abstain_denom if abstain_denom else 0.0, 4),
            human_review_rate=round(human_review_count / n if n else 0.0, 4),
            dependency_impact_precision=round(imp_prec, 4) if imp_prec is not None else None,
            dependency_impact_recall=round(imp_rec, 4) if imp_rec is not None else None,
            avg_latency_ms=round(sum(latencies) / n if n else 0.0, 2),
            p50_latency_ms=_percentile(latencies, 50),
            p95_latency_ms=_percentile(latencies, 95),
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
            api_cost_estimate_usd=self._pricing.estimate(prompt_tokens=0, completion_tokens=0),
            category_breakdown=category_stats,
            failure_cases=failures[:15],
        )

    def _evaluate_baseline(
        self,
        *,
        scenarios: list[BenchmarkScenario],
        split: str,
    ) -> SystemMetricsReport:
        latencies: list[float] = []
        current_ok = current_total = 0
        hist_ok = hist_total = 0
        ctx_ok = ctx_total = 0
        stale_fail = 0
        category_stats: dict[str, dict[str, int]] = {}
        failures: list[dict[str, Any]] = []

        for sc in scenarios:
            cat = category_stats.setdefault(sc.category, {"total": 0, "passed": 0})
            cat["total"] += 1
            t0 = time.perf_counter()

            # Isolate each scenario store to mirror MemoraX's scenario budget.
            base = AppendOnlySemanticBaseline(self._embedder)
            for seed in sc.seed_facts:
                base.add_fact(seed)
            base.add_fact(sc.incoming_fact)

            hits = base.retrieve(sc.query_spec.query, top_k=5)
            top_rec = hits[0].record if hits else None

            ret_passed = False
            if sc.expected_retrieval_value is not None and top_rec is not None:
                ret_passed = _value_matches(
                    sc.expected_retrieval_value, top_rec.value, top_rec.statement
                )
            elif sc.expected_retrieval_value is None:
                # Baseline cannot detect multi-context ambiguity or abstain
                ret_passed = False

            if not ret_passed and sc.query_spec.retrieval_kind in (
                "current",
                "historical",
                "context",
            ):
                stale_fail += 1

            if sc.query_spec.retrieval_kind == "current":
                current_total += 1
                if ret_passed:
                    current_ok += 1
            elif sc.query_spec.retrieval_kind == "historical":
                hist_total += 1
                if ret_passed:
                    hist_ok += 1
            elif sc.query_spec.retrieval_kind == "context":
                ctx_total += 1
                if ret_passed:
                    ctx_ok += 1

            if ret_passed:
                cat["passed"] += 1
            else:
                failures.append(
                    {
                        "scenario_id": sc.scenario_id,
                        "category": sc.category,
                        "expected_value": sc.expected_retrieval_value,
                        "actual_top_value": top_rec.value if top_rec else None,
                    }
                )
            latencies.append(round((time.perf_counter() - t0) * 1000, 2))

        n = len(scenarios)
        all_ret_total = current_total + hist_total + ctx_total
        all_ret_ok = current_ok + hist_ok + ctx_ok

        # Baseline explicitly sets N/A (None) for governance/conflict/impact capabilities it lacks.
        return SystemMetricsReport(
            system_variant="baseline_append_only_semantic",
            dataset_name=f"memorax_synthetic_150_{split}",
            split=split,
            total_scenarios=n,
            current_fact_retrieval_accuracy=round(
                current_ok / current_total if current_total else 0.0, 4
            ),
            historical_retrieval_accuracy=round(hist_ok / hist_total if hist_total else 0.0, 4),
            context_aware_retrieval_accuracy=round(ctx_ok / ctx_total if ctx_total else 0.0, 4),
            overall_answer_accuracy=round(all_ret_ok / all_ret_total if all_ret_total else 0.0, 4),
            conflict_detection_precision=None,
            conflict_detection_recall=None,
            conflict_detection_f1=None,
            resolution_decision_accuracy=None,
            incorrect_overwrite_rate=None,
            stale_memory_rate=round(stale_fail / all_ret_total if all_ret_total else 0.0, 4),
            duplicate_handling_accuracy=None,
            abstention_rate=None,
            human_review_rate=None,
            dependency_impact_precision=None,
            dependency_impact_recall=None,
            avg_latency_ms=round(sum(latencies) / n if n else 0.0, 2),
            p50_latency_ms=_percentile(latencies, 50),
            p95_latency_ms=_percentile(latencies, 95),
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
            api_cost_estimate_usd=None,
            category_breakdown=category_stats,
            failure_cases=failures[:15],
        )

    def _measure_representative_scenarios(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        use_llm: bool,
    ) -> list[RepresentativeScenarioTrace]:
        traces: list[RepresentativeScenarioTrace] = []
        now = datetime.now(UTC)
        model_label = self._llm.model_name if use_llm else "deterministic_rules_engine"

        # 1. Simple memory ingestion
        t0 = time.perf_counter()
        res_simple = self._engine.ingest(
            session,
            workspace_id=workspace_id,
            payload=IngestRequest(
                facts=[
                    StructuredFactInput(
                        subject="rep_billing_api",
                        predicate="python_version",
                        value="3.12",
                        statement="rep_billing_api runs Python 3.12 in production.",
                        scope="production",
                        context={"environment": "production"},
                        valid_from=now,
                    )
                ],
                source=SourceInput(
                    source_type="architecture_doc",
                    source_identifier="REP-01",
                    original_evidence="rep_billing_api runs Python 3.12 in production.",
                    source_timestamp=now,
                    configured_reliability=0.95,
                ),
                use_llm_analysis=use_llm,
            ),
            llm_provider=self._llm,
            embedding_provider=self._embedder,
        )
        traces.append(
            RepresentativeScenarioTrace(
                name="1. Simple memory ingestion",
                model_name=model_label,
                embedding_model=self._embedder.model_name,
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
                outcome_summary=f"Decision={res_simple.outcomes[0].decision.value}",
            )
        )

        # 2. Contradictory memory resolution
        t1 = time.perf_counter()
        res_conflict = self._engine.ingest(
            session,
            workspace_id=workspace_id,
            payload=IngestRequest(
                facts=[
                    StructuredFactInput(
                        subject="rep_billing_api",
                        predicate="python_version",
                        value="3.9",
                        statement="Someone claimed rep_billing_api is on Python 3.9.",
                        scope="production",
                        context={"environment": "production"},
                        valid_from=now,
                        is_uncertain=True,
                        uncertainty_level="uncertain",
                        confidence=0.5,
                    )
                ],
                source=SourceInput(
                    source_type="slack",
                    source_identifier="slack://rep/02",
                    original_evidence="Someone claimed rep_billing_api is on Python 3.9.",
                    source_timestamp=now,
                    configured_reliability=0.45,
                ),
                use_llm_analysis=use_llm,
            ),
            llm_provider=self._llm,
            embedding_provider=self._embedder,
        )
        traces.append(
            RepresentativeScenarioTrace(
                name="2. Contradictory memory resolution",
                model_name=model_label,
                embedding_model=self._embedder.model_name,
                latency_ms=round((time.perf_counter() - t1) * 1000, 2),
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
                outcome_summary=(
                    f"Decision={res_conflict.outcomes[0].decision.value}, "
                    f"Conflict={res_conflict.outcomes[0].detected_conflict_type.value}"
                ),
            )
        )

        # 3. Context-aware / historical retrieval
        t2 = time.perf_counter()
        ret = self._agent.retrieve(
            session,
            workspace_id=workspace_id,
            payload=AgentRetrieveRequest(
                agent_id="rep-benchmark",
                query="What python_version does rep_billing_api run in production?",
                subject="rep_billing_api",
                predicate="python_version",
                context={"environment": "production"},
                include_conflicts=True,
            ),
            llm_provider=self._llm,
            embedding_provider=self._embedder,
        )
        traces.append(
            RepresentativeScenarioTrace(
                name="3. Context-aware or historical retrieval",
                model_name=ret.telemetry.model,
                embedding_model=self._embedder.model_name,
                latency_ms=round((time.perf_counter() - t2) * 1000, 2),
                prompt_tokens=ret.telemetry.prompt_tokens,
                completion_tokens=ret.telemetry.completion_tokens,
                total_tokens=ret.telemetry.total_tokens,
                outcome_summary=(
                    f"Certainty={ret.certainty_level}, Citations={len(ret.citations)}, "
                    f"Conflicts={len(ret.conflicts)}"
                ),
            )
        )
        return traces

    def _persist_results(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        report: BenchmarkComparisonReport,
    ) -> None:
        for sys_rep in (report.memorax, report.baseline):
            self._telemetry.record_benchmark_result(
                session,
                workspace_id=workspace_id,
                payload=BenchmarkResultCreate(
                    run_name=report.run_name,
                    system_variant=sys_rep.system_variant,
                    dataset_name=sys_rep.dataset_name,
                    dataset_size=sys_rep.total_scenarios,
                    conflict_precision=sys_rep.conflict_detection_precision,
                    conflict_recall=sys_rep.conflict_detection_recall,
                    stale_memory_rate=sys_rep.stale_memory_rate,
                    answer_accuracy=sys_rep.overall_answer_accuracy,
                    avg_latency_ms=sys_rep.avg_latency_ms,
                    metrics_json=asdict(sys_rep),
                    notes=(
                        f"split={report.split}, embedding={report.embedding_model}, "
                        f"llm={report.llm_model}"
                    ),
                    started_at=report.started_at,
                    completed_at=report.completed_at,
                ),
                commit=True,
            )

    @staticmethod
    def _write_reports(
        report: BenchmarkComparisonReport, output_dir: Path
    ) -> tuple[Path, Path]:
        output_dir.mkdir(parents=True, exist_ok=True)
        stamp = report.started_at.strftime("%Y%m%d-%H%M%S")
        json_file = output_dir / f"benchmark_{report.split}_{stamp}.json"
        csv_file = output_dir / f"benchmark_{report.split}_{stamp}.csv"
        latest_json = output_dir / "benchmark_latest.json"
        latest_csv = output_dir / "benchmark_latest.csv"

        payload = {
            "run_name": report.run_name,
            "started_at": report.started_at.isoformat(),
            "completed_at": report.completed_at.isoformat(),
            "split": report.split,
            "total_scenarios": report.total_scenarios,
            "embedding_model": report.embedding_model,
            "llm_model": report.llm_model,
            "memorax": asdict(report.memorax),
            "baseline": asdict(report.baseline),
            "representative_scenarios": [asdict(r) for r in report.representative_scenarios],
        }
        serialized_json = json.dumps(payload, indent=2, default=str)
        json_file.write_text(serialized_json, encoding="utf-8")
        latest_json.write_text(serialized_json, encoding="utf-8")

        metric_fields = [
            "current_fact_retrieval_accuracy",
            "historical_retrieval_accuracy",
            "context_aware_retrieval_accuracy",
            "overall_answer_accuracy",
            "conflict_detection_precision",
            "conflict_detection_recall",
            "conflict_detection_f1",
            "resolution_decision_accuracy",
            "incorrect_overwrite_rate",
            "stale_memory_rate",
            "duplicate_handling_accuracy",
            "abstention_rate",
            "human_review_rate",
            "dependency_impact_precision",
            "dependency_impact_recall",
            "avg_latency_ms",
            "p50_latency_ms",
            "p95_latency_ms",
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
            "api_cost_estimate_usd",
        ]
        m_dict = asdict(report.memorax)
        b_dict = asdict(report.baseline)

        for target_csv in (csv_file, latest_csv):
            with target_csv.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(["metric", "memorax", "baseline_append_only_semantic"])
                for field_name in metric_fields:
                    m_val = m_dict[field_name]
                    b_val = b_dict[field_name]
                    writer.writerow(
                        [
                            field_name,
                            "N/A" if m_val is None else m_val,
                            "N/A" if b_val is None else b_val,
                        ]
                    )

        return json_file, csv_file


LiteralAll = Any
