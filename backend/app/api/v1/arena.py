"""Ranked ±100 Elo shared-concept matchmaking & 3-round duel endpoints."""

from __future__ import annotations

import asyncio
import json
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_authenticated_user, resolve_authorized_user_id
from app.core.database import async_session_factory, get_db
from app.core.rate_limit import rate_limit_execution
from app.core.redis import get_redis
from app.models.user import User
from app.schemas.arena import (
    ArenaDsaCaseResultDTO,
    ArenaDsaProblemDetailResponse,
    ArenaDsaProblemsListResponse,
    ArenaDsaProblemSummaryDTO,
    ArenaDsaRunRequest,
    ArenaDsaRunResponse,
    ArenaDsaSampleCaseDTO,
    ArenaDsaSubmitRequest,
    ArenaDsaSubmitResponse,
    MatchmakingCancelResponse,
    MatchmakingEnqueueRequest,
    MatchmakingStatusResponse,
    RankedMatchStateResponse,
    RoundSubmitRequest,
    RoundSubmitResponse,
)
from app.services.debrief_service import generate_or_fetch_match_debrief
from app.services.domain_types import PersonaId
from app.services.dsa_bank import DSA_BANK_DB_PATH, get_dsa_problem, query_dsa_problems_page
from app.services.dsa_cpp_harness import run_dsa_sample_cases
from app.services.dsa_grading_service import (
    fetch_user_dsa_attempt_stats,
    grade_and_record_dsa_submission,
)
from app.services.matchmaking_service import (
    cancel_matchmaking,
    enqueue_player,
    get_ranked_match_state,
    match_events_channel,
    poll_matchmaking_status,
    submit_match_round,
    touch_player_heartbeat,
)

arena_router = APIRouter(prefix="/arena", tags=["arena"])


def _resolve_user_id(
    explicit_id: UUID | None, current_user: User
) -> UUID:
    return resolve_authorized_user_id(current_user, explicit_id)


