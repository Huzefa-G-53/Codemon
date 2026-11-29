from fastapi import APIRouter, Depends, HTTPException, status
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.redis import get_redis

api_router = APIRouter()


@api_router.get("/health", tags=["health"])
async def health_check(
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
) -> dict[str, str]:
    """Verify PostgreSQL and Redis connectivity."""
    postgres_status = "disconnected"
    redis_status = "disconnected"

    try:
        await db.execute(text("SELECT 1"))
        postgres_status = "connected"
    except Exception:
        postgres_status = "error"

    try:
        if await redis_client.ping():
            redis_status = "connected"
    except Exception:
        redis_status = "error"

    if postgres_status != "connected" or redis_status != "connected":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": "error",
                "postgres": postgres_status,
                "redis": redis_status,
            },
        )

    return {
        "status": "ok",
        "postgres": postgres_status,
        "redis": redis_status,
    }
