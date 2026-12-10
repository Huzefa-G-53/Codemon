from datetime import datetime, timedelta, timezone
import json
from typing import Any, cast
from uuid import UUID, uuid4

import redis.asyncio as aioredis
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import (
    AttemptLog,
    LearnerDoubt,
    MentorInteractionLog,
    WorkspaceProcessEvent,
)
from app.models.concept import ConceptNode, Question
from app.schemas.cognitive import EvaluateAttemptResponse
from app.schemas.workspace import (
    DefenseChallengeDTO,
    SuspectedPitfallDTO,
    WorkspaceDefendResponse,
)
from app.services.bkt_engine import (
    compute_effective_mastery,
    evaluate_learner_transition,
)
from app.services.counterexample_finder import (
    _DEFAULT_CANDIDATES,
    _run_batch,
    outputs_match,
)
from app.services.domain_types import (
    Language,
    PedagogyStrategy,
    Phase,
    TestCaseResult,
    TestCaseSpec,
)
from app.services.error_classifier import classify_error
from app.services.league_engine import evaluate_card_league
from app.services.cognitive_pipeline import process_diagnostic_event
from app.services.mistake_classifier import (
    build_diagnostic_event,
    classify_mistake_deterministic,
    resolve_pending_comprehension,
    resolve_scoped_doubts,
)
from app.services.pack_loader import (
    CommonPitfallSpec,
    CounterexampleSpec,
    get_item_difficulty_beta,
    get_question_counterexample_spec,
    get_question_pitfalls,
)
from app.services.state_mapper import (
    get_or_create_bkt_state,
    to_concept_snapshot,
    to_learner_snapshot,
)

PITFALL_CACHE_PREFIX = "cm:pitfall:"
PITFALL_CACHE_TTL_SEC = 1800
DEFENSE_CACHE_PREFIX = "cm:defense:"
DEFENSE_CACHE_TTL_SEC = 300


def match_suspected_pitfall(
    question_id: str,
    failed_indices: list[int],
    pitfalls: list[CommonPitfallSpec] | None = None,
) -> SuspectedPitfallDTO | None:
    """Match failed 0-based test indices against configured question pitfalls (Jaccard >= 0.75)."""
    if not failed_indices:
        return None
    failed_set = set(failed_indices)
    candidates = pitfalls if pitfalls is not None else get_question_pitfalls(question_id)
    best_match: tuple[float, CommonPitfallSpec] | None = None

    for pitfall in candidates:
        target_set = set(pitfall.failing_test_indices)
        if not target_set:
            continue
        inter = len(failed_set & target_set)
        union = len(failed_set | target_set)
        jaccard = (inter / union) if union > 0 else 0.0
        if failed_set == target_set:
            jaccard = 1.0
        if jaccard >= 0.75 and (best_match is None or jaccard > best_match[0]):
            best_match = (jaccard, pitfall)

    if best_match is None:
        return None
    conf, matched = best_match
    return SuspectedPitfallDTO(
        pitfall_id=matched.id,
        label=matched.label,
        diagnostic_hint=matched.diagnostic_hint,
        confidence=round(conf, 2),
    )


async def cache_suspected_pitfall(
    redis_client: aioredis.Redis | None,
    user_id: UUID,
    concept_slug: str,
    pitfall: SuspectedPitfallDTO,
) -> None:
    if redis_client is None:
        return
    try:
        await redis_client.set(
            f"{PITFALL_CACHE_PREFIX}{user_id}:{concept_slug}",
            pitfall.model_dump_json(),
            ex=PITFALL_CACHE_TTL_SEC,
        )
    except Exception:
        pass


async def fetch_cached_suspected_pitfall(
    redis_client: aioredis.Redis | None,
    user_id: UUID,
    concept_slug: str,
) -> dict[str, Any] | None:
    if redis_client is None:
        return None
    try:
        raw = await redis_client.get(f"{PITFALL_CACHE_PREFIX}{user_id}:{concept_slug}")
        if not raw:
            return None
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _select_defense_stdin(
    question_id: str,
    existing_test_cases: list[TestCaseSpec],
    spec: CounterexampleSpec | None = None,
) -> str | None:
    resolved_spec = spec or get_question_counterexample_spec(question_id)
    sample_stdin = (
        existing_test_cases[0].stdin.strip() if existing_test_cases else ""
    )

    pool: list[str] = []
    if resolved_spec is not None:
        pool.extend(resolved_spec.candidate_inputs)
        pool.extend(_DEFAULT_CANDIDATES.get(resolved_spec.input_kind, []))
    for tc in existing_test_cases[1:]:
        pool.append(tc.stdin)

    for candidate in pool:
        if candidate.strip() != sample_stdin:
            return candidate
    if existing_test_cases:
        return existing_test_cases[-1].stdin
    return None


