"""phase5a_mcq_predict_questions

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-07 00:15:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "b8c9d0e1f2a3"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "questions",
        sa.Column(
            "question_type",
            sa.String(length=16),
            nullable=False,
            server_default="code",
        ),
    )
    op.add_column(
        "questions",
        sa.Column(
            "options_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )
    op.add_column(
        "questions",
        sa.Column("correct_option_index", sa.Integer(), nullable=True),
    )
    op.add_column(
        "questions",
        sa.Column("explanation", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("questions", "explanation")
    op.drop_column("questions", "correct_option_index")
    op.drop_column("questions", "options_json")
    op.drop_column("questions", "question_type")
