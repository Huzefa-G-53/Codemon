"""phase1a_process_telemetry_and_transfer

Revision ID: 9a1c2e3f4b5d
Revises: 6d5fefd129cf
Create Date: 2026-12-05 15:28:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "9a1c2e3f4b5d"
down_revision: Union[str, Sequence[str], None] = "6d5fefd129cf"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "workspace_process_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("concept_node_id", sa.UUID(), nullable=False),
        sa.Column("question_id", sa.String(length=100), nullable=True),
        sa.Column("event_type", sa.String(length=24), nullable=False),
        sa.Column(
            "passed",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("error_tag", sa.String(length=64), nullable=True),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["concept_node_id"], ["concept_nodes.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["question_id"], ["questions.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_workspace_process_events_concept_node_id"),
        "workspace_process_events",
        ["concept_node_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workspace_process_events_created_at"),
        "workspace_process_events",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workspace_process_events_question_id"),
        "workspace_process_events",
        ["question_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workspace_process_events_user_id"),
        "workspace_process_events",
        ["user_id"],
        unique=False,
    )

    op.add_column(
        "attempt_logs",
        sa.Column(
            "compile_iterations",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "attempt_logs",
        sa.Column(
            "trace_runs_before_pass",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "attempt_logs",
        sa.Column("time_to_first_pass_sec", sa.Integer(), nullable=True),
    )
    op.add_column(
        "attempt_logs",
        sa.Column(
            "paste_burst_ratio",
            sa.Float(),
            server_default="0.0",
            nullable=False,
        ),
    )
    op.add_column(
        "attempt_logs",
        sa.Column(
            "keystroke_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "attempt_logs",
        sa.Column(
            "is_suspicious_paste",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )

    op.add_column(
        "learner_bkt_states",
        sa.Column(
            "transfer_passes_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("learner_bkt_states", "transfer_passes_count")

    op.drop_column("attempt_logs", "is_suspicious_paste")
    op.drop_column("attempt_logs", "keystroke_count")
    op.drop_column("attempt_logs", "paste_burst_ratio")
    op.drop_column("attempt_logs", "time_to_first_pass_sec")
    op.drop_column("attempt_logs", "trace_runs_before_pass")
    op.drop_column("attempt_logs", "compile_iterations")

    op.drop_index(
        op.f("ix_workspace_process_events_user_id"),
        table_name="workspace_process_events",
    )
    op.drop_index(
        op.f("ix_workspace_process_events_question_id"),
        table_name="workspace_process_events",
    )
    op.drop_index(
        op.f("ix_workspace_process_events_created_at"),
        table_name="workspace_process_events",
    )
    op.drop_index(
        op.f("ix_workspace_process_events_concept_node_id"),
        table_name="workspace_process_events",
    )
    op.drop_table("workspace_process_events")