async def create_defense_challenge(
    redis_client: aioredis.Redis | None,
    *,
    user_id: UUID,
    concept_slug: str,
    question: Question,
    language: Language,
    learner_code: str,
    existing_test_cases: list[TestCaseSpec],
    grant_transfer_credit: bool,
    attempt_id: UUID | None = None,
    spec: CounterexampleSpec | None = None,
) -> DefenseChallengeDTO | None:
    """Generate a single-use post-pass output prediction challenge against the learner's own code."""
    if redis_client is None:
        return None
    defense_stdin = _select_defense_stdin(question.id, existing_test_cases, spec=spec)
    if defense_stdin is None:
        return None

    try:
        res = await _run_batch(
            language=language,
            source_code=learner_code,
            specs=[TestCaseSpec(stdin=defense_stdin, expected_stdout="", is_hidden=False)],
            time_limit_ms=min(1500, int(getattr(question, "time_limit_ms", 1500) or 1500)),
            memory_limit_mb=int(getattr(question, "memory_limit_mb", 128) or 128),
        )
    except Exception:
        return None

    if res.phase != "run" or res.exit_code != 0 or res.timed_out or not res.test_results:
        return None

    expected_out = res.test_results[0].actual_stdout.strip()
    token = uuid4().hex
    payload = {
        "user_id": str(user_id),
        "question_id": question.id,
        "concept_slug": concept_slug,
        "defense_stdin": defense_stdin,
        "expected_stdout": expected_out,
        "grant_transfer_credit": bool(grant_transfer_credit),
        "attempt_id": str(attempt_id) if attempt_id is not None else None,
    }
    try:
        await redis_client.set(
            f"{DEFENSE_CACHE_PREFIX}{token}",
            json.dumps(payload),
            ex=DEFENSE_CACHE_TTL_SEC,
        )
    except Exception:
        return None

    return DefenseChallengeDTO(
        defense_token=token,
        question_id=question.id,
        stdin=defense_stdin,
        prompt="Predict the exact output your code will produce on this input:",
    )


