"""Stale anonymous guest account cleanup utilities."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import logging

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_factory
from app.models.user import User

logger = logging.getLogger(__name__)


async def cleanup_stale_guests(
    db: AsyncSession,
    *,
    max_age_hours: int = 168,
    now: datetime | None = None,
) -> int:
    """Delete anonymous guest accounts older than max_age_hours (cascading dependent rows)."""
    ref_now = now or datetime.now(timezone.utc)
    cutoff = ref_now - timedelta(hours=max(1, int(max_age_hours)))
    result = await db.execute(
        delete(User).where(
            User.is_guest.is_(True),
            User.created_at < cutoff,
        )
    )
    await db.commit()
    return int(result.rowcount or 0)


async def run_periodic_guest_cleanup(interval_seconds: int = 86400) -> None:
    """Periodically prune expired guest accounts in non-test deployments."""
    while True:
        try:
            async with async_session_factory() as db:
                removed = await cleanup_stale_guests(db)
                if removed > 0:
                    logger.info("Cleaned up %d stale guest accounts", removed)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Stale guest cleanup sweep failed")
        await asyncio.sleep(interval_seconds)


if __name__ == "__main__":
    async def _main() -> None:
        async with async_session_factory() as db:
            removed = await cleanup_stale_guests(db)
            logger.info("Removed %d stale guest accounts", removed)

    asyncio.run(_main())
