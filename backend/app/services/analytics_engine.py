"""Empirical learning effectiveness telemetry & anonymized cohort benchmarking."""

from __future__ import annotations

from datetime import datetime, timezone
import statistics
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bug_hunt import BugHuntAttempt, BugHuntGeneratedChallenge
from app.models.cognitive import AttemptLog, LearnerBktState, UserSkillState
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.services.bkt_engine import compute_effective_mastery
from app.services.pack_loader import get_bug_hunt_challenge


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


class CodeReviewStatsDTO(BaseModel):
    attempts_completed: int = 0
    attempts_abandoned: int = 0
    total_attempts: int = 0
    clean_solves: int = 0
    average_score: float | None = None
    best_score: int | None = None
    location_accuracy: float = 0.0
    bug_class_accuracy: float = 0.0
    code_review_theta: float | None = None
    code_review_classification: str | None = None


class AnalyticsOverviewDTO(BaseModel):
    hint_dependency_decay: HintDependencyDecayDTO
    debug_velocity: DebugVelocityDTO
    transfer_readiness: TransferReadinessDTO
    retention_health: RetentionHealthDTO
    concept_breakdown: list[ConceptAnalyticsDTO] = Field(default_factory=list)
    cohort_benchmark: CohortBenchmarkDTO
    code_review: CodeReviewStatsDTO = Field(default_factory=CodeReviewStatsDTO)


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

    # 7. Bug Hunt / Code Review telemetry
    bh_rows = list(
        (
            await db.execute(
                select(BugHuntAttempt).where(BugHuntAttempt.user_id == user_id)
            )
        ).scalars().all()
    )
    bh_completed = [
        r for r in bh_rows if r.status == "broken" and r.completed_at is not None
    ]
    bh_abandoned = [r for r in bh_rows if r.status == "abandoned"]
    bh_scores = [int(r.score) for r in bh_completed if r.score is not None]
    loc_hits = 0
    class_hits = 0
    clean_solves = 0
    missing_cids = [
        r.challenge_id
        for r in bh_completed
        if get_bug_hunt_challenge(r.challenge_id) is None
    ]
    gen_by_cid: dict[str, BugHuntGeneratedChallenge] = {}
    if missing_cids:
        gen_rows = (
            await db.execute(
                select(BugHuntGeneratedChallenge).where(
                    BugHuntGeneratedChallenge.challenge_id.in_(missing_cids)
                )
            )
        ).scalars().all()
        gen_by_cid = {g.challenge_id: g for g in gen_rows}

    for r in bh_completed:
        ch_entry = get_bug_hunt_challenge(r.challenge_id)
        if ch_entry is not None:
            _, _, ch_spec = ch_entry
            bug_lines = list(ch_spec.bug_lines)
            bug_class = ch_spec.bug_class
        elif r.challenge_id in gen_by_cid:
            g = gen_by_cid[r.challenge_id]
            bug_lines = list(g.bug_lines_json or [])
            bug_class = g.bug_class
        else:
            continue
        located_ok = r.located_line is not None and int(r.located_line) in bug_lines
        class_ok = r.bug_class_guess is not None and r.bug_class_guess == bug_class
        if located_ok:
            loc_hits += 1
        if class_ok:
            class_hits += 1
        if located_ok and int(r.hints_used or 0) == 0:
            clean_solves += 1

    code_review_skill = (
        await db.execute(
            select(UserSkillState).where(
                UserSkillState.user_id == user_id,
                UserSkillState.skill_tag == "code-review",
            )
        )
    ).scalar_one_or_none()

    code_review_stats = CodeReviewStatsDTO(
        attempts_completed=len(bh_completed),
        attempts_abandoned=len(bh_abandoned),
        total_attempts=len(bh_rows),
        clean_solves=clean_solves,
        average_score=(
            round(sum(bh_scores) / len(bh_scores), 1) if bh_scores else None
        ),
        best_score=max(bh_scores) if bh_scores else None,
        location_accuracy=(
            round(loc_hits / len(bh_completed), 4) if bh_completed else 0.0
        ),
        bug_class_accuracy=(
            round(class_hits / len(bh_completed), 4) if bh_completed else 0.0
        ),
        code_review_theta=(
            round(float(code_review_skill.theta), 4)
            if code_review_skill is not None
            else None
        ),
        code_review_classification=(
            code_review_skill.classification
            if code_review_skill is not None
            else None
        ),
    )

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
        code_review=code_review_stats,
    )


