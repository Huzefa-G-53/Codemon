"""Global pytest configuration: isolate tests onto codemon_test and provide auth helpers."""

from __future__ import annotations

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core import database as core_db
from app.core.config import settings
from app.core.security import create_access_token


def _to_test_db_url(raw_url: str, db_name: str = "codemon_test") -> str:
    base, _, current = raw_url.rpartition("/")
    if not base or current == db_name:
        return raw_url
    return f"{base}/{db_name}"


async def _ensure_test_database(test_url: str) -> None:
    base, _, db_name = test_url.rpartition("/")
    admin_engine = create_async_engine(
        f"{base}/postgres", isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    try:
        async with admin_engine.connect() as conn:
            exists = (
                await conn.execute(
                    text("SELECT 1 FROM pg_database WHERE datname = :name"),
                    {"name": db_name},
                )
            ).scalar_one_or_none()
            if not exists:
                await conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    except Exception:
        # Let individual tests handle missing DB services if Postgres isn't running
        pass
    finally:
        await admin_engine.dispose()


_TEST_DB_URL = _to_test_db_url(settings.DATABASE_URL, "codemon_test")
settings.ENV = "test"
settings.BUG_HUNT_LIVE_ENABLED = False
settings.DATABASE_URL = _TEST_DB_URL
core_db.engine = create_async_engine(_TEST_DB_URL, echo=False, pool_pre_ping=True)
core_db.async_session_factory = async_sessionmaker(
    bind=core_db.engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


@pytest.fixture(scope="session", autouse=True)
def _isolate_test_database() -> None:
    """Ensure the isolated codemon_test database exists before any test module touches DB."""
    asyncio.run(_ensure_test_database(_TEST_DB_URL))


def auth_headers(user_id: UUID | str) -> dict[str, str]:
    """Build valid Bearer auth headers for a test learner ID."""
    token = create_access_token(str(user_id))
    return {"Authorization": f"Bearer {token}"}
