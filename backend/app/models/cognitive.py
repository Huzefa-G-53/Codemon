from datetime import datetime, timezone
import uuid

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.services.bkt_engine import default_error_counts


class LearnerBktState(Base):
    """Per-user, per-concept Bayesian Knowledge Tracing and error taxonomy state."""

    __tablename__ = "learner_bkt_states"
    __table_args__ = (
        UniqueConstraint("user_id", "concept_node_id", name="uq_user_concept_bkt"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    concept_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("concept_nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    p_mastery: Mapped[float] = mapped_column(Float, nullable=False)
    error_taxonomy_counts: Mapped[dict[str, int]] = mapped_column(
        MutableDict.as_mutable(JSONB),
        nullable=False,
        default=default_error_counts,
        server_default=text(
            '\'{"syntax_error": 0, "null_deref": 0, "out_of_bounds": 0, '
            '"recursion_or_loop": 0, "type_or_symbol": 0, "logic_mismatch": 0}\'::jsonb'
        ),
    )
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    valid_attempts_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    preferred_pedagogy: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="analogy_first",
        server_default="analogy_first",
    )
    last_strategy_used: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_strategy_helped: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    last_error_tag: Mapped[str | None] = mapped_column(String(32), nullable=True)
    transfer_passes_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    trace_predictions_passed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    trace_predictions_total: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    arena_patches_passed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    arena_patches_total: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    arena_best_repair_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    card_league: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unranked", server_default="unranked"
    )
    arena_wins: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    arena_losses: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    arena_high_elo_wins: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    bonus_logic: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    bonus_efficiency: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    bonus_memory: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    bonus_debugging: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_practiced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AttemptLog(Base):
    """Immutable log of code execution/submission attempts and BKT transitions."""

    __tablename__ = "attempt_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    concept_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("concept_nodes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    language: Mapped[str] = mapped_column(String(16), nullable=False)
    phase: Mapped[str] = mapped_column(String(16), nullable=False)
    source_code: Mapped[str] = mapped_column(Text, nullable=False)
    exit_code: Mapped[int] = mapped_column(Integer, nullable=False)
    stderr: Mapped[str] = mapped_column(Text, nullable=False, default="")
    timed_out: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    hint_assisted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_repeat_question: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    classified_error_tag: Mapped[str | None] = mapped_column(String(32), nullable=True)
    strategy_at_attempt: Mapped[str] = mapped_column(String(32), nullable=False)
    predicted_p_correct: Mapped[float] = mapped_column(Float, nullable=False)
    p_mastery_before: Mapped[float] = mapped_column(Float, nullable=False)
    p_mastery_after: Mapped[float] = mapped_column(Float, nullable=False)
    compile_iterations: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    trace_runs_before_pass: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    time_to_first_pass_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    paste_burst_ratio: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0, server_default="0.0"
    )
    keystroke_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    is_suspicious_paste: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )


class MentorInteractionLog(Base):
    """Audit log of adaptive AI mentor prompts and responses."""

    __tablename__ = "mentor_interaction_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    concept_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("concept_nodes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    language: Mapped[str] = mapped_column(String(16), nullable=False)
    mode: Mapped[str] = mapped_column(
        String(10), nullable=False, default="coach", server_default="coach"
    )
    persona_used: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="study_buddy",
        server_default="study_buddy",
    )
    strategy_used: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="socratic_question",
        server_default="socratic_question",
    )
    led_to_unassisted_pass: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    leak_guard_triggered: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    user_message: Mapped[str] = mapped_column(Text, nullable=False)
    code_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    stderr_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    classified_error_tag: Mapped[str | None] = mapped_column(String(32), nullable=True)
    compiled_system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    assistant_response: Mapped[str] = mapped_column(Text, nullable=False)
    p_mastery_snapshot: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )


class LearnerDoubt(Base):
    """Conceptual learner doubt extracted from mentor interactions."""

    __tablename__ = "learner_doubts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    concept_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("concept_nodes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    doubt_tag: Mapped[str] = mapped_column(String(32), nullable=False)
    summary: Mapped[str] = mapped_column(String(240), nullable=False)
    category: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="conceptual_gap",
        server_default="conceptual_gap",
    )
    linked_error_tag: Mapped[str | None] = mapped_column(String(64), nullable=True)
    confidence: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.8, server_default="0.8"
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="open", server_default="open"
    )
    source_log_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("mentor_interaction_logs.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class BattleMatch(Base):
    """Immutable audit log of completed 1v1 TCG Boss Battle matches."""

    __tablename__ = "battle_matches"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    boss_slug: Mapped[str] = mapped_column(String(64), nullable=False)
    boss_name: Mapped[str] = mapped_column(String(120), nullable=False)
    boss_elo: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    turns_taken: Mapped[int] = mapped_column(Integer, nullable=False)
    elo_before: Mapped[int] = mapped_column(Integer, nullable=False)
    elo_after: Mapped[int] = mapped_column(Integer, nullable=False)
    elo_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    active_synergies_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )


class WorkspaceProcessEvent(Base):
    """Server-authoritative telemetry for /workspace/run and /workspace/trace events."""

    __tablename__ = "workspace_process_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    concept_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("concept_nodes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_id: Mapped[str | None] = mapped_column(
        String(100),
        ForeignKey("questions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(24), nullable=False)
    passed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    error_tag: Mapped[str | None] = mapped_column(String(64), nullable=True)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
        index=True,
    )
