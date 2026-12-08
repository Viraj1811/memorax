"""Workspace-scoped repository for inference telemetry and benchmark evaluation results."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.models.telemetry import BenchmarkResult, InferenceMetric
from app.repositories.base import as_utc, as_utc_optional, atomic_write
from app.schemas.memory import BenchmarkResultCreate, InferenceMetricCreate


class TelemetryRepository:
    """Data access for ``inference_metrics`` and ``benchmark_results``."""

    def record_inference_metric(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        payload: InferenceMetricCreate,
        commit: bool = True,
    ) -> InferenceMetric:
        metric = InferenceMetric(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            conversation_id=payload.conversation_id,
            message_id=payload.message_id,
            operation=payload.operation,
            provider=payload.provider,
            model_name=payload.model_name,
            latency_ms=payload.latency_ms,
            prompt_tokens=payload.prompt_tokens,
            completion_tokens=payload.completion_tokens,
            total_tokens=payload.total_tokens,
            success=payload.success,
            error_code=payload.error_code,
            metadata_json=dict(payload.metadata_json),
            created_at=utcnow(),
        )
        with atomic_write(session, commit=commit):
            session.add(metric)
            session.flush()
        return metric

    def list_inference_metrics(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        operation: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[InferenceMetric]:
        stmt = select(InferenceMetric).where(InferenceMetric.workspace_id == workspace_id)
        if operation is not None:
            stmt = stmt.where(InferenceMetric.operation == operation)
        stmt = (
            stmt.order_by(InferenceMetric.created_at.desc(), InferenceMetric.id)
            .limit(limit)
            .offset(offset)
        )
        return list(session.execute(stmt).scalars().all())

    def record_benchmark_result(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        payload: BenchmarkResultCreate,
        commit: bool = True,
    ) -> BenchmarkResult:
        result = BenchmarkResult(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            run_name=payload.run_name,
            system_variant=payload.system_variant,
            dataset_name=payload.dataset_name,
            dataset_size=payload.dataset_size,
            conflict_precision=payload.conflict_precision,
            conflict_recall=payload.conflict_recall,
            stale_memory_rate=payload.stale_memory_rate,
            answer_accuracy=payload.answer_accuracy,
            avg_latency_ms=payload.avg_latency_ms,
            metrics_json=dict(payload.metrics_json),
            notes=payload.notes,
            started_at=as_utc(payload.started_at),
            completed_at=as_utc_optional(payload.completed_at),
            created_at=utcnow(),
        )
        with atomic_write(session, commit=commit):
            session.add(result)
            session.flush()
        return result

    def list_benchmark_results(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        system_variant: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[BenchmarkResult]:
        stmt = select(BenchmarkResult).where(BenchmarkResult.workspace_id == workspace_id)
        if system_variant is not None:
            stmt = stmt.where(BenchmarkResult.system_variant == system_variant)
        stmt = (
            stmt.order_by(BenchmarkResult.created_at.desc(), BenchmarkResult.id)
            .limit(limit)
            .offset(offset)
        )
        return list(session.execute(stmt).scalars().all())
