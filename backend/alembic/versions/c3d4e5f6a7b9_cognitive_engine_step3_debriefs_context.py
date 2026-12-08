"""Cognitive Engine Upgrade Step 3: MatchDebrief table & MentorInteractionLog.context_key.

Revision ID: c3d4e5f6a7b9
Revises: b2c3d4e5f6a7
Create Date: 2026-12-08
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c3d4e5f6a7b9"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "mentor_interaction_logs",
        sa.Column("context_key", sa.String(length=80), nullable=True),
    )

    op.create_table(
        "match_debriefs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "match_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("arena_ranked_matches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "persona_id",
            sa.String(length=32),
            nullable=False,
            server_default="study_buddy",
        ),
        sa.Column("diagnosis_type", sa.String(length=32), nullable=False),
        sa.Column(
            "whiteboard_debrief_json",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        sa.Column("spoken_debrief_script", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "match_id",
            "user_id",
            "persona_id",
            name="uq_match_debrief_user_persona",
        ),
    )
    op.create_index("ix_match_debriefs_match_id", "match_debriefs", ["match_id"])
    op.create_index("ix_match_debriefs_user_id", "match_debriefs", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_match_debriefs_user_id", table_name="match_debriefs")
    op.drop_index("ix_match_debriefs_match_id", table_name="match_debriefs")
    op.drop_table("match_debriefs")
    op.drop_column("mentor_interaction_logs", "context_key")
