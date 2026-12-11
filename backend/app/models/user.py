from datetime import datetime
import uuid

from sqlalchemy import Boolean, DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class User(Base):
    """Platform learner account."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    username: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_guest: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    elo_rating: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1000, server_default="1000"
    )
    streak_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    mentor_persona: Mapped[str] = mapped_column(
        String(32), nullable=False, default="study_buddy", server_default="study_buddy"
    )
    bug_hunt_source_pref: Mapped[str] = mapped_column(
        String(16), nullable=False, default="auto", server_default="auto"
    )
    display_name: Mapped[str] = mapped_column(
        String(80), nullable=False, default="", server_default=""
    )
    tagline: Mapped[str] = mapped_column(
        String(240), nullable=False, default="", server_default=""
    )
    unlock_all: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    default_language: Mapped[str] = mapped_column(
        String(16), nullable=False, default="cpp", server_default="cpp"
    )
    xp: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
