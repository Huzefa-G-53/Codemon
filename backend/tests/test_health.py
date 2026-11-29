from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock

from httpx import ASGITransport, AsyncClient
import pytest

from app.core.database import get_db
from app.core.redis import get_redis
from app.main import app


@pytest.mark.asyncio
async def test_health_ok() -> None:
    """GET /api/v1/health returns ok when PostgreSQL and Redis respond."""
    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(return_value=1)

    mock_redis = AsyncMock()
    mock_redis.ping = AsyncMock(return_value=True)

    async def override_get_db() -> AsyncGenerator[AsyncMock, None]:
        yield mock_db

    async def override_get_redis() -> AsyncGenerator[AsyncMock, None]:
        yield mock_redis

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/v1/health")

        assert response.status_code == 200
        assert response.json() == {
            "status": "ok",
            "postgres": "connected",
            "redis": "connected",
        }
        mock_db.execute.assert_awaited_once()
        mock_redis.ping.assert_awaited_once()
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_health_degraded_when_dependency_fails() -> None:
    """GET /api/v1/health returns 503 if PostgreSQL or Redis fails."""
    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(side_effect=RuntimeError("db down"))

    mock_redis = AsyncMock()
    mock_redis.ping = AsyncMock(return_value=True)

    async def override_get_db() -> AsyncGenerator[AsyncMock, None]:
        yield mock_db

    async def override_get_redis() -> AsyncGenerator[AsyncMock, None]:
        yield mock_redis

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/v1/health")

        assert response.status_code == 503
        assert response.json() == {
            "detail": {
                "status": "error",
                "postgres": "error",
                "redis": "connected",
            }
        }
    finally:
        app.dependency_overrides.clear()
