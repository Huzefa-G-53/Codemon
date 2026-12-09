from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Literal, cast
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import AttemptLog, LearnerBktState, LearnerDoubt, MentorInteractionLog
from app.models.concept import ConceptNode, PrerequisiteEdge
from app.services.bkt_engine import compute_effective_mastery
from app.services.domain_types import (
    MASTERY_THRESHOLD,
    CrossConceptProfile,
    PedagogyStrategy,
    normalize_pedagogy_strategy,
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
    origin_concept_slug: str | None = None


EMPIRICAL_STRATEGIES: tuple[str, ...] = (
    "visual_trace",
    "minimal_counterexample",
    "analogy",
    "socratic_question",
)

_LEGACY_TO_EMPIRICAL: dict[str, str] = {
    "step_trace": "visual_trace",
    "analogy_first": "analogy",
    "socratic_hint": "socratic_question",
}

_EMPIRICAL_TO_LEGACY: dict[str, PedagogyStrategy] = {
    "visual_trace": "step_trace",
    "analogy": "analogy_first",
    "minimal_counterexample": "socratic_hint",
    "socratic_question": "socratic_hint",
}


@dataclass
class StrategyDecision:
    recommended_strategy: str
    strategy_win_rates: dict[str, float]
    scores: dict[str, float]


def normalize_empirical_strategy(strategy: str) -> str:
    """Map legacy PedagogyStrategy names onto the 4 empirical bandit arms."""
    if strategy in EMPIRICAL_STRATEGIES:
        return strategy
    return _LEGACY_TO_EMPIRICAL.get(strategy, "socratic_question")


def to_legacy_pedagogy(strategy: str) -> PedagogyStrategy:
    """Map an empirical bandit arm to the canonical 3-value PedagogyStrategy."""
    if strategy in ("analogy_first", "step_trace", "socratic_hint"):
        return cast(PedagogyStrategy, strategy)
    return _EMPIRICAL_TO_LEGACY.get(strategy, "socratic_hint")


def select_optimal_strategy(
    interaction_logs: list[MentorInteractionLog],
    error_taxonomy_counts: dict[str, int],
    default_strategy: str = "socratic_question",
) -> StrategyDecision:
    """Select next coaching strategy via UCB1 with error-domain priors and immediate failure pivot."""
    default_arm = normalize_empirical_strategy(default_strategy)
    counts: dict[str, int] = {s: 0 for s in EMPIRICAL_STRATEGIES}
    wins: dict[str, int] = {s: 0 for s in EMPIRICAL_STRATEGIES}

    resolved_logs = [
        log
        for log in interaction_logs
        if getattr(log, "led_to_unassisted_pass", None) is not None
    ]
    for log in resolved_logs:
        arm = normalize_empirical_strategy(str(log.strategy_used))
        counts[arm] += 1
        if bool(log.led_to_unassisted_pass):
            wins[arm] += 1

    total_n = sum(counts.values())

    dominant_tag: str | None = None
    max_err = 0
    for tag, cnt in (error_taxonomy_counts or {}).items():
        if int(cnt) > max_err:
            max_err = int(cnt)
            dominant_tag = tag

    priors: dict[str, float] = {s: 1.0 for s in EMPIRICAL_STRATEGIES}
    if dominant_tag in (
        "null_deref",
        "out_of_bounds",
        "memory_corruption",
        "infinite_loop",
        "recursion_overflow",
        "recursion_or_loop",
    ):
        priors["visual_trace"] += 0.15
    elif dominant_tag in ("logic_mismatch", "off_by_one"):
        priors["minimal_counterexample"] += 0.15
    elif total_n == 0:
        priors[default_arm] += 0.02

    last_failed_arm: str | None = None
    if resolved_logs:
        latest = resolved_logs[-1]
        if latest.led_to_unassisted_pass is False:
            last_failed_arm = normalize_empirical_strategy(str(latest.strategy_used))

    scores: dict[str, float] = {}
    win_rates: dict[str, float] = {}
    for arm in EMPIRICAL_STRATEGIES:
        n_s = counts[arm]
        w_s = wins[arm]
        win_rates[arm] = round(w_s / n_s, 4) if n_s > 0 else 0.5
        ucb = ((w_s + priors[arm]) / (n_s + 2.0)) + 0.35 * math.sqrt(
            math.log(total_n + 2.0) / (n_s + 1.0)
        )
        if arm == last_failed_arm:
            ucb -= 0.50
        scores[arm] = round(ucb, 4)

    best_arm = max(EMPIRICAL_STRATEGIES, key=lambda s: scores[s])
    return StrategyDecision(
        recommended_strategy=best_arm,
        strategy_win_rates=win_rates,
        scores=scores,
    )


def normalize_doubt_status(
    raw_status: str,
) -> Literal["open", "resolved", "resolved_by_proof", "dismissed_by_user"]:
    """Normalize legacy or mixed-case LearnerDoubt status strings to canonical lowercase."""
    norm = raw_status.strip().lower()
    if norm in ("resolved", "resolved_by_proof", "dismissed_by_user"):
        return cast(
            Literal["open", "resolved", "resolved_by_proof", "dismissed_by_user"],
            norm,
        )
    return "open"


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
        (
            "prerequisite_doubt"
            if d.concept_node_id != current_concept_id
            else d.doubt_tag,
            (
                f"[{d.origin_concept_slug}] {d.summary}"
                if d.concept_node_id != current_concept_id and d.origin_concept_slug
                else d.summary
            ),
        )
        for d in prioritized_doubts[:4]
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

    now = datetime.now(timezone.utc)
    concept_rows: list[ConceptProfileRow] = []
    for state in bkt_states:
        node = concept_map.get(state.concept_node_id)
        if node is None:
            continue
        effective = compute_effective_mastery(
            float(state.p_mastery), state.last_practiced_at, now=now
        )
        concept_rows.append(
            ConceptProfileRow(
                concept_id=node.id,
                title=node.title,
                difficulty_tier=node.difficulty_tier,
                p_mastery=effective,
                valid_attempts_count=int(state.valid_attempts_count),
                preferred_pedagogy=normalize_pedagogy_strategy(state.preferred_pedagogy),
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
        if getattr(clog, "attributed", False) and clog.led_to_unassisted_pass is not None:
            coach_outcomes.append(
                CoachOutcomeRow(
                    strategy_used=cast(PedagogyStrategy, clog.strategy_used),
                    helped=bool(clog.led_to_unassisted_pass),
                )
            )
            continue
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

    bkt_by_concept = {s.concept_node_id: s for s in bkt_states}
    prereq_parent_ids = list(
        (
            await db.execute(
                select(PrerequisiteEdge.parent_node_id).where(
                    PrerequisiteEdge.child_node_id == current_concept.id
                )
            )
        ).scalars().all()
    )

    doubt_concept_ids = [current_concept.id, *prereq_parent_ids]
    open_doubt_models = (
        await db.execute(
            select(LearnerDoubt)
            .where(
                LearnerDoubt.user_id == user_id,
                LearnerDoubt.concept_node_id.in_(doubt_concept_ids),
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
            origin_concept_slug=(
                concept_map[d.concept_node_id].slug
                if d.concept_node_id != current_concept.id
                and d.concept_node_id in concept_map
                else None
            ),
        )
        for d in open_doubt_models
    ]

    direct_prior_status: list[tuple[str, float]] = []
    for parent_id in prereq_parent_ids:
        parent_node = concept_map.get(parent_id)
        if parent_node is None:
            continue
        parent_state = bkt_by_concept.get(parent_id)
        p_val = (
            compute_effective_mastery(
                float(parent_state.p_mastery), parent_state.last_practiced_at, now=now
            )
            if parent_state is not None
            else float(parent_node.bkt_p_l0)
        )
        direct_prior_status.append((parent_node.title, p_val))

    profile = aggregate_profile(
        current_concept_id=current_concept.id,
        current_difficulty_tier=current_concept.difficulty_tier,
        concept_rows=concept_rows,
        attempt_errors=attempt_errors,
        coach_outcomes=coach_outcomes,
        open_doubt_rows=open_doubt_rows,
        prior_concept_status_override=direct_prior_status,
    )

    current_state = bkt_by_concept.get(current_concept.id)
    error_counts = (
        dict(current_state.error_taxonomy_counts)
        if current_state is not None and current_state.error_taxonomy_counts
        else {}
    )
    decision = select_optimal_strategy(
        interaction_logs=list(coach_logs),
        error_taxonomy_counts=error_counts,
        default_strategy=normalize_empirical_strategy(profile.best_pedagogy),
    )
    profile.recommended_strategy = decision.recommended_strategy
    profile.strategy_win_rates = decision.strategy_win_rates
    return profile


def build_persona_memory_hooks(
    *,
    concept_title: str,
    mastered_prerequisites: list[str] | None = None,
    error_taxonomy_counts: dict[str, int] | None = None,
    active_error_tag: str | None = None,
    stderr_snapshot: str | None = None,
    open_doubts: list[tuple[str, str]] | None = None,
) -> list[str]:
    """Deterministically build 2-4 grounded learner-memory hooks for persona prompt injection."""
    hooks: list[str] = []

    if mastered_prerequisites:
        prereq_list = ", ".join(mastered_prerequisites[:3])
        hooks.append(
            f"Mastered Prerequisite Bridge: The learner already mastered {prereq_list}; "
            f"explicitly connect {concept_title} back to that mastered mental model."
        )

    recurring = sorted(
        (
            (str(tag), int(cnt))
            for tag, cnt in (error_taxonomy_counts or {}).items()
            if int(cnt) >= 2
        ),
        key=lambda item: (-item[1], item[0]),
    )
    if recurring:
        top_tag, top_cnt = recurring[0]
        hooks.append(
            f"Recurring Error Callback: The learner has hit '{top_tag}' {top_cnt} times "
            f"on this concept; reference this recurring trap naturally in character."
        )

    cleaned_stderr = (stderr_snapshot or "").strip()
    if active_error_tag or cleaned_stderr:
        first_line = next(
            (line.strip() for line in cleaned_stderr.splitlines() if line.strip()),
            "",
        )[:160]
        fault_label = active_error_tag or "runtime_error"
        detail = f" ({first_line})" if first_line else ""
        hooks.append(
            f"Live Workspace Fault: Their latest run or trace just hit '{fault_label}'{detail}; "
            "react directly to what happened on their screen."
        )

    if open_doubts:
        doubt_summary = "; ".join(
            f"[{tag}] {summary[:100]}" for tag, summary in open_doubts[:2]
        )
        hooks.append(
            f"Open Doubts Continuity: Tie your explanation back to their unresolved question(s): {doubt_summary}."
        )

    return hooks[:4]
