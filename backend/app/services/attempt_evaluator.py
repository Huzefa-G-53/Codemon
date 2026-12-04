from datetime import datetime, timezone
from typing import cast
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import AttemptLog, LearnerDoubt, MentorInteractionLog
from app.models.concept import ConceptNode, Question
from app.schemas.cognitive import EvaluateAttemptResponse
from app.services.bkt_engine import evaluate_learner_transition
from app.services.domain_types import Language, PedagogyStrategy, Phase
from app.services.error_classifier import classify_error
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
) -> EvaluateAttemptResponse:
    """Persist an evaluated code attempt, update BKT & error taxonomy, and commit."""
    state = await get_or_create_bkt_state(db, user_id, concept, for_update=True)

    repeat_row = (
        await db.execute(
            select(AttemptLog.id)
            .where(
                AttemptLog.user_id == user_id,
                AttemptLog.concept_node_id == concept.id,
                AttemptLog.question_id == question.id,
                AttemptLog.passed.is_(True),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    is_repeat_question = repeat_row is not None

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
    )

    if should_update_strategy_feedback:
        state.last_strategy_used = None

    now = datetime.now(timezone.utc)
    state.p_mastery = result.p_mastery_after
    state.consecutive_failures = result.consecutive_failures
    state.valid_attempts_count = result.valid_attempts_count
    state.preferred_pedagogy = result.preferred_pedagogy
    state.error_taxonomy_counts = dict(result.error_taxonomy_counts)
    state.last_error_tag = None if passed else error_tag
    state.last_practiced_at = now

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
    )

    await db.commit()
    return response_dto
