"""Phase 2: persistent memory tables, bitemporal history, provenance, conflicts, and pgvector.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core.config import get_configured_embedding_dimension

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_VALID_STATUS_SQL = (
    "status IN ('ACTIVE', 'HISTORICAL', 'DISPUTED', 'REJECTED', 'PENDING_REVIEW', 'INVALIDATED')"
)
_VALID_REL_SQL = (
    "relationship_type IN ("
    "'DEPENDS_ON', 'SUPPORTS', 'DERIVED_FROM', 'SUPERSEDES', "
    "'CONTRADICTS', 'RELATES_TO', 'REQUIRES', 'INVALIDATES'"
    ")"
)


def _is_postgresql() -> bool:
    return op.get_context().dialect.name == "postgresql"


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    if _is_postgresql():
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    embedding_dim = get_configured_embedding_dimension()
    json_type = _json_type()

    with op.batch_alter_table("workspaces") as batch_op:
        batch_op.add_column(sa.Column("owner_id", sa.String(length=120), nullable=True))
        batch_op.add_column(
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            )
        )

    op.create_table(
        "sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("source_identifier", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("original_evidence", sa.Text(), nullable=False),
        sa.Column("source_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("configured_reliability", sa.Float(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("metadata_json", json_type, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "configured_reliability >= 0.0 AND configured_reliability <= 1.0",
            name=op.f("ck_sources_reliability_range"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_sources_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sources")),
        sa.UniqueConstraint(
            "workspace_id",
            "source_type",
            "source_identifier",
            "content_hash",
            name="uq_sources_workspace_dedup",
        ),
    )
    op.create_index(op.f("ix_sources_workspace_id"), "sources", ["workspace_id"], unique=False)
    op.create_index(
        "ix_sources_workspace_type_ts",
        "sources",
        ["workspace_id", "source_type", "source_timestamp"],
        unique=False,
    )

    op.create_table(
        "memories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("predicate", sa.String(length=255), nullable=False),
        sa.Column("structured_value", json_type, nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("scope", sa.String(length=120), nullable=False),
        sa.Column("context", json_type, nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("latest_source_id", sa.Uuid(), nullable=True),
        sa.Column("current_version_number", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("payload_hash", sa.String(length=64), nullable=True),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("embedding", Vector(embedding_dim), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "confidence >= 0.0 AND confidence <= 1.0",
            name=op.f("ck_memories_confidence_range"),
        ),
        sa.CheckConstraint(_VALID_STATUS_SQL, name=op.f("ck_memories_status_valid")),
        sa.CheckConstraint(
            "current_version_number >= 1", name=op.f("ck_memories_current_version_positive")
        ),
        sa.CheckConstraint("row_version >= 1", name=op.f("ck_memories_row_version_positive")),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from",
            name=op.f("ck_memories_valid_interval_ordered"),
        ),
        sa.ForeignKeyConstraint(
            ["latest_source_id"],
            ["sources.id"],
            name=op.f("fk_memories_latest_source_id_sources"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_memories_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memories")),
        sa.UniqueConstraint(
            "workspace_id",
            "idempotency_key",
            name="uq_memories_workspace_idempotency_key",
        ),
    )
    op.create_index(
        op.f("ix_memories_latest_source_id"), "memories", ["latest_source_id"], unique=False
    )
    op.create_index(op.f("ix_memories_workspace_id"), "memories", ["workspace_id"], unique=False)
    op.create_index("ix_memories_workspace_scope", "memories", ["workspace_id", "scope"])
    op.create_index("ix_memories_workspace_status", "memories", ["workspace_id", "status"])
    op.create_index(
        "ix_memories_workspace_subject_predicate",
        "memories",
        ["workspace_id", "subject", "predicate"],
    )
    op.create_index(
        "ix_memories_workspace_updated_at", "memories", ["workspace_id", "updated_at"]
    )

    op.create_table(
        "memory_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("memory_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("predicate", sa.String(length=255), nullable=False),
        sa.Column("structured_value", json_type, nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("scope", sa.String(length=120), nullable=False),
        sa.Column("context", json_type, nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("change_reason", sa.String(length=255), nullable=True),
        sa.Column("embedding", Vector(embedding_dim), nullable=True),
        sa.CheckConstraint(
            "confidence >= 0.0 AND confidence <= 1.0",
            name=op.f("ck_memory_versions_confidence_range"),
        ),
        sa.CheckConstraint(_VALID_STATUS_SQL, name=op.f("ck_memory_versions_status_valid")),
        sa.CheckConstraint(
            "version_number >= 1", name=op.f("ck_memory_versions_version_number_positive")
        ),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from",
            name=op.f("ck_memory_versions_valid_interval_ordered"),
        ),
        sa.CheckConstraint(
            "superseded_at IS NULL OR superseded_at >= recorded_at",
            name=op.f("ck_memory_versions_tx_interval_ordered"),
        ),
        sa.ForeignKeyConstraint(
            ["memory_id"],
            ["memories.id"],
            name=op.f("fk_memory_versions_memory_id_memories"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_memory_versions_source_id_sources"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_memory_versions_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memory_versions")),
        sa.UniqueConstraint(
            "memory_id", "version_number", name="uq_memory_versions_memory_version"
        ),
    )
    op.create_index(
        op.f("ix_memory_versions_memory_id"), "memory_versions", ["memory_id"], unique=False
    )
    op.create_index(
        op.f("ix_memory_versions_source_id"), "memory_versions", ["source_id"], unique=False
    )
    op.create_index(
        op.f("ix_memory_versions_workspace_id"), "memory_versions", ["workspace_id"], unique=False
    )
    op.create_index(
        "ix_memory_versions_workspace_memory_ver",
        "memory_versions",
        ["workspace_id", "memory_id", "version_number"],
    )
    op.create_index(
        "ix_memory_versions_workspace_tx_time",
        "memory_versions",
        ["workspace_id", "recorded_at", "superseded_at"],
    )
    op.create_index(
        "ix_memory_versions_workspace_valid_time",
        "memory_versions",
        ["workspace_id", "valid_from", "valid_to"],
    )

    op.create_table(
        "memory_relationships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("source_memory_id", sa.Uuid(), nullable=False),
        sa.Column("target_memory_id", sa.Uuid(), nullable=False),
        sa.Column("relationship_type", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("metadata_json", json_type, nullable=False),
        sa.Column("created_by_source_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source_memory_id != target_memory_id",
            name=op.f("ck_memory_relationships_no_self_loop"),
        ),
        sa.CheckConstraint(
            "confidence >= 0.0 AND confidence <= 1.0",
            name=op.f("ck_memory_relationships_confidence_range"),
        ),
        sa.CheckConstraint(_VALID_REL_SQL, name=op.f("ck_memory_relationships_type_valid")),
        sa.ForeignKeyConstraint(
            ["created_by_source_id"],
            ["sources.id"],
            name=op.f("fk_memory_relationships_created_by_source_id_sources"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_memory_id"],
            ["memories.id"],
            name=op.f("fk_memory_relationships_source_memory_id_memories"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["target_memory_id"],
            ["memories.id"],
            name=op.f("fk_memory_relationships_target_memory_id_memories"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_memory_relationships_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memory_relationships")),
        sa.UniqueConstraint(
            "workspace_id",
            "source_memory_id",
            "target_memory_id",
            "relationship_type",
            name="uq_memory_relationships_edge",
        ),
    )
    op.create_index(
        op.f("ix_memory_relationships_source_memory_id"),
        "memory_relationships",
        ["source_memory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_memory_relationships_target_memory_id"),
        "memory_relationships",
        ["target_memory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_memory_relationships_workspace_id"),
        "memory_relationships",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        "ix_memory_relationships_workspace_source",
        "memory_relationships",
        ["workspace_id", "source_memory_id"],
    )
    op.create_index(
        "ix_memory_relationships_workspace_target",
        "memory_relationships",
        ["workspace_id", "target_memory_id"],
    )

    op.create_table(
        "conflicts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("existing_memory_id", sa.Uuid(), nullable=False),
        sa.Column("existing_version_id", sa.Uuid(), nullable=True),
        sa.Column("incoming_memory_id", sa.Uuid(), nullable=True),
        sa.Column("incoming_source_id", sa.Uuid(), nullable=True),
        sa.Column("incoming_statement", sa.Text(), nullable=False),
        sa.Column("incoming_value", json_type, nullable=False),
        sa.Column("conflict_type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("similarity_score", sa.Float(), nullable=True),
        sa.Column("proposed_action", sa.String(length=32), nullable=True),
        sa.Column("resolved_action", sa.String(length=32), nullable=True),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "conflict_type IN ('VALUE_CONTRADICTION', 'TEMPORAL_OVERLAP', "
            "'PROVENANCE_CONFLICT', 'SEMANTIC_CONFLICT', 'POLICY_CONFLICT')",
            name=op.f("ck_conflicts_conflict_type_valid"),
        ),
        sa.CheckConstraint(
            "severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name=op.f("ck_conflicts_severity_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('OPEN', 'UNDER_REVIEW', 'RESOLVED', 'DISMISSED')",
            name=op.f("ck_conflicts_status_valid"),
        ),
        sa.CheckConstraint(
            "similarity_score IS NULL OR (similarity_score >= 0.0 AND similarity_score <= 1.0)",
            name=op.f("ck_conflicts_similarity_range"),
        ),
        sa.ForeignKeyConstraint(
            ["existing_memory_id"],
            ["memories.id"],
            name=op.f("fk_conflicts_existing_memory_id_memories"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["existing_version_id"],
            ["memory_versions.id"],
            name=op.f("fk_conflicts_existing_version_id_memory_versions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["incoming_memory_id"],
            ["memories.id"],
            name=op.f("fk_conflicts_incoming_memory_id_memories"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["incoming_source_id"],
            ["sources.id"],
            name=op.f("fk_conflicts_incoming_source_id_sources"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conflicts_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conflicts")),
    )
    op.create_index(
        op.f("ix_conflicts_existing_memory_id"), "conflicts", ["existing_memory_id"], unique=False
    )
    op.create_index(
        op.f("ix_conflicts_incoming_memory_id"), "conflicts", ["incoming_memory_id"], unique=False
    )
    op.create_index(op.f("ix_conflicts_workspace_id"), "conflicts", ["workspace_id"], unique=False)
    op.create_index(
        "ix_conflicts_workspace_detected_at", "conflicts", ["workspace_id", "detected_at"]
    )
    op.create_index(
        "ix_conflicts_workspace_status_severity",
        "conflicts",
        ["workspace_id", "status", "severity"],
    )

    op.create_table(
        "resolution_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("memory_id", sa.Uuid(), nullable=True),
        sa.Column("memory_version_id", sa.Uuid(), nullable=True),
        sa.Column("conflict_id", sa.Uuid(), nullable=True),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("actor_type", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.String(length=120), nullable=True),
        sa.Column("proposed_action", sa.String(length=32), nullable=True),
        sa.Column("validator_verdict", sa.String(length=64), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("input_payload", json_type, nullable=False),
        sa.Column("decision_metadata", json_type, nullable=False),
        sa.Column("confidence_before", sa.Float(), nullable=True),
        sa.Column("confidence_after", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('CREATE', 'REPLACE', 'MODIFY', 'COEXIST', 'REJECT', "
            "'FLAG_FOR_REVIEW', 'APPROVE', 'INVALIDATE', 'MANUAL_OVERRIDE')",
            name=op.f("ck_resolution_events_action_valid"),
        ),
        sa.CheckConstraint(
            "actor_type IN ('SYSTEM', 'AI_PROPOSAL', 'VALIDATOR', 'HUMAN', 'API_AGENT', 'SEED')",
            name=op.f("ck_resolution_events_actor_type_valid"),
        ),
        sa.CheckConstraint(
            "confidence_before IS NULL OR (confidence_before >= 0.0 AND confidence_before <= 1.0)",
            name=op.f("ck_resolution_events_confidence_before_range"),
        ),
        sa.CheckConstraint(
            "confidence_after IS NULL OR (confidence_after >= 0.0 AND confidence_after <= 1.0)",
            name=op.f("ck_resolution_events_confidence_after_range"),
        ),
        sa.ForeignKeyConstraint(
            ["conflict_id"],
            ["conflicts.id"],
            name=op.f("fk_resolution_events_conflict_id_conflicts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["memory_id"],
            ["memories.id"],
            name=op.f("fk_resolution_events_memory_id_memories"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["memory_version_id"],
            ["memory_versions.id"],
            name=op.f("fk_resolution_events_memory_version_id_memory_versions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_resolution_events_source_id_sources"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_resolution_events_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resolution_events")),
    )
    op.create_index(
        op.f("ix_resolution_events_conflict_id"),
        "resolution_events",
        ["conflict_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_resolution_events_memory_id"), "resolution_events", ["memory_id"], unique=False
    )
    op.create_index(
        op.f("ix_resolution_events_workspace_id"),
        "resolution_events",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        "ix_resolution_events_workspace_created",
        "resolution_events",
        ["workspace_id", "created_at"],
    )

    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("external_session_id", sa.String(length=120), nullable=True),
        sa.Column("model_name", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("metadata_json", json_type, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'ARCHIVED')", name=op.f("ck_conversations_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conversations_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
    )
    op.create_index(
        op.f("ix_conversations_workspace_id"), "conversations", ["workspace_id"], unique=False
    )
    op.create_index(
        "ix_conversations_workspace_updated", "conversations", ["workspace_id", "updated_at"]
    )

    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("retrieved_memory_ids", json_type, nullable=False),
        sa.Column("decision_summary", json_type, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "sequence_number >= 1", name=op.f("ck_messages_sequence_positive")
        ),
        sa.CheckConstraint(
            "role IN ('USER', 'ASSISTANT', 'SYSTEM', 'TOOL')",
            name=op.f("ck_messages_role_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_messages_conversation_id_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_messages_source_id_sources"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_messages_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
        sa.UniqueConstraint(
            "conversation_id", "sequence_number", name="uq_messages_conversation_sequence"
        ),
    )
    op.create_index(
        op.f("ix_messages_conversation_id"), "messages", ["conversation_id"], unique=False
    )
    op.create_index(op.f("ix_messages_workspace_id"), "messages", ["workspace_id"], unique=False)
    op.create_index(
        "ix_messages_workspace_conversation",
        "messages",
        ["workspace_id", "conversation_id"],
    )

    op.create_table(
        "inference_metrics",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("message_id", sa.Uuid(), nullable=True),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model_name", sa.String(length=120), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("metadata_json", json_type, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "latency_ms >= 0.0", name=op.f("ck_inference_metrics_latency_non_negative")
        ),
        sa.CheckConstraint(
            "prompt_tokens >= 0", name=op.f("ck_inference_metrics_prompt_tokens_non_negative")
        ),
        sa.CheckConstraint(
            "completion_tokens >= 0",
            name=op.f("ck_inference_metrics_completion_tokens_non_negative"),
        ),
        sa.CheckConstraint(
            "total_tokens >= 0", name=op.f("ck_inference_metrics_total_tokens_non_negative")
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_inference_metrics_conversation_id_conversations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name=op.f("fk_inference_metrics_message_id_messages"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_inference_metrics_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inference_metrics")),
    )
    op.create_index(
        op.f("ix_inference_metrics_workspace_id"),
        "inference_metrics",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        "ix_inference_metrics_workspace_created",
        "inference_metrics",
        ["workspace_id", "created_at"],
    )
    op.create_index(
        "ix_inference_metrics_workspace_operation",
        "inference_metrics",
        ["workspace_id", "operation"],
    )

    op.create_table(
        "benchmark_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("run_name", sa.String(length=120), nullable=False),
        sa.Column("system_variant", sa.String(length=64), nullable=False),
        sa.Column("dataset_name", sa.String(length=120), nullable=False),
        sa.Column("dataset_size", sa.Integer(), nullable=False),
        sa.Column("conflict_precision", sa.Float(), nullable=True),
        sa.Column("conflict_recall", sa.Float(), nullable=True),
        sa.Column("stale_memory_rate", sa.Float(), nullable=True),
        sa.Column("answer_accuracy", sa.Float(), nullable=True),
        sa.Column("avg_latency_ms", sa.Float(), nullable=True),
        sa.Column("metrics_json", json_type, nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "dataset_size >= 0", name=op.f("ck_benchmark_results_dataset_size_non_negative")
        ),
        sa.CheckConstraint(
            "conflict_precision IS NULL OR "
            "(conflict_precision >= 0.0 AND conflict_precision <= 1.0)",
            name=op.f("ck_benchmark_results_conflict_precision_range"),
        ),
        sa.CheckConstraint(
            "conflict_recall IS NULL OR (conflict_recall >= 0.0 AND conflict_recall <= 1.0)",
            name=op.f("ck_benchmark_results_conflict_recall_range"),
        ),
        sa.CheckConstraint(
            "stale_memory_rate IS NULL OR "
            "(stale_memory_rate >= 0.0 AND stale_memory_rate <= 1.0)",
            name=op.f("ck_benchmark_results_stale_rate_range"),
        ),
        sa.CheckConstraint(
            "answer_accuracy IS NULL OR (answer_accuracy >= 0.0 AND answer_accuracy <= 1.0)",
            name=op.f("ck_benchmark_results_answer_accuracy_range"),
        ),
        sa.CheckConstraint(
            "avg_latency_ms IS NULL OR avg_latency_ms >= 0.0",
            name=op.f("ck_benchmark_results_avg_latency_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_benchmark_results_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_benchmark_results")),
    )
    op.create_index(
        op.f("ix_benchmark_results_workspace_id"),
        "benchmark_results",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        "ix_benchmark_results_workspace_variant",
        "benchmark_results",
        ["workspace_id", "system_variant"],
    )

    if _is_postgresql():
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_memories_embedding_hnsw "
            "ON memories USING hnsw (embedding vector_cosine_ops)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_memory_versions_embedding_hnsw "
            "ON memory_versions USING hnsw (embedding vector_cosine_ops)"
        )


def downgrade() -> None:
    if _is_postgresql():
        op.execute("DROP INDEX IF EXISTS ix_memory_versions_embedding_hnsw")
        op.execute("DROP INDEX IF EXISTS ix_memories_embedding_hnsw")

    op.drop_index("ix_benchmark_results_workspace_variant", table_name="benchmark_results")
    op.drop_index(op.f("ix_benchmark_results_workspace_id"), table_name="benchmark_results")
    op.drop_table("benchmark_results")

    op.drop_index("ix_inference_metrics_workspace_operation", table_name="inference_metrics")
    op.drop_index("ix_inference_metrics_workspace_created", table_name="inference_metrics")
    op.drop_index(op.f("ix_inference_metrics_workspace_id"), table_name="inference_metrics")
    op.drop_table("inference_metrics")

    op.drop_index("ix_messages_workspace_conversation", table_name="messages")
    op.drop_index(op.f("ix_messages_workspace_id"), table_name="messages")
    op.drop_index(op.f("ix_messages_conversation_id"), table_name="messages")
    op.drop_table("messages")

    op.drop_index("ix_conversations_workspace_updated", table_name="conversations")
    op.drop_index(op.f("ix_conversations_workspace_id"), table_name="conversations")
    op.drop_table("conversations")

    op.drop_index("ix_resolution_events_workspace_created", table_name="resolution_events")
    op.drop_index(op.f("ix_resolution_events_workspace_id"), table_name="resolution_events")
    op.drop_index(op.f("ix_resolution_events_memory_id"), table_name="resolution_events")
    op.drop_index(op.f("ix_resolution_events_conflict_id"), table_name="resolution_events")
    op.drop_table("resolution_events")

    op.drop_index("ix_conflicts_workspace_status_severity", table_name="conflicts")
    op.drop_index("ix_conflicts_workspace_detected_at", table_name="conflicts")
    op.drop_index(op.f("ix_conflicts_workspace_id"), table_name="conflicts")
    op.drop_index(op.f("ix_conflicts_incoming_memory_id"), table_name="conflicts")
    op.drop_index(op.f("ix_conflicts_existing_memory_id"), table_name="conflicts")
    op.drop_table("conflicts")

    op.drop_index("ix_memory_relationships_workspace_target", table_name="memory_relationships")
    op.drop_index("ix_memory_relationships_workspace_source", table_name="memory_relationships")
    op.drop_index(op.f("ix_memory_relationships_workspace_id"), table_name="memory_relationships")
    op.drop_index(
        op.f("ix_memory_relationships_target_memory_id"), table_name="memory_relationships"
    )
    op.drop_index(
        op.f("ix_memory_relationships_source_memory_id"), table_name="memory_relationships"
    )
    op.drop_table("memory_relationships")

    op.drop_index("ix_memory_versions_workspace_valid_time", table_name="memory_versions")
    op.drop_index("ix_memory_versions_workspace_tx_time", table_name="memory_versions")
    op.drop_index("ix_memory_versions_workspace_memory_ver", table_name="memory_versions")
    op.drop_index(op.f("ix_memory_versions_workspace_id"), table_name="memory_versions")
    op.drop_index(op.f("ix_memory_versions_source_id"), table_name="memory_versions")
    op.drop_index(op.f("ix_memory_versions_memory_id"), table_name="memory_versions")
    op.drop_table("memory_versions")

    op.drop_index("ix_memories_workspace_updated_at", table_name="memories")
    op.drop_index("ix_memories_workspace_subject_predicate", table_name="memories")
    op.drop_index("ix_memories_workspace_status", table_name="memories")
    op.drop_index("ix_memories_workspace_scope", table_name="memories")
    op.drop_index(op.f("ix_memories_workspace_id"), table_name="memories")
    op.drop_index(op.f("ix_memories_latest_source_id"), table_name="memories")
    op.drop_table("memories")

    op.drop_index("ix_sources_workspace_type_ts", table_name="sources")
    op.drop_index(op.f("ix_sources_workspace_id"), table_name="sources")
    op.drop_table("sources")

    with op.batch_alter_table("workspaces") as batch_op:
        batch_op.drop_column("updated_at")
        batch_op.drop_column("owner_id")
