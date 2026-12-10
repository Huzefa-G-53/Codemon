"""add_bug_hunt_tables

Revision ID: a2b3c4d5e6f7
Revises: 5f2b1b1c6cc4
Create Date: 2026-12-10 21:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a2b3c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "5f2b1b1c6cc4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create bug_hunt_attempts and bug_hunt_probes tables."""
    op.create_table(
        "bug_hunt_attempts",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("challenge_id", sa.String(length=100), nullable=False),
        sa.Column("concept_slug", sa.String(length=100), nullable=False),
        sa.Column("mode", sa.String(length=24), server_default="practice", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="in_progress", nullable=False),
        sa.Column("probes_used", sa.Integer(), server_default="0", nullable=False),
        sa.Column("hints_used", sa.Integer(), server_default="0", nullable=False),
        sa.Column("breaking_stdin", sa.Text(), nullable=True),
        sa.Column("located_line", sa.Integer(), nullable=True),
        sa.Column("bug_class_guess", sa.String(length=48), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("match_id", sa.UUID(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_bug_hunt_attempts_challenge_id"),
        "bug_hunt_attempts",
        ["challenge_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_bug_hunt_attempts_concept_slug"),
        "bug_hunt_attempts",
        ["concept_slug"],
        unique=False,
    )
    op.create_index(
        op.f("ix_bug_hunt_attempts_match_id"),
        "bug_hunt_attempts",
        ["match_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_bug_hunt_attempts_user_id"),
        "bug_hunt_attempts",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "bug_hunt_probes",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("attempt_id", sa.UUID(), nullable=False),
        sa.Column("stdin", sa.Text(), nullable=False),
        sa.Column("verdict", sa.String(length=24), nullable=False),
        sa.Column("error_tag", sa.String(length=32), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["attempt_id"], ["bug_hunt_attempts.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_bug_hunt_probes_attempt_id"),
        "bug_hunt_probes",
        ["attempt_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop bug_hunt_probes and bug_hunt_attempts tables."""
    op.drop_index(op.f("ix_bug_hunt_probes_attempt_id"), table_name="bug_hunt_probes")
    op.drop_table("bug_hunt_probes")
    op.drop_index(op.f("ix_bug_hunt_attempts_user_id"), table_name="bug_hunt_attempts")
    op.drop_index(op.f("ix_bug_hunt_attempts_match_id"), table_name="bug_hunt_attempts")
    op.drop_index(
        op.f("ix_bug_hunt_attempts_concept_slug"), table_name="bug_hunt_attempts"
    )
    op.drop_index(
        op.f("ix_bug_hunt_attempts_challenge_id"), table_name="bug_hunt_attempts"
    )
    op.drop_table("bug_hunt_attempts")
