import asyncio
from collections import defaultdict, deque
from datetime import datetime, timezone
import json
import logging
import time
from typing import Literal, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse
import redis.asyncio as aioredis
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.redis import get_redis
from app.models.cognitive import (
    AttemptLog,
    LearnerBktState,
    LearnerDiagnosticEvent,
    LearnerDoubt,
    MentorInteractionLog,
    UserSkillState,
)
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.models.user import User
from app.schemas.cognitive import (
    CognitiveOverviewResponse,
    CognitiveStateResponse,
    ErrorPatternItem,
    MentorChatRequest,
    MentorChatResponse,
    MentorPersonaResponse,
    MentorPersonaUpdateRequest,
    MentorTtsRequest,
    OpenDoubtItem,
    SpeechScriptRequest,
    SpeechScriptResponse,
)
from app.services.attempt_evaluator import fetch_cached_suspected_pitfall
from app.services.bkt_engine import compute_effective_mastery, default_error_counts
from app.services.domain_types import (
    ConceptType,
    ErrorTag,
    MentorMode,
    PedagogyStrategy,
    PersonaId,
    SkillEdgeInput,
    SkillNodeInput,
)
from app.services.skill_tree_engine import compute_skill_tree
from app.services.doubt_extractor import extract_and_store_doubt
from app.services.error_classifier import classify_error
from app.services.learner_profile import (
    fetch_cross_concept_profile,
    normalize_empirical_strategy,
    select_optimal_strategy,
    to_legacy_pedagogy,
)
from app.services.cognitive_pipeline import process_diagnostic_event
from app.services.mentor_service import (
    DualOutputStreamSplitter,
    MentorLLMClient,
    SPOKEN_SCRIPT_DELIMITER,
    SpokenSentenceStreamSplitter,
)
from app.services.mistake_classifier import (
    detect_comprehension_confirmation,
    detect_confusion_signal,
    resolve_pending_comprehension,
)
from app.services.teaching_bandit import (
    build_context_key,
    select_teaching_strategy,
)
from app.services.prompt_compiler import (
    compile_spoken_teacher_prompt,
    compile_whiteboard_prompt,
)
from app.services.solution_guard import inspect_coach_response
from app.services.tts_service import synthesize_speech_wav
from app.services.state_mapper import (
    get_bkt_state_or_default,
    to_concept_snapshot,
    to_learner_snapshot,
)

mentor_router = APIRouter()
logger = logging.getLogger(__name__)

_MENTOR_RATE_LIMIT_MAX = 30
_MENTOR_RATE_LIMIT_WINDOW_SEC = 60.0
_mentor_memory_buckets: dict[str, deque[float]] = defaultdict(deque)
_mentor_rate_lock = asyncio.Lock()


async def rate_limit_mentor(
    request: Request,
    redis_client: aioredis.Redis = Depends(get_redis),
) -> None:
    """Sliding-window rate guard: max 30 mentor chat calls per 60s per client."""
    client_host = request.client.host if request.client else "unknown"
    key = f"codemon:rl:mentor:{client_host}"
    now = time.time()
    cutoff = now - _MENTOR_RATE_LIMIT_WINDOW_SEC

    try:
        pipe = redis_client.pipeline(transaction=True)
        pipe.zremrangebyscore(key, 0, cutoff)
        pipe.zcard(key)
        pipe.zadd(key, {f"{now}:{uuid4().hex}": now})
        pipe.expire(key, int(_MENTOR_RATE_LIMIT_WINDOW_SEC) + 5)
        results = await pipe.execute()
        if int(results[1]) >= _MENTOR_RATE_LIMIT_MAX:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Mentor chat rate limit exceeded (max 30 per 60s)",
            )
        return
    except HTTPException:
        raise
    except Exception:
        async with _mentor_rate_lock:
            bucket = _mentor_memory_buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= _MENTOR_RATE_LIMIT_MAX:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Mentor chat rate limit exceeded (max 30 per 60s)",
                )
            bucket.append(now)


def _extract_problem_summary(prompt_markdown: str) -> str:
    """Return a concise single-line summary from a question's prompt_markdown."""
    for line in prompt_markdown.splitlines():
        cleaned = line.strip()
        if cleaned and not cleaned.startswith("#"):
            return cleaned[:160]
    return ""