class CohortMisconceptionItemDTO(BaseModel):
    pitfall_id: str
    concept_slug: str
    concept_title: str
    label: str
    diagnostic_hint: str
    hit_count: int
    affected_learners: int
    subsequent_mastery_rate: float


class ConceptFrictionItemDTO(BaseModel):
    concept_slug: str
    concept_title: str
    avg_attempts_before_pass: float
    dominant_error_tag: str | None = None
    top_pitfall_label: str | None = None
    defense_pass_rate: float = 0.0


class CohortMisconceptionOverviewDTO(BaseModel):
    active_learners_count: int
    total_diagnosed_attempts: int
    overall_defense_pass_rate: float
    top_misconceptions: list[CohortMisconceptionItemDTO] = Field(default_factory=list)
    concept_friction: list[ConceptFrictionItemDTO] = Field(default_factory=list)


def _pitfall_catalog_index() -> dict[str, tuple[str, str]]:
    """Map pitfall_id -> (label, diagnostic_hint) across all YAML packs."""
    from app.services.pack_loader import load_all_tracks

    catalog: dict[str, tuple[str, str]] = {}
    try:
        for pack in load_all_tracks():
            for concept in pack.concepts:
                for p in concept.common_pitfalls:
                    catalog[p.id] = (p.label, p.diagnostic_hint or "")
    except Exception:
        pass
    return catalog


