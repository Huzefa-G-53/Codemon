"""ORM models for Bug Hunt solo practice (and future duel) attempts and probes."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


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
