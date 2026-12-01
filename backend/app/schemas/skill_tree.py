from uuid import UUID

from pydantic import BaseModel

from app.services.domain_types import ConceptType, NodeStatus, PedagogyStrategy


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
