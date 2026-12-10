"""Shared sliding-window rate limiter and login throttling backed by Redis with in-memory fallback."""

from __future__ import annotations

import asyncio
from collections import defaultdict, deque
import time
from uuid import uuid4

from fastapi import Depends, HTTPException, Request, status
import redis.asyncio as aioredis

from app.api.deps import extract_bearer_or_cookie_token
from app.core.redis import get_redis
from app.core.security import decode_access_token

_SLIDING_WINDOW_LUA = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, ARGV[1])
local cnt = redis.call('ZCARD', KEYS[1])
if cnt >= tonumber(ARGV[2]) then
  return 0
end
redis.call('ZADD', KEYS[1], ARGV[3], ARGV[4])
redis.call('EXPIRE', KEYS[1], ARGV[5])
return 1
"""

_memory_rate_buckets: dict[str, deque[float]] = defaultdict(deque)
_memory_rate_lock = asyncio.Lock()


def _resolve_rate_limit_subject(request: Request) -> str:
    """Prefer authenticated user subject over client IP so shared NATs do not collide."""
    token = extract_bearer_or_cookie_token(request)
    if token:
        claims = decode_access_token(token)
        if claims and claims.get("sub"):
            return f"user:{claims['sub']}"
    host = request.client.host if request.client else "unknown"
    return f"ip:{host}"


async def check_sliding_window(
    redis_client: aioredis.Redis,
    *,
    key: str,
    max_requests: int,
    window_sec: float,
    detail: str,
    record_hit: bool = True,
) -> int:
    """Check (and optionally record) a sliding-window hit without extending the window on rejection."""
    now = time.time()
    cutoff = now - window_sec
    ttl_sec = int(window_sec) + 5

    try:
        if record_hit and hasattr(redis_client, "eval"):
            allowed = await redis_client.eval(
                _SLIDING_WINDOW_LUA,
                1,
                key,
                cutoff,
                max_requests,
                now,
                f"{now}:{uuid4().hex}",
                ttl_sec,
            )
            if int(allowed) == 0:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=detail,
                )
            return 0

        await redis_client.zremrangebyscore(key, 0, cutoff)
        current_count = int(await redis_client.zcard(key))
        if current_count >= max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=detail,
            )
        if record_hit:
            await redis_client.zadd(key, {f"{now}:{uuid4().hex}": now})
            await redis_client.expire(key, ttl_sec)
        return current_count
    except HTTPException:
        raise
    except Exception:
        async with _memory_rate_lock:
            bucket = _memory_rate_buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=detail,
                )
            if record_hit:
                bucket.append(now)
            return len(bucket)


async def record_sliding_window_hit(
    redis_client: aioredis.Redis,
    *,
    key: str,
    window_sec: float,
) -> None:
    """Record a single event timestamp (e.g. failed login) in Redis or memory fallback."""
    now = time.time()
    cutoff = now - window_sec
    ttl_sec = int(window_sec) + 5
    try:
        pipe = redis_client.pipeline(transaction=True)
        pipe.zremrangebyscore(key, 0, cutoff)
        pipe.zadd(key, {f"{now}:{uuid4().hex}": now})
        pipe.expire(key, ttl_sec)
        await pipe.execute()
    except Exception:
        async with _memory_rate_lock:
            bucket = _memory_rate_buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            bucket.append(now)


async def clear_sliding_window(redis_client: aioredis.Redis, *, key: str) -> None:
    try:
        await redis_client.delete(key)
    except Exception:
        pass
    async with _memory_rate_lock:
        _memory_rate_buckets.pop(key, None)


async def rate_limit_execution(
    request: Request,
    redis_client: aioredis.Redis = Depends(get_redis),
) -> None:
    """Sliding-window rate guard: max 20 sandbox executions per 60s per learner."""
    subject = _resolve_rate_limit_subject(request)
    await check_sliding_window(
        redis_client,
        key=f"codemon:rl:exec:{subject}",
        max_requests=20,
        window_sec=60.0,
        detail="Execution rate limit exceeded (max 20 per 60s)",
    )


async def rate_limit_bug_hunt_probe(
    request: Request,
    redis_client: aioredis.Redis = Depends(get_redis),
) -> None:
    """Sliding-window rate guard: max 20 Bug Hunt probes per 60s per learner."""
    subject = _resolve_rate_limit_subject(request)
    await check_sliding_window(
        redis_client,
        key=f"codemon:rl:bughunt:{subject}",
        max_requests=20,
        window_sec=60.0,
        detail="Bug Hunt probe rate limit exceeded (max 20 per 60s)",
    )


async def rate_limit_mentor(
    request: Request,
    redis_client: aioredis.Redis = Depends(get_redis),
) -> None:
    """Sliding-window rate guard: max 30 mentor LLM requests per 60s per learner."""
    subject = _resolve_rate_limit_subject(request)
    await check_sliding_window(
        redis_client,
        key=f"codemon:rl:mentor:{subject}",
        max_requests=30,
        window_sec=60.0,
        detail="Mentor rate limit exceeded (max 30 per 60s)",
    )


async def rate_limit_tts(
    request: Request,
    redis_client: aioredis.Redis = Depends(get_redis),
) -> None:
    """Sliding-window rate guard: max 20 TTS synthesis calls per 60s per learner."""
    subject = _resolve_rate_limit_subject(request)
    await check_sliding_window(
        redis_client,
        key=f"codemon:rl:tts:{subject}",
        max_requests=20,
        window_sec=60.0,
        detail="TTS rate limit exceeded (max 20 per 60s)",
    )


async def rate_limit_guest_creation(
    request: Request,
    redis_client: aioredis.Redis = Depends(get_redis),
) -> None:
    """Sliding-window rate guard: max 10 guest accounts per hour per IP."""
    host = request.client.host if request.client else "unknown"
    await check_sliding_window(
        redis_client,
        key=f"codemon:rl:guest:ip:{host}",
        max_requests=10,
        window_sec=3600.0,
        detail="Guest session limit exceeded; please register or sign in",
    )


def login_throttle_key(request: Request, identifier: str) -> str:
    host = request.client.host if request.client else "unknown"
    return f"codemon:rl:login:{host}:{identifier.strip().lower()}"


async def check_login_throttle(
    redis_client: aioredis.Redis,
    *,
    key: str,
) -> None:
    """Block login attempts after 10 consecutive failed attempts within 15 minutes."""
    await check_sliding_window(
        redis_client,
        key=key,
        max_requests=10,
        window_sec=900.0,
        detail="Too many failed login attempts. Please wait and try again.",
        record_hit=False,
    )
