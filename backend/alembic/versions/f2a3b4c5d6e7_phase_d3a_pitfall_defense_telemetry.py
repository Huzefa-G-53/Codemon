"""Phase D3A: persist matched_pitfall_id and defense_passed on attempt_logs.

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-12-08
"""

from alembic import op
import sqlalchemy as sa

revision = "f2a3b4c5d6e7"
down_revision = "e1f2a3b4c5d6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "attempt_logs",
        sa.Column("matched_pitfall_id", sa.String(length=128), nullable=True),
    )
    op.create_index(
        "ix_attempt_logs_matched_pitfall_id",
        "attempt_logs",
        ["matched_pitfall_id"],
        unique=False,
    )
    op.add_column(
        "attempt_logs",
        sa.Column("defense_passed", sa.Boolean(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("attempt_logs", "defense_passed")
    op.drop_index("ix_attempt_logs_matched_pitfall_id", table_name="attempt_logs")
    op.drop_column("attempt_logs", "matched_pitfall_id")
