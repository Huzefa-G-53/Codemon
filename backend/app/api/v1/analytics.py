"""Empirical learning effectiveness analytics endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.services.analytics_engine import (
    AnalyticsOverviewDTO,
    compute_analytics_overview,
)

analytics_router = APIRouter(prefix="/analytics", tags=["analytics"])


@analytics_router.get("/overview", response_model=AnalyticsOverviewDTO)
async def get_analytics_overview(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalyticsOverviewDTO:
    """Return empirical learning telemetry and anonymized cohort benchmarks for the active learner."""
    return await compute_analytics_overview(db, current_user.id)
