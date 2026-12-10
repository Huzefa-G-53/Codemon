from fastapi import APIRouter, Depends, HTTPException, status
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.analytics import analytics_router
from app.api.v1.arena import arena_router
from app.api.v1.auth import auth_router
from app.api.v1.battle import battle_router
from app.api.v1.bug_hunt import bug_hunt_router
from app.api.v1.cognitive import cognitive_router
from app.api.v1.mentor import mentor_router
from app.api.v1.profile import profile_router
from app.api.v1.review import review_router
from app.api.v1.skill_tree import skill_tree_router
from app.api.v1.workspace import workspace_router
from app.core.database import get_db
from app.core.redis import get_redis

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(analytics_router)
api_router.include_router(mentor_router)
api_router.include_router(cognitive_router)
api_router.include_router(workspace_router)
api_router.include_router(skill_tree_router)
api_router.include_router(battle_router)
api_router.include_router(arena_router)
api_router.include_router(bug_hunt_router)
api_router.include_router(review_router)
api_router.include_router(profile_router)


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
