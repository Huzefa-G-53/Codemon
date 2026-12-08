"""phase6a_arena_psychometrics_synergies

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-06 00:08:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f6a7b8c9d0e1"
down_revision: Union[str, Sequence[str], None] = "e5f6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add Arena psychometric counters on learner_bkt_states and synergies on battle_matches."""
    op.add_column(
        "learner_bkt_states",
        sa.Column(
            "arena_patches_passed",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "learner_bkt_states",
        sa.Column(
            "arena_patches_total",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "learner_bkt_states",
        sa.Column("arena_best_repair_ms", sa.Integer(), nullable=True),
    )
    op.add_column(
        "battle_matches",
        sa.Column(
            "active_synergies_json",
            sa.JSON(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Remove Arena psychometric counters and synergies column."""
    op.drop_column("battle_matches", "active_synergies_json")
    op.drop_column("learner_bkt_states", "arena_best_repair_ms")
    op.drop_column("learner_bkt_states", "arena_patches_total")
    op.drop_column("learner_bkt_states", "arena_patches_passed")
