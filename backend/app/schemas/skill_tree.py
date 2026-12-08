from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.services.domain_types import (
    ConceptType,
    Language,
    NodeStatus,
    PedagogyStrategy,
)
from app.services.league_engine import CardLeague


class ConceptCardStatsDTO(BaseModel):
    logic: int
    efficiency: int
    memory: int
    debugging: int


class RemediationTargetDTO(BaseModel):
    concept_slug: str
    concept_title: str
    reason: str
    recommended_stage: Literal["practice"] = "practice"


class SkillTreeNodeDTO(BaseModel):
    id: str
    slug: str
    title: str
    description: str
    concept_type: ConceptType
    difficulty_tier: int
    mastery_threshold: float
    p_mastery: float
    valid_attempts_count: int
    preferred_pedagogy: PedagogyStrategy
    status: NodeStatus
    prerequisite_ids: list[str]
    missing_prerequisite_titles: list[str]
    unlock_progress: float
    raw_mastery: float = 0.0
    effective_mastery: float = 0.0
    transfer_passes_count: int = 0
    needs_calibration: bool = False
    days_since_last_practice: int | None = None
    remediation_targets: list[RemediationTargetDTO] = Field(default_factory=list)
    card_league: CardLeague = "unranked"
    arena_eligible: bool = False
    arena_wins: int = 0
    arena_losses: int = 0
    base_stats: ConceptCardStatsDTO | None = None
    effective_stats: ConceptCardStatsDTO | None = None
    next_league: CardLeague | None = None
    next_league_requirements: str = ""


class SkillTreeEdgeDTO(BaseModel):
    id: str
    source: str
    target: str
    is_satisfied: bool


class SkillTreeSummaryDTO(BaseModel):
    total_nodes: int
    mastered_count: int
    unlocked_count: int
    locked_count: int


class SkillTreeResponse(BaseModel):
    user_id: UUID
    nodes: list[SkillTreeNodeDTO]
    edges: list[SkillTreeEdgeDTO]
    summary: SkillTreeSummaryDTO


class TestOutStartRequest(BaseModel):
    user_id: UUID | None = None
    language: Language | None = None


class TestOutStartResponse(BaseModel):
    test_out_token: str
    concept_slug: str
    title: str
    prompt: str
    starter_code: str
    language: Language
    sample_input: str
    expected_output: str
    time_limit_seconds: int = 180


class TestOutSubmitRequest(BaseModel):
    test_out_token: str = Field(..., min_length=1, max_length=128)
    submitted_code: str = Field(..., min_length=1, max_length=20000)
    paste_burst_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    language: Language | None = None


class TestOutSubmitResponse(BaseModel):
    passed: bool
    unlocked_children: list[str] = Field(default_factory=list)
    error_tag: str | None = None
    feedback: str | None = None