@arena_router.post("/matchmaking/enqueue", response_model=MatchmakingStatusResponse)
async def enqueue_ranked_matchmaking(
    payload: MatchmakingEnqueueRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> MatchmakingStatusResponse:
    uid = _resolve_user_id(payload.user_id, current_user)
    return await enqueue_player(
        db,
        redis_client,
        uid,
        prefer_bot=payload.prefer_bot,
        focus_concept_slug=payload.focus_concept_slug,
        focus_skill_tag=payload.focus_skill_tag,
    )


@arena_router.get("/matchmaking/status", response_model=MatchmakingStatusResponse)
async def get_ranked_matchmaking_status(
    user_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> MatchmakingStatusResponse:
    uid = _resolve_user_id(user_id, current_user)
    return await poll_matchmaking_status(db, redis_client, uid)


@arena_router.delete("/matchmaking/cancel", response_model=MatchmakingCancelResponse)
async def cancel_ranked_matchmaking(
    user_id: UUID | None = Query(default=None),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> MatchmakingCancelResponse:
    uid = _resolve_user_id(user_id, current_user)
    cancelled = await cancel_matchmaking(redis_client, uid)
    return MatchmakingCancelResponse(cancelled=cancelled)


@arena_router.get("/matches/{match_id}", response_model=RankedMatchStateResponse)
async def get_ranked_match(
    match_id: UUID,
    user_id: UUID | None = Query(default=None),
    since_version: int | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> RankedMatchStateResponse:
    caller_id = _resolve_user_id(user_id, current_user)
    return await get_ranked_match_state(
        db,
        match_id,
        redis_client=redis_client,
        caller_user_id=caller_id,
    )


@arena_router.get("/matches/{match_id}/stream")
async def stream_ranked_match(
    match_id: UUID,
    request: Request,
    user_id: UUID | None = Query(default=None),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> StreamingResponse:
    """Server-Sent Events stream for real-time ranked match updates with 5s keepalive."""
    caller_id = _resolve_user_id(user_id, current_user)

    async def _event_generator():
        pubsub = redis_client.pubsub()
        channel = match_events_channel(match_id)
        await pubsub.subscribe(channel)
        last_version = 0
        try:
            async with async_session_factory() as db:
                initial = await get_ranked_match_state(
                    db,
                    match_id,
                    redis_client=redis_client,
                    caller_user_id=caller_id,
                )
            last_version = initial.state_version
            yield f"event: match_state\ndata: {initial.model_dump_json()}\n\n"
            if initial.status != "active":
                return

            while True:
                if await request.is_disconnected():
                    break
                msg = await pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=5.0
                )
                if caller_id is not None:
                    await touch_player_heartbeat(redis_client, match_id, caller_id)
                if msg is not None and msg.get("type") == "message":
                    raw = msg.get("data")
                    data_str = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
                    try:
                        parsed = json.loads(data_str)
                        ver = int(parsed.get("state_version", 0))
                    except Exception:
                        ver = last_version + 1
                    if ver > last_version:
                        last_version = ver
                        yield f"event: match_state\ndata: {data_str}\n\n"
                        if parsed.get("status") != "active":
                            break
                else:
                    # 5s keepalive ping + timeout/forfeit check
                    async with async_session_factory() as db:
                        checked = await get_ranked_match_state(
                            db,
                            match_id,
                            redis_client=redis_client,
                            caller_user_id=caller_id,
                        )
                    if checked.state_version > last_version:
                        last_version = checked.state_version
                        yield f"event: match_state\ndata: {checked.model_dump_json()}\n\n"
                        if checked.status != "active":
                            break
                    else:
                        yield ": keepalive\n\n"
                await asyncio.sleep(0.05)
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@arena_router.post(
    "/matches/{match_id}/rounds/{round_number}/submit",
    response_model=RoundSubmitResponse,
    dependencies=[Depends(rate_limit_execution)],
)
async def submit_ranked_match_round(
    match_id: UUID,
    round_number: int,
    payload: RoundSubmitRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> RoundSubmitResponse:
    uid = _resolve_user_id(payload.user_id, current_user)
    return await submit_match_round(
        db,
        redis_client,
        match_id=match_id,
        round_number=round_number,
        user_id=uid,
        source_code=payload.source_code,
        language=payload.language,
        elapsed_ms=payload.elapsed_ms,
        background_tasks=background_tasks,
        session_factory=getattr(request.app.state, "session_factory", None),
        llm_client=getattr(request.app.state, "mentor_client", None),
    )


class MatchDebriefRequest(BaseModel):
    user_id: UUID | None = None
    persona_id: PersonaId | None = None
    force_refresh: bool = False


@arena_router.post("/matches/{match_id}/debrief")
async def create_or_get_match_debrief(
    match_id: UUID,
    request: Request,
    payload: MatchDebriefRequest = Body(default_factory=MatchDebriefRequest),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> dict[str, object]:
    """Generate or return cached dual-channel post-exam teacher debrief for a ranked/bot match."""
    uid = _resolve_user_id(payload.user_id, current_user)
    persona = payload.persona_id or (
        getattr(current_user, "mentor_persona", None) if current_user else None
    ) or "study_buddy"
    return await generate_or_fetch_match_debrief(
        db,
        match_id=match_id,
        user_id=uid,
        persona_id=str(persona),
        force_refresh=payload.force_refresh,
        llm_client=getattr(request.app.state, "mentor_client", None),
    )


def _get_dsa_problem_or_error(slug: str):
    """Fetch a DSA problem by slug, raising HTTP 503 if the bank is missing or 404 if unknown."""
    try:
        problem = get_dsa_problem(slug)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "DSA_BANK_NOT_INSTALLED", "message": str(exc)},
        ) from exc
    if problem is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"DSA problem '{slug}' not found",
        )
    return problem


@arena_router.get("/dsa/status")
async def get_dsa_bank_status() -> dict[str, bool]:
    """Report whether the optional Arena DSA problem bank SQLite file is installed."""
    return {"available": DSA_BANK_DB_PATH.exists()}


@arena_router.get("/dsa/problems", response_model=ArenaDsaProblemsListResponse)
async def list_arena_dsa_problems(
    difficulty: str = Query(default="all"),
    tag: str | None = Query(default=None),
    search: str | None = Query(default=None),
    status_filter: str = Query(default="all", alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    user_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> ArenaDsaProblemsListResponse:
    """List paginated curated LeetCode DSA problems joined with the learner's Arena DSA history."""
    uid = _resolve_user_id(user_id, current_user)
    stats_map = await fetch_user_dsa_attempt_stats(db, uid)
    try:
        data = query_dsa_problems_page(
            difficulty=difficulty,
            tag=tag,
            search=search,
            status_filter=status_filter,
            page=page,
            page_size=page_size,
            user_attempt_stats=stats_map,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "DSA_BANK_NOT_INSTALLED", "message": str(exc)},
        ) from exc
    return ArenaDsaProblemsListResponse(
        total=data["total"],
        page=data["page"],
        page_size=data["page_size"],
        total_pages=data["total_pages"],
        counts_by_difficulty=data["counts_by_difficulty"],
        solved_by_difficulty=data["solved_by_difficulty"],
        available_tags=data["available_tags"],
        items=[ArenaDsaProblemSummaryDTO(**item) for item in data["items"]],
    )


@arena_router.get("/dsa/problems/{slug}", response_model=ArenaDsaProblemDetailResponse)
async def get_arena_dsa_problem_detail(
    slug: str,
    user_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> ArenaDsaProblemDetailResponse:
    """Return problem description, C++17 default starter, Python starter, and sample cases."""
    problem = _get_dsa_problem_or_error(slug)
    uid = _resolve_user_id(user_id, current_user)
    stats_map = await fetch_user_dsa_attempt_stats(db, uid)
    st = stats_map.get(slug, {})
    solved = bool(st.get("solved", False))
    return ArenaDsaProblemDetailResponse(
        slug=problem.slug,
        question_id=problem.question_id,
        title=problem.title,
        difficulty=problem.difficulty,  # type: ignore[arg-type]
        tags=problem.tags,
        mapped_concept_slugs=problem.mapped_concept_slugs,
        problem_description=problem.problem_description,
        default_language="cpp",
        starter_code_by_language={
            "cpp": problem.cpp_starter_code,
            "python": problem.starter_code,
        },
        sample_cases=[
            ArenaDsaSampleCaseDTO(input=c["input"], output=c["output"])
            for c in problem.input_output[:3]
        ],
        xp_reward=problem.xp_reward,
        solved=solved,
        best_runtime_ms=st.get("best_runtime_ms"),
        explanation=problem.explanation if solved else None,
    )


@arena_router.post(
    "/dsa/problems/{slug}/run",
    response_model=ArenaDsaRunResponse,
    dependencies=[Depends(rate_limit_execution)],
)
async def run_arena_dsa_problem(
    slug: str,
    payload: ArenaDsaRunRequest,
    current_user: User = Depends(require_authenticated_user),
) -> ArenaDsaRunResponse:
    """Run user C++17 (default) or Python solution against sample/custom cases without changing Elo."""
    problem = _get_dsa_problem_or_error(slug)
    custom = (
        [{"input": c.input} for c in payload.custom_cases]
        if payload.custom_cases
        else None
    )
    res = await run_dsa_sample_cases(
        problem,
        language=payload.language,
        code=payload.code,
        custom_cases=custom,
    )
    return ArenaDsaRunResponse(
        all_passed=res.all_passed,
        compile_error=res.compile_error,
        cases=[
            ArenaDsaCaseResultDTO(
                case_index=c.case_index,
                input=c.input_str,
                stdout=c.stdout,
                actual_output=c.actual_output,
                expected_output=c.expected_output,
                passed=c.passed,
                runtime_ms=c.runtime_ms,
                error=c.error,
            )
            for c in res.cases
        ],
    )


@arena_router.post(
    "/dsa/problems/{slug}/submit",
    response_model=ArenaDsaSubmitResponse,
    dependencies=[Depends(rate_limit_execution)],
)
async def submit_arena_dsa_problem(
    slug: str,
    payload: ArenaDsaSubmitRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> ArenaDsaSubmitResponse:
    """Grade full suite in C++17/Python and update Concept Cards, Elo, AttemptLog, and Cognitive Profile."""
    uid = _resolve_user_id(payload.user_id, current_user)
    try:
        result = await grade_and_record_dsa_submission(
            db,
            user_id=uid,
            slug=slug,
            language=payload.language,
            code=payload.code,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "DSA_BANK_NOT_INSTALLED", "message": str(exc)},
        ) from exc
    return ArenaDsaSubmitResponse(**result)
