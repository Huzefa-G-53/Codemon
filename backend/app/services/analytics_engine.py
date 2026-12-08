"""Empirical learning effectiveness telemetry & anonymized cohort benchmarking."""

from __future__ import annotations

from datetime import datetime, timezone
import statistics
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import AttemptLog, LearnerBktState
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.services.bkt_engine import compute_effective_mastery


class HintDependencyDecayDTO(BaseModel):
    early_hint_rate: float = 0.0
    recent_hint_rate: float = 0.0
    delta: float = 0.0
    total_assisted_passes: int = 0
    total_unassisted_passes: int = 0


class DebugVelocityDTO(BaseModel):
    median_recovery_seconds: float | None = None
    resolved_fault_chains: int = 0
    fastest_recovery_seconds: float | None = None


class TransferReadinessDTO(BaseModel):
    unassisted_transfer_rate: float = 0.0
    transfer_passes: int = 0
    transfer_attempts: int = 0
    trace_prediction_accuracy: float = 0.0


class RetentionHealthDTO(BaseModel):
    active_mastered_count: int = 0
    decayed_count: int = 0
    average_effective_mastery: float = 0.0
    average_raw_mastery: float = 0.0


class ConceptAnalyticsDTO(BaseModel):
    slug: str
    title: str
    tier: int
    raw_mastery: float
    effective_mastery: float
    needs_calibration: bool
    passes_count: int
    transfer_passes_count: int
    arena_win_rate: float | None = None
    dominant_error_tag: str | None = None


class CohortBenchmarkDTO(BaseModel):
    cohort_avg_mastery: float = 0.0
    cohort_avg_transfer_rate: float = 0.0
    cohort_median_debug_sec: float | None = None


class AnalyticsOverviewDTO(BaseModel):
    hint_dependency_decay: HintDependencyDecayDTO
    debug_velocity: DebugVelocityDTO
    transfer_readiness: TransferReadinessDTO
    retention_health: RetentionHealthDTO
    concept_breakdown: list[ConceptAnalyticsDTO] = Field(default_factory=list)
    cohort_benchmark: CohortBenchmarkDTO


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _extract_recovery_durations(attempts: list[AttemptLog]) -> list[float]:
    """Measure elapsed seconds from first failure to next pass per (user_id, question_id)."""
    open_fault_at: dict[tuple[UUID, str], datetime] = {}
    recoveries: list[float] = []
    for att in attempts:
        key = (att.user_id, att.question_id)
        ts = _as_utc(att.created_at)
        if not att.passed:
            if key not in open_fault_at:
                open_fault_at[key] = ts
        else:
            fault_ts = open_fault_at.pop(key, None)
            if fault_ts is not None:
                recoveries.append(max(0.0, (ts - fault_ts).total_seconds()))
    return recoveries


