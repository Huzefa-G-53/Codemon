"""stage3_match_version_sse

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
Create Date: 2026-12-08 11:45:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "e1f2a3b4c5d6"
down_revision = "d0e1f2a3b4c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "arena_ranked_matches",
        sa.Column("state_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "arena_ranked_matches",
        sa.Column("round_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "arena_ranked_matches",
        sa.Column("round_deadline_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "arena_ranked_matches",
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("arena_ranked_matches", "settled_at")
    op.drop_column("arena_ranked_matches", "round_deadline_at")
    op.drop_column("arena_ranked_matches", "round_started_at")
    op.drop_column("arena_ranked_matches", "state_version")
