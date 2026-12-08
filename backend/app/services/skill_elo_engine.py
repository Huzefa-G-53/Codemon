"""Compensatory Q-matrix Multivariate Elo & learning velocity engine (pure Python)."""

from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Literal

from app.models.cognitive import UserSkillState

SkillClassification = Literal[
    "unassessed",
    "strong_suit",
    "proficient",
    "developing",
    "weak_area",
    "pressure_fragile",
]

THETA_MIN: float = -4.0
THETA_MAX: float = 4.0
VELOCITY_ALPHA: float = 0.35
DEFAULT_NOMINAL_TIME_MS: float = 120_000.0


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def compute_expected_p(thetas: list[float], difficulty_beta: float) -> float:
    """Compute compensatory Q-matrix logistic probability with uniform weights a_m = 1/M."""
    if not thetas:
        z = -float(difficulty_beta)
    else:
        weight = 1.0 / float(len(thetas))
        z = sum(weight * float(t) for t in thetas) - float(difficulty_beta)
    z = _clamp(z, -30.0, 30.0)
    return 1.0 / (1.0 + math.exp(-z))


def compute_effective_score(
    outcome: str,
    *,
    hints_used: int = 0,
    time_spent_ms: int | None = None,
    nominal_time_ms: float = DEFAULT_NOMINAL_TIME_MS,
) -> float:
    """Map diagnostic outcome, hint count, and solve time onto effective score s_eff in [0, 1]."""
    if outcome in ("fail", "timeout", "comprehension_miss"):
        return 0.0
    if outcome == "hint_assisted_pass":
        return max(0.35, round(0.65 - 0.15 * max(0, int(hints_used)), 4))
    if outcome in ("pass", "comprehension_hit"):
        if (
            time_spent_ms is not None
            and nominal_time_ms > 0
            and float(time_spent_ms) > 2.5 * float(nominal_time_ms)
        ):
            return 0.85
        return 1.0
    return 0.0


def classify_skill(state: UserSkillState) -> SkillClassification:
    """Deterministically classify a micro-skill from attempts, Elo theta, velocity, and Arena resilience."""
    attempts = int(state.attempts or 0)
    if attempts < 2:
        return "unassessed"

    clean_passes = int(state.clean_passes or 0)
    arena_passes = int(state.arena_passes or 0)
    arena_failures = int(state.arena_failures or 0)
    theta = float(state.theta or 0.0)
    velocity = float(state.learning_velocity or 0.0)

    if (
        arena_failures >= 2
        and clean_passes >= 2
        and (arena_passes / max(1, arena_passes + arena_failures)) < 0.45
    ):
        return "pressure_fragile"

    clean_rate = clean_passes / float(attempts)
    if theta >= 0.85 and velocity >= 0.0 and clean_rate >= 0.70:
        return "strong_suit"
    if theta >= 0.35:
        return "proficient"
    if theta <= -0.35 or (attempts >= 3 and clean_rate < 0.40):
        return "weak_area"
    return "developing"


def update_skills_elo(
    skill_states: list[UserSkillState],
    *,
    outcome: str,
    difficulty_beta: float,
    hints_used: int = 0,
    time_spent_ms: int | None = None,
    under_time_pressure: bool = False,
    is_arena: bool = False,
    nominal_time_ms: float = DEFAULT_NOMINAL_TIME_MS,
    now: datetime | None = None,
) -> dict[str, float]:
    """Apply compensatory M-Elo update and velocity EWMA across all active skill_states."""
    if not skill_states:
        return {}

    ts = now or datetime.now(timezone.utc)
    thetas = [float(s.theta or 0.0) for s in skill_states]
    expected_p = compute_expected_p(thetas, difficulty_beta)
    s_eff = compute_effective_score(
        outcome,
        hints_used=hints_used,
        time_spent_ms=time_spent_ms,
        nominal_time_ms=nominal_time_ms,
    )

    a_m = 1.0 / float(len(skill_states))
    arena_boost = 1.15 if (under_time_pressure and s_eff == 1.0) else 1.0
    deltas: dict[str, float] = {}

    for state in skill_states:
        prev_attempts = int(state.attempts or 0)
        u_rate = 0.85 / (1.0 + 0.12 * prev_attempts)
        delta_theta = a_m * u_rate * (s_eff - expected_p) * arena_boost

        state.theta = round(
            _clamp(float(state.theta or 0.0) + delta_theta, THETA_MIN, THETA_MAX), 4
        )
        state.learning_velocity = round(
            VELOCITY_ALPHA * delta_theta
            + (1.0 - VELOCITY_ALPHA) * float(state.learning_velocity or 0.0),
            4,
        )
        state.attempts = prev_attempts + 1

        if outcome == "pass":
            state.clean_passes = int(state.clean_passes or 0) + 1
        elif outcome == "hint_assisted_pass":
            state.hint_passes = int(state.hint_passes or 0) + 1

        if is_arena:
            if outcome == "pass":
                state.arena_passes = int(state.arena_passes or 0) + 1
            elif outcome in ("fail", "timeout"):
                state.arena_failures = int(state.arena_failures or 0) + 1

        if time_spent_ms is not None and time_spent_ms >= 0:
            if state.avg_solve_time_ms is None:
                state.avg_solve_time_ms = float(time_spent_ms)
            else:
                state.avg_solve_time_ms = round(
                    0.35 * float(time_spent_ms) + 0.65 * float(state.avg_solve_time_ms),
                    2,
                )

        state.classification = classify_skill(state)
        state.updated_at = ts
        deltas[state.skill_tag] = round(delta_theta, 4)

    return deltas
