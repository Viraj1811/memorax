"""Graph edges, dependency provenance, and auditable impact events."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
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
    UniqueConstraint,
    Uuid,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow
from app.db.types import JsonVariant


class RelationshipType(StrEnum):
    DEPENDS_ON = "DEPENDS_ON"
    SUPPORTS = "SUPPORTS"
    CONTRADICTS = "CONTRADICTS"
    SUPERSEDES = "SUPERSEDES"
    DERIVED_FROM = "DERIVED_FROM"
    RELATED_TO = "RELATED_TO"
    BELONGS_TO_CONTEXT = "BELONGS_TO_CONTEXT"
    # Phase 2/4 existing types kept for backward compatibility:
    RELATES_TO = "RELATES_TO"
    REQUIRES = "REQUIRES"
    INVALIDATES = "INVALIDATES"


class RelationshipProvenance(StrEnum):
    VERIFIED = "VERIFIED"
    AI_SUGGESTED = "AI_SUGGESTED"


class ImpactPriority(StrEnum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class ImpactStatus(StrEnum):
    OPEN = "OPEN"
    REVIEWED = "REVIEWED"
    DISMISSED = "DISMISSED"


_VALID_REL_SQL = (
    "relationship_type IN ("
    "'DEPENDS_ON', 'SUPPORTS', 'CONTRADICTS', 'SUPERSEDES', "
    "'DERIVED_FROM', 'RELATED_TO', 'BELONGS_TO_CONTEXT', "
    "'RELATES_TO', 'REQUIRES', 'INVALIDATES'"
    ")"
)


class MemoryRelationship(Base):
    __tablename__ = "memory_relationships"
    __table_args__ = (
        CheckConstraint("source_memory_id != target_memory_id", name="no_self_loop"),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="confidence_range"),
        CheckConstraint(_VALID_REL_SQL, name="type_valid"),
        CheckConstraint(
            "provenance_kind IN ('VERIFIED', 'AI_SUGGESTED')",
            name="provenance_kind_valid",
        ),
        UniqueConstraint(
            "workspace_id",
            "source_memory_id",
            "target_memory_id",
            "relationship_type",
            name="uq_memory_relationships_edge",
        ),
        Index(
            "ix_memory_relationships_workspace_source",
            "workspace_id",
            "source_memory_id",
        ),
        Index(
            "ix_memory_relationships_workspace_target",
            "workspace_id",
            "target_memory_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_memory_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("memories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_memory_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("memories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    relationship_type: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    provenance_kind: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=RelationshipProvenance.VERIFIED.value,
        server_default=RelationshipProvenance.VERIFIED.value,
    )
    evidence_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JsonVariant, nullable=False, default=dict
    )
    created_by_source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )


class ImpactEvent(Base):
    """Auditable record created when a memory change impacts dependent memories."""

    __tablename__ = "impact_events"
    __table_args__ = (
        CheckConstraint("impact_depth >= 1", name="depth_positive"),
        CheckConstraint(
            "priority IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')",
            name="priority_valid",
        ),
        CheckConstraint(
            "status IN ('OPEN', 'REVIEWED', 'DISMISSED')",
            name="status_valid",
        ),
        Index("ix_impact_events_workspace_trigger", "workspace_id", "trigger_memory_id"),
        Index("ix_impact_events_workspace_affected", "workspace_id", "affected_memory_id"),
        Index(
            "ix_impact_events_workspace_priority_status",
            "workspace_id",
            "priority",
            "status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    trigger_memory_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("memories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    trigger_version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    trigger_action: Mapped[str] = mapped_column(String(32), nullable=False)
    affected_memory_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("memories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    impact_depth: Mapped[int] = mapped_column(Integer, nullable=False)
    is_direct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False)
    relationship_path: Mapped[list[dict[str, Any]]] = mapped_column(
        JsonVariant, nullable=False, default=list
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    marked_for_revalidation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ImpactStatus.OPEN.value,
        server_default=ImpactStatus.OPEN.value,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
