from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal, cast
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import AttemptLog, LearnerBktState, LearnerDoubt, MentorInteractionLog
from app.models.concept import ConceptNode, PrerequisiteEdge
from app.services.domain_types import (
    MASTERY_THRESHOLD,
    CrossConceptProfile,
    PedagogyStrategy,
)


@dataclass
class ConceptProfileRow:
    concept_id: UUID
    title: str
    difficulty_tier: int
    p_mastery: float
    valid_attempts_count: int
    preferred_pedagogy: PedagogyStrategy
    last_strategy_helped: bool | None


@dataclass
class AttemptErrorRow:
    error_tag: str | None
    created_at: datetime | None


@dataclass
class CoachOutcomeRow:
    strategy_used: PedagogyStrategy
    helped: bool


@dataclass
class DoubtRow:
    concept_node_id: UUID
    doubt_tag: str
    summary: str


def normalize_doubt_status(raw_status: str) -> Literal["open", "resolved"]:
    """Normalize legacy or mixed-case LearnerDoubt status strings to canonical lowercase."""
    return "resolved" if raw_status.strip().lower() == "resolved" else "open"


def aggregate_profile(
    *,
    current_concept_id: UUID,
    current_difficulty_tier: int,
    concept_rows: list[ConceptProfileRow],
    attempt_errors: list[AttemptErrorRow],
    coach_outcomes: list[CoachOutcomeRow],
    open_doubt_rows: list[DoubtRow],
    prior_concept_status_override: list[tuple[str, float]] | None = None,
    now: datetime | None = None,
) -> CrossConceptProfile:
    """Aggregate cross-concept learner state purely from structured rows."""
    practiced_rows = [r for r in concept_rows if r.valid_attempts_count > 0]

    mastered_topics = [
        r.title for r in practiced_rows if r.p_mastery >= MASTERY_THRESHOLD
    ][:5]

    weak_topics = [
        r.title
        for r in practiced_rows
        if r.valid_attempts_count >= 2 and r.p_mastery < 0.40
    ][:5]

    prior_concept_status = (
        list(prior_concept_status_override)
        if prior_concept_status_override is not None
        else [
            (r.title, r.p_mastery)
            for r in practiced_rows
            if r.difficulty_tier < current_difficulty_tier
        ]
    )

    reference_now = now or datetime.now(timezone.utc)
    cutoff = reference_now - timedelta(days=30)
    has_timestamps = any(row.created_at is not None for row in attempt_errors)

    error_counter: Counter[str] = Counter()
    for row in attempt_errors:
        if not row.error_tag:
            continue
        if has_timestamps and row.created_at is not None:
            ts = (
                row.created_at
                if row.created_at.tzinfo is not None
                else row.created_at.replace(tzinfo=timezone.utc)
            )
            if ts < cutoff:
                continue
        error_counter[row.error_tag] += 1

    top_error_patterns = sorted(
        ((tag, count) for tag, count in error_counter.items() if count >= 2),
        key=lambda item: (-item[1], item[0]),
    )[:3]

    best_pedagogy: PedagogyStrategy = "analogy_first"
    pedagogy_confidence: Literal["low", "medium"] = "low"
    if len(coach_outcomes) >= 2:
        stats: dict[PedagogyStrategy, list[int]] = {}
        for outcome in coach_outcomes:
            bucket = stats.setdefault(outcome.strategy_used, [0, 0])
            bucket[1] += 1
            if outcome.helped:
                bucket[0] += 1

        strategy_priority: dict[PedagogyStrategy, int] = {
            "analogy_first": 0,
            "step_trace": 1,
            "socratic_hint": 2,
        }
        ranked = sorted(
            stats.items(),
            key=lambda kv: (
                -(kv[1][0] / kv[1][1]),
                -kv[1][1],
                strategy_priority.get(kv[0], 99),
            ),
        )
        best_pedagogy = ranked[0][0]
        pedagogy_confidence = "medium"

    current_row = next(
        (r for r in concept_rows if r.concept_id == current_concept_id), None
    )
    if (
        current_row is not None
        and current_row.valid_attempts_count >= 1
        and current_row.preferred_pedagogy
    ):
        best_pedagogy = current_row.preferred_pedagogy

    prioritized_doubts = sorted(
        open_doubt_rows,
        key=lambda d: 0 if d.concept_node_id == current_concept_id else 1,
    )
    open_doubts = [
        (d.doubt_tag, d.summary) for d in prioritized_doubts[:3]
    ]

    total_valid_attempts = sum(r.valid_attempts_count for r in concept_rows)
    is_cold_start = (
        total_valid_attempts == 0
        and len(attempt_errors) == 0
        and len(open_doubt_rows) == 0
    )

    return CrossConceptProfile(
        is_cold_start=is_cold_start,
        mastered_topics=mastered_topics,
        weak_topics=weak_topics,
        prior_concept_status=prior_concept_status,
        top_error_patterns=top_error_patterns,
        best_pedagogy=best_pedagogy,
        pedagogy_confidence=pedagogy_confidence,
        open_doubts=open_doubts,
    )


