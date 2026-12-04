from typing import cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.models.cognitive import LearnerBktState
from app.models.concept import ConceptNode, PrerequisiteEdge
from app.models.user import User
from app.schemas.skill_tree import (
    SkillTreeEdgeDTO,
    SkillTreeNodeDTO,
    SkillTreeResponse,
    SkillTreeSummaryDTO,
)
from app.services.domain_types import (
    ConceptType,
    PedagogyStrategy,
    SkillEdgeInput,
    SkillNodeInput,
)
from app.services.skill_tree_engine import compute_skill_tree

skill_tree_router = APIRouter(prefix="/skill-tree", tags=["skill-tree"])


@skill_tree_router.get("/{user_id}", response_model=SkillTreeResponse)
async def get_skill_tree(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> SkillTreeResponse:
    """Compute and return the learner's Concept-Node Dependency Skill Tree DAG."""
    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    concepts = (
        await db.execute(
            select(ConceptNode).order_by(
                ConceptNode.difficulty_tier.asc(), ConceptNode.slug.asc()
            )
        )
    ).scalars().all()

    edges = (await db.execute(select(PrerequisiteEdge))).scalars().all()

    bkt_states = (
        await db.execute(
            select(LearnerBktState).where(LearnerBktState.user_id == user_id)
        )
    ).scalars().all()
    bkt_by_concept = {s.concept_node_id: s for s in bkt_states}

    node_inputs: list[SkillNodeInput] = []
    for concept in concepts:
        state = bkt_by_concept.get(concept.id)
        node_inputs.append(
            SkillNodeInput(
                id=str(concept.id),
                slug=concept.slug,
                title=concept.title,
                description=concept.description,
                concept_type=cast(ConceptType, concept.concept_type),
                difficulty_tier=concept.difficulty_tier,
                mastery_threshold=float(concept.mastery_threshold),
                p_mastery=(
                    float(state.p_mastery)
                    if state is not None
                    else float(concept.bkt_p_l0)
                ),
                valid_attempts_count=(
                    int(state.valid_attempts_count) if state is not None else 0
                ),
                preferred_pedagogy=(
                    cast(PedagogyStrategy, state.preferred_pedagogy)
                    if state is not None
                    else "analogy_first"
                ),
            )
        )

    edge_inputs = [
        SkillEdgeInput(
            parent_node_id=str(e.parent_node_id),
            child_node_id=str(e.child_node_id),
        )
        for e in edges
    ]

    computed_nodes = compute_skill_tree(
        node_inputs, edge_inputs, unlock_all=settings.CODEMON_UNLOCK_ALL_NODES
    )
    status_by_id = {n.id: n.status for n in computed_nodes}

    node_dtos = [
        SkillTreeNodeDTO(
            id=n.id,
            slug=n.slug,
            title=n.title,
            description=n.description,
            concept_type=n.concept_type,
            difficulty_tier=n.difficulty_tier,
            mastery_threshold=n.mastery_threshold,
            p_mastery=n.p_mastery,
            valid_attempts_count=n.valid_attempts_count,
            preferred_pedagogy=n.preferred_pedagogy,
            status=n.status,
            prerequisite_ids=n.prerequisite_ids,
            missing_prerequisite_titles=n.missing_prerequisite_titles,
            unlock_progress=n.unlock_progress,
        )
        for n in computed_nodes
    ]

    edge_dtos = [
        SkillTreeEdgeDTO(
            id=str(e.id),
            source=str(e.parent_node_id),
            target=str(e.child_node_id),
            is_satisfied=(status_by_id.get(str(e.parent_node_id)) == "MASTERED"),
        )
        for e in edges
    ]

    mastered_count = sum(1 for n in computed_nodes if n.status == "MASTERED")
    unlocked_count = sum(1 for n in computed_nodes if n.status == "UNLOCKED")
    locked_count = sum(1 for n in computed_nodes if n.status == "LOCKED")

    return SkillTreeResponse(
        user_id=user.id,
        nodes=node_dtos,
        edges=edge_dtos,
        summary=SkillTreeSummaryDTO(
            total_nodes=len(computed_nodes),
            mastered_count=mastered_count,
            unlocked_count=unlocked_count,
            locked_count=locked_count,
        ),
    )
