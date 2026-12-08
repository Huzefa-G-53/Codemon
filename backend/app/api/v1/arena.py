"""Ranked ±100 Elo shared-concept matchmaking & 3-round duel endpoints."""

from __future__ import annotations

import asyncio
import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import async_session_factory, get_db
from app.core.redis import get_redis
from app.models.user import User
from app.schemas.arena import (
    MatchmakingCancelResponse,
    MatchmakingEnqueueRequest,
    MatchmakingStatusResponse,
    RankedMatchStateResponse,
    RoundSubmitRequest,
    RoundSubmitResponse,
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
    explicit_id: UUID | None, current_user: User | None
) -> UUID:
    if explicit_id is not None:
        return explicit_id
    if current_user is not None:
        return current_user.id
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication or user_id required",
    )


@arena_router.post("/matchmaking/enqueue", response_model=MatchmakingStatusResponse)
async def enqueue_ranked_matchmaking(
    payload: MatchmakingEnqueueRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User | None = Depends(get_current_user),
) -> MatchmakingStatusResponse:
    uid = _resolve_user_id(payload.user_id, current_user)
    return await enqueue_player(
        db, redis_client, uid, prefer_bot=payload.prefer_bot
    )


@arena_router.get("/matchmaking/status", response_model=MatchmakingStatusResponse)
async def get_ranked_matchmaking_status(
    user_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User | None = Depends(get_current_user),
) -> MatchmakingStatusResponse:
    uid = _resolve_user_id(user_id, current_user)
    return await poll_matchmaking_status(db, redis_client, uid)


@arena_router.delete("/matchmaking/cancel", response_model=MatchmakingCancelResponse)
async def cancel_ranked_matchmaking(
    user_id: UUID | None = Query(default=None),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User | None = Depends(get_current_user),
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
    current_user: User | None = Depends(get_current_user),
) -> RankedMatchStateResponse:
    caller_id = user_id or (current_user.id if current_user is not None else None)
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
    current_user: User | None = Depends(get_current_user),
) -> StreamingResponse:
    """Server-Sent Events stream for real-time ranked match updates with 5s keepalive."""
    caller_id = user_id or (current_user.id if current_user is not None else None)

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
)
async def submit_ranked_match_round(
    match_id: UUID,
    round_number: int,
    payload: RoundSubmitRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User | None = Depends(get_current_user),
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
    )
