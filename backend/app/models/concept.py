from datetime import datetime
import uuid

from sqlalchemy import (
    CheckConstraint,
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
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ConceptNode(Base):
    """Curriculum concept node with calibrated BKT parameters."""

    __tablename__ = "concept_nodes"
    __table_args__ = (
        CheckConstraint(
            "concept_type IN ('foundational_logic', 'memory_and_pointers', "
            "'recursive_abstraction', 'pointer_data_structures')",
            name="ck_concept_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    slug: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    difficulty_tier: Mapped[int] = mapped_column(Integer, nullable=False)
    mastery_threshold: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.80, server_default="0.80"
    )
    bkt_p_l0: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.25, server_default="0.25"
    )
    bkt_p_t: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.08, server_default="0.08"
    )
    bkt_p_g: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.15, server_default="0.15"
    )
    bkt_p_s: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.10, server_default="0.10"
    )
    youtube_playlist_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    youtube_video_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    video_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    local_video_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    concept_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="foundational_logic",
        server_default="foundational_logic",
    )
    overview_md: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Question(Base):
    """Practice question belonging to a ConceptNode."""

    __tablename__ = "questions"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    concept_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("concept_nodes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    difficulty: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    supported_languages: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=lambda: ["python", "c"],
        server_default=text('\'["python", "c"]\'::jsonb'),
    )
    prompt_markdown: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    starter_code_json: Mapped[dict[str, str]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    reference_solution_json: Mapped[dict[str, str]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    test_cases_json: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    time_limit_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=2000, server_default="2000"
    )
    memory_limit_mb: Mapped[int] = mapped_column(
        Integer, nullable=False, default=128, server_default="128"
    )
    question_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="code", server_default="code"
    )
    options_json: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    correct_option_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)


class PrerequisiteEdge(Base):
    """Directed prerequisite edge (parent_node_id -> child_node_id) in the Skill Tree DAG."""

    __tablename__ = "prerequisite_edges"
    __table_args__ = (
        UniqueConstraint("parent_node_id", "child_node_id", name="uq_prerequisite_edge"),
        CheckConstraint(
            "parent_node_id != child_node_id", name="ck_no_self_prerequisite"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    parent_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("concept_nodes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    child_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("concept_nodes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
