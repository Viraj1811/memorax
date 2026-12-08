"""Workspace-scoped analytics, telemetry aggregation, and benchmark read endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import (
    AuthDep,
    DbSession,
    EmbeddingProviderDep,
    LLMProviderDep,
    SettingsDep,
)
from app.evaluation.runner import BenchmarkRunner
from app.models.conflict import Conflict, ResolutionEvent
from app.models.memory import Memory, MemoryVersion
from app.models.memory_relationship import ImpactEvent, ImpactStatus, MemoryRelationship
from app.models.source import Source
from app.models.telemetry import BenchmarkResult, InferenceMetric
from app.schemas.common import ErrorResponse
from app.schemas.memory import BenchmarkResultRead, InferenceMetricRead

router = APIRouter(prefix="/analytics", tags=["analytics"])


class InferenceSummaryRead(BaseModel):
    total_calls: int
    success_calls: int
    avg_latency_ms: float
    total_prompt_tokens: int
    total_completion_tokens: int
    total_tokens: int
    calls_by_operation: dict[str, int] = Field(default_factory=dict)


class RuntimeConfigSummaryRead(BaseModel):
    app_env: str
    llm_provider: str
    llm_model: str
    llm_configured: bool
    embedding_model: str
    embedding_dimension: int


class WorkspaceAnalyticsResponse(BaseModel):
    workspace_id: uuid.UUID
    memory_total: int
    memory_counts_by_status: dict[str, int]
    needs_revalidation_count: int
    version_count: int
    relationship_count: int
    source_count: int
    conflict_counts_by_status: dict[str, int]
    impact_open_count: int
    decision_distribution: dict[str, int]
    inference_summary: InferenceSummaryRead
    recent_inference_metrics: list[InferenceMetricRead]
    benchmark_results: list[BenchmarkResultRead]
    runtime_config: RuntimeConfigSummaryRead


@router.get(
    "",
    response_model=WorkspaceAnalyticsResponse,
    summary="Get real database-backed analytics, telemetry, and non-secret workspace config",
    responses={401: {"model": ErrorResponse, "description": "Missing or invalid API key"}},
)
def get_workspace_analytics(
    auth: AuthDep,
    session: DbSession,
    settings: SettingsDep,
) -> WorkspaceAnalyticsResponse:
    """Return actual DB counts, resolution distributions, inference telemetry, and benchmarks."""
    ws_id = auth.workspace_id

    mem_rows = session.execute(
        select(Memory.status, func.count(Memory.id))
        .where(Memory.workspace_id == ws_id)
        .group_by(Memory.status)
    ).all()
    memory_counts_by_status = {str(status): int(cnt) for status, cnt in mem_rows}
    memory_total = sum(memory_counts_by_status.values())

    needs_revalidation_count = int(
        session.scalar(
            select(func.count(Memory.id)).where(
                Memory.workspace_id == ws_id, Memory.needs_revalidation.is_(True)
            )
        )
        or 0
    )
    version_count = int(
        session.scalar(
            select(func.count(MemoryVersion.id)).where(MemoryVersion.workspace_id == ws_id)
        )
        or 0
    )
    relationship_count = int(
        session.scalar(
            select(func.count(MemoryRelationship.id)).where(
                MemoryRelationship.workspace_id == ws_id
            )
        )
        or 0
    )
    source_count = int(
        session.scalar(select(func.count(Source.id)).where(Source.workspace_id == ws_id)) or 0
    )

    conflict_rows = session.execute(
        select(Conflict.status, func.count(Conflict.id))
        .where(Conflict.workspace_id == ws_id)
        .group_by(Conflict.status)
    ).all()
    conflict_counts_by_status = {str(st): int(cnt) for st, cnt in conflict_rows}

    impact_open_count = int(
        session.scalar(
            select(func.count(ImpactEvent.id)).where(
                ImpactEvent.workspace_id == ws_id,
                ImpactEvent.status == ImpactStatus.OPEN.value,
            )
        )
        or 0
    )

    decision_rows = session.execute(
        select(ResolutionEvent.action, func.count(ResolutionEvent.id))
        .where(ResolutionEvent.workspace_id == ws_id)
        .group_by(ResolutionEvent.action)
    ).all()
    decision_distribution = {str(act): int(cnt) for act, cnt in decision_rows}

    metrics = list(
        session.scalars(
            select(InferenceMetric)
            .where(InferenceMetric.workspace_id == ws_id)
            .order_by(InferenceMetric.created_at.desc(), InferenceMetric.id)
            .limit(50)
        ).all()
    )
    agg = session.execute(
        select(
            func.count(InferenceMetric.id),
            func.coalesce(func.avg(InferenceMetric.latency_ms), 0.0),
            func.coalesce(func.sum(InferenceMetric.prompt_tokens), 0),
            func.coalesce(func.sum(InferenceMetric.completion_tokens), 0),
            func.coalesce(func.sum(InferenceMetric.total_tokens), 0),
        ).where(InferenceMetric.workspace_id == ws_id)
    ).one()
    success_calls = int(
        session.scalar(
            select(func.count(InferenceMetric.id)).where(
                InferenceMetric.workspace_id == ws_id, InferenceMetric.success.is_(True)
            )
        )
        or 0
    )
    op_rows = session.execute(
        select(InferenceMetric.operation, func.count(InferenceMetric.id))
        .where(InferenceMetric.workspace_id == ws_id)
        .group_by(InferenceMetric.operation)
    ).all()

    benchmarks = list(
        session.scalars(
            select(BenchmarkResult)
            .where(BenchmarkResult.workspace_id == ws_id)
            .order_by(BenchmarkResult.created_at.desc(), BenchmarkResult.id)
            .limit(20)
        ).all()
    )

    return WorkspaceAnalyticsResponse(
        workspace_id=ws_id,
        memory_total=memory_total,
        memory_counts_by_status=memory_counts_by_status,
        needs_revalidation_count=needs_revalidation_count,
        version_count=version_count,
        relationship_count=relationship_count,
        source_count=source_count,
        conflict_counts_by_status=conflict_counts_by_status,
        impact_open_count=impact_open_count,
        decision_distribution=decision_distribution,
        inference_summary=InferenceSummaryRead(
            total_calls=int(agg[0] or 0),
            success_calls=success_calls,
            avg_latency_ms=round(float(agg[1] or 0.0), 2),
            total_prompt_tokens=int(agg[2] or 0),
            total_completion_tokens=int(agg[3] or 0),
            total_tokens=int(agg[4] or 0),
            calls_by_operation={str(op): int(cnt) for op, cnt in op_rows},
        ),
        recent_inference_metrics=[InferenceMetricRead.model_validate(m) for m in metrics],
        benchmark_results=[BenchmarkResultRead.model_validate(b) for b in benchmarks],
        runtime_config=RuntimeConfigSummaryRead(
            app_env=settings.app_env.value,
            llm_provider=settings.llm_provider,
            llm_model=settings.gemini_model,
            llm_configured=bool(settings.gemini_api_key),
            embedding_model=settings.embedding_model,
            embedding_dimension=settings.embedding_dimension,
        ),
    )


class BenchmarkRunRequest(BaseModel):
    split: Literal["dev", "eval", "all"] = "eval"
    use_llm: bool = False


class BenchmarkRunResponse(BaseModel):
    run_name: str
    split: str
    total_scenarios: int
    memorax_accuracy: float
    baseline_accuracy: float
    memorax_f1: float | None
    memorax_decision_accuracy: float | None


@router.post(
    "/benchmarks/run",
    response_model=BenchmarkRunResponse,
    summary="Execute reproducible benchmark suite and store real BenchmarkResult rows",
    responses={401: {"model": ErrorResponse, "description": "Missing or invalid API key"}},
)
def run_workspace_benchmark(
    payload: BenchmarkRunRequest,
    auth: AuthDep,
    session: DbSession,
    settings: SettingsDep,
    llm_provider: LLMProviderDep,
    embedding_provider: EmbeddingProviderDep,
) -> BenchmarkRunResponse:
    """Run MemoraX vs baseline evaluation and persist results in benchmark_results."""
    runner = BenchmarkRunner(
        settings=settings,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
    )
    report = runner.run(
        session,
        target_workspace_id=auth.workspace_id,
        split=payload.split,
        use_llm=payload.use_llm,
        output_dir=Path("reports"),
        persist_to_db=True,
    )
    return BenchmarkRunResponse(
        run_name=report.run_name,
        split=report.split,
        total_scenarios=report.total_scenarios,
        memorax_accuracy=report.memorax.overall_answer_accuracy,
        baseline_accuracy=report.baseline.overall_answer_accuracy,
        memorax_f1=report.memorax.conflict_detection_f1,
        memorax_decision_accuracy=report.memorax.resolution_decision_accuracy,
    )
