from datetime import datetime, timezone
import uuid

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ArenaRankedMatch(Base):
    """Persistent 3-round ranked Arena match (human PvP or calibrated Bot)."""

    __tablename__ = "arena_ranked_matches"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    player1_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    player2_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    is_bot_match: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    bot_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    bot_elo: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active", server_default="active"
    )
    player1_elo_before: Mapped[int] = mapped_column(Integer, nullable=False)
    player2_elo_before: Mapped[int] = mapped_column(Integer, nullable=False)
    player1_elo_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    player2_elo_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    winner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    draft_snapshot_json: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    state_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    round_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    round_deadline_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    settled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ArenaMatchRound(Base):
    """Single drafted concept round (1..3) within an ArenaRankedMatch."""

    __tablename__ = "arena_match_rounds"
    __table_args__ = (
        UniqueConstraint("match_id", "round_number", name="uq_arena_match_round"),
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
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    concept_slug: Mapped[str] = mapped_column(String(100), nullable=False)
    challenge_id: Mapped[str] = mapped_column(String(100), nullable=False)
    player1_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    player1_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    player2_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    player2_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    round_winner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