async def compute_analytics_overview(
    db: AsyncSession,
    user_id: UUID,
) -> AnalyticsOverviewDTO:
    """Compute empirical learning telemetry for a single learner plus anonymized cohort benchmarks."""
    now = datetime.now(timezone.utc)

    concepts = (
        await db.execute(
            select(ConceptNode).order_by(
                ConceptNode.difficulty_tier.asc(), ConceptNode.slug.asc()
            )
        )
    ).scalars().all()
    questions = (await db.execute(select(Question))).scalars().all()
    difficulty_by_qid = {q.id: int(q.difficulty) for q in questions}

    bkt_rows = (
        await db.execute(
            select(LearnerBktState).where(LearnerBktState.user_id == user_id)
        )
    ).scalars().all()
    bkt_by_cid = {row.concept_node_id: row for row in bkt_rows}

    user_attempts = (
        await db.execute(
            select(AttemptLog)
            .where(AttemptLog.user_id == user_id)
            .order_by(AttemptLog.created_at.asc())
        )
    ).scalars().all()

    # 1. Hint dependency decay (first half vs second half of passing attempts)
    passing_attempts = [a for a in user_attempts if a.passed]
    total_assisted = sum(1 for a in passing_attempts if a.hint_assisted)
    total_unassisted = len(passing_attempts) - total_assisted
    if not passing_attempts:
        early_rate = 0.0
        recent_rate = 0.0
    elif len(passing_attempts) == 1:
        rate = 1.0 if passing_attempts[0].hint_assisted else 0.0
        early_rate = rate
        recent_rate = rate
    else:
        mid = len(passing_attempts) // 2
        early_slice = passing_attempts[:mid]
        recent_slice = passing_attempts[mid:]
        early_rate = sum(1 for a in early_slice if a.hint_assisted) / len(early_slice)
        recent_rate = sum(1 for a in recent_slice if a.hint_assisted) / len(
            recent_slice
        )

    hint_decay = HintDependencyDecayDTO(
        early_hint_rate=round(early_rate, 4),
        recent_hint_rate=round(recent_rate, 4),
        delta=round(recent_rate - early_rate, 4),
        total_assisted_passes=total_assisted,
        total_unassisted_passes=total_unassisted,
    )

    # 2. Debug velocity
    recoveries = _extract_recovery_durations(user_attempts)
    debug_velocity = DebugVelocityDTO(
        median_recovery_seconds=(
            round(float(statistics.median(recoveries)), 2) if recoveries else None
        ),
        resolved_fault_chains=len(recoveries),
        fastest_recovery_seconds=(
            round(min(recoveries), 2) if recoveries else None
        ),
    )

    # 3. Transfer readiness (difficulty >= 3 + Predict-Before-Step checkpoints)
    hard_attempts = [
        a for a in user_attempts if difficulty_by_qid.get(a.question_id, 1) >= 3
    ]
    transfer_attempts = len(hard_attempts)
    transfer_passes = sum(
        1 for a in hard_attempts if a.passed and not a.hint_assisted
    )
    pred_passed = sum(int(r.trace_predictions_passed or 0) for r in bkt_rows)
    pred_total = sum(int(r.trace_predictions_total or 0) for r in bkt_rows)

    transfer_readiness = TransferReadinessDTO(
        unassisted_transfer_rate=(
            round(transfer_passes / transfer_attempts, 4)
            if transfer_attempts > 0
            else 0.0
        ),
        transfer_passes=transfer_passes,
        transfer_attempts=transfer_attempts,
        trace_prediction_accuracy=(
            round(pred_passed / pred_total, 4) if pred_total > 0 else 0.0
        ),
    )

    # 4 & 5. Retention health & per-concept breakdown
    passes_by_cid: dict[UUID, int] = {}
    for a in passing_attempts:
        passes_by_cid[a.concept_node_id] = passes_by_cid.get(a.concept_node_id, 0) + 1

    concept_breakdown: list[ConceptAnalyticsDTO] = []
    raw_values: list[float] = []
    eff_values: list[float] = []
    active_mastered = 0
    decayed_count = 0

    for concept in concepts:
        bkt = bkt_by_cid.get(concept.id)
        raw_m = float(bkt.p_mastery) if bkt is not None else float(concept.bkt_p_l0)
        eff_m = compute_effective_mastery(
            raw_m,
            bkt.last_practiced_at if bkt is not None else None,
            now=now,
        )
        raw_values.append(raw_m)
        eff_values.append(eff_m)

        valid_cnt = int(bkt.valid_attempts_count) if bkt is not None else 0
        threshold = float(concept.mastery_threshold)
        needs_cal = (raw_m - eff_m) >= 0.05 or (
            raw_m >= threshold and eff_m < threshold
        )
        if eff_m >= threshold and valid_cnt >= 4:
            active_mastered += 1
        elif raw_m >= threshold and eff_m < threshold:
            decayed_count += 1

        arena_total = int(bkt.arena_patches_total or 0) if bkt is not None else 0
        arena_passed = int(bkt.arena_patches_passed or 0) if bkt is not None else 0
        arena_rate = (
            round(arena_passed / arena_total, 4) if arena_total > 0 else None
        )

        dom_tag: str | None = None
        if bkt is not None and bkt.error_taxonomy_counts:
            best_tag, best_cnt = max(
                bkt.error_taxonomy_counts.items(),
                key=lambda kv: int(kv[1]),
                default=("", 0),
            )
            if int(best_cnt) > 0:
                dom_tag = str(best_tag)

        concept_breakdown.append(
            ConceptAnalyticsDTO(
                slug=concept.slug,
                title=concept.title,
                tier=int(concept.difficulty_tier),
                raw_mastery=round(raw_m, 4),
                effective_mastery=round(eff_m, 4),
                needs_calibration=needs_cal,
                passes_count=passes_by_cid.get(concept.id, 0),
                transfer_passes_count=(
                    int(bkt.transfer_passes_count or 0) if bkt is not None else 0
                ),
                arena_win_rate=arena_rate,
                dominant_error_tag=dom_tag,
            )
        )

    retention_health = RetentionHealthDTO(
        active_mastered_count=active_mastered,
        decayed_count=decayed_count,
        average_effective_mastery=(
            round(sum(eff_values) / len(eff_values), 4) if eff_values else 0.0
        ),
        average_raw_mastery=(
            round(sum(raw_values) / len(raw_values), 4) if raw_values else 0.0
        ),
    )

    # 6. Anonymized cohort benchmark across all non-guest users
    cohort_user_ids = list(
        (
            await db.execute(select(User.id).where(User.is_guest.is_(False)))
        ).scalars().all()
    )
    if cohort_user_ids:
        cohort_bkt = (
            await db.execute(
                select(LearnerBktState).where(
                    LearnerBktState.user_id.in_(cohort_user_ids)
                )
            )
        ).scalars().all()
        cohort_effs = [
            compute_effective_mastery(
                float(r.p_mastery), r.last_practiced_at, now=now
            )
            for r in cohort_bkt
        ]
        cohort_avg_mastery = (
            round(sum(cohort_effs) / len(cohort_effs), 4) if cohort_effs else 0.0
        )

        cohort_attempts = (
            await db.execute(
                select(AttemptLog)
                .where(AttemptLog.user_id.in_(cohort_user_ids))
                .order_by(AttemptLog.created_at.asc())
            )
        ).scalars().all()
        cohort_hard = [
            a
            for a in cohort_attempts
            if difficulty_by_qid.get(a.question_id, 1) >= 3
        ]
        cohort_avg_transfer = (
            round(
                sum(1 for a in cohort_hard if a.passed and not a.hint_assisted)
                / len(cohort_hard),
                4,
            )
            if cohort_hard
            else 0.0
        )
        cohort_recoveries = _extract_recovery_durations(cohort_attempts)
        cohort_median_debug = (
            round(float(statistics.median(cohort_recoveries)), 2)
            if cohort_recoveries
            else None
        )
    else:
        cohort_avg_mastery = 0.0
        cohort_avg_transfer = 0.0
        cohort_median_debug = None

    return AnalyticsOverviewDTO(
        hint_dependency_decay=hint_decay,
        debug_velocity=debug_velocity,
        transfer_readiness=transfer_readiness,
        retention_health=retention_health,
        concept_breakdown=concept_breakdown,
        cohort_benchmark=CohortBenchmarkDTO(
            cohort_avg_mastery=cohort_avg_mastery,
            cohort_avg_transfer_rate=cohort_avg_transfer,
            cohort_median_debug_sec=cohort_median_debug,
        ),
    )
