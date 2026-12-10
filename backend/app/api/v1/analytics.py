"""Empirical learning effectiveness analytics endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_authenticated_user
from app.core.database import get_db
from app.models.user import User
from app.services.analytics_engine import (
    AnalyticsOverviewDTO,
    CohortMisconceptionOverviewDTO,
    compute_analytics_overview,
    compute_cohort_misconceptions,
)

analytics_router = APIRouter(prefix="/analytics", tags=["analytics"])


@analytics_router.get("/overview", response_model=AnalyticsOverviewDTO)
async def get_analytics_overview(
    current_user: User = Depends(require_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> AnalyticsOverviewDTO:
    """Return empirical learning telemetry and anonymized cohort benchmarks for the active learner."""
    return await compute_analytics_overview(db, current_user.id)


@analytics_router.get("/misconceptions", response_model=CohortMisconceptionOverviewDTO)
async def get_cohort_misconceptions(
    current_user: User = Depends(require_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> CohortMisconceptionOverviewDTO:
    """Return cohort-level misconception fingerprints, defense pass rates, and concept friction."""
    _ = current_user
    return await compute_cohort_misconceptions(db)
