"""stage1_card_leagues

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
Create Date: 2026-12-08 11:20:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "c9d0e1f2a3b4"
down_revision = "b8c9d0e1f2a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "learner_bkt_states",
        sa.Column(
            "card_league",
            sa.String(length=16),
            nullable=False,
            server_default="unranked",
        ),
    )
    op.add_column(
        "learner_bkt_states",
        sa.Column("arena_wins", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "learner_bkt_states",
        sa.Column("arena_losses", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "learner_bkt_states",
        sa.Column(
            "arena_high_elo_wins", sa.Integer(), nullable=False, server_default="0"
        ),
    )
    op.add_column(
        "learner_bkt_states",
        sa.Column("bonus_logic", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "learner_bkt_states",
        sa.Column(
            "bonus_efficiency", sa.Integer(), nullable=False, server_default="0"
        ),
    )
    op.add_column(
        "learner_bkt_states",
        sa.Column("bonus_memory", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "learner_bkt_states",
        sa.Column(
            "bonus_debugging", sa.Integer(), nullable=False, server_default="0"
        ),
    )


def downgrade() -> None:
    op.drop_column("learner_bkt_states", "bonus_debugging")
    op.drop_column("learner_bkt_states", "bonus_memory")
    op.drop_column("learner_bkt_states", "bonus_efficiency")
    op.drop_column("learner_bkt_states", "bonus_logic")
    op.drop_column("learner_bkt_states", "arena_high_elo_wins")
    op.drop_column("learner_bkt_states", "arena_losses")
    op.drop_column("learner_bkt_states", "arena_wins")
    op.drop_column("learner_bkt_states", "card_league")
