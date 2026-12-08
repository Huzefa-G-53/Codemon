"""phase4a_mentor_guardrails_and_doubts

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-05 16:50:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add mentor strategy attribution, leak guardrail flag, and structured doubt columns."""
    op.alter_column(
        "mentor_interaction_logs",
        "strategy_used",
        existing_type=sa.String(length=32),
        server_default="socratic_question",
        existing_nullable=False,
    )
    op.add_column(
        "mentor_interaction_logs",
        sa.Column("led_to_unassisted_pass", sa.Boolean(), nullable=True),
    )
    op.add_column(
        "mentor_interaction_logs",
        sa.Column(
            "leak_guard_triggered",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )

    op.alter_column(
        "learner_doubts",
        "summary",
        existing_type=sa.String(length=120),
        type_=sa.String(length=240),
        existing_nullable=False,
    )
    op.add_column(
        "learner_doubts",
        sa.Column(
            "category",
            sa.String(length=32),
            server_default="conceptual_gap",
            nullable=False,
        ),
    )
    op.add_column(
        "learner_doubts",
        sa.Column("linked_error_tag", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "learner_doubts",
        sa.Column(
            "confidence",
            sa.Float(),
            server_default="0.8",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Revert mentor guardrail and structured doubt columns."""
    op.drop_column("learner_doubts", "confidence")
    op.drop_column("learner_doubts", "linked_error_tag")
    op.drop_column("learner_doubts", "category")
    op.alter_column(
        "learner_doubts",
        "summary",
        existing_type=sa.String(length=240),
        type_=sa.String(length=120),
        existing_nullable=False,
    )

    op.drop_column("mentor_interaction_logs", "leak_guard_triggered")
    op.drop_column("mentor_interaction_logs", "led_to_unassisted_pass")
    op.alter_column(
        "mentor_interaction_logs",
        "strategy_used",
        existing_type=sa.String(length=32),
        server_default=None,
        existing_nullable=False,
    )
