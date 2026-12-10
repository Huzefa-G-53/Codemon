"""Unified cognitive event pipeline & read snapshot (M-Elo + FSRS-6 + Contextual Bandit)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import (
    LearnerDiagnosticEvent,
    UserBanditArmState,
    UserSkillState,
)
from app.services.fsrs_engine import (
    get_fading_skills,
    map_outcome_to_fsrs_grade,
    update_fsrs_state,
)
from app.services.mistake_classifier import resolve_skill_tags
from app.services.skill_elo_engine import update_skills_elo
from app.services.teaching_bandit import (
    BANDIT_STRATEGIES,
    build_context_key,
    domain_family_for_concept,
    normalize_bandit_strategy,
    record_strategy_reward,
)

_SKILL_UPDATE_MODES = frozenset(
    {
        "practice",
        "trace_checkpoint",
        "arena_pvp",
        "arena_bot",
        "arena_boss",
        "arena_dsa",
        "arena_bughunt",
    }
)


def _beta_from_event(
    event: LearnerDiagnosticEvent, explicit_beta: float | None
) -> float:
    if explicit_beta is not None:
        return max(-2.0, min(2.0, float(explicit_beta)))
    diff = max(0.0, min(1.0, float(event.item_difficulty or 0.5)))
    return round(max(-2.0, min(2.0, -1.0 + 2.3 * diff)), 3)


async def _load_or_create_skill_states(
    db: AsyncSession,
    *,
    user_id: UUID,
    concept_slug: str,
    skill_tags: list[str],
    now: datetime,
) -> list[UserSkillState]:
    tags = skill_tags or resolve_skill_tags(concept_slug)
    existing = (
        await db.execute(
            select(UserSkillState).where(
                UserSkillState.user_id == user_id,
                UserSkillState.skill_tag.in_(tags),
            )
        )
    ).scalars().all()
    by_tag = {s.skill_tag: s for s in existing}

    ordered: list[UserSkillState] = []
    for tag in tags:
        state = by_tag.get(tag)
        if state is None:
            state = UserSkillState(
                user_id=user_id,
                concept_slug=concept_slug,
                skill_tag=tag,
                theta=0.0,
                attempts=0,
                clean_passes=0,
                hint_passes=0,
                arena_passes=0,
                arena_failures=0,
                learning_velocity=0.0,
                classification="unassessed",
                fsrs_stability=0.0,
                fsrs_difficulty=5.0,
                fsrs_lapses=0,
                updated_at=now,
            )
            db.add(state)
            by_tag[tag] = state
        ordered.append(state)
    return ordered


async def process_diagnostic_event(
    db: AsyncSession,
    event: LearnerDiagnosticEvent,
    *,
    difficulty_beta: float | None = None,
    attributed_strategy: str | None = None,
    context_key_override: str | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    """Process a persisted LearnerDiagnosticEvent through M-Elo, FSRS-6, and Bandit updates."""
    ts = now or event.created_at or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    skill_deltas: dict[str, float] = {}
    bandit_updated: dict[str, object] | None = None
    skill_states: list[UserSkillState] = []

    if event.source_mode in _SKILL_UPDATE_MODES:
        tags = list(event.skill_tags or []) or resolve_skill_tags(event.concept_slug)
        skill_states = await _load_or_create_skill_states(
            db,
            user_id=event.user_id,
            concept_slug=event.concept_slug,
            skill_tags=tags,
            now=ts,
        )
        beta_j = _beta_from_event(event, difficulty_beta)
        skill_deltas = update_skills_elo(
            skill_states,
            outcome=event.outcome,
            difficulty_beta=beta_j,
            hints_used=int(event.hints_used or 0),
            time_spent_ms=event.time_spent_ms,
            under_time_pressure=bool(event.under_time_pressure),
            is_arena=event.source_mode.startswith("arena_"),
            now=ts,
        )
        grade = map_outcome_to_fsrs_grade(
            event.outcome,
            time_spent_ms=event.time_spent_ms,
            under_time_pressure=bool(event.under_time_pressure),
        )
        for st in skill_states:
            update_fsrs_state(st, grade, now=ts)

    should_update_bandit = event.outcome in (
        "comprehension_hit",
        "comprehension_miss",
    ) or (
        attributed_strategy is not None
        and event.outcome in ("pass", "hint_assisted_pass", "fail", "timeout")
    )
    strategy_for_reward = attributed_strategy or event.strategy_used
    if should_update_bandit and strategy_for_reward:
        if not skill_states:
            skill_states = list(
                (
                    await db.execute(
                        select(UserSkillState).where(
                            UserSkillState.user_id == event.user_id,
                            UserSkillState.concept_slug == event.concept_slug,
                        )
                    )
                ).scalars().all()
            )
        context_key = (
            context_key_override
            if context_key_override
            else build_context_key(event.concept_slug, [event], skill_states)
        )
        arm = await record_strategy_reward(
            db,
            event.user_id,
            context_key,
            strategy_for_reward,
            event.outcome,
            now=ts,
        )
        bandit_updated = {
            "context_key": context_key,
            "strategy": arm.strategy,
            "alpha": float(arm.alpha),
            "beta": float(arm.beta),
            "pulls": int(arm.pulls),
        }

    return {
        "skill_deltas": skill_deltas,
        "bandit_updated": bandit_updated,
    }


async def get_user_cognitive_snapshot(
    db: AsyncSession,
    user_id: UUID,
    concept_slug: str,
    *,
    now: datetime | None = None,
    fading_threshold: float = 0.82,
) -> dict[str, object]:
    """Return granular micro-skill classifications, live FSRS decay, and preferred strategies."""
    ts = now or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    skill_rows = list(
        (
            await db.execute(
                select(UserSkillState).where(
                    UserSkillState.user_id == user_id,
                    UserSkillState.concept_slug == concept_slug,
                )
            )
        ).scalars().all()
    )

    def _skill_summary(row: UserSkillState) -> dict[str, object]:
        return {
            "skill_tag": row.skill_tag,
            "concept_slug": row.concept_slug,
            "theta": round(float(row.theta or 0.0), 4),
            "learning_velocity": round(float(row.learning_velocity or 0.0), 4),
            "attempts": int(row.attempts or 0),
            "clean_passes": int(row.clean_passes or 0),
            "classification": row.classification,
            "user_override_status": row.user_override_status,
        }

    strong_suits = [_skill_summary(r) for r in skill_rows if r.classification == "strong_suit"]
    weak_areas = [_skill_summary(r) for r in skill_rows if r.classification == "weak_area"]
    pressure_fragile_skills = [
        _skill_summary(r) for r in skill_rows if r.classification == "pressure_fragile"
    ]
    fading_skills = await get_fading_skills(
        db,
        user_id,
        now=ts,
        threshold=fading_threshold,
        concept_slug=concept_slug,
    )

    domain_prefix = f"{domain_family_for_concept(concept_slug)}:"
    arm_rows = list(
        (
            await db.execute(
                select(UserBanditArmState).where(
                    UserBanditArmState.user_id == user_id,
                )
            )
        ).scalars().all()
    )
    domain_arms = [a for a in arm_rows if a.context_key.startswith(domain_prefix)]
    relevant_arms = domain_arms if domain_arms else arm_rows

    strat_agg: dict[str, list[float]] = {}
    for arm in relevant_arms:
        norm = normalize_bandit_strategy(arm.strategy)
        bucket = strat_agg.setdefault(norm, [0.0, 0.0, 0.0])
        bucket[0] += float(arm.alpha)
        bucket[1] += float(arm.beta)
        bucket[2] += float(arm.pulls or 0)

    preferred_strategies: list[dict[str, object]] = []
    for strat in BANDIT_STRATEGIES:
        if strat in strat_agg:
            a_sum, b_sum, pulls = strat_agg[strat]
            mean = a_sum / max(0.01, a_sum + b_sum)
        else:
            a_sum, b_sum, pulls = 1.5, 1.5, 0.0
            mean = 0.5
        preferred_strategies.append(
            {
                "strategy": strat,
                "posterior_mean": round(mean, 4),
                "alpha": round(a_sum, 4),
                "beta": round(b_sum, 4),
                "pulls": int(pulls),
            }
        )
    preferred_strategies.sort(
        key=lambda item: (-float(item["posterior_mean"]), -int(item["pulls"]), str(item["strategy"]))
    )

    return {
        "concept_slug": concept_slug,
        "strong_suits": strong_suits,
        "weak_areas": weak_areas,
        "pressure_fragile_skills": pressure_fragile_skills,
        "fading_skills": fading_skills,
        "preferred_strategies": preferred_strategies,
    }
