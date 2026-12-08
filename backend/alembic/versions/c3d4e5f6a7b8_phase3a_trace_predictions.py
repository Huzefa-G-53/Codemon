"""phase3a_trace_predictions

Revision ID: c3d4e5f6a7b8
Revises: 9a1c2e3f4b5d
Create Date: 2026-12-05 16:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "9a1c2e3f4b5d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add server-verified trace prediction counters to learner_bkt_states."""
    op.add_column(
        "learner_bkt_states",
        sa.Column(
            "trace_predictions_passed",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "learner_bkt_states",
        sa.Column(
            "trace_predictions_total",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Remove trace prediction counters from learner_bkt_states."""
    op.drop_column("learner_bkt_states", "trace_predictions_total")
    op.drop_column("learner_bkt_states", "trace_predictions_passed")
