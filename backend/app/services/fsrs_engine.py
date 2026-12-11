"""FSRS-6 DSR (Difficulty, Stability, Retrievability) memory decay engine (pure Python)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import UserSkillState

# Standard FSRS-6 population-default weights (w0..w20)
FSRS_WEIGHTS: tuple[float, ...] = (
    0.212,
    1.2931,
    2.3065,
    8.2956,
    6.4133,
    0.8334,
    3.0194,
    0.001,
    1.8722,
    0.1666,
    0.796,
    1.4835,
    0.0614,
    0.2629,
    1.6483,
    0.6014,
    1.8729,
    0.5425,
    0.0912,
    0.0658,
    0.1542,
)
W20: float = FSRS_WEIGHTS[20]
TARGET_RETENTION: float = 0.90
DECAY_FACTOR: float = (TARGET_RETENTION ** (-1.0 / W20)) - 1.0


def _clamp_difficulty(d: float) -> float:
    return max(1.0, min(10.0, d))


def _initial_difficulty(grade: int) -> float:
    g = max(1, min(4, int(grade)))
    return _clamp_difficulty(FSRS_WEIGHTS[4] - math.exp(FSRS_WEIGHTS[5] * (g - 1)) + 1.0)


def map_outcome_to_fsrs_grade(
    outcome: str,
    *,
    time_spent_ms: int | None = None,
    under_time_pressure: bool = False,
    nominal_time_ms: float = 120_000.0,
) -> int:
    """Map diagnostic outcome onto FSRS-6 grade 1 (Again), 2 (Hard), 3 (Good), 4 (Easy)."""
    if outcome in ("fail", "timeout", "comprehension_miss"):
        return 1
    if outcome == "hint_assisted_pass":
        return 2
    if outcome in ("pass", "comprehension_hit"):
        is_fast = (
            time_spent_ms is not None
            and nominal_time_ms > 0
            and float(time_spent_ms) <= 0.5 * float(nominal_time_ms)
        )
        if under_time_pressure or is_fast:
            return 4
        return 3
    return 1


def compute_retrievability(elapsed_days: float, stability: float) -> float:
    """Compute FSRS-6 power-law retrievability R(t, S); R(S, S) == 0.90."""
    if stability <= 0.0:
        return 0.0
    t = max(0.0, float(elapsed_days))
    r = (1.0 + DECAY_FACTOR * (t / float(stability))) ** (-W20)
    return max(0.0, min(1.0, r))


def is_skill_due_review(
    skill: UserSkillState,
    *,
    now: datetime | None = None,
    threshold: float = 0.80,
) -> bool:
    """Return True when a UserSkillState row is due by schedule or FSRS retrievability."""
    ts = now or datetime.now(timezone.utc)
    stability = float(skill.fsrs_stability or 0.0)
    if skill.last_practiced_at is not None and stability > 0.0:
        last_ts = (
            skill.last_practiced_at
            if skill.last_practiced_at.tzinfo is not None
            else skill.last_practiced_at.replace(tzinfo=timezone.utc)
        )
        elapsed_days = max(0.0, (ts - last_ts).total_seconds() / 86400.0)
        retrievability = compute_retrievability(elapsed_days, stability)
    else:
        retrievability = 0.0 if int(skill.attempts or 0) == 0 else 1.0

    if skill.next_review_at is None:
        return False
    next_ts = (
        skill.next_review_at
        if skill.next_review_at.tzinfo is not None
        else skill.next_review_at.replace(tzinfo=timezone.utc)
    )
    return next_ts <= ts or retrievability < threshold


def update_fsrs_state(
    state: UserSkillState,
    grade: int,
    now: datetime | None = None,
) -> tuple[float, float, datetime]:
    """Update UserSkillState FSRS-6 stability, difficulty, lapses, and next_review_at."""
    ts = now or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    g = max(1, min(4, int(grade)))
    w = FSRS_WEIGHTS

    prev_s = float(state.fsrs_stability or 0.0)
    prev_d = float(state.fsrs_difficulty or 5.0)

    if prev_s <= 0.0:
        new_s = max(0.1, float(w[g - 1]))
        new_d = _initial_difficulty(g)
        if g == 1:
            state.fsrs_lapses = int(state.fsrs_lapses or 0) + 1
    else:
        last_ts = state.last_practiced_at or ts
        if last_ts.tzinfo is None:
            last_ts = last_ts.replace(tzinfo=timezone.utc)
        elapsed_days = max(0.0, (ts - last_ts).total_seconds() / 86400.0)
        r = compute_retrievability(elapsed_days, prev_s)

        # Mean-reverted difficulty update toward D0(4)
        d0_4 = _initial_difficulty(4)
        delta_d = -w[6] * (g - 3.0)
        d_next = prev_d + delta_d * ((10.0 - prev_d) / 9.0)
        new_d = _clamp_difficulty(w[7] * d0_4 + (1.0 - w[7]) * d_next)

        if elapsed_days < 1.0:
            # FSRS-6 same-day review stability formula
            s_same = prev_s * math.exp(w[17] * (g - 3.0 + w[18])) * (prev_s ** (-w[19]))
            if g == 1:
                state.fsrs_lapses = int(state.fsrs_lapses or 0) + 1
                new_s = min(s_same, prev_s)
            elif g >= 3:
                new_s = max(s_same, prev_s)
            else:
                new_s = s_same
        elif g == 1:
            # Post-lapse stability formula
            state.fsrs_lapses = int(state.fsrs_lapses or 0) + 1
            s_lapse = (
                w[11]
                * (new_d ** (-w[12]))
                * (((prev_s + 1.0) ** w[13]) - 1.0)
                * math.exp(w[14] * (1.0 - r))
            )
            new_s = min(s_lapse, prev_s)
        else:
            # Recall stability growth formula for g in {2, 3, 4}
            hard_penalty = w[15] if g == 2 else 1.0
            easy_bonus = w[16] if g == 4 else 1.0
            new_s = prev_s * (
                1.0
                + math.exp(w[8])
                * (11.0 - new_d)
                * (prev_s ** (-w[9]))
                * (math.exp(w[10] * (1.0 - r)) - 1.0)
                * hard_penalty
                * easy_bonus
            )

    new_s = round(max(0.1, new_s), 4)
    new_d = round(_clamp_difficulty(new_d), 4)
    next_review_at = ts + timedelta(days=max(0.5, new_s))

    state.fsrs_stability = new_s
    state.fsrs_difficulty = new_d
    state.last_practiced_at = ts
    state.next_review_at = next_review_at
    state.updated_at = ts
    return new_s, new_d, next_review_at


async def get_fading_skills(
    db: AsyncSession,
    user_id: UUID,
    *,
    now: datetime | None = None,
    threshold: float = 0.82,
    concept_slug: str | None = None,
) -> list[dict[str, object]]:
    """Return practiced skills whose real-time FSRS-6 retrievability R < threshold, lowest first."""
    ts = now or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    stmt = select(UserSkillState).where(
        UserSkillState.user_id == user_id,
        UserSkillState.attempts >= 1,
    )
    if concept_slug is not None:
        stmt = stmt.where(UserSkillState.concept_slug == concept_slug)

    rows = (await db.execute(stmt)).scalars().all()
    fading: list[dict[str, object]] = []
    for row in rows:
        stability = float(row.fsrs_stability or 0.0)
        if row.last_practiced_at is None or stability <= 0.0:
            retrievability = 0.0
            elapsed_days = 0.0
        else:
            last_ts = (
                row.last_practiced_at
                if row.last_practiced_at.tzinfo is not None
                else row.last_practiced_at.replace(tzinfo=timezone.utc)
            )
            elapsed_days = max(0.0, (ts - last_ts).total_seconds() / 86400.0)
            retrievability = compute_retrievability(elapsed_days, stability)

        if retrievability < threshold:
            fading.append(
                {
                    "skill_tag": row.skill_tag,
                    "concept_slug": row.concept_slug,
                    "retrievability": round(retrievability, 4),
                    "stability_days": round(stability, 4),
                    "elapsed_days": round(elapsed_days, 2),
                    "theta": round(float(row.theta or 0.0), 4),
                    "classification": row.classification,
                    "next_review_at": row.next_review_at,
                }
            )

    fading.sort(key=lambda item: (float(item["retrievability"]), str(item["skill_tag"])))
    return fading