async def _build_bandit_directives(
    db: AsyncSession,
    user_id: UUID,
    concept_slug: str,
    cross_profile,
) -> tuple[str, str, dict[str, object]]:
    """Select bandit strategy (excluding immediately missed modality) and compile Strong-Suit directives."""
    all_skills = list(
        (
            await db.execute(
                select(UserSkillState).where(UserSkillState.user_id == user_id)
            )
        ).scalars().all()
    )
    concept_skills = [s for s in all_skills if s.concept_slug == concept_slug]
    recent_events = list(
        (
            await db.execute(
                select(LearnerDiagnosticEvent)
                .where(
                    LearnerDiagnosticEvent.user_id == user_id,
                    LearnerDiagnosticEvent.concept_slug == concept_slug,
                )
                .order_by(LearnerDiagnosticEvent.created_at.desc())
                .limit(12)
            )
        ).scalars().all()
    )

    context_key = build_context_key(concept_slug, recent_events, concept_skills)
    exclude_strategy: str | None = None
    latest_teach = next(
        (e for e in recent_events if e.source_mode == "mentor_teach"), None
    )
    if (
        latest_teach is not None
        and latest_teach.outcome == "comprehension_miss"
        and latest_teach.strategy_used
    ):
        exclude_strategy = latest_teach.strategy_used

    chosen_strategy, _, _ = await select_teaching_strategy(
        db,
        user_id,
        context_key,
        exclude_strategy=exclude_strategy,
    )

    strong_anchors = [
        s.skill_tag
        for s in sorted(
            (s for s in all_skills if s.classification == "strong_suit"),
            key=lambda s: (-float(s.theta or 0.0), s.skill_tag),
        )[:2]
    ]
    weak_mistakes: list[str] = []
    for ev in recent_events:
        if ev.error_category and len(weak_mistakes) < 2:
            tag = (ev.skill_tags or [f"{concept_slug}:core"])[0]
            lbl = ev.misconception_label or ev.error_category
            weak_mistakes.append(
                f"{tag} ({ev.error_category}: {lbl} in {ev.source_mode})"
            )
    if cross_profile is not None:
        for d_tag, d_sum in getattr(cross_profile, "open_doubts", []) or []:
            if d_tag == "prerequisite_doubt" and len(weak_mistakes) < 3:
                weak_mistakes.append(f"prerequisite_doubt: {d_sum[:80]}")

    directives: dict[str, object] = {
        "chosen_strategy": chosen_strategy,
        "context_key": context_key,
        "exclude_strategy": exclude_strategy,
        "strong_suit_anchors": strong_anchors,
        "active_weaknesses_and_mistakes": weak_mistakes,
    }
    return chosen_strategy, context_key, directives


async def _persist_interaction(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    user_id: UUID,
    concept_node_id: UUID,
    default_p_l0: float,
    language: str,
    mode: MentorMode,
    persona_used: PersonaId = "study_buddy",
    strategy_used: str,
    user_message: str,
    code_snapshot: str | None,
    stderr_snapshot: str | None,
    classified_error_tag: ErrorTag | None,
    compiled_system_prompt: str,
    assistant_response: str,
    p_mastery_snapshot: float,
    leak_guard_triggered: bool = False,
    question_id: str | None = None,
    context_key: str | None = None,
) -> UUID:
    """Persist MentorInteractionLog and (in coach mode) update last_strategy_used."""
    async with session_factory() as session:
        async with session.begin():
            if mode == "teach":
                await session.execute(
                    update(MentorInteractionLog)
                    .where(
                        MentorInteractionLog.user_id == user_id,
                        MentorInteractionLog.concept_node_id == concept_node_id,
                        MentorInteractionLog.mode == "teach",
                        MentorInteractionLog.comprehension_pending.is_(True),
                    )
                    .values(comprehension_pending=False)
                )
            log = MentorInteractionLog(
                user_id=user_id,
                concept_node_id=concept_node_id,
                question_id=question_id,
                language=language,
                mode=mode,
                persona_used=persona_used,
                strategy_used=strategy_used,
                context_key=context_key,
                comprehension_pending=(mode == "teach"),
                leak_guard_triggered=leak_guard_triggered,
                user_message=user_message,
                code_snapshot=code_snapshot,
                stderr_snapshot=stderr_snapshot,
                classified_error_tag=classified_error_tag,
                compiled_system_prompt=compiled_system_prompt,
                assistant_response=assistant_response,
                p_mastery_snapshot=p_mastery_snapshot,
                created_at=datetime.now(timezone.utc),
            )
            session.add(log)
            await session.flush()
            log_id = log.id

            if mode == "coach":
                legacy_strategy = to_legacy_pedagogy(strategy_used)
                ensure_stmt = (
                    pg_insert(LearnerBktState)
                    .values(
                        user_id=user_id,
                        concept_node_id=concept_node_id,
                        p_mastery=default_p_l0,
                        error_taxonomy_counts=default_error_counts(),
                    )
                    .on_conflict_do_nothing(
                        index_elements=["user_id", "concept_node_id"]
                    )
                )
                await session.execute(ensure_stmt)

                update_stmt = (
                    update(LearnerBktState)
                    .where(
                        LearnerBktState.user_id == user_id,
                        LearnerBktState.concept_node_id == concept_node_id,
                    )
                    .values(last_strategy_used=legacy_strategy)
                )
                await session.execute(update_stmt)

    return log_id


