"""Phase 4: conflict resolution engine audit fields, MERGE action, and ingestion idempotency.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.base import NAMING_CONVENTION

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_CONFLICT_TYPES_SQL = (
    "conflict_type IN ('VALUE_CONTRADICTION', 'TEMPORAL_OVERLAP', "
    "'PROVENANCE_CONFLICT', 'SEMANTIC_CONFLICT', 'POLICY_CONFLICT')"
)
_NEW_CONFLICT_TYPES_SQL = (
    "conflict_type IN ("
    "'NONE', 'DIRECT_CONTRADICTION', 'TEMPORAL_SUPERSESSION', 'CONTEXTUAL_DIFFERENCE', "
    "'DUPLICATE_INFORMATION', 'PARTIAL_MODIFICATION', 'AMBIGUOUS_INFORMATION', "
    "'UNVERIFIED_SOURCE_CONFLICT', 'DEPENDENCY_INCONSISTENCY', "
    "'VALUE_CONTRADICTION', 'TEMPORAL_OVERLAP', 'PROVENANCE_CONFLICT', "
    "'SEMANTIC_CONFLICT', 'POLICY_CONFLICT'"
    ")"
)

_OLD_ACTIONS_SQL = (
    "action IN ('CREATE', 'REPLACE', 'MODIFY', 'COEXIST', 'REJECT', "
    "'FLAG_FOR_REVIEW', 'APPROVE', 'INVALIDATE', 'MANUAL_OVERRIDE')"
)
_NEW_ACTIONS_SQL = (
    "action IN ('CREATE', 'MERGE', 'REPLACE', 'MODIFY', 'COEXIST', 'REJECT', "
    "'FLAG_FOR_REVIEW', 'APPROVE', 'INVALIDATE', 'MANUAL_OVERRIDE')"
)


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    json_type = _json_type()

    with op.batch_alter_table("conflicts", naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_constraint("conflict_type_valid", type_="check")
        batch_op.create_check_constraint("conflict_type_valid", _NEW_CONFLICT_TYPES_SQL)

    with op.batch_alter_table(
        "resolution_events", naming_convention=NAMING_CONVENTION
    ) as batch_op:
        batch_op.drop_constraint("action_valid", type_="check")
        batch_op.create_check_constraint("action_valid", _NEW_ACTIONS_SQL)
        batch_op.add_column(
            sa.Column("detected_conflict_type", sa.String(length=64), nullable=True)
        )
        batch_op.add_column(
            sa.Column("incoming_fact", json_type, nullable=False, server_default=sa.text("'{}'"))
        )
        batch_op.add_column(
            sa.Column(
                "existing_memory_ids", json_type, nullable=False, server_default=sa.text("'[]'")
            )
        )
        batch_op.add_column(
            sa.Column(
                "affected_memory_ids", json_type, nullable=False, server_default=sa.text("'[]'")
            )
        )
        batch_op.add_column(
            sa.Column(
                "supporting_evidence", json_type, nullable=False, server_default=sa.text("'[]'")
            )
        )
        batch_op.add_column(
            sa.Column(
                "conflicting_evidence", json_type, nullable=False, server_default=sa.text("'[]'")
            )
        )
        batch_op.add_column(
            sa.Column(
                "applicable_rules", json_type, nullable=False, server_default=sa.text("'[]'")
            )
        )
        batch_op.add_column(
            sa.Column(
                "confidence_breakdown", json_type, nullable=False, server_default=sa.text("'{}'")
            )
        )

    op.create_table(
        "ingestion_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("response_payload", json_type, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_ingestion_records_source_id_sources"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_ingestion_records_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingestion_records")),
        sa.UniqueConstraint(
            "workspace_id",
            "idempotency_key",
            name="uq_ingestion_records_workspace_idempotency_key",
        ),
    )
    op.create_index(
        op.f("ix_ingestion_records_workspace_id"),
        "ingestion_records",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_ingestion_records_workspace_id"), table_name="ingestion_records")
    op.drop_table("ingestion_records")

    with op.batch_alter_table(
        "resolution_events", naming_convention=NAMING_CONVENTION
    ) as batch_op:
        batch_op.drop_column("confidence_breakdown")
        batch_op.drop_column("applicable_rules")
        batch_op.drop_column("conflicting_evidence")
        batch_op.drop_column("supporting_evidence")
        batch_op.drop_column("affected_memory_ids")
        batch_op.drop_column("existing_memory_ids")
        batch_op.drop_column("incoming_fact")
        batch_op.drop_column("detected_conflict_type")
        batch_op.drop_constraint("action_valid", type_="check")
        batch_op.create_check_constraint("action_valid", _OLD_ACTIONS_SQL)

    with op.batch_alter_table("conflicts", naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_constraint("conflict_type_valid", type_="check")
        batch_op.create_check_constraint("conflict_type_valid", _OLD_CONFLICT_TYPES_SQL)
