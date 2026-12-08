"""Cognitive Engine Upgrade Step 1: unified diagnostic ledger & signal hygiene columns.

Revision ID: a1b2c3d4e5f6
Revises: f2a3b4c5d6e7
Create Date: 2026-12-08
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "a1b2c3d4e5f6"
down_revision = "f2a3b4c5d6e7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "learner_diagnostic_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("concept_slug", sa.String(length=100), nullable=False),
        sa.Column(
            "skill_tags",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
        sa.Column("source_mode", sa.String(length=32), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("error_category", sa.String(length=32), nullable=True),
        sa.Column("misconception_label", sa.String(length=128), nullable=True),
        sa.Column("misconception_evidence", sa.Text(), nullable=True),
        sa.Column(
            "item_difficulty",
            sa.Float(),
            nullable=False,
            server_default="0.5",
        ),
        sa.Column("time_spent_ms", sa.Integer(), nullable=True),
        sa.Column("hints_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "under_time_pressure",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
        sa.Column("strategy_used", sa.String(length=32), nullable=True),
        sa.Column("source_ref_id", sa.String(length=160), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_learner_diagnostic_events_user_id",
        "learner_diagnostic_events",
        ["user_id"],
    )
    op.create_index(
        "ix_learner_diagnostic_events_concept_slug",
        "learner_diagnostic_events",
        ["concept_slug"],
    )
    op.create_index(
        "ix_learner_diagnostic_events_source_mode",
        "learner_diagnostic_events",
        ["source_mode"],
    )
    op.create_index(
        "ix_learner_diagnostic_events_source_ref_id",
        "learner_diagnostic_events",
        ["source_ref_id"],
    )
    op.create_index(
        "ix_learner_diagnostic_events_created_at",
        "learner_diagnostic_events",
        ["created_at"],
    )

    op.add_column(
        "learner_doubts",
        sa.Column(
            "skill_tags",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )
    op.alter_column(
        "learner_doubts",
        "status",
        existing_type=sa.String(length=16),
        type_=sa.String(length=24),
        existing_nullable=False,
    )

    op.add_column(
        "mentor_interaction_logs",
        sa.Column("question_id", sa.String(length=100), nullable=True),
    )
    op.create_index(
        "ix_mentor_interaction_logs_question_id",
        "mentor_interaction_logs",
        ["question_id"],
    )
    op.add_column(
        "mentor_interaction_logs",
        sa.Column(
            "attributed",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
    )
    op.add_column(
        "mentor_interaction_logs",
        sa.Column(
            "comprehension_pending",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
    )


def downgrade() -> None:
    op.drop_column("mentor_interaction_logs", "comprehension_pending")
    op.drop_column("mentor_interaction_logs", "attributed")
    op.drop_index(
        "ix_mentor_interaction_logs_question_id",
        table_name="mentor_interaction_logs",
    )
    op.drop_column("mentor_interaction_logs", "question_id")

    op.alter_column(
        "learner_doubts",
        "status",
        existing_type=sa.String(length=24),
        type_=sa.String(length=16),
        existing_nullable=False,
    )
    op.drop_column("learner_doubts", "skill_tags")

    op.drop_index(
        "ix_learner_diagnostic_events_created_at",
        table_name="learner_diagnostic_events",
    )
    op.drop_index(
        "ix_learner_diagnostic_events_source_ref_id",
        table_name="learner_diagnostic_events",
    )
    op.drop_index(
        "ix_learner_diagnostic_events_source_mode",
        table_name="learner_diagnostic_events",
    )
    op.drop_index(
        "ix_learner_diagnostic_events_concept_slug",
        table_name="learner_diagnostic_events",
    )
    op.drop_index(
        "ix_learner_diagnostic_events_user_id",
        table_name="learner_diagnostic_events",
    )
    op.drop_table("learner_diagnostic_events")
