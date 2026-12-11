"""ORM models for Bug Hunt solo practice (and future duel) attempts and probes."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class BugHuntGeneratedChallenge(Base):
    """Persisted live-generated Bug Hunt challenge for replay, attempts, and pool promotion."""

    __tablename__ = "bug_hunt_generated_challenges"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    challenge_id: Mapped[str] = mapped_column(
        String(100), nullable=False, unique=True, index=True
    )
    concept_slug: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    problem_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    language: Mapped[str] = mapped_column(String(16), nullable=False)
    task_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    ai_code: Mapped[str] = mapped_column(Text, nullable=False)
    reference_solution: Mapped[str] = mapped_column(Text, nullable=False)
    bug_lines_json: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    bug_class: Mapped[str] = mapped_column(String(48), nullable=False)
    error_tag: Mapped[str] = mapped_column(String(32), nullable=False)
    subconcept: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    input_spec_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    comparison_mode: Mapped[str] = mapped_column(
        String(24), nullable=False, default="exact", server_default="exact"
    )
    sample_tests_json: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)
    known_breaking_inputs_json: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False
    )
    hint_ladder_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    explanation_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    difficulty_beta: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.4, server_default="0.4"
    )
    skill_tags_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    generated_live: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    llm_model: Mapped[str] = mapped_column(String(120), nullable=False)
    solution_style: Mapped[str] = mapped_column(String(64), nullable=False)
    generation_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    promoted_to_pool: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )


class BugHuntAttempt(Base):
    """Persistent Bug Hunt attempt ('Break the AI's Code') for solo practice or duels."""

    __tablename__ = "bug_hunt_attempts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    challenge_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    generated_challenge_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bug_hunt_generated_challenges.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    concept_slug: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    mode: Mapped[str] = mapped_column(
        String(24), nullable=False, default="practice", server_default="practice"
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="in_progress", server_default="in_progress"
    )
    probes_used: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    hints_used: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    breaking_stdin: Mapped[str | None] = mapped_column(Text, nullable=True)
    located_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bug_class_guess: Mapped[str | None] = mapped_column(String(48), nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    match_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )


class BugHuntProbe(Base):
    """Individual stdin probe executed during a BugHuntAttempt."""

    __tablename__ = "bug_hunt_probes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    attempt_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bug_hunt_attempts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stdin: Mapped[str] = mapped_column(Text, nullable=False)
    verdict: Mapped[str] = mapped_column(String(24), nullable=False)
    error_tag: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
