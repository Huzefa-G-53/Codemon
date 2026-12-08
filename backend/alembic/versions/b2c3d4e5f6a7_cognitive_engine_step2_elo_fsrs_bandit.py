"""Cognitive Engine Upgrade Step 2: UserSkillState (M-Elo/FSRS-6) & UserBanditArmState.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-08
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_skill_states",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("concept_slug", sa.String(length=100), nullable=False),
        sa.Column("skill_tag", sa.String(length=120), nullable=False),
        sa.Column("theta", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("clean_passes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hint_passes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("arena_passes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("arena_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("learning_velocity", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("avg_solve_time_ms", sa.Float(), nullable=True),
        sa.Column(
            "classification",
            sa.String(length=24),
            nullable=False,
            server_default="unassessed",
        ),
        sa.Column("fsrs_stability", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("fsrs_difficulty", sa.Float(), nullable=False, server_default="5.0"),
        sa.Column("fsrs_lapses", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_practiced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_review_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_override_status", sa.String(length=24), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("user_id", "skill_tag", name="uq_user_skill_state"),
    )
    op.create_index("ix_user_skill_states_user_id", "user_skill_states", ["user_id"])
    op.create_index(
        "ix_user_skill_states_concept_slug", "user_skill_states", ["concept_slug"]
    )
    op.create_index("ix_user_skill_states_skill_tag", "user_skill_states", ["skill_tag"])

    op.create_table(
        "user_bandit_arm_states",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("context_key", sa.String(length=80), nullable=False),
        sa.Column("strategy", sa.String(length=40), nullable=False),
        sa.Column("alpha", sa.Float(), nullable=False, server_default="1.5"),
        sa.Column("beta", sa.Float(), nullable=False, server_default="1.5"),
        sa.Column("pulls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "last_updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "user_id", "context_key", "strategy", name="uq_user_bandit_arm"
        ),
    )
    op.create_index(
        "ix_user_bandit_arm_states_user_id", "user_bandit_arm_states", ["user_id"]
    )
    op.create_index(
        "ix_user_bandit_arm_states_context_key",
        "user_bandit_arm_states",
        ["context_key"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_user_bandit_arm_states_context_key", table_name="user_bandit_arm_states"
    )
    op.drop_index(
        "ix_user_bandit_arm_states_user_id", table_name="user_bandit_arm_states"
    )
    op.drop_table("user_bandit_arm_states")

    op.drop_index("ix_user_skill_states_skill_tag", table_name="user_skill_states")
    op.drop_index("ix_user_skill_states_concept_slug", table_name="user_skill_states")
    op.drop_index("ix_user_skill_states_user_id", table_name="user_skill_states")
    op.drop_table("user_skill_states")
