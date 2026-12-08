"""Phase 5: preserve original_valid_to on memory_versions for exact transaction-time snapshots.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("memory_versions") as batch_op:
        batch_op.add_column(
            sa.Column("original_valid_to", sa.DateTime(timezone=True), nullable=True)
        )
    op.execute(
        "UPDATE memory_versions SET original_valid_to = valid_to WHERE superseded_at IS NULL"
    )


def downgrade() -> None:
    with op.batch_alter_table("memory_versions") as batch_op:
        batch_op.drop_column("original_valid_to")