async def grade_defense_challenge(
    db: AsyncSession,
    redis_client: aioredis.Redis,
    *,
    defense_token: str,
    predicted_output: str,
    expected_user_id: UUID | None = None,
) -> WorkspaceDefendResponse | None:
    """Atomically consume a single-use defense token, verify prediction, and update BKT/transfer credit."""
    key = f"{DEFENSE_CACHE_PREFIX}{defense_token}"
    if expected_user_id is not None:
        peek = await redis_client.get(key)
        if not peek:
            return None
        peek_data = json.loads(peek)
        if UUID(str(peek_data["user_id"])) != expected_user_id:
            from fastapi import HTTPException, status

            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Defense challenge belongs to another learner",
            )

    raw: str | None = None
    try:
        raw = await redis_client.getdel(key)
    except AttributeError:
        pipe = redis_client.pipeline(transaction=True)
        pipe.get(key)
        pipe.delete(key)
        results = await pipe.execute()
        raw = results[0] if results else None

    if not raw:
        return None

    data = json.loads(raw)
    user_id = UUID(str(data["user_id"]))
    concept_slug = str(data["concept_slug"])
    expected_stdout = str(data["expected_stdout"])
    grant_transfer = bool(data.get("grant_transfer_credit", False))
    attempt_id_raw = data.get("attempt_id")

    defended = outputs_match(expected_stdout, predicted_output, "exact")
    mastery_delta = 0.0

    if attempt_id_raw:
        try:
            await db.execute(
                update(AttemptLog)
                .where(AttemptLog.id == UUID(str(attempt_id_raw)))
                .values(defense_passed=defended)
            )
        except Exception:
            pass

    concept = (
        await db.execute(select(ConceptNode).where(ConceptNode.slug == concept_slug))
    ).scalar_one_or_none()
    if concept is not None:
        state = await get_or_create_bkt_state(db, user_id, concept, for_update=True)
        if defended:
            old_p = float(state.p_mastery)
            new_p = min(0.99, round(old_p + 0.05, 4))
            state.p_mastery = new_p
            mastery_delta = round(new_p - old_p, 4)
            if grant_transfer:
                state.transfer_passes_count = int(state.transfer_passes_count or 0) + 1
            state.card_league = evaluate_card_league(
                current_league=getattr(state, "card_league", "unranked"),
                p_mastery=float(state.p_mastery),
                solved_practice_count=int(state.valid_attempts_count or 0),
                arena_wins=int(getattr(state, "arena_wins", 0) or 0),
                arena_losses=int(getattr(state, "arena_losses", 0) or 0),
                arena_high_elo_wins=int(getattr(state, "arena_high_elo_wins", 0) or 0),
            )
        else:
            counts = dict(state.error_taxonomy_counts or {})
            counts["comprehension_defense_failed"] = (
                int(counts.get("comprehension_defense_failed", 0)) + 1
            )
            state.error_taxonomy_counts = counts
        await db.commit()

    return WorkspaceDefendResponse(
        defended=defended,
        expected_output=expected_stdout,
        mastery_delta=mastery_delta,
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
    matched_pitfall_id: str | None = None,
    test_results: list[TestCaseResult] | None = None,
    suspected_pitfall: SuspectedPitfallDTO | None = None,
    explicit_skill_tags: list[str] | None = None,
    diagnostic_event_out: dict[str, Any] | None = None,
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

    hints_count_stmt = select(func.count(MentorInteractionLog.id)).where(
        MentorInteractionLog.user_id == user_id,
        MentorInteractionLog.concept_node_id == concept.id,
        MentorInteractionLog.mode == "coach",
        or_(
            MentorInteractionLog.question_id == question.id,
            MentorInteractionLog.question_id.is_(None),
        ),
    )
    if last_pass_at is not None:
        hints_count_stmt = hints_count_stmt.where(
            MentorInteractionLog.created_at > last_pass_at
        )
    hints_used = int((await db.execute(hints_count_stmt)).scalar_one() or 0)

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
        code_length=len(source_code),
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
        matched_pitfall_id=matched_pitfall_id,
        created_at=now,
    )
    db.add(attempt)
    await db.flush()

    classification = classify_mistake_deterministic(
        language=language,
        phase=phase,
        exit_code=exit_code,
        stderr=stderr,
        passed=passed,
        timed_out=timed_out,
        test_results=test_results,
        under_time_pressure=False,
        source_code=source_code,
        suspected_pitfall_label=(
            suspected_pitfall.label if suspected_pitfall is not None else None
        ),
        suspected_pitfall_hint=(
            suspected_pitfall.diagnostic_hint if suspected_pitfall is not None else None
        ),
    )
    diag_outcome = (
        "timeout"
        if timed_out
        else (("hint_assisted_pass" if hints_used > 0 else "pass") if passed else "fail")
    )
    time_spent_ms = (
        max(0, int(elapsed_seconds) * 1000)
        if elapsed_seconds is not None
        else (
            max(0, int(time_to_first_pass_sec) * 1000)
            if time_to_first_pass_sec is not None
            else None
        )
    )
    diag_event = build_diagnostic_event(
        user_id=user_id,
        concept_slug=concept.slug,
        source_mode="practice",
        outcome=diag_outcome,
        skill_tags=explicit_skill_tags,
        item_id=question.id,
        error_category=classification.error_category,
        error_tag=error_tag,
        misconception_label=classification.misconception_label,
        misconception_evidence=classification.misconception_evidence,
        item_difficulty=min(1.0, max(0.0, float(question.difficulty) / 4.0)),
        time_spent_ms=time_spent_ms,
        hints_used=hints_used,
        under_time_pressure=False,
        strategy_used=strategy_at_attempt,
        source_ref_id=f"submission:{attempt.id}",
        created_at=now,
    )
    db.add(diag_event)
    await db.flush()
    if diagnostic_event_out is not None:
        diagnostic_event_out["event_id"] = diag_event.id
        diagnostic_event_out["error_category"] = classification.error_category

    if passed:
        await resolve_scoped_doubts(
            db,
            user_id=user_id,
            concept_node_id=concept.id,
            passed_skill_tags=diag_event.skill_tags,
            is_high_proof=(int(question.difficulty) >= 3),
            now=now,
        )

    comp_event = None
    if not passed or hints_used == 0:
        comp_event = await resolve_pending_comprehension(
            db,
            user_id=user_id,
            concept_node_id=concept.id,
            concept_slug=concept.slug,
            passed=bool(passed and hints_used == 0),
            evidence=(
                None
                if passed
                else (
                    classification.misconception_evidence
                    or f"Failed practice question {question.id}."
                )
            ),
            now=now,
        )

    # Single last-turn coach strategy attribution (within 15m, idempotent via attributed=True)
    attribution_cutoff = now - timedelta(minutes=15)
    unresolved_coach = (
        await db.execute(
            select(MentorInteractionLog)
            .where(
                MentorInteractionLog.user_id == user_id,
                MentorInteractionLog.concept_node_id == concept.id,
                MentorInteractionLog.mode == "coach",
                MentorInteractionLog.attributed.is_(False),
                MentorInteractionLog.led_to_unassisted_pass.is_(None),
                MentorInteractionLog.created_at >= attribution_cutoff,
                or_(
                    MentorInteractionLog.question_id == question.id,
                    MentorInteractionLog.question_id.is_(None),
                ),
            )
            .order_by(MentorInteractionLog.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    attributed_strategy: str | None = None
    attributed_context_key: str | None = None
    if unresolved_coach is not None:
        unresolved_coach.attributed = True
        attributed_strategy = unresolved_coach.strategy_used
        attributed_context_key = getattr(unresolved_coach, "context_key", None)
        if passed and not result.is_suspicious_paste:
            unresolved_coach.led_to_unassisted_pass = True
        else:
            unresolved_coach.led_to_unassisted_pass = False

    await process_diagnostic_event(
        db,
        diag_event,
        difficulty_beta=get_item_difficulty_beta(
            question.id, fallback_difficulty=int(question.difficulty)
        ),
        attributed_strategy=attributed_strategy,
        context_key_override=attributed_context_key,
        now=now,
    )
    if comp_event is not None:
        await process_diagnostic_event(db, comp_event, now=now)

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