async def compute_cohort_misconceptions(
    db: AsyncSession,
) -> CohortMisconceptionOverviewDTO:
    """Aggregate misconception fingerprints, defense pass rates, and concept friction across non-guest users."""
    concepts = list(
        (
            await db.execute(
                select(ConceptNode).order_by(
                    ConceptNode.difficulty_tier.asc(), ConceptNode.slug.asc()
                )
            )
        ).scalars().all()
    )
    concept_by_id = {c.id: c for c in concepts}

    cohort_user_ids = list(
        (
            await db.execute(select(User.id).where(User.is_guest.is_(False)))
        ).scalars().all()
    )
    if not cohort_user_ids:
        return CohortMisconceptionOverviewDTO(
            active_learners_count=0,
            total_diagnosed_attempts=0,
            overall_defense_pass_rate=0.0,
            top_misconceptions=[],
            concept_friction=[],
        )

    attempts = list(
        (
            await db.execute(
                select(AttemptLog)
                .where(AttemptLog.user_id.in_(cohort_user_ids))
                .order_by(AttemptLog.created_at.asc())
            )
        ).scalars().all()
    )
    active_learners = {a.user_id for a in attempts}
    catalog = _pitfall_catalog_index()

    # Defense pass rate overall & per concept
    graded_defenses = [
        a for a in attempts if getattr(a, "defense_passed", None) is not None
    ]
    overall_defense_rate = (
        round(
            sum(1 for a in graded_defenses if a.defense_passed is True)
            / len(graded_defenses),
            4,
        )
        if graded_defenses
        else 0.0
    )

    # Track per-(pitfall_id, concept_node_id) hits and first hit timestamp per (user_id, question_id)
    pitfall_hits: dict[tuple[str, UUID], int] = {}
    pitfall_first_hit: dict[tuple[str, UUID], dict[tuple[UUID, str], datetime]] = {}
    latest_pass_ts: dict[tuple[UUID, str], datetime] = {}

    # Per-concept friction accumulators
    attempts_before_pass: dict[UUID, list[int]] = {}
    running_fail_counts: dict[tuple[UUID, str], int] = {}
    first_pass_recorded: set[tuple[UUID, str]] = set()
    err_counts_by_cid: dict[UUID, dict[str, int]] = {}
    pitfall_counts_by_cid: dict[UUID, dict[str, int]] = {}
    defense_by_cid: dict[UUID, list[bool]] = {}

    for att in attempts:
        ts = _as_utc(att.created_at)
        uq_key = (att.user_id, att.question_id)
        cid = att.concept_node_id

        if getattr(att, "defense_passed", None) is not None:
            defense_by_cid.setdefault(cid, []).append(bool(att.defense_passed))

        if att.passed:
            prev_latest = latest_pass_ts.get(uq_key)
            if prev_latest is None or ts > prev_latest:
                latest_pass_ts[uq_key] = ts
            if uq_key not in first_pass_recorded:
                first_pass_recorded.add(uq_key)
                attempts_before_pass.setdefault(cid, []).append(
                    running_fail_counts.get(uq_key, 0) + 1
                )
        else:
            if uq_key not in first_pass_recorded:
                running_fail_counts[uq_key] = running_fail_counts.get(uq_key, 0) + 1
            if att.classified_error_tag:
                ec = err_counts_by_cid.setdefault(cid, {})
                ec[att.classified_error_tag] = ec.get(att.classified_error_tag, 0) + 1

        pid = getattr(att, "matched_pitfall_id", None)
        if pid:
            pkey = (pid, cid)
            pitfall_hits[pkey] = pitfall_hits.get(pkey, 0) + 1
            pc = pitfall_counts_by_cid.setdefault(cid, {})
            pc[pid] = pc.get(pid, 0) + 1
            fmap = pitfall_first_hit.setdefault(pkey, {})
            if uq_key not in fmap or ts < fmap[uq_key]:
                fmap[uq_key] = ts

    top_misconceptions: list[CohortMisconceptionItemDTO] = []
    for (pid, cid), hit_count in sorted(
        pitfall_hits.items(), key=lambda kv: (-kv[1], kv[0][0])
    ):
        concept = concept_by_id.get(cid)
        if concept is None:
            continue
        fmap = pitfall_first_hit.get((pid, cid), {})
        affected_users = {uid for uid, _ in fmap.keys()}
        resolved_users: set[UUID] = set()
        for (uid, qid), hit_ts in fmap.items():
            pass_ts = latest_pass_ts.get((uid, qid))
            if pass_ts is not None and pass_ts > hit_ts:
                resolved_users.add(uid)
        subseq_rate = (
            round(len(resolved_users) / len(affected_users), 4)
            if affected_users
            else 0.0
        )
        label, hint = catalog.get(pid, (pid.replace("-", " ").title(), ""))
        top_misconceptions.append(
            CohortMisconceptionItemDTO(
                pitfall_id=pid,
                concept_slug=concept.slug,
                concept_title=concept.title,
                label=label,
                diagnostic_hint=hint,
                hit_count=hit_count,
                affected_learners=len(affected_users),
                subsequent_mastery_rate=subseq_rate,
            )
        )

    concept_friction: list[ConceptFrictionItemDTO] = []
    for concept in concepts:
        cid = concept.id
        abp_list = attempts_before_pass.get(cid, [])
        avg_abp = round(sum(abp_list) / len(abp_list), 2) if abp_list else 0.0
        ec = err_counts_by_cid.get(cid, {})
        dom_err = max(ec.items(), key=lambda kv: kv[1])[0] if ec else None
        pc = pitfall_counts_by_cid.get(cid, {})
        top_pid = max(pc.items(), key=lambda kv: kv[1])[0] if pc else None
        top_plabel = catalog.get(top_pid, (top_pid, ""))[0] if top_pid else None
        defs = defense_by_cid.get(cid, [])
        def_rate = round(sum(1 for d in defs if d) / len(defs), 4) if defs else 0.0
        concept_friction.append(
            ConceptFrictionItemDTO(
                concept_slug=concept.slug,
                concept_title=concept.title,
                avg_attempts_before_pass=avg_abp,
                dominant_error_tag=dom_err,
                top_pitfall_label=top_plabel,
                defense_pass_rate=def_rate,
            )
        )

    return CohortMisconceptionOverviewDTO(
        active_learners_count=len(active_learners),
        total_diagnosed_attempts=sum(pitfall_hits.values()),
        overall_defense_pass_rate=overall_defense_rate,
        top_misconceptions=top_misconceptions,
        concept_friction=concept_friction,
    )
