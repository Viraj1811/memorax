"""Phase 6: graph provenance, revalidation flags, and impact_events table.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.base import NAMING_CONVENTION

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_REL_SQL = (
    "relationship_type IN ("
    "'DEPENDS_ON', 'SUPPORTS', 'DERIVED_FROM', 'SUPERSEDES', "
    "'CONTRADICTS', 'RELATES_TO', 'REQUIRES', 'INVALIDATES'"
    ")"
)
_NEW_REL_SQL = (
    "relationship_type IN ("
    "'DEPENDS_ON', 'SUPPORTS', 'CONTRADICTS', 'SUPERSEDES', "
    "'DERIVED_FROM', 'RELATED_TO', 'BELONGS_TO_CONTEXT', "
    "'RELATES_TO', 'REQUIRES', 'INVALIDATES'"
    ")"
)


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    json_type = _json_type()

    with op.batch_alter_table("memories", naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(
            sa.Column(
                "needs_revalidation",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(sa.Column("revalidation_reason", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("revalidation_requested_at", sa.DateTime(timezone=True), nullable=True)
        )

    with op.batch_alter_table(
        "memory_relationships", naming_convention=NAMING_CONVENTION
    ) as batch_op:
        batch_op.drop_constraint("type_valid", type_="check")
        batch_op.create_check_constraint("type_valid", _NEW_REL_SQL)
        batch_op.add_column(
            sa.Column(
                "provenance_kind",
                sa.String(length=32),
                nullable=False,
                server_default="VERIFIED",
            )
        )
        batch_op.add_column(sa.Column("evidence_quote", sa.Text(), nullable=True))
        batch_op.create_check_constraint(
            "provenance_kind_valid",
            "provenance_kind IN ('VERIFIED', 'AI_SUGGESTED')",
        )

    op.create_table(
        "impact_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("trigger_memory_id", sa.Uuid(), nullable=False),
        sa.Column("trigger_version_number", sa.Integer(), nullable=False),
        sa.Column("trigger_action", sa.String(length=32), nullable=False),
        sa.Column("affected_memory_id", sa.Uuid(), nullable=False),
        sa.Column("impact_depth", sa.Integer(), nullable=False),
        sa.Column("is_direct", sa.Boolean(), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False),
        sa.Column("relationship_path", json_type, nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column(
            "marked_for_revalidation",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default="OPEN",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("impact_depth >= 1", name=op.f("ck_impact_events_depth_positive")),
        sa.CheckConstraint(
            "priority IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')",
            name=op.f("ck_impact_events_priority_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('OPEN', 'REVIEWED', 'DISMISSED')",
            name=op.f("ck_impact_events_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["affected_memory_id"],
            ["memories.id"],
            name=op.f("fk_impact_events_affected_memory_id_memories"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["trigger_memory_id"],
            ["memories.id"],
            name=op.f("fk_impact_events_trigger_memory_id_memories"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_impact_events_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_impact_events")),
    )
    op.create_index(
        op.f("ix_impact_events_affected_memory_id"),
        "impact_events",
        ["affected_memory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_impact_events_trigger_memory_id"),
        "impact_events",
        ["trigger_memory_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_impact_events_workspace_id"),
        "impact_events",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        "ix_impact_events_workspace_affected",
        "impact_events",
        ["workspace_id", "affected_memory_id"],
    )
    op.create_index(
        "ix_impact_events_workspace_priority_status",
        "impact_events",
        ["workspace_id", "priority", "status"],
    )
    op.create_index(
        "ix_impact_events_workspace_trigger",
        "impact_events",
        ["workspace_id", "trigger_memory_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_impact_events_workspace_trigger", table_name="impact_events")
    op.drop_index("ix_impact_events_workspace_priority_status", table_name="impact_events")
    op.drop_index("ix_impact_events_workspace_affected", table_name="impact_events")
    op.drop_index(op.f("ix_impact_events_workspace_id"), table_name="impact_events")
    op.drop_index(op.f("ix_impact_events_trigger_memory_id"), table_name="impact_events")
    op.drop_index(op.f("ix_impact_events_affected_memory_id"), table_name="impact_events")
    op.drop_table("impact_events")

    with op.batch_alter_table(
        "memory_relationships", naming_convention=NAMING_CONVENTION
    ) as batch_op:
        batch_op.drop_constraint("provenance_kind_valid", type_="check")
        batch_op.drop_column("evidence_quote")
        batch_op.drop_column("provenance_kind")
        batch_op.drop_constraint("type_valid", type_="check")
        batch_op.create_check_constraint("type_valid", _OLD_REL_SQL)

    with op.batch_alter_table("memories", naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_column("revalidation_requested_at")
        batch_op.drop_column("revalidation_reason")
        batch_op.drop_column("needs_revalidation")
