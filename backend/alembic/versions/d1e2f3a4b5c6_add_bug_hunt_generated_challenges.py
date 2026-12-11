"""add_bug_hunt_generated_challenges

Revision ID: b8c9d0e1f2a3
Revises: a2b3c4d5e6f7
Create Date: 2026-12-11 13:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d1e2f3a4b5c6"
down_revision: Union[str, Sequence[str], None] = "a2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create bug_hunt_generated_challenges table and link bug_hunt_attempts."""
    op.create_table(
        "bug_hunt_generated_challenges",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("challenge_id", sa.String(length=100), nullable=False),
        sa.Column("concept_slug", sa.String(length=100), nullable=False),
        sa.Column("problem_id", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("task_markdown", sa.Text(), nullable=False),
        sa.Column("ai_code", sa.Text(), nullable=False),
        sa.Column("reference_solution", sa.Text(), nullable=False),
        sa.Column(
            "bug_lines_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("bug_class", sa.String(length=48), nullable=False),
        sa.Column("error_tag", sa.String(length=32), nullable=False),
        sa.Column("subconcept", sa.String(length=64), nullable=False),
        sa.Column(
            "input_spec_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "comparison_mode",
            sa.String(length=24),
            server_default="exact",
            nullable=False,
        ),
        sa.Column(
            "sample_tests_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "known_breaking_inputs_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "hint_ladder_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("explanation_markdown", sa.Text(), nullable=False),
        sa.Column("difficulty_beta", sa.Float(), server_default="0.4", nullable=False),
        sa.Column(
            "skill_tags_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "generated_live", sa.Boolean(), server_default="true", nullable=False
        ),
        sa.Column("llm_model", sa.String(length=120), nullable=False),
        sa.Column("solution_style", sa.String(length=64), nullable=False),
        sa.Column("generation_ms", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.UUID(), nullable=True),
        sa.Column(
            "promoted_to_pool", sa.Boolean(), server_default="false", nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_bug_hunt_generated_challenges_challenge_id"),
        "bug_hunt_generated_challenges",
        ["challenge_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_bug_hunt_generated_challenges_concept_slug"),
        "bug_hunt_generated_challenges",
        ["concept_slug"],
        unique=False,
    )
    op.create_index(
        op.f("ix_bug_hunt_generated_challenges_created_by_user_id"),
        "bug_hunt_generated_challenges",
        ["created_by_user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_bug_hunt_generated_challenges_problem_id"),
        "bug_hunt_generated_challenges",
        ["problem_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_bug_hunt_generated_challenges_subconcept"),
        "bug_hunt_generated_challenges",
        ["subconcept"],
        unique=False,
    )

    op.add_column(
        "bug_hunt_attempts",
        sa.Column("generated_challenge_id", sa.UUID(), nullable=True),
    )
    op.create_index(
        op.f("ix_bug_hunt_attempts_generated_challenge_id"),
        "bug_hunt_attempts",
        ["generated_challenge_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_bug_hunt_attempts_generated_challenge_id",
        "bug_hunt_attempts",
        "bug_hunt_generated_challenges",
        ["generated_challenge_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Drop bug_hunt_generated_challenges and unlink bug_hunt_attempts."""
    op.drop_constraint(
        "fk_bug_hunt_attempts_generated_challenge_id",
        "bug_hunt_attempts",
        type_="foreignkey",
    )
    op.drop_index(
        op.f("ix_bug_hunt_attempts_generated_challenge_id"),
        table_name="bug_hunt_attempts",
    )
    op.drop_column("bug_hunt_attempts", "generated_challenge_id")

    op.drop_index(
        op.f("ix_bug_hunt_generated_challenges_subconcept"),
        table_name="bug_hunt_generated_challenges",
    )
    op.drop_index(
        op.f("ix_bug_hunt_generated_challenges_problem_id"),
        table_name="bug_hunt_generated_challenges",
    )
    op.drop_index(
        op.f("ix_bug_hunt_generated_challenges_created_by_user_id"),
        table_name="bug_hunt_generated_challenges",
    )
    op.drop_index(
        op.f("ix_bug_hunt_generated_challenges_concept_slug"),
        table_name="bug_hunt_generated_challenges",
    )
    op.drop_index(
        op.f("ix_bug_hunt_generated_challenges_challenge_id"),
        table_name="bug_hunt_generated_challenges",
    )
    op.drop_table("bug_hunt_generated_challenges")
