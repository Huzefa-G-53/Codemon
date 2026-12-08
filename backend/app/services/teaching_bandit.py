"""Contextual Thompson Sampling bandit for personalized teaching strategy selection."""

from __future__ import annotations

from datetime import datetime, timezone
import random
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import (
    LearnerDiagnosticEvent,
    UserBanditArmState,
    UserSkillState,
)

BanditStrategy = Literal[
    "analogy_first",
    "step_by_step_trace",
    "minimal_code_example",
    "socratic_guided",
]

BANDIT_STRATEGIES: tuple[BanditStrategy, ...] = (
    "analogy_first",
    "step_by_step_trace",
    "minimal_code_example",
    "socratic_guided",
)

DEFAULT_PRIOR_ALPHA: float = 1.5
DEFAULT_PRIOR_BETA: float = 1.5
SLIDING_WINDOW_CAP: float = 30.0

_STRATEGY_ALIAS_MAP: dict[str, BanditStrategy] = {
    "analogy_first": "analogy_first",
    "analogy": "analogy_first",
    "step_by_step_trace": "step_by_step_trace",
    "step_trace": "step_by_step_trace",
    "visual_trace": "step_by_step_trace",
    "minimal_code_example": "minimal_code_example",
    "minimal_counterexample": "minimal_code_example",
    "socratic_guided": "socratic_guided",
    "socratic_question": "socratic_guided",
    "socratic_hint": "socratic_guided",
}

_MEMORY_POINTER_SLUGS = frozenset(
    {
        "pointers-references",
        "pointers-and-memory",
        "arrays-memory-layout",
        "functions-call-stack",
        "singly-linked-lists",
        "linked-lists",
    }
)
_LINEAR_STRUCTURE_SLUGS = frozenset(
    {
        "stacks",
        "queues-and-deques",
        "hash-maps-and-sets",
        "two-pointers-sliding-window",
        "sorting-algorithms",
        "binary-search",
        "variables-control-flow",
    }
)
_TREE_GRAPH_SLUGS = frozenset(
    {
        "binary-trees",
        "binary-search-trees",
        "heaps-and-priority-queues",
        "tries-and-prefix-trees",
        "graphs-bfs-dfs",
        "shortest-paths",
        "disjoint-set-union",
    }
)


def normalize_bandit_strategy(raw: str | None) -> BanditStrategy:
    """Normalize any legacy or empirical strategy identifier onto the 4 bandit arms."""
    if not raw:
        return "analogy_first"
    return _STRATEGY_ALIAS_MAP.get(raw.strip().lower(), "analogy_first")


def domain_family_for_concept(concept_slug: str) -> str:
    """Map concept_slug onto one of the 4 contextual bandit domain families."""
    slug = (concept_slug or "").strip().lower()
    if slug in _MEMORY_POINTER_SLUGS or "pointer" in slug or "linked" in slug or "memory" in slug:
        return "memory_pointers"
    if slug in _TREE_GRAPH_SLUGS or "tree" in slug or "graph" in slug or "heap" in slug or "trie" in slug:
        return "trees_graphs"
    if slug in _LINEAR_STRUCTURE_SLUGS or "array" in slug or "stack" in slug or "queue" in slug:
        return "linear_structures"
    return "paradigms"


def build_context_key(
    concept_slug: str,
    recent_events: list[LearnerDiagnosticEvent],
    skill_states: list[UserSkillState],
) -> str:
    """Build '{domain_family}:{struggle_state}' context key for Thompson Sampling."""
    domain = domain_family_for_concept(concept_slug)

    teach_events = [
        ev for ev in recent_events if ev.source_mode == "mentor_teach"
    ]
    if teach_events:
        latest_teach = max(
            teach_events,
            key=lambda e: e.created_at or datetime.min.replace(tzinfo=timezone.utc),
        )
        if latest_teach.outcome == "comprehension_miss":
            return f"{domain}:conceptual_miss"

    if any(s.classification == "pressure_fragile" for s in skill_states):
        return f"{domain}:pressure_fragile"

    total_attempts = sum(int(s.attempts or 0) for s in skill_states)
    if total_attempts == 0:
        return f"{domain}:first_exposure"

    return f"{domain}:practicing"


