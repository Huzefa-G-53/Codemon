"""Daily 3-Question Decay Review Queue endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_authenticated_user
from app.core.database import get_db
from app.core.redis import get_redis
from app.models.user import User
from app.services.daily_review import (
    DailyReviewResponse,
    DailyReviewSubmitRequest,
    DailyReviewSubmitResponse,
    get_or_create_daily_review,
    submit_daily_review_answer,
)

review_router = APIRouter(prefix="/review", tags=["review"])


@review_router.get("/daily", response_model=DailyReviewResponse)
async def get_daily_review(
    current_user: User = Depends(require_authenticated_user),
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
) -> DailyReviewResponse:
    """Return today's 3-question decay review deck (omitting ground-truth answers)."""
    return await get_or_create_daily_review(db, redis_client, current_user.id)


@review_router.post("/submit", response_model=DailyReviewSubmitResponse)
async def submit_daily_review(
    payload: DailyReviewSubmitRequest,
    current_user: User = Depends(require_authenticated_user),
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
) -> DailyReviewSubmitResponse:
    """Grade a daily review prediction and recalibrate BKT retention decay."""
    result = await submit_daily_review_answer(
        db=db,
        redis_client=redis_client,
        user_id=current_user.id,
        review_id=payload.review_id,
        predicted_output=payload.predicted_output,
    )
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Daily review item not found or expired",
        )
    return result
