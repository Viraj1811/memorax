"""Provenance sources: evidence, origin metadata, timestamp, and reliability."""

from __future__ import annotations

import uuid
from datetime import datetime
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


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (
        CheckConstraint(
            "configured_reliability >= 0.0 AND configured_reliability <= 1.0",
            name="reliability_range",
        ),
        UniqueConstraint(
            "workspace_id",
            "source_type",
            "source_identifier",
            "content_hash",
            name="uq_sources_workspace_dedup",
        ),
        Index(
            "ix_sources_workspace_type_ts",
            "workspace_id",
            "source_type",
            "source_timestamp",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    original_evidence: Mapped[str] = mapped_column(Text, nullable=False)
    source_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    configured_reliability: Mapped[float] = mapped_column(Float, nullable=False, default=0.8)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JsonVariant, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
