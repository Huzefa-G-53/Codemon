import asyncio
from collections import defaultdict, deque
from datetime import datetime, timezone
import json
import time
from typing import Literal, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
import redis.asyncio as aioredis
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import get_db
from app.core.redis import get_redis
from app.models.cognitive import LearnerBktState, LearnerDoubt, MentorInteractionLog
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.models.user import User
from app.schemas.cognitive import (
    CognitiveOverviewResponse,
    CognitiveStateResponse,
    ErrorPatternItem,
    EvaluateAttemptRequest,
    EvaluateAttemptResponse,
    MentorChatRequest,
    MentorChatResponse,
    OpenDoubtItem,
)
from app.services.attempt_evaluator import record_evaluated_attempt
from app.services.bkt_engine import default_error_counts
from app.services.domain_types import (
    ConceptType,
    ErrorTag,
    MentorMode,
    PedagogyStrategy,
    SkillEdgeInput,
    SkillNodeInput,
)
from app.services.skill_tree_engine import compute_skill_tree
from app.services.doubt_extractor import extract_and_store_doubt
from app.services.error_classifier import classify_error
from app.services.learner_profile import fetch_cross_concept_profile
from app.services.mentor_service import MentorLLMClient
from app.services.prompt_compiler import compile_mentor_system_prompt
from app.services.state_mapper import (
    get_bkt_state_or_default,
    to_concept_snapshot,
    to_learner_snapshot,
)

mentor_router = APIRouter()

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


async def _persist_interaction(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    user_id: UUID,
    concept_node_id: UUID,
    default_p_l0: float,
    language: str,
    mode: MentorMode,
    strategy_used: PedagogyStrategy,
    user_message: str,
    code_snapshot: str | None,
    stderr_snapshot: str | None,
    classified_error_tag: ErrorTag | None,
    compiled_system_prompt: str,
    assistant_response: str,
    p_mastery_snapshot: float,
) -> UUID:
    """Persist MentorInteractionLog and (in coach mode) update last_strategy_used."""
    async with session_factory() as session:
        async with session.begin():
            log = MentorInteractionLog(
                user_id=user_id,
                concept_node_id=concept_node_id,
                language=language,
                mode=mode,
                strategy_used=strategy_used,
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
                    .values(last_strategy_used=strategy_used)
                )
                await session.execute(update_stmt)

    return log_id


@mentor_router.post(
    "/cognitive/evaluate-attempt",
    response_model=EvaluateAttemptResponse,
    tags=["cognitive"],
)
async def evaluate_attempt(
    payload: EvaluateAttemptRequest,
    db: AsyncSession = Depends(get_db),
) -> EvaluateAttemptResponse:
    """Evaluate a code submission, update BKT & error taxonomy, and log the attempt."""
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

    question = (
        await db.execute(
            select(Question).where(
                Question.id == payload.question_id,
                Question.concept_node_id == concept.id,
            )
        )
    ).scalar_one_or_none()
    if question is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Question not found"
        )

    return await record_evaluated_attempt(
        db=db,
        user_id=user.id,
        concept=concept,
        question=question,
        language=payload.language,
        phase=payload.phase,
        source_code=payload.source_code,
        exit_code=payload.exit_code,
        stderr=payload.stderr,
        timed_out=payload.timed_out,
        passed=payload.passed,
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

    state = await get_bkt_state_or_default(db, user.id, concept)
    p_mastery_snapshot = float(state.p_mastery)
    learner_snapshot = to_learner_snapshot(state)
    concept_snapshot = to_concept_snapshot(concept)
    concept_id = concept.id
    concept_slug = concept.slug
    concept_title = concept.title
    concept_type = concept.concept_type
    default_p_l0 = float(concept.bkt_p_l0)

    cross_profile = None
    practice_problems: list[tuple[str, str]] | None = None
    strategy_used = cast(PedagogyStrategy, state.preferred_pedagogy)

    if payload.mode == "teach":
        cross_profile = await fetch_cross_concept_profile(db, user.id, concept)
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

    compiled_system_prompt = compile_mentor_system_prompt(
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
    )

    mentor_client: MentorLLMClient = request.app.state.mentor_client
    session_factory: async_sessionmaker[AsyncSession] = (
        request.app.state.session_factory
    )
    max_tokens = None
    history_turns: list[tuple[Literal["user", "assistant"], str]] = [
        (turn.role, turn.content) for turn in payload.history[-8:]
    ]

    if not payload.stream:
        try:
            assistant_response = await mentor_client.complete_chat(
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

        log_id = await _persist_interaction(
            session_factory,
            user_id=payload.user_id,
            concept_node_id=concept_id,
            default_p_l0=default_p_l0,
            language=payload.language,
            mode=payload.mode,
            strategy_used=strategy_used,
            user_message=payload.message,
            code_snapshot=payload.code_snapshot,
            stderr_snapshot=payload.stderr_snapshot,
            classified_error_tag=active_error_tag,
            compiled_system_prompt=compiled_system_prompt,
            assistant_response=assistant_response,
            p_mastery_snapshot=p_mastery_snapshot,
        )
        background_tasks.add_task(
            extract_and_store_doubt,
            session_factory,
            payload.user_id,
            concept_id,
            payload.message,
            log_id,
        )

        return MentorChatResponse(
            concept_slug=concept_slug,
            mode=payload.mode,
            strategy_used=strategy_used,
            classified_error_tag=active_error_tag,
            assistant_response=assistant_response,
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
            )

    background_tasks.add_task(_run_doubt_extraction)

    async def event_generator():
        chunks: list[str] = []
        completed = False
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
                chunks.append(chunk)
                yield f"data: {json.dumps({'delta': chunk})}\n\n"

            assistant_response = "".join(chunks)
            log_id = await asyncio.shield(
                _persist_interaction(
                    session_factory,
                    user_id=payload.user_id,
                    concept_node_id=concept_id,
                    default_p_l0=default_p_l0,
                    language=payload.language,
                    mode=payload.mode,
                    strategy_used=strategy_used,
                    user_message=payload.message,
                    code_snapshot=payload.code_snapshot,
                    stderr_snapshot=payload.stderr_snapshot,
                    classified_error_tag=active_error_tag,
                    compiled_system_prompt=compiled_system_prompt,
                    assistant_response=assistant_response,
                    p_mastery_snapshot=p_mastery_snapshot,
                )
            )
            persisted_ref["log_id"] = log_id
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

    state = await get_bkt_state_or_default(db, user.id, concept)
    is_mastered = (
        state.p_mastery >= concept.mastery_threshold
        and state.valid_attempts_count >= 4
    )

    return CognitiveStateResponse(
        user_id=user.id,
        concept_slug=concept.slug,
        p_mastery=state.p_mastery,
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

    node_inputs: list[SkillNodeInput] = []
    mastery_sum = 0.0
    error_totals: dict[str, int] = {}

    for concept in concepts:
        state = bkt_by_concept.get(concept.id)
        p_mastery = (
            float(state.p_mastery) if state is not None else float(concept.bkt_p_l0)
        )
        mastery_sum += p_mastery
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
                p_mastery=p_mastery,
                valid_attempts_count=(
                    int(state.valid_attempts_count) if state is not None else 0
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
