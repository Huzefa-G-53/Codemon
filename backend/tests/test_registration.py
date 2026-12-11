from collections.abc import AsyncGenerator

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.models.user import User
from app.seed import SEED_CONCEPTS, SEED_PREREQUISITE_EDGES, SEED_QUESTIONS
from tests.conftest import auth_headers


class _OfflineRedis:
    def pipeline(self, transaction: bool = True):
        raise ConnectionError("offline")

    async def get(self, *args, **kwargs):
        return None

    async def set(self, *args, **kwargs):
        raise ConnectionError("offline")


@pytest_asyncio.fixture
async def registration_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession]], None]:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    monkeypatch.setattr(settings, "CODEMON_UNLOCK_ALL_NODES", False)

    base, _, _ = settings.DATABASE_URL.rpartition("/")
    engine: AsyncEngine = create_async_engine(f"{base}/codemon_test", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )

    async with session_factory() as db:
        concept_by_slug: dict[str, ConceptNode] = {}
        for cdata in SEED_CONCEPTS:
            node = ConceptNode(**cdata)
            db.add(node)
            concept_by_slug[node.slug] = node
        await db.flush()

        for parent_slug, child_slug in SEED_PREREQUISITE_EDGES:
            db.add(
                PrerequisiteEdge(
                    parent_node_id=concept_by_slug[parent_slug].id,
                    child_node_id=concept_by_slug[child_slug].id,
                )
            )
        for qdata in SEED_QUESTIONS:
            q_copy = dict(qdata)
            c_slug = q_copy.pop("concept_slug")
            db.add(Question(concept_node_id=concept_by_slug[c_slug].id, **q_copy))
        await db.commit()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    async def _override_redis():
        return _OfflineRedis()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis] = _override_redis

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            yield client, session_factory
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_registration_login_profile_and_demo_isolation(
    registration_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> None:
    client, session_factory = registration_env

    # Ensure demo accounts are seeded first
    demo_before = await client.get("/api/v1/auth/demo-users")
    assert demo_before.status_code == 200
    assert len(demo_before.json()) == 6

    # 1. Register a new learner without email (uses display_name + cpp default)
    reg_resp = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "  New_Coder01 ",
            "display_name": "New Coder",
            "password": "strong-password-99",
            "tagline": "Preparing for C++17 interviews",
            "default_language": "cpp",
        },
    )
    assert reg_resp.status_code == 201
    reg_data = reg_resp.json()
    assert reg_data["session_user"] == "new_coder01"
    user_dto = reg_data["user"]
    assert user_dto["username"] == "new_coder01"
    assert user_dto["display_name"] == "New Coder"
    assert user_dto["unlock_all"] is False
    assert user_dto["default_language"] == "cpp"
    assert user_dto["elo_rating"] == 1200
    assert user_dto["xp"] == 0
    reg_token = reg_data["access_token"]

    # Verify scrypt password hash stored in DB
    async with session_factory() as db:
        db_user = (
            await db.execute(
                select(User).where(func.lower(User.username) == "new_coder01")
            )
        ).scalar_one()
        assert db_user.password_hash is not None
        assert db_user.password_hash.startswith("scrypt$")

    # 2. Duplicate username (case-insensitive) returns 409 Conflict
    dup_resp = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "NEW_CODER01",
            "display_name": "Duplicate",
            "password": "another-password",
        },
    )
    assert dup_resp.status_code == 409
    assert "taken" in dup_resp.json()["detail"].lower()

    # 3. Registered login: right password succeeds, wrong/missing password returns 401
    ok_login = await client.post(
        "/api/v1/auth/login",
        json={"username": "New_Coder01", "password": "strong-password-99"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["user"]["username"] == "new_coder01"

    bad_pw = await client.post(
        "/api/v1/auth/login",
        json={"username": "new_coder01", "password": "wrong-password"},
    )
    assert bad_pw.status_code == 401

    missing_pw = await client.post(
        "/api/v1/auth/login",
        json={"username": "new_coder01"},
    )
    assert missing_pw.status_code == 401

    # Demo login for Huzaifa still works passwordlessly
    huzaifa_login = await client.post(
        "/api/v1/auth/login",
        json={"username": "huzaifa"},
    )
    assert huzaifa_login.status_code == 200
    assert huzaifa_login.json()["user"]["unlock_all"] is True

    # 4. Registered user gets root/entry concepts unlocked, profile/me & memory/import working immediately
    headers = {"Authorization": f"Bearer {reg_token}"}
    prof_resp = await client.get("/api/v1/profile/me", headers=headers)
    assert prof_resp.status_code == 200
    prof = prof_resp.json()
    assert prof["user"]["username"] == "new_coder01"
    assert prof["stats"]["concepts_unlocked"] >= 1
    assert prof["stats"]["concepts_unlocked"] < prof["stats"]["concepts_total"]

    import_resp = await client.post(
        "/api/v1/profile/memory/import",
        headers=headers,
        json={
            "source_ai": "chatgpt",
            "raw_text": (
                "1. Background & Languages\n"
                "- Writes C++17 utilities and Python scripts.\n"
                "5. Preferred Teaching Style\n"
                "- Learns best with concrete memory traces and Socratic hints.\n"
            ),
            "mode": "preview",
        },
    )
    assert import_resp.status_code == 200
    assert len(import_resp.json()["preview_items"]) >= 1

    # Registered user can access root concept workspace immediately
    root_ws = await client.get(
        "/api/v1/workspace/variables-control-flow",
        headers=auth_headers(user_dto["id"]),
    )
    assert root_ws.status_code == 200

    # 5. GET /api/v1/auth/demo-users returns ONLY the 6 seeded demo users
    demo_after = await client.get("/api/v1/auth/demo-users")
    assert demo_after.status_code == 200
    cards = demo_after.json()
    assert len(cards) == 6
    assert "new_coder01" not in {c["username"] for c in cards}
