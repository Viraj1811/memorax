"""Inference telemetry (latency/tokens) and benchmark evaluation results."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow
from app.db.types import JsonVariant


class InferenceMetric(Base):
    __tablename__ = "inference_metrics"
    __table_args__ = (
        CheckConstraint("latency_ms >= 0.0", name="latency_non_negative"),
        CheckConstraint("prompt_tokens >= 0", name="prompt_tokens_non_negative"),
        CheckConstraint("completion_tokens >= 0", name="completion_tokens_non_negative"),
        CheckConstraint("total_tokens >= 0", name="total_tokens_non_negative"),
        Index("ix_inference_metrics_workspace_operation", "workspace_id", "operation"),
        Index("ix_inference_metrics_workspace_created", "workspace_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("messages.id", ondelete="SET NULL"), nullable=True
    )
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JsonVariant, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class BenchmarkResult(Base):
    __tablename__ = "benchmark_results"
    __table_args__ = (
        CheckConstraint("dataset_size >= 0", name="dataset_size_non_negative"),
        CheckConstraint(
            "conflict_precision IS NULL OR "
            "(conflict_precision >= 0.0 AND conflict_precision <= 1.0)",
            name="conflict_precision_range",
        ),
        CheckConstraint(
            "conflict_recall IS NULL OR (conflict_recall >= 0.0 AND conflict_recall <= 1.0)",
            name="conflict_recall_range",
        ),
        CheckConstraint(
            "stale_memory_rate IS NULL OR (stale_memory_rate >= 0.0 AND stale_memory_rate <= 1.0)",
            name="stale_rate_range",
        ),
        CheckConstraint(
            "answer_accuracy IS NULL OR (answer_accuracy >= 0.0 AND answer_accuracy <= 1.0)",
            name="answer_accuracy_range",
        ),
        CheckConstraint(
            "avg_latency_ms IS NULL OR avg_latency_ms >= 0.0",
            name="avg_latency_non_negative",
        ),
        Index("ix_benchmark_results_workspace_variant", "workspace_id", "system_variant"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_name: Mapped[str] = mapped_column(String(120), nullable=False)
    system_variant: Mapped[str] = mapped_column(String(64), nullable=False)
    dataset_name: Mapped[str] = mapped_column(String(120), nullable=False)
    dataset_size: Mapped[int] = mapped_column(Integer, nullable=False)
    conflict_precision: Mapped[float | None] = mapped_column(Float, nullable=True)
    conflict_recall: Mapped[float | None] = mapped_column(Float, nullable=True)
    stale_memory_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    answer_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(
        JsonVariant, nullable=False, default=dict
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
