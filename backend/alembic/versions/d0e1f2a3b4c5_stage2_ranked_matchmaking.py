"""stage2_ranked_matchmaking

Revision ID: d0e1f2a3b4c5
Revises: c9d0e1f2a3b4
Create Date: 2026-12-08 11:30:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "d0e1f2a3b4c5"
down_revision = "c9d0e1f2a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "arena_ranked_matches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "player1_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "player2_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "is_bot_match",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
        sa.Column("bot_name", sa.String(length=80), nullable=True),
        sa.Column("bot_elo", sa.Integer(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="active",
        ),
        sa.Column("player1_elo_before", sa.Integer(), nullable=False),
        sa.Column("player2_elo_before", sa.Integer(), nullable=False),
        sa.Column("player1_elo_after", sa.Integer(), nullable=True),
        sa.Column("player2_elo_after", sa.Integer(), nullable=True),
        sa.Column("winner_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "draft_snapshot_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_arena_ranked_matches_player1_id",
        "arena_ranked_matches",
        ["player1_id"],
    )
    op.create_index(
        "ix_arena_ranked_matches_player2_id",
        "arena_ranked_matches",
        ["player2_id"],
    )

    op.create_table(
        "arena_match_rounds",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "match_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("arena_ranked_matches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("concept_slug", sa.String(length=100), nullable=False),
        sa.Column("challenge_id", sa.String(length=100), nullable=False),
        sa.Column("player1_passed", sa.Boolean(), nullable=True),
        sa.Column("player1_time_ms", sa.Integer(), nullable=True),
        sa.Column("player2_passed", sa.Boolean(), nullable=True),
        sa.Column("player2_time_ms", sa.Integer(), nullable=True),
        sa.Column("round_winner_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.UniqueConstraint("match_id", "round_number", name="uq_arena_match_round"),
    )
    op.create_index(
        "ix_arena_match_rounds_match_id", "arena_match_rounds", ["match_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_arena_match_rounds_match_id", table_name="arena_match_rounds")
    op.drop_table("arena_match_rounds")
    op.drop_index(
        "ix_arena_ranked_matches_player2_id", table_name="arena_ranked_matches"
    )
    op.drop_index(
        "ix_arena_ranked_matches_player1_id", table_name="arena_ranked_matches"
    )
    op.drop_table("arena_ranked_matches")