async def fetch_cross_concept_profile(
    db: AsyncSession,
    user_id: UUID,
    current_concept: ConceptNode,
) -> CrossConceptProfile:
    """Query DB telemetry for a user and aggregate cross-concept learner memory."""
    concepts = (
        await db.execute(
            select(ConceptNode).order_by(
                ConceptNode.difficulty_tier.asc(), ConceptNode.slug.asc()
            )
        )
    ).scalars().all()
    concept_map = {c.id: c for c in concepts}

    bkt_states = (
        await db.execute(
            select(LearnerBktState).where(LearnerBktState.user_id == user_id)
        )
    ).scalars().all()

    concept_rows: list[ConceptProfileRow] = []
    for state in bkt_states:
        node = concept_map.get(state.concept_node_id)
        if node is None:
            continue
        concept_rows.append(
            ConceptProfileRow(
                concept_id=node.id,
                title=node.title,
                difficulty_tier=node.difficulty_tier,
                p_mastery=float(state.p_mastery),
                valid_attempts_count=int(state.valid_attempts_count),
                preferred_pedagogy=cast(PedagogyStrategy, state.preferred_pedagogy),
                last_strategy_helped=state.last_strategy_helped,
            )
        )

    attempt_logs = (
        await db.execute(
            select(AttemptLog)
            .where(AttemptLog.user_id == user_id)
            .order_by(AttemptLog.created_at.asc())
        )
    ).scalars().all()

    attempt_errors = [
        AttemptErrorRow(
            error_tag=log.classified_error_tag,
            created_at=log.created_at,
        )
        for log in attempt_logs
        if log.classified_error_tag is not None
    ]

    coach_logs = (
        await db.execute(
            select(MentorInteractionLog)
            .where(
                MentorInteractionLog.user_id == user_id,
                MentorInteractionLog.mode == "coach",
            )
            .order_by(MentorInteractionLog.created_at.asc())
        )
    ).scalars().all()

    attempts_by_concept: dict[UUID, list[AttemptLog]] = {}
    for attempt in attempt_logs:
        attempts_by_concept.setdefault(attempt.concept_node_id, []).append(attempt)

    coach_outcomes: list[CoachOutcomeRow] = []
    for clog in coach_logs:
        concept_attempts = attempts_by_concept.get(clog.concept_node_id, [])
        next_attempt = next(
            (a for a in concept_attempts if a.created_at > clog.created_at),
            None,
        )
        if next_attempt is not None:
            coach_outcomes.append(
                CoachOutcomeRow(
                    strategy_used=cast(PedagogyStrategy, clog.strategy_used),
                    helped=bool(next_attempt.passed),
                )
            )

    await db.execute(
        update(LearnerDoubt)
        .where(LearnerDoubt.status == "RESOLVED")
        .values(status="resolved")
    )

    open_doubt_models = (
        await db.execute(
            select(LearnerDoubt)
            .where(
                LearnerDoubt.user_id == user_id,
                func.lower(LearnerDoubt.status) == "open",
            )
            .order_by(LearnerDoubt.created_at.desc())
        )
    ).scalars().all()

    open_doubt_rows = [
        DoubtRow(
            concept_node_id=d.concept_node_id,
            doubt_tag=d.doubt_tag,
            summary=d.summary,
        )
        for d in open_doubt_models
    ]

    bkt_by_concept = {s.concept_node_id: s for s in bkt_states}
    prereq_parent_ids = (
        await db.execute(
            select(PrerequisiteEdge.parent_node_id).where(
                PrerequisiteEdge.child_node_id == current_concept.id
            )
        )
    ).scalars().all()

    direct_prior_status: list[tuple[str, float]] = []
    for parent_id in prereq_parent_ids:
        parent_node = concept_map.get(parent_id)
        if parent_node is None:
            continue
        parent_state = bkt_by_concept.get(parent_id)
        p_val = (
            float(parent_state.p_mastery)
            if parent_state is not None
            else float(parent_node.bkt_p_l0)
        )
        direct_prior_status.append((parent_node.title, p_val))

    return aggregate_profile(
        current_concept_id=current_concept.id,
        current_difficulty_tier=current_concept.difficulty_tier,
        concept_rows=concept_rows,
        attempt_errors=attempt_errors,
        coach_outcomes=coach_outcomes,
        open_doubt_rows=open_doubt_rows,
        prior_concept_status_override=direct_prior_status,
    )
