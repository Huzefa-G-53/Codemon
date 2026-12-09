from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import LearnerBktState
from app.models.concept import ConceptNode
from app.services.bkt_engine import default_error_counts
from app.services.domain_types import (
    ConceptSnapshot,
    ErrorTag,
    LearnerStateSnapshot,
    PedagogyStrategy,
    normalize_pedagogy_strategy,
)
from app.services.pack_loader import (
    get_concept_grounding,
    trim_lecture_on_section_boundary,
)


def to_concept_snapshot(concept: ConceptNode) -> ConceptSnapshot:
    """Convert an ORM ConceptNode into an enriched ConceptSnapshot with YAML curriculum grounding."""
    grounding = get_concept_grounding(concept.slug)
    lecture = grounding.get("lecture_excerpt") or trim_lecture_on_section_boundary(
        getattr(concept, "overview_md", None) or "", max_chars=4500
    )
    return ConceptSnapshot(
        slug=concept.slug,
        title=concept.title,
        description=concept.description,
        mastery_threshold=concept.mastery_threshold,
        bkt_p_t=concept.bkt_p_t,
        bkt_p_g=concept.bkt_p_g,
        bkt_p_s=concept.bkt_p_s,
        concept_type=str(
            grounding.get("concept_type")
            or getattr(concept, "concept_type", None)
            or "foundational_logic"
        ),
        prerequisites=list(grounding.get("prerequisites") or []),
        subtopics=list(grounding.get("subtopics") or []),
        lecture_excerpt=str(lecture),
        core_invariants=list(grounding.get("core_invariants") or []),
        common_pitfalls=list(grounding.get("common_pitfalls") or []),
        verified_facts=list(grounding.get("verified_facts") or []),
    )


def to_learner_snapshot(state: LearnerBktState) -> LearnerStateSnapshot:
    """Convert an ORM LearnerBktState into a pure LearnerStateSnapshot dataclass."""
    counts = default_error_counts()
    if state.error_taxonomy_counts:
        for key, value in state.error_taxonomy_counts.items():
            counts[key] = int(value)

    return LearnerStateSnapshot(
        p_mastery=state.p_mastery,
        error_taxonomy_counts=counts,
        consecutive_failures=state.consecutive_failures,
        valid_attempts_count=state.valid_attempts_count,
        preferred_pedagogy=normalize_pedagogy_strategy(state.preferred_pedagogy),
        last_strategy_used=cast(PedagogyStrategy | None, state.last_strategy_used),
        last_strategy_helped=state.last_strategy_helped,
        last_error_tag=cast(ErrorTag | None, state.last_error_tag),
        transfer_passes_count=int(getattr(state, "transfer_passes_count", 0) or 0),
        last_practiced_at=getattr(state, "last_practiced_at", None),
    )


async def get_or_create_bkt_state(
    db: AsyncSession,
    user_id: UUID,
    concept: ConceptNode,
    for_update: bool = False,
) -> LearnerBktState:
    """Atomically ensure LearnerBktState exists, then select (with optional row lock)."""
    insert_stmt = (
        pg_insert(LearnerBktState)
        .values(
            user_id=user_id,
            concept_node_id=concept.id,
            p_mastery=concept.bkt_p_l0,
            error_taxonomy_counts=default_error_counts(),
        )
        .on_conflict_do_nothing(index_elements=["user_id", "concept_node_id"])
    )
    await db.execute(insert_stmt)

    stmt = select(LearnerBktState).where(
        LearnerBktState.user_id == user_id,
        LearnerBktState.concept_node_id == concept.id,
    )
    if for_update:
        stmt = stmt.with_for_update()

    result = await db.execute(stmt)
    return result.scalar_one()


async def get_bkt_state_or_default(
    db: AsyncSession,
    user_id: UUID,
    concept: ConceptNode,
) -> LearnerBktState:
    """Read-only lookup returning existing LearnerBktState or a transient default without DB writes."""
    stmt = select(LearnerBktState).where(
        LearnerBktState.user_id == user_id,
        LearnerBktState.concept_node_id == concept.id,
    )
    result = await db.execute(stmt)
    state = result.scalar_one_or_none()
    if state is not None:
        return state

    return LearnerBktState(
        user_id=user_id,
        concept_node_id=concept.id,
        p_mastery=concept.bkt_p_l0,
        error_taxonomy_counts=default_error_counts(),
        consecutive_failures=0,
        valid_attempts_count=0,
        transfer_passes_count=0,
        preferred_pedagogy="analogy_first",
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag=None,
        last_practiced_at=None,
    )
