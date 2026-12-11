"""add_bug_hunt_source_pref_to_users

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
Create Date: 2026-12-11 13:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "e2f3a4b5c6d7"
down_revision: Union[str, Sequence[str], None] = "d1e2f3a4b5c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add bug_hunt_source_pref column to users table."""
    op.add_column(
        "users",
        sa.Column(
            "bug_hunt_source_pref",
            sa.String(length=16),
            server_default="auto",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Remove bug_hunt_source_pref column from users table."""
    op.drop_column("users", "bug_hunt_source_pref")