async def _load_or_init_arms(
    db: AsyncSession,
    user_id: UUID,
    context_key: str,
) -> dict[BanditStrategy, UserBanditArmState]:
    existing = (
        await db.execute(
            select(UserBanditArmState).where(
                UserBanditArmState.user_id == user_id,
                UserBanditArmState.context_key == context_key,
            )
        )
    ).scalars().all()
    by_strategy: dict[BanditStrategy, UserBanditArmState] = {}
    for arm in existing:
        norm = normalize_bandit_strategy(arm.strategy)
        by_strategy[norm] = arm

    now = datetime.now(timezone.utc)
    for strat in BANDIT_STRATEGIES:
        if strat not in by_strategy:
            arm = UserBanditArmState(
                user_id=user_id,
                context_key=context_key,
                strategy=strat,
                alpha=DEFAULT_PRIOR_ALPHA,
                beta=DEFAULT_PRIOR_BETA,
                pulls=0,
                last_updated_at=now,
            )
            db.add(arm)
            by_strategy[strat] = arm
    return by_strategy


async def select_teaching_strategy(
    db: AsyncSession,
    user_id: UUID,
    context_key: str,
    *,
    exclude_strategy: str | None = None,
    rng: random.Random | None = None,
) -> tuple[BanditStrategy, str, dict[str, dict[str, float]]]:
    """Select next teaching strategy via Beta Thompson Sampling with optional modality exclusion."""
    arms = await _load_or_init_arms(db, user_id, context_key)
    excluded = (
        normalize_bandit_strategy(exclude_strategy)
        if exclude_strategy is not None
        else None
    )
    candidates = [s for s in BANDIT_STRATEGIES if s != excluded]
    if not candidates:
        candidates = list(BANDIT_STRATEGIES)

    sampler = rng if rng is not None else random.Random()
    best_strategy: BanditStrategy = candidates[0]
    best_score = -1.0
    snapshot: dict[str, dict[str, float]] = {}

    for strat in BANDIT_STRATEGIES:
        arm = arms[strat]
        a = max(0.01, float(arm.alpha))
        b = max(0.01, float(arm.beta))
        mean = round(a / (a + b), 4)
        snapshot[strat] = {
            "alpha": round(a, 4),
            "beta": round(b, 4),
            "mean": mean,
            "pulls": float(arm.pulls or 0),
        }

    for strat in candidates:
        arm = arms[strat]
        score = sampler.betavariate(max(0.01, float(arm.alpha)), max(0.01, float(arm.beta)))
        if score > best_score:
            best_score = score
            best_strategy = strat

    return best_strategy, context_key, snapshot


async def record_strategy_reward(
    db: AsyncSession,
    user_id: UUID,
    context_key: str,
    strategy: str,
    outcome: str,
    *,
    now: datetime | None = None,
) -> UserBanditArmState:
    """Update Beta posterior for (user_id, context_key, strategy) with non-stationary window cap."""
    ts = now or datetime.now(timezone.utc)
    norm_strategy = normalize_bandit_strategy(strategy)
    arms = await _load_or_init_arms(db, user_id, context_key)
    arm = arms[norm_strategy]

    alpha = float(arm.alpha if arm.alpha is not None else DEFAULT_PRIOR_ALPHA)
    beta = float(arm.beta if arm.beta is not None else DEFAULT_PRIOR_BETA)

    if outcome in ("comprehension_hit", "pass"):
        alpha += 1.0
    elif outcome == "hint_assisted_pass":
        alpha += 0.4
        beta += 0.6
    elif outcome in ("comprehension_miss", "fail", "timeout"):
        beta += 1.0

    total = alpha + beta
    if total > SLIDING_WINDOW_CAP:
        scale = SLIDING_WINDOW_CAP / total
        alpha *= scale
        beta *= scale

    arm.alpha = round(alpha, 4)
    arm.beta = round(beta, 4)
    arm.pulls = int(arm.pulls or 0) + 1
    arm.last_updated_at = ts
    return arm
