from datetime import datetime, timezone
from typing import cast
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import (
    AttemptLog,
    LearnerDoubt,
    MentorInteractionLog,
    WorkspaceProcessEvent,
)
from app.models.concept import ConceptNode, Question
from app.schemas.cognitive import EvaluateAttemptResponse
from app.services.bkt_engine import (
    compute_effective_mastery,
    evaluate_learner_transition,
)
from app.services.domain_types import Language, PedagogyStrategy, Phase
from app.services.error_classifier import classify_error
from app.services.league_engine import evaluate_card_league
from app.services.state_mapper import (
    get_or_create_bkt_state,
    to_concept_snapshot,
    to_learner_snapshot,
)


async def record_evaluated_attempt(
    db: AsyncSession,
    user_id: UUID,
    concept: ConceptNode,
    question: Question,
    language: Language,
    phase: Phase,
    source_code: str,
    exit_code: int,
    stderr: str,
    timed_out: bool,
    passed: bool,
    paste_burst_ratio: float = 0.0,
    keystroke_count: int = 0,
    elapsed_seconds: int | None = None,
) -> EvaluateAttemptResponse:
    """Persist an evaluated code attempt with process telemetry, update BKT, and commit."""
    now = datetime.now(timezone.utc)
    state = await get_or_create_bkt_state(db, user_id, concept, for_update=True)

    last_pass_at = (
        await db.execute(
            select(func.max(AttemptLog.created_at)).where(
                AttemptLog.user_id == user_id,
                AttemptLog.concept_node_id == concept.id,
                AttemptLog.question_id == question.id,
                AttemptLog.passed.is_(True),
            )
        )
    ).scalar_one_or_none()
    is_repeat_question = last_pass_at is not None

    # Authoritative process telemetry since last pass on this question
    distinct_run_hashes_stmt = select(
        func.count(func.distinct(WorkspaceProcessEvent.code_hash))
    ).where(
        WorkspaceProcessEvent.user_id == user_id,
        WorkspaceProcessEvent.question_id == question.id,
        WorkspaceProcessEvent.event_type == "run",
    )
    failing_attempts_stmt = select(func.count(AttemptLog.id)).where(
        AttemptLog.user_id == user_id,
        AttemptLog.question_id == question.id,
        AttemptLog.passed.is_(False),
    )
    distinct_trace_hashes_stmt = select(
        func.count(func.distinct(WorkspaceProcessEvent.code_hash))
    ).where(
        WorkspaceProcessEvent.user_id == user_id,
        WorkspaceProcessEvent.concept_node_id == concept.id,
        WorkspaceProcessEvent.event_type == "trace",
    )
    if last_pass_at is not None:
        distinct_run_hashes_stmt = distinct_run_hashes_stmt.where(
            WorkspaceProcessEvent.created_at > last_pass_at
        )
        failing_attempts_stmt = failing_attempts_stmt.where(
            AttemptLog.created_at > last_pass_at
        )
        distinct_trace_hashes_stmt = distinct_trace_hashes_stmt.where(
            WorkspaceProcessEvent.created_at > last_pass_at
        )

    distinct_runs = int((await db.execute(distinct_run_hashes_stmt)).scalar_one() or 0)
    failing_attempts = int((await db.execute(failing_attempts_stmt)).scalar_one() or 0)
    compile_iterations = distinct_runs + failing_attempts
    trace_runs_before_pass = int(
        (await db.execute(distinct_trace_hashes_stmt)).scalar_one() or 0
    )

    time_to_first_pass_sec: int | None = None
    if passed and last_pass_at is None:
        earliest_event_ts = (
            await db.execute(
                select(func.min(WorkspaceProcessEvent.created_at)).where(
                    WorkspaceProcessEvent.user_id == user_id,
                    WorkspaceProcessEvent.question_id == question.id,
                )
            )
        ).scalar_one_or_none()
        earliest_attempt_ts = (
            await db.execute(
                select(func.min(AttemptLog.created_at)).where(
                    AttemptLog.user_id == user_id,
                    AttemptLog.question_id == question.id,
                )
            )
        ).scalar_one_or_none()
        candidates = [
            ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)
            for ts in (earliest_event_ts, earliest_attempt_ts)
            if ts is not None
        ]
        if candidates:
            earliest_ts = min(candidates)
            time_to_first_pass_sec = max(0, int((now - earliest_ts).total_seconds()))
        elif elapsed_seconds is not None:
            time_to_first_pass_sec = max(0, int(elapsed_seconds))

    latest_attempt_at = (
        await db.execute(
            select(AttemptLog.created_at)
            .where(
                AttemptLog.user_id == user_id,
                AttemptLog.concept_node_id == concept.id,
            )
            .order_by(AttemptLog.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    hint_stmt = select(MentorInteractionLog.id).where(
        MentorInteractionLog.user_id == user_id,
        MentorInteractionLog.concept_node_id == concept.id,
        MentorInteractionLog.mode == "coach",
    )
    if latest_attempt_at is not None:
        hint_stmt = hint_stmt.where(
            MentorInteractionLog.created_at > latest_attempt_at
        )
    hint_assisted = (
        await db.execute(hint_stmt.limit(1))
    ).scalar_one_or_none() is not None

    q_type = getattr(question, "question_type", None) or "code"
    if q_type in ("mcq", "predict"):
        error_tag = None if passed else "logic_mismatch"
    else:
        error_tag = classify_error(
            language=language,
            phase=phase,
            exit_code=exit_code,
            stderr=stderr,
            passed=passed,
            timed_out=timed_out,
        )

    strategy_at_attempt = cast(PedagogyStrategy, state.preferred_pedagogy)
    predicted_p_correct = (
        state.p_mastery * (1.0 - concept.bkt_p_s)
        + (1.0 - state.p_mastery) * concept.bkt_p_g
    )

    should_update_strategy_feedback = (
        state.last_strategy_used is not None
        and hint_assisted
        and not is_repeat_question
        and error_tag != "syntax_error"
    )
    if should_update_strategy_feedback:
        state.last_strategy_helped = passed

    concept_snapshot = to_concept_snapshot(concept)
    learner_snapshot = to_learner_snapshot(state)
    result = evaluate_learner_transition(
        concept=concept_snapshot,
        state=learner_snapshot,
        passed=passed,
        error_tag=error_tag,
        is_repeat_question=is_repeat_question,
        hint_assisted=hint_assisted,
        difficulty=int(question.difficulty),
        compile_iterations=compile_iterations,
        trace_runs_before_pass=trace_runs_before_pass,
        paste_burst_ratio=0.0 if q_type in ("mcq", "predict") else paste_burst_ratio,
        keystroke_count=0 if q_type in ("mcq", "predict") else keystroke_count,
        question_type=q_type,
    )

    if should_update_strategy_feedback:
        state.last_strategy_used = None

    state.p_mastery = result.p_mastery_after
    state.consecutive_failures = result.consecutive_failures
    state.valid_attempts_count = result.valid_attempts_count
    state.transfer_passes_count = result.transfer_passes_count
    state.preferred_pedagogy = result.preferred_pedagogy
    state.error_taxonomy_counts = dict(result.error_taxonomy_counts)
    state.last_error_tag = None if passed else error_tag
    state.last_practiced_at = now
    state.card_league = evaluate_card_league(
        current_league=getattr(state, "card_league", "unranked"),
        p_mastery=float(state.p_mastery),
        solved_practice_count=int(state.valid_attempts_count or 0),
        arena_wins=int(getattr(state, "arena_wins", 0) or 0),
        arena_losses=int(getattr(state, "arena_losses", 0) or 0),
        arena_high_elo_wins=int(getattr(state, "arena_high_elo_wins", 0) or 0),
    )

    attempt = AttemptLog(
        user_id=user_id,
        concept_node_id=concept.id,
        question_id=question.id,
        language=language,
        phase=phase,
        source_code=source_code,
        exit_code=exit_code,
        stderr=stderr,
        timed_out=timed_out,
        passed=passed,
        hint_assisted=hint_assisted,
        is_repeat_question=is_repeat_question,
        classified_error_tag=error_tag,
        strategy_at_attempt=strategy_at_attempt,
        predicted_p_correct=predicted_p_correct,
        p_mastery_before=result.p_mastery_before,
        p_mastery_after=result.p_mastery_after,
        compile_iterations=compile_iterations,
        trace_runs_before_pass=trace_runs_before_pass,
        time_to_first_pass_sec=time_to_first_pass_sec,
        paste_burst_ratio=paste_burst_ratio,
        keystroke_count=keystroke_count,
        is_suspicious_paste=result.is_suspicious_paste,
        created_at=now,
    )
    db.add(attempt)
    await db.flush()

    if passed:
        await db.execute(
            update(LearnerDoubt)
            .where(
                LearnerDoubt.user_id == user_id,
                LearnerDoubt.concept_node_id == concept.id,
                func.lower(LearnerDoubt.status) == "open",
            )
            .values(status="resolved", resolved_at=now)
        )

    # Attribute outcome to most recent unresolved coach interaction on this concept
    unresolved_coach = (
        await db.execute(
            select(MentorInteractionLog)
            .where(
                MentorInteractionLog.user_id == user_id,
                MentorInteractionLog.concept_node_id == concept.id,
                MentorInteractionLog.mode == "coach",
                MentorInteractionLog.led_to_unassisted_pass.is_(None),
            )
            .order_by(MentorInteractionLog.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if unresolved_coach is not None:
        if passed and not result.is_suspicious_paste:
            unresolved_coach.led_to_unassisted_pass = True
        elif not passed:
            unresolved_coach.led_to_unassisted_pass = False

    effective = compute_effective_mastery(result.p_mastery_after, now, now=now)
    response_dto = EvaluateAttemptResponse(
        attempt_id=attempt.id,
        concept_slug=concept.slug,
        question_id=question.id,
        p_mastery_before=result.p_mastery_before,
        p_mastery_after=result.p_mastery_after,
        predicted_p_correct=predicted_p_correct,
        newly_mastered=result.newly_mastered,
        is_mastered=result.is_mastered,
        classified_error_tag=error_tag,
        preferred_pedagogy=result.preferred_pedagogy,
        consecutive_failures=result.consecutive_failures,
        valid_attempts_count=result.valid_attempts_count,
        error_taxonomy_counts=dict(result.error_taxonomy_counts),
        hint_assisted=hint_assisted,
        is_repeat_question=is_repeat_question,
        raw_mastery=round(result.p_mastery_after, 4),
        effective_mastery=effective,
        transfer_passes_count=result.transfer_passes_count,
        is_suspicious_paste=result.is_suspicious_paste,
        evidence_weight=result.evidence_weight,
        needs_calibration=False,
        days_since_last_practice=0,
    )

    await db.commit()
    return response_dto
