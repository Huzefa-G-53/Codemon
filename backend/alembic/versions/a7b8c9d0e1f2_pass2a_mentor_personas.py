"""pass2a_mentor_personas

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-06 16:20:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "a7b8c9d0e1f2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "mentor_persona",
            sa.String(length=32),
            nullable=False,
            server_default="study_buddy",
        ),
    )
    op.add_column(
        "mentor_interaction_logs",
        sa.Column(
            "persona_used",
            sa.String(length=32),
            nullable=False,
            server_default="study_buddy",
        ),
    )


def downgrade() -> None:
    op.drop_column("mentor_interaction_logs", "persona_used")
    op.drop_column("users", "mentor_persona")
