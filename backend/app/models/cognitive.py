from datetime import datetime, timezone
import uuid

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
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
    matched_pitfall_id: Mapped[str | None] = mapped_column(
        String(128), nullable=True, index=True
    )
    defense_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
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
    question_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True, index=True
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
    context_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    led_to_unassisted_pass: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    attributed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    comprehension_pending: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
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
    skill_tags: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="open", server_default="open"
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


class LearnerDiagnosticEvent(Base):
    """Unified cross-app diagnostic telemetry ledger across Practice, Trace, Arena, and Mentor."""

    __tablename__ = "learner_diagnostic_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    concept_slug: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    skill_tags: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    source_mode: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    error_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    misconception_label: Mapped[str | None] = mapped_column(String(128), nullable=True)
    misconception_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    item_difficulty: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.5, server_default="0.5"
    )
    time_spent_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hints_used: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    under_time_pressure: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    strategy_used: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_ref_id: Mapped[str | None] = mapped_column(
        String(160), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
        index=True,
    )


class UserSkillState(Base):
    """Per-user, per-micro-skill Multivariate Elo, velocity, and FSRS-6 DSR memory state."""

    __tablename__ = "user_skill_states"
    __table_args__ = (
        UniqueConstraint("user_id", "skill_tag", name="uq_user_skill_state"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    concept_slug: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    skill_tag: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    theta: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0, server_default="0.0"
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    clean_passes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    hint_passes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    arena_passes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    arena_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    learning_velocity: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0, server_default="0.0"
    )
    avg_solve_time_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="unassessed",
        server_default="unassessed",
    )
    fsrs_stability: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0, server_default="0.0"
    )
    fsrs_difficulty: Mapped[float] = mapped_column(
        Float, nullable=False, default=5.0, server_default="5.0"
    )
    fsrs_lapses: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_practiced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    next_review_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    user_override_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )


class UserBanditArmState(Base):
    """Per-user Contextual Thompson Sampling Beta posterior for teaching strategy arms."""

    __tablename__ = "user_bandit_arm_states"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "context_key", "strategy", name="uq_user_bandit_arm"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    context_key: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    strategy: Mapped[str] = mapped_column(String(40), nullable=False)
    alpha: Mapped[float] = mapped_column(
        Float, nullable=False, default=1.5, server_default="1.5"
    )
    beta: Mapped[float] = mapped_column(
        Float, nullable=False, default=1.5, server_default="1.5"
    )
    pulls: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )


class MatchDebrief(Base):
    """Cached dual-channel post-exam teacher debrief per (match_id, user_id, persona_id)."""

    __tablename__ = "match_debriefs"
    __table_args__ = (
        UniqueConstraint(
            "match_id", "user_id", "persona_id", name="uq_match_debrief_user_persona"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    match_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("arena_ranked_matches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    persona_id: Mapped[str] = mapped_column(
        String(32), nullable=False, default="study_buddy", server_default="study_buddy"
    )
    diagnosis_type: Mapped[str] = mapped_column(String(32), nullable=False)
    whiteboard_debrief_json: Mapped[dict[str, object]] = mapped_column(
        JSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    spoken_debrief_script: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )


class ArenaDsaAttempt(Base):
    """Per-user Arena DSA submission record for solved status, best runtime, XP, and telemetry."""

    __tablename__ = "arena_dsa_attempts"
    __table_args__ = (
        Index("ix_arena_dsa_attempts_user_slug", "user_id", "dsa_slug"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dsa_slug: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    question_id: Mapped[int] = mapped_column(Integer, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    language: Mapped[str] = mapped_column(String(16), nullable=False)
    verdict: Mapped[str] = mapped_column(String(32), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    runtime_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tests_passed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tests_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_tag: Mapped[str | None] = mapped_column(String(32), nullable=True)
    xp_awarded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    elo_delta: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    primary_concepts_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    detected_concepts_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    code_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )


class UserMemoryItem(Base):
    """Concise, ChatGPT-style personal AI Memory takeaway derived from learner telemetry."""

    __tablename__ = "user_memory_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="telemetry_summary",
        server_default="telemetry_summary",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
