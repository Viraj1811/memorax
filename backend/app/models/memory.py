"""Memories (stable identity) and append-only bitemporal memory versions."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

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
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow
from app.db.types import JsonVariant, embedding_column_type

if TYPE_CHECKING:
    from app.models.source import Source


class MemoryStatus(StrEnum):
    ACTIVE = "ACTIVE"
    HISTORICAL = "HISTORICAL"
    DISPUTED = "DISPUTED"
    REJECTED = "REJECTED"
    PENDING_REVIEW = "PENDING_REVIEW"
    INVALIDATED = "INVALIDATED"


_VALID_STATUS_SQL = (
    "status IN ('ACTIVE', 'HISTORICAL', 'DISPUTED', 'REJECTED', 'PENDING_REVIEW', 'INVALIDATED')"
)


class Memory(Base):
    """Stable identity of a fact/memory within a workspace."""

    __tablename__ = "memories"
    __table_args__ = (
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="confidence_range"),
        CheckConstraint(_VALID_STATUS_SQL, name="status_valid"),
        CheckConstraint("current_version_number >= 1", name="current_version_positive"),
        CheckConstraint("row_version >= 1", name="row_version_positive"),
        CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from",
            name="valid_interval_ordered",
        ),
        UniqueConstraint(
            "workspace_id",
            "idempotency_key",
            name="uq_memories_workspace_idempotency_key",
        ),
        Index("ix_memories_workspace_status", "workspace_id", "status"),
        Index("ix_memories_workspace_subject_predicate", "workspace_id", "subject", "predicate"),
        Index("ix_memories_workspace_scope", "workspace_id", "scope"),
        Index("ix_memories_workspace_updated_at", "workspace_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    predicate: Mapped[str] = mapped_column(String(255), nullable=False)
    structured_value: Mapped[Any] = mapped_column(JsonVariant, nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str] = mapped_column(String(120), nullable=False, default="global")
    context: Mapped[dict[str, Any]] = mapped_column(JsonVariant, nullable=False, default=dict)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=MemoryStatus.ACTIVE.value
    )
    latest_source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    current_version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    needs_revalidation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    revalidation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    revalidation_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    embedding: Mapped[list[float] | None] = mapped_column(embedding_column_type(), nullable=True)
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

    latest_source: Mapped[Source | None] = relationship(foreign_keys=[latest_source_id])
    versions: Mapped[list[MemoryVersion]] = relationship(
        back_populates="memory",
        order_by="MemoryVersion.version_number.asc()",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class MemoryVersion(Base):
    """Append-only bitemporal history of a memory (valid-time + transaction-time)."""

    __tablename__ = "memory_versions"
    __table_args__ = (
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="confidence_range"),
        CheckConstraint(_VALID_STATUS_SQL, name="status_valid"),
        CheckConstraint("version_number >= 1", name="version_number_positive"),
        CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from",
            name="valid_interval_ordered",
        ),
        CheckConstraint(
            "superseded_at IS NULL OR superseded_at >= recorded_at",
            name="tx_interval_ordered",
        ),
        UniqueConstraint(
            "memory_id",
            "version_number",
            name="uq_memory_versions_memory_version",
        ),
        Index(
            "ix_memory_versions_workspace_memory_ver",
            "workspace_id",
            "memory_id",
            "version_number",
        ),
        Index(
            "ix_memory_versions_workspace_valid_time",
            "workspace_id",
            "valid_from",
            "valid_to",
        ),
        Index(
            "ix_memory_versions_workspace_tx_time",
            "workspace_id",
            "recorded_at",
            "superseded_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    memory_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("memories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    predicate: Mapped[str] = mapped_column(String(255), nullable=False)
    structured_value: Mapped[Any] = mapped_column(JsonVariant, nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str] = mapped_column(String(120), nullable=False, default="global")
    context: Mapped[dict[str, Any]] = mapped_column(JsonVariant, nullable=False, default=dict)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sources.id", ondelete="SET NULL"), nullable=True, index=True
    )
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    original_valid_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    change_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(embedding_column_type(), nullable=True)

    memory: Mapped[Memory] = relationship(back_populates="versions")
    source: Mapped[Source | None] = relationship(foreign_keys=[source_id])
