from collections.abc import AsyncGenerator

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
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
async def auth_profile_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[AsyncClient, None]:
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
            yield client
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_demo_users_huzaifa_full_unlock_and_isolation(
    auth_profile_env: AsyncClient,
) -> None:
    client = auth_profile_env

    # 1. All 6 demo accounts seeded and returned
    demo_resp = await client.get("/api/v1/auth/demo-users")
    assert demo_resp.status_code == 200
    cards = demo_resp.json()
    assert len(cards) == 6
    by_user = {c["username"]: c for c in cards}
    assert {"huzaifa", "aarav", "meera", "rohan", "ananya", "kabir"} == set(by_user)

    huzaifa_card = by_user["huzaifa"]
    assert huzaifa_card["unlock_all"] is True
    assert huzaifa_card["total_concepts_count"] == len(SEED_CONCEPTS)
    assert huzaifa_card["unlocked_concepts_count"] == len(SEED_CONCEPTS)

    # 1b. Skill-tree endpoint must return 200 across seeded demo users (normalized pedagogy)
    for demo_uname in ("huzaifa", "meera", "ananya"):
        st_resp = await client.get(
            f"/api/v1/skill-tree/{by_user[demo_uname]['id']}",
            headers=auth_headers(by_user[demo_uname]["id"]),
        )
        assert st_resp.status_code == 200, f"{demo_uname} skill-tree failed: {st_resp.text}"

    # 2. Simple demo login for Huzaifa succeeds without password
    login_resp = await client.post("/api/v1/auth/login", json={"username": "Huzaifa"})
    assert login_resp.status_code == 200
    login_data = login_resp.json()
    assert login_data["user"]["username"] == "huzaifa"
    assert login_data["user"]["unlock_all"] is True
    huz_tok = login_data["access_token"]

    aarav_login = await client.post("/api/v1/auth/login", json={"username": "aarav"})
    assert aarav_login.status_code == 200
    aarav_tok = aarav_login.json()["access_token"]

    # 3. Huzaifa can open locked-by-DAG concept while Aarav stays gated by prerequisites
    huz_dp = await client.get(
        "/api/v1/workspace/dynamic-programming",
        headers={"Authorization": f"Bearer {huz_tok}"},
    )
    assert huz_dp.status_code == 200

    aarav_dp = await client.get(
        "/api/v1/workspace/dynamic-programming",
        headers={"Authorization": f"Bearer {aarav_tok}"},
    )
    assert aarav_dp.status_code == 403
    assert aarav_dp.json()["detail"]["code"] == "CONCEPT_LOCKED"


@pytest.mark.asyncio
async def test_profile_me_memory_refresh_and_delete(
    auth_profile_env: AsyncClient,
) -> None:
    client = auth_profile_env

    # Trigger demo seeding and fetch Huzaifa's profile via Bearer token
    seed_resp = await client.get("/api/v1/auth/demo-users")
    assert seed_resp.status_code == 200
    by_user = {c["username"]: c["id"] for c in seed_resp.json()}
    huz_headers = auth_headers(by_user["huzaifa"])
    aarav_headers = auth_headers(by_user["aarav"])

    huz_prof_resp = await client.get(
        "/api/v1/profile/me",
        headers=huz_headers,
    )
    assert huz_prof_resp.status_code == 200
    huz_prof = huz_prof_resp.json()
    assert huz_prof["user"]["username"] == "huzaifa"
    assert huz_prof["user"]["unlock_all"] is True
    assert huz_prof["stats"]["concepts_unlocked"] == len(SEED_CONCEPTS)
    assert len(huz_prof["unlocked_concepts"]) == len(SEED_CONCEPTS)
    assert len(huz_prof["ai_memory"]["items"]) >= 4

    # Switching Bearer token to aarav yields Aarav's isolated profile and memory
    aarav_prof_resp = await client.get(
        "/api/v1/profile/me",
        headers=aarav_headers,
    )
    assert aarav_prof_resp.status_code == 200
    aarav_prof = aarav_prof_resp.json()
    assert aarav_prof["user"]["username"] == "aarav"
    assert aarav_prof["user"]["unlock_all"] is False
    assert aarav_prof["stats"]["concepts_unlocked"] < len(SEED_CONCEPTS)

    # Refresh memory on Huzaifa returns concise updated statements
    refresh_resp = await client.post(
        "/api/v1/profile/memory/refresh",
        headers=huz_headers,
    )
    assert refresh_resp.status_code == 200
    refreshed = refresh_resp.json()
    assert 4 <= len(refreshed["items"]) <= 8
    first_id = refreshed["items"][0]["id"]

    # Cross-user delete must fail cleanly (404)
    wrong_del = await client.delete(
        f"/api/v1/profile/memory/{first_id}",
        headers=aarav_headers,
    )
    assert wrong_del.status_code == 404

    # Owner delete succeeds and reduces memory items by 1
    ok_del = await client.delete(
        f"/api/v1/profile/memory/{first_id}",
        headers=huz_headers,
    )
    assert ok_del.status_code == 200
    del_data = ok_del.json()
    assert del_data["ok"] is True
    assert len(del_data["ai_memory"]["items"]) == len(refreshed["items"]) - 1

    # Kabir has seeded UserSkillState rows: profile/me and memory/refresh must handle FSRS retrievability cleanly
    kabir_headers = auth_headers(by_user["kabir"])
    kabir_prof = await client.get("/api/v1/profile/me", headers=kabir_headers)
    assert kabir_prof.status_code == 200
    assert any(c["is_due_review"] for c in kabir_prof.json()["unlocked_concepts"])
    kabir_ref = await client.post("/api/v1/profile/memory/refresh", headers=kabir_headers)
    assert kabir_ref.status_code == 200
