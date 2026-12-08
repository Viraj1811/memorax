"""Contradiction records (conflicts), audit log (resolution_events), and ingestion idempotency."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow
from app.db.types import JsonVariant


class ConflictType(StrEnum):
    NONE = "NONE"
    DIRECT_CONTRADICTION = "DIRECT_CONTRADICTION"
    TEMPORAL_SUPERSESSION = "TEMPORAL_SUPERSESSION"
    CONTEXTUAL_DIFFERENCE = "CONTEXTUAL_DIFFERENCE"
    DUPLICATE_INFORMATION = "DUPLICATE_INFORMATION"
    PARTIAL_MODIFICATION = "PARTIAL_MODIFICATION"
    AMBIGUOUS_INFORMATION = "AMBIGUOUS_INFORMATION"
    UNVERIFIED_SOURCE_CONFLICT = "UNVERIFIED_SOURCE_CONFLICT"
    DEPENDENCY_INCONSISTENCY = "DEPENDENCY_INCONSISTENCY"
    # Phase 2 legacy/general types retained for backward compatibility:
    VALUE_CONTRADICTION = "VALUE_CONTRADICTION"
    TEMPORAL_OVERLAP = "TEMPORAL_OVERLAP"
    PROVENANCE_CONFLICT = "PROVENANCE_CONFLICT"
    SEMANTIC_CONFLICT = "SEMANTIC_CONFLICT"
    POLICY_CONFLICT = "POLICY_CONFLICT"


class ConflictSeverity(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ConflictStatus(StrEnum):
    OPEN = "OPEN"
    UNDER_REVIEW = "UNDER_REVIEW"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class ResolutionAction(StrEnum):
    CREATE = "CREATE"
    MERGE = "MERGE"
    REPLACE = "REPLACE"
    MODIFY = "MODIFY"
    COEXIST = "COEXIST"
    REJECT = "REJECT"
    FLAG_FOR_REVIEW = "FLAG_FOR_REVIEW"
    APPROVE = "APPROVE"
    INVALIDATE = "INVALIDATE"
    MANUAL_OVERRIDE = "MANUAL_OVERRIDE"


class ResolutionActorType(StrEnum):
    SYSTEM = "SYSTEM"
    AI_PROPOSAL = "AI_PROPOSAL"
    VALIDATOR = "VALIDATOR"
    HUMAN = "HUMAN"
    API_AGENT = "API_AGENT"
    SEED = "SEED"


VALID_CONFLICT_TYPES_SQL = (
    "conflict_type IN ("
    "'NONE', 'DIRECT_CONTRADICTION', 'TEMPORAL_SUPERSESSION', 'CONTEXTUAL_DIFFERENCE', "
    "'DUPLICATE_INFORMATION', 'PARTIAL_MODIFICATION', 'AMBIGUOUS_INFORMATION', "
    "'UNVERIFIED_SOURCE_CONFLICT', 'DEPENDENCY_INCONSISTENCY', "
    "'VALUE_CONTRADICTION', 'TEMPORAL_OVERLAP', 'PROVENANCE_CONFLICT', "
    "'SEMANTIC_CONFLICT', 'POLICY_CONFLICT'"
    ")"
)

VALID_RESOLUTION_ACTIONS_SQL = (
    "action IN ('CREATE', 'MERGE', 'REPLACE', 'MODIFY', 'COEXIST', 'REJECT', "
    "'FLAG_FOR_REVIEW', 'APPROVE', 'INVALIDATE', 'MANUAL_OVERRIDE')"
)


class Conflict(Base):
    __tablename__ = "conflicts"
    __table_args__ = (
        CheckConstraint(VALID_CONFLICT_TYPES_SQL, name="conflict_type_valid"),
        CheckConstraint(
            "severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name="severity_valid",
        ),
        CheckConstraint(
            "status IN ('OPEN', 'UNDER_REVIEW', 'RESOLVED', 'DISMISSED')",
            name="status_valid",
        ),
        CheckConstraint(
            "similarity_score IS NULL OR (similarity_score >= 0.0 AND similarity_score <= 1.0)",
            name="similarity_range",
        ),
        Index("ix_conflicts_workspace_status_severity", "workspace_id", "status", "severity"),
        Index("ix_conflicts_workspace_detected_at", "workspace_id", "detected_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    existing_memory_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("memories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    existing_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("memory_versions.id", ondelete="SET NULL"), nullable=True
    )
    incoming_memory_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("memories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    incoming_source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    incoming_statement: Mapped[str] = mapped_column(Text, nullable=False)
    incoming_value: Mapped[Any] = mapped_column(JsonVariant, nullable=False)
    conflict_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ConflictSeverity.MEDIUM.value
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ConflictStatus.OPEN.value
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    similarity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    proposed_action: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resolved_action: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ResolutionEvent(Base):
    """Append-only audit log of every memory decision, rejection, flag, and resolution."""

    __tablename__ = "resolution_events"
    __table_args__ = (
        CheckConstraint(VALID_RESOLUTION_ACTIONS_SQL, name="action_valid"),
        CheckConstraint(
            "actor_type IN ('SYSTEM', 'AI_PROPOSAL', 'VALIDATOR', 'HUMAN', 'API_AGENT', 'SEED')",
            name="actor_type_valid",
        ),
        CheckConstraint(
            "confidence_before IS NULL OR (confidence_before >= 0.0 AND confidence_before <= 1.0)",
            name="confidence_before_range",
        ),
        CheckConstraint(
            "confidence_after IS NULL OR (confidence_after >= 0.0 AND confidence_after <= 1.0)",
            name="confidence_after_range",
        ),
        Index("ix_resolution_events_workspace_created", "workspace_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    memory_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("memories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    memory_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("memory_versions.id", ondelete="SET NULL"), nullable=True
    )
    conflict_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("conflicts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    proposed_action: Mapped[str | None] = mapped_column(String(32), nullable=True)
    validator_verdict: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detected_conflict_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    incoming_fact: Mapped[dict[str, Any]] = mapped_column(
        JsonVariant, nullable=False, default=dict
    )
    existing_memory_ids: Mapped[list[str]] = mapped_column(
        JsonVariant, nullable=False, default=list
    )
    affected_memory_ids: Mapped[list[str]] = mapped_column(
        JsonVariant, nullable=False, default=list
    )
    supporting_evidence: Mapped[list[dict[str, Any]]] = mapped_column(
        JsonVariant, nullable=False, default=list
    )
    conflicting_evidence: Mapped[list[dict[str, Any]]] = mapped_column(
        JsonVariant, nullable=False, default=list
    )
    applicable_rules: Mapped[list[str]] = mapped_column(
        JsonVariant, nullable=False, default=list
    )
    confidence_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JsonVariant, nullable=False, default=dict
    )
    input_payload: Mapped[dict[str, Any]] = mapped_column(
        JsonVariant, nullable=False, default=dict
    )
    decision_metadata: Mapped[dict[str, Any]] = mapped_column(
        JsonVariant, nullable=False, default=dict
    )
    confidence_before: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_after: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class IngestionRecord(Base):
    """Idempotency ledger for multi-fact memory ingestion requests per workspace."""

    __tablename__ = "ingestion_records"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "idempotency_key",
            name="uq_ingestion_records_workspace_idempotency_key",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    response_payload: Mapped[dict[str, Any]] = mapped_column(
        JsonVariant, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