@mentor_router.post(
    "/cognitive/evaluate-attempt",
    tags=["cognitive"],
)
async def evaluate_attempt() -> None:
    """Reject client-trusted BKT evaluation; grading requires server-side sandbox execution."""
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="Client-trusted evaluation is disabled; submit code via POST /api/v1/workspace/submit.",
    )


@mentor_router.patch(
    "/mentor/persona",
    response_model=MentorPersonaResponse,
    tags=["mentor"],
)
async def update_mentor_persona(
    payload: MentorPersonaUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MentorPersonaResponse:
    """Persist the authenticated learner's preferred AI Mentor teaching persona."""
    await db.execute(
        update(User)
        .where(User.id == current_user.id)
        .values(mentor_persona=payload.persona)
    )
    await db.commit()
    return MentorPersonaResponse(persona=payload.persona)


@mentor_router.post(
    "/mentor/tts",
    tags=["mentor"],
)
async def synthesize_mentor_tts(payload: MentorTtsRequest) -> Response:
    """Synthesize expressive local Pocket TTS neural WAV audio for the active mentor persona."""
    try:
        audio_bytes = await synthesize_speech_wav(
            payload.text, persona=payload.persona
        )
    except Exception as exc:
        logger.exception(
            "POST /api/v1/mentor/tts failed for persona=%s", payload.persona
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Neural TTS service unavailable: {exc}",
        ) from exc

    return Response(content=audio_bytes, media_type="audio/wav")


@mentor_router.post(
    "/mentor/speech-script",
    response_model=SpeechScriptResponse,
    tags=["mentor"],
    dependencies=[Depends(rate_limit_mentor)],
)
async def generate_mentor_speech_script(
    payload: SpeechScriptRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
) -> SpeechScriptResponse:
    """Generate an ephemeral conversational spoken script (never persisted in MentorInteractionLog)."""
    concept = (
        await db.execute(
            select(ConceptNode).where(ConceptNode.slug == payload.concept_slug)
        )
    ).scalar_one_or_none()
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Concept not found"
        )

    resolved_user_id = payload.user_id or (
        current_user.id if current_user is not None else None
    )
    concept_snapshot = to_concept_snapshot(concept)
    if resolved_user_id is not None:
        state = await get_bkt_state_or_default(db, resolved_user_id, concept)
        learner_snapshot = to_learner_snapshot(state)
        cross_profile = await fetch_cross_concept_profile(db, resolved_user_id, concept)
    else:
        dummy_state = LearnerBktState(
            user_id=uuid4(),
            concept_node_id=concept.id,
            p_mastery=float(concept.bkt_p_l0),
            error_taxonomy_counts=default_error_counts(),
            consecutive_failures=0,
            valid_attempts_count=0,
            preferred_pedagogy="analogy_first",
        )
        learner_snapshot = to_learner_snapshot(dummy_state)
        cross_profile = None

    reference_solutions: list[tuple[str, str]] = []
    if payload.mode == "coach":
        if payload.question_id is not None:
            q_obj = (
                await db.execute(
                    select(Question).where(Question.id == str(payload.question_id))
                )
            ).scalar_one_or_none()
            if q_obj is not None:
                ref_code = (q_obj.reference_solution_json or {}).get(payload.language)
                if ref_code:
                    reference_solutions.append((q_obj.title, ref_code))
        if not reference_solutions:
            q_rows = (
                await db.execute(
                    select(Question).where(Question.concept_node_id == concept.id)
                )
            ).scalars().all()
            for q_obj in q_rows:
                ref_code = (q_obj.reference_solution_json or {}).get(payload.language)
                if ref_code:
                    reference_solutions.append((q_obj.title, ref_code))

    spoken_directives: dict[str, object] | None = None
    if resolved_user_id is not None:
        _, _, spoken_directives = await _build_bandit_directives(
            db, resolved_user_id, concept.slug, cross_profile
        )

    spoken_prompt = compile_spoken_teacher_prompt(
        concept=concept_snapshot,
        state=learner_snapshot,
        language=payload.language,
        code_snapshot=payload.editor_code or None,
        stderr_snapshot=None,
        active_error_tag=learner_snapshot.last_error_tag,
        video_context=None,
        mode=payload.mode,
        cross_profile=cross_profile,
        persona=payload.persona,
        assistant_reply=payload.assistant_reply,
        trace_summary=payload.trace_summary,
        pedagogical_directives=spoken_directives,
    )

    mentor_client: MentorLLMClient = request.app.state.mentor_client
    try:
        raw_script = await mentor_client.complete_spoken_script(
            system_prompt=spoken_prompt,
            user_message=payload.user_message,
            concept_title=concept.title,
            mode=payload.mode,
            max_tokens=900,
        )
    except Exception as exc:
        status_code = getattr(exc, "status_code", None)
        logger.warning(
            "POST /api/v1/mentor/speech-script upstream error (status=%s, type=%s): %s",
            status_code,
            type(exc).__name__,
            exc,
        )
        # Degrade gracefully instead of crashing the UI with 502 when OmniRoute is unreachable
        raw_script = (payload.assistant_reply or "").strip()
        if not raw_script:
            return SpeechScriptResponse(
                sentences=[],
                full_script="",
                persona=payload.persona,
            )

    guarded_script = raw_script
    if payload.mode == "coach" and reference_solutions:
        for q_title, ref_code in reference_solutions:
            verdict = inspect_coach_response(
                guarded_script,
                ref_code,
                payload.language,
                error_tag=learner_snapshot.last_error_tag,
                question_title=q_title,
            )
            if verdict.leaked:
                guarded_script = verdict.sanitized_text

    splitter = SpokenSentenceStreamSplitter()
    sentences = splitter.feed(guarded_script) + splitter.flush()
    full_script = " ".join(sentences).strip()
    return SpeechScriptResponse(
        sentences=sentences,
        full_script=full_script,
        persona=payload.persona,
    )


@mentor_router.post(
    "/mentor/chat",
    tags=["mentor"],
    dependencies=[Depends(rate_limit_mentor)],
)
async def mentor_chat(
    payload: MentorChatRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
):
    """Compile adaptive XML system prompt and stream or return mentor guidance."""
    user = (
        await db.execute(select(User).where(User.id == payload.user_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    concept = (
        await db.execute(
            select(ConceptNode).where(ConceptNode.slug == payload.concept_slug)
        )
    ).scalar_one_or_none()
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Concept not found"
        )

    active_persona: PersonaId = cast(
        PersonaId,
        payload.persona or getattr(user, "mentor_persona", None) or "study_buddy",
    )
    if payload.persona is not None and payload.persona != user.mentor_persona:
        user.mentor_persona = payload.persona
        await db.commit()

    # Check if learner's message resolves a pending mentor_teach comprehension check
    if detect_confusion_signal(payload.message):
        comp_event = await resolve_pending_comprehension(
            db,
            user_id=user.id,
            concept_node_id=concept.id,
            concept_slug=concept.slug,
            passed=False,
            evidence=payload.message[:200],
        )
        if comp_event is not None:
            await process_diagnostic_event(db, comp_event)
            await db.commit()
    elif detect_comprehension_confirmation(payload.message):
        comp_event = await resolve_pending_comprehension(
            db,
            user_id=user.id,
            concept_node_id=concept.id,
            concept_slug=concept.slug,
            passed=True,
        )
        if comp_event is not None:
            await process_diagnostic_event(db, comp_event)
            await db.commit()

    state = await get_bkt_state_or_default(db, user.id, concept)
    p_mastery_snapshot = float(state.p_mastery)
    learner_snapshot = to_learner_snapshot(state)
    concept_snapshot = to_concept_snapshot(concept)
    concept_id = concept.id
    concept_slug = concept.slug
    concept_title = concept.title
    concept_type = concept.concept_type
    default_p_l0 = float(concept.bkt_p_l0)

    cross_profile = await fetch_cross_concept_profile(db, user.id, concept)
    practice_problems: list[tuple[str, str]] | None = None
    strategy_used: str = str(state.preferred_pedagogy)
    reference_solutions: list[tuple[str, str]] = []

    if payload.mode == "teach":
        strategy_used = cross_profile.best_pedagogy
        questions = (
            await db.execute(
                select(Question)
                .where(Question.concept_node_id == concept.id)
                .order_by(Question.difficulty.asc(), Question.id.asc())
            )
        ).scalars().all()
        practice_problems = [
            (q.title, _extract_problem_summary(q.prompt_markdown))
            for q in questions
        ]
    else:
        coach_history_logs = (
            await db.execute(
                select(MentorInteractionLog)
                .where(
                    MentorInteractionLog.user_id == user.id,
                    MentorInteractionLog.mode == "coach",
                )
                .order_by(MentorInteractionLog.created_at.asc())
            )
        ).scalars().all()
        decision = select_optimal_strategy(
            interaction_logs=list(coach_history_logs),
            error_taxonomy_counts=dict(state.error_taxonomy_counts or {}),
            default_strategy=normalize_empirical_strategy(str(state.preferred_pedagogy)),
        )
        strategy_used = decision.recommended_strategy

        if payload.question_id:
            q_obj = (
                await db.execute(
                    select(Question).where(Question.id == payload.question_id)
                )
            ).scalar_one_or_none()
            if q_obj is not None:
                ref_code = (q_obj.reference_solution_json or {}).get(payload.language)
                if ref_code:
                    reference_solutions.append((q_obj.title, ref_code))
        else:
            q_rows = (
                await db.execute(
                    select(Question).where(Question.concept_node_id == concept.id)
                )
            ).scalars().all()
            for q_obj in q_rows:
                ref_code = (q_obj.reference_solution_json or {}).get(payload.language)
                if ref_code:
                    reference_solutions.append((q_obj.title, ref_code))

    active_error_tag: ErrorTag | None = (
        classify_error(
            language=payload.language,
            phase=payload.phase,
            exit_code=(
                payload.exit_code
                if payload.exit_code is not None
                else (1 if payload.stderr_snapshot else 0)
            ),
            stderr=payload.stderr_snapshot or "",
            passed=False,
        )
        if payload.stderr_snapshot
        else None
    )

    suspected_pitfall = await fetch_cached_suspected_pitfall(
        redis_client, payload.user_id, concept.slug
    )
    if suspected_pitfall is not None:
        cross_profile.suspected_pitfall = suspected_pitfall

    bandit_strategy, bandit_context_key, pedagogical_directives = (
        await _build_bandit_directives(db, user.id, concept.slug, cross_profile)
    )
    if payload.mode == "teach":
        strategy_used = bandit_strategy

    compiled_system_prompt = compile_whiteboard_prompt(
        concept=concept_snapshot,
        state=learner_snapshot,
        language=payload.language,
        code_snapshot=payload.code_snapshot,
        stderr_snapshot=payload.stderr_snapshot,
        active_error_tag=active_error_tag,
        video_context=payload.video_context,
        mode=payload.mode,
        concept_type=concept_type,
        cross_profile=cross_profile,
        practice_problems=practice_problems,
        recommended_strategy=strategy_used if payload.mode == "coach" else None,
        persona=active_persona,
        spoken_context=payload.spoken_context,
        suspected_pitfall=suspected_pitfall,
        pedagogical_directives=pedagogical_directives,
        include_spoken_script=payload.include_spoken_script,
    )

    mentor_client: MentorLLMClient = request.app.state.mentor_client
    session_factory: async_sessionmaker[AsyncSession] = (
        request.app.state.session_factory
    )
    max_tokens = None
    history_turns: list[tuple[Literal["user", "assistant"], str]] = [
        (turn.role, turn.content) for turn in payload.history[-8:]
    ]

    def _apply_solution_guard(raw_text: str) -> tuple[str, bool]:
        if payload.mode != "coach" or not reference_solutions:
            return raw_text, False
        cur_text = raw_text
        any_leaked = False
        for q_title, ref_code in reference_solutions:
            verdict = inspect_coach_response(
                cur_text,
                ref_code,
                payload.language,
                error_tag=active_error_tag,
                question_title=q_title,
            )
            if verdict.leaked:
                any_leaked = True
                cur_text = verdict.sanitized_text
        return cur_text, any_leaked

    if not payload.stream:
        try:
            raw_response = await mentor_client.complete_chat(
                system_prompt=compiled_system_prompt,
                user_message=payload.message,
                strategy=strategy_used,
                concept_title=concept_title,
                mode=payload.mode,
                history=history_turns,
                max_tokens=max_tokens,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Mentor LLM upstream error: {exc}",
            ) from exc

        if payload.include_spoken_script and SPOKEN_SCRIPT_DELIMITER in raw_response:
            raw_response = raw_response.split(SPOKEN_SCRIPT_DELIMITER, 1)[0].rstrip()
        assistant_response, leak_guard_triggered = _apply_solution_guard(raw_response)

        log_id = await _persist_interaction(
            session_factory,
            user_id=payload.user_id,
            concept_node_id=concept_id,
            default_p_l0=default_p_l0,
            language=payload.language,
            mode=payload.mode,
            persona_used=active_persona,
            strategy_used=strategy_used,
            user_message=payload.message,
            code_snapshot=payload.code_snapshot,
            stderr_snapshot=payload.stderr_snapshot,
            classified_error_tag=active_error_tag,
            compiled_system_prompt=compiled_system_prompt,
            assistant_response=assistant_response,
            p_mastery_snapshot=p_mastery_snapshot,
            leak_guard_triggered=leak_guard_triggered,
            question_id=payload.question_id,
            context_key=bandit_context_key,
        )
        background_tasks.add_task(
            extract_and_store_doubt,
            session_factory,
            payload.user_id,
            concept_id,
            payload.message,
            log_id,
            concept_title=concept_title,
            concept_slug=concept_slug,
            active_error_tag=active_error_tag,
            llm_client=mentor_client,
        )

        return MentorChatResponse(
            concept_slug=concept_slug,
            mode=payload.mode,
            persona_used=active_persona,
            strategy_used=strategy_used,
            classified_error_tag=active_error_tag,
            assistant_response=assistant_response,
            leak_guard_triggered=leak_guard_triggered,
        )

    persisted_ref: dict[str, UUID | None] = {"log_id": None}

    async def _run_doubt_extraction() -> None:
        if persisted_ref["log_id"] is not None:
            await extract_and_store_doubt(
                session_factory,
                payload.user_id,
                concept_id,
                payload.message,
                persisted_ref["log_id"],
                concept_title=concept_title,
                concept_slug=concept_slug,
                active_error_tag=active_error_tag,
                llm_client=mentor_client,
            )

    background_tasks.add_task(_run_doubt_extraction)

    async def event_generator():
        screen_parts: list[str] = []
        completed = False
        dual_splitter = DualOutputStreamSplitter() if payload.include_spoken_script else None
        raw_spoken = ""
        try:
            async for chunk in mentor_client.stream_chat(
                system_prompt=compiled_system_prompt,
                user_message=payload.message,
                strategy=strategy_used,
                concept_title=concept_title,
                mode=payload.mode,
                history=history_turns,
                max_tokens=max_tokens,
            ):
                if dual_splitter is not None:
                    for visual_chunk in dual_splitter.feed(chunk):
                        screen_parts.append(visual_chunk)
                        yield (
                            "data: "
                            + json.dumps({"type": "token", "content": visual_chunk, "delta": visual_chunk})
                            + "\n\n"
                        )
                else:
                    screen_parts.append(chunk)
                    yield (
                        "data: "
                        + json.dumps({"type": "token", "content": chunk, "delta": chunk})
                        + "\n\n"
                    )

            if dual_splitter is not None:
                rem_visual, raw_spoken = dual_splitter.flush()
                for visual_chunk in rem_visual:
                    screen_parts.append(visual_chunk)
                    yield (
                        "data: "
                        + json.dumps({"type": "token", "content": visual_chunk, "delta": visual_chunk})
                        + "\n\n"
                    )

            raw_screen = "".join(screen_parts)
            assistant_response, leak_guard_triggered = _apply_solution_guard(
                raw_screen
            )
            if leak_guard_triggered:
                yield (
                    "data: "
                    + json.dumps(
                        {
                            "type": "guardrail",
                            "leak_guard_triggered": True,
                            "sanitized_content": assistant_response,
                        }
                    )
                    + "\n\n"
                )

            log_id = await asyncio.shield(
                _persist_interaction(
                    session_factory,
                    user_id=payload.user_id,
                    concept_node_id=concept_id,
                    default_p_l0=default_p_l0,
                    language=payload.language,
                    mode=payload.mode,
                    persona_used=active_persona,
                    strategy_used=strategy_used,
                    user_message=payload.message,
                    code_snapshot=payload.code_snapshot,
                    stderr_snapshot=payload.stderr_snapshot,
                    classified_error_tag=active_error_tag,
                    compiled_system_prompt=compiled_system_prompt,
                    assistant_response=assistant_response,
                    p_mastery_snapshot=p_mastery_snapshot,
                    leak_guard_triggered=leak_guard_triggered,
                    question_id=payload.question_id,
                    context_key=bandit_context_key,
                )
            )
            persisted_ref["log_id"] = log_id
            if payload.include_spoken_script and raw_spoken.strip():
                guarded_spoken, _ = _apply_solution_guard(raw_spoken)
                spoken_splitter = SpokenSentenceStreamSplitter()
                spoken_sentences = spoken_splitter.feed(guarded_spoken) + spoken_splitter.flush()
                cleaned_script = " ".join(spoken_sentences).strip()
                if cleaned_script:
                    yield (
                        "data: "
                        + json.dumps(
                            {
                                "type": "speech_script",
                                "script": cleaned_script,
                                "sentences": spoken_sentences,
                            }
                        )
                        + "\n\n"
                    )
            completed = True
            yield "data: [DONE]\n\n"
        except Exception as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc)})}\n\n"
            return
        finally:
            if not completed:
                pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        background=background_tasks,
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@mentor_router.get(
    "/cognitive/state/{user_id}/{concept_slug}",
    response_model=CognitiveStateResponse,
    tags=["cognitive"],
)
async def get_cognitive_state(
    user_id: UUID,
    concept_slug: str,
    db: AsyncSession = Depends(get_db),
) -> CognitiveStateResponse:
    """Read-only telemetry endpoint returning current BKT and error taxonomy state."""
    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    concept = (
        await db.execute(
            select(ConceptNode).where(ConceptNode.slug == concept_slug)
        )
    ).scalar_one_or_none()
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Concept not found"
        )

    now = datetime.now(timezone.utc)
    state = await get_bkt_state_or_default(db, user.id, concept)
    raw_mastery = round(float(state.p_mastery), 4)
    effective_mastery = compute_effective_mastery(
        raw_mastery, state.last_practiced_at, now=now
    )
    transfer_passes = int(getattr(state, "transfer_passes_count", 0) or 0)
    has_earned = (
        raw_mastery >= concept.mastery_threshold
        and state.valid_attempts_count >= 4
        and transfer_passes >= 1
    )
    needs_calibration = has_earned and effective_mastery < 0.75
    is_mastered = has_earned and effective_mastery >= 0.75

    days_since: int | None = None
    if state.last_practiced_at is not None:
        practiced_utc = (
            state.last_practiced_at
            if state.last_practiced_at.tzinfo is not None
            else state.last_practiced_at.replace(tzinfo=timezone.utc)
        )
        days_since = max(0, int((now - practiced_utc).total_seconds() // 86400))

    last_attempt = (
        await db.execute(
            select(AttemptLog.is_suspicious_paste)
            .where(
                AttemptLog.user_id == user.id,
                AttemptLog.concept_node_id == concept.id,
            )
            .order_by(AttemptLog.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    return CognitiveStateResponse(
        user_id=user.id,
        concept_slug=concept.slug,
        p_mastery=effective_mastery,
        mastery_threshold=concept.mastery_threshold,
        is_mastered=is_mastered,
        preferred_pedagogy=cast(PedagogyStrategy, state.preferred_pedagogy),
        consecutive_failures=state.consecutive_failures,
        valid_attempts_count=state.valid_attempts_count,
        error_taxonomy_counts=dict(state.error_taxonomy_counts),
        last_error_tag=cast(ErrorTag | None, state.last_error_tag),
        last_strategy_used=cast(
            PedagogyStrategy | None, state.last_strategy_used
        ),
        last_strategy_helped=state.last_strategy_helped,
        raw_mastery=raw_mastery,
        effective_mastery=effective_mastery,
        transfer_passes_count=transfer_passes,
        needs_calibration=needs_calibration,
        days_since_last_practice=days_since,
        is_suspicious_last_attempt=bool(last_attempt) if last_attempt is not None else False,
    )


@mentor_router.get(
    "/cognitive/overview/{user_id}",
    response_model=CognitiveOverviewResponse,
    tags=["cognitive"],
)
async def get_cognitive_overview(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> CognitiveOverviewResponse:
    """Read-only overview of learner mastery, error patterns, open doubts, and next focus."""
    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    concepts = (
        await db.execute(
            select(ConceptNode).order_by(
                ConceptNode.difficulty_tier.asc(), ConceptNode.slug.asc()
            )
        )
    ).scalars().all()
    edges = (await db.execute(select(PrerequisiteEdge))).scalars().all()
    bkt_states = (
        await db.execute(
            select(LearnerBktState).where(LearnerBktState.user_id == user_id)
        )
    ).scalars().all()
    bkt_by_concept = {s.concept_node_id: s for s in bkt_states}
    concept_by_id = {c.id: c for c in concepts}

    now = datetime.now(timezone.utc)
    node_inputs: list[SkillNodeInput] = []
    mastery_sum = 0.0
    error_totals: dict[str, int] = {}

    for concept in concepts:
        state = bkt_by_concept.get(concept.id)
        raw_mastery = (
            float(state.p_mastery) if state is not None else float(concept.bkt_p_l0)
        )
        effective_mastery = compute_effective_mastery(
            raw_mastery,
            state.last_practiced_at if state is not None else None,
            now=now,
        )
        mastery_sum += effective_mastery
        if state is not None and state.error_taxonomy_counts:
            for tag, count in state.error_taxonomy_counts.items():
                if count > 0:
                    error_totals[tag] = error_totals.get(tag, 0) + int(count)

        node_inputs.append(
            SkillNodeInput(
                id=str(concept.id),
                slug=concept.slug,
                title=concept.title,
                description=concept.description,
                concept_type=cast(ConceptType, concept.concept_type),
                difficulty_tier=concept.difficulty_tier,
                mastery_threshold=float(concept.mastery_threshold),
                p_mastery=effective_mastery,
                raw_mastery=raw_mastery,
                effective_mastery=effective_mastery,
                valid_attempts_count=(
                    int(state.valid_attempts_count) if state is not None else 0
                ),
                transfer_passes_count=(
                    int(state.transfer_passes_count) if state is not None else 0
                ),
                preferred_pedagogy=cast(
                    PedagogyStrategy,
                    state.preferred_pedagogy if state is not None else "analogy_first",
                ),
            )
        )

    edge_inputs = [
        SkillEdgeInput(
            parent_node_id=str(e.parent_node_id),
            child_node_id=str(e.child_node_id),
        )
        for e in edges
    ]
    computed_nodes = compute_skill_tree(
        node_inputs,
        edge_inputs,
        unlock_all=settings.CODEMON_UNLOCK_ALL_NODES,
    )

    total_concepts = len(concepts)
    average_mastery = (mastery_sum / total_concepts) if total_concepts > 0 else 0.0
    mastered_count = sum(1 for n in computed_nodes if n.status == "MASTERED")

    top_errors = [
        ErrorPatternItem(tag=tag, count=count)
        for tag, count in sorted(
            error_totals.items(), key=lambda kv: (-kv[1], kv[0])
        )[:4]
    ]

    open_doubts = (
        await db.execute(
            select(LearnerDoubt)
            .where(
                LearnerDoubt.user_id == user_id,
                func.lower(LearnerDoubt.status) == "open",
            )
            .order_by(LearnerDoubt.created_at.desc())
        )
    ).scalars().all()

    recent_doubts: list[OpenDoubtItem] = []
    for doubt in open_doubts[:3]:
        c = concept_by_id.get(doubt.concept_node_id)
        if c is None:
            continue
        recent_doubts.append(
            OpenDoubtItem(
                doubt_id=doubt.id,
                concept_slug=c.slug,
                concept_title=c.title,
                doubt_tag=doubt.doubt_tag,
                summary=doubt.summary,
                doubt_summary=doubt.summary,
                category=doubt.category,
                linked_error_tag=doubt.linked_error_tag,
                confidence=float(doubt.confidence),
                status=doubt.status.lower(),
            )
        )

    recommended = next(
        (n for n in computed_nodes if n.status == "UNLOCKED"),
        computed_nodes[0] if computed_nodes else None,
    )

    return CognitiveOverviewResponse(
        user_id=user.id,
        username=user.username,
        elo_rating=user.elo_rating,
        streak_days=user.streak_days,
        average_mastery=round(average_mastery, 4),
        mastered_count=mastered_count,
        total_concepts=total_concepts,
        top_error_patterns=top_errors,
        open_doubts_count=len(open_doubts),
        recent_doubts=recent_doubts,
        recommended_concept_slug=recommended.slug if recommended else "",
        recommended_concept_title=recommended.title if recommended else "",
    )
