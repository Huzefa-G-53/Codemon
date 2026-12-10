from collections.abc import AsyncGenerator
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import Settings, settings
from app.core.database import Base, get_db
from app.main import app
from app.models.cognitive import BattleMatch, LearnerBktState, LearnerDoubt
from app.models.concept import ConceptNode, PrerequisiteEdge
from app.models.user import User
from app.seed import SEED_CONCEPTS, SEED_PREREQUISITE_EDGES
from tests.conftest import auth_headers


def _test_db_url() -> str:
    base, _, _ = settings.DATABASE_URL.rpartition("/")
    return f"{base}/codemon_test"


def _admin_db_url() -> str:
    base, _, _ = settings.DATABASE_URL.rpartition("/")
    return f"{base}/postgres"


async def _ensure_test_database() -> None:
    admin_engine = create_async_engine(
        _admin_db_url(), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    async with admin_engine.connect() as conn:
        exists = (
            await conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = 'codemon_test'")
            )
        ).scalar_one_or_none()
        if not exists:
            await conn.execute(text("CREATE DATABASE codemon_test"))
    await admin_engine.dispose()


@pytest_asyncio.fixture
async def feature5_db_engine() -> AsyncGenerator[AsyncEngine, None]:
    await _ensure_test_database()
    engine = create_async_engine(_test_db_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def feature5_env(
    feature5_db_engine: AsyncEngine,
) -> AsyncGenerator[
    tuple[AsyncClient, async_sessionmaker[AsyncSession], dict[str, ConceptNode]],
    None,
]:
    session_factory = async_sessionmaker(feature5_db_engine, expire_on_commit=False)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    async with session_factory() as session:
        async with session.begin():
            concept_by_slug: dict[str, ConceptNode] = {}
            for c_data in SEED_CONCEPTS:
                concept = ConceptNode(**c_data)
                session.add(concept)
                concept_by_slug[concept.slug] = concept
            await session.flush()

            for parent_slug, child_slug in SEED_PREREQUISITE_EDGES:
                session.add(
                    PrerequisiteEdge(
                        parent_node_id=concept_by_slug[parent_slug].id,
                        child_node_id=concept_by_slug[child_slug].id,
                    )
                )

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            yield client, session_factory, concept_by_slug
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_resolve_doubt_endpoint_and_overview_fields(feature5_env) -> None:
    client, session_factory, concept_by_slug = feature5_env
    pointers = concept_by_slug["pointers-references"]

    async with session_factory() as session:
        async with session.begin():
            user = User(
                username="doubt_tester",
                email="doubt@codemon.dev",
                elo_rating=1050,
            )
            session.add(user)
            await session.flush()

            doubt = LearnerDoubt(
                user_id=user.id,
                concept_node_id=pointers.id,
                doubt_tag="null_deref",
                summary="Why does dereferencing an uninitialized pointer segfault?",
                status="open",
            )
            session.add(doubt)

    overview_before = await client.get(
        f"/api/v1/cognitive/overview/{user.id}",
        headers=auth_headers(user.id),
    )
    assert overview_before.status_code == 200
    before_json = overview_before.json()
    assert before_json["open_doubts_count"] == 1
    assert len(before_json["recent_doubts"]) == 1
    item = before_json["recent_doubts"][0]
    assert item["doubt_id"] == str(doubt.id)
    assert item["concept_slug"] == "pointers-references"
    assert item["concept_title"] == pointers.title
    assert (
        item["doubt_summary"]
        == "Why does dereferencing an uninitialized pointer segfault?"
    )
    assert item["status"] == "open"

    resolve_resp = await client.patch(
        f"/api/v1/cognitive/doubts/{doubt.id}/resolve",
        headers=auth_headers(user.id),
    )
    assert resolve_resp.status_code == 200
    resolved_json = resolve_resp.json()
    assert resolved_json["doubt_id"] == str(doubt.id)
    assert resolved_json["status"] == "resolved"
    assert resolved_json["resolved_at"] is not None

    overview_after = await client.get(
        f"/api/v1/cognitive/overview/{user.id}",
        headers=auth_headers(user.id),
    )
    assert overview_after.status_code == 200
    assert overview_after.json()["open_doubts_count"] == 0
    assert overview_after.json()["recent_doubts"] == []

    missing_resp = await client.patch(
        f"/api/v1/cognitive/doubts/{uuid.uuid4()}/resolve",
        headers=auth_headers(user.id),
    )
    assert missing_resp.status_code == 404


@pytest.mark.asyncio
async def test_battle_leaderboard_ordering_and_stats(feature5_env) -> None:
    client, session_factory, concept_by_slug = feature5_env
    c1 = concept_by_slug["variables-control-flow"]
    c2 = concept_by_slug["functions-call-stack"]

    async with session_factory() as session:
        async with session.begin():
            u1 = User(username="aarav_c", email="a@codemon.dev", elo_rating=1265)
            u2 = User(username="meera_py", email="m@codemon.dev", elo_rating=1215)
            u3 = User(username="rohan_ds", email="r@codemon.dev", elo_rating=1170)
            u4 = User(username="huzefa", email="h@codemon.dev", elo_rating=1000)
            session.add_all([u1, u2, u3, u4])
            await session.flush()

            session.add_all(
                [
                    LearnerBktState(
                        user_id=u1.id,
                        concept_node_id=c1.id,
                        p_mastery=0.91,
                        valid_attempts_count=5,
                    ),
                    LearnerBktState(
                        user_id=u1.id,
                        concept_node_id=c2.id,
                        p_mastery=0.88,
                        valid_attempts_count=4,
                    ),
                    LearnerBktState(
                        user_id=u2.id,
                        concept_node_id=c1.id,
                        p_mastery=0.85,
                        valid_attempts_count=2,  # Not enough valid attempts -> not mastered
                    ),
                ]
            )

            session.add_all(
                [
                    BattleMatch(
                        user_id=u1.id,
                        boss_slug="null-sentinel",
                        boss_name="Null Sentinel",
                        boss_elo=1100,
                        outcome="WIN",
                        turns_taken=4,
                        elo_before=1250,
                        elo_after=1265,
                        elo_delta=15,
                    ),
                    BattleMatch(
                        user_id=u1.id,
                        boss_slug="null-sentinel",
                        boss_name="Null Sentinel",
                        boss_elo=1100,
                        outcome="LOSS",
                        turns_taken=5,
                        elo_before=1275,
                        elo_after=1265,
                        elo_delta=-10,
                    ),
                ]
            )

    resp = await client.get("/api/v1/battle/leaderboard")
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 4
    assert [r["username"] for r in rows] == [
        "aarav_c",
        "meera_py",
        "rohan_ds",
        "huzefa",
    ]
    assert [r["rank"] for r in rows] == [1, 2, 3, 4]
    assert rows[0]["elo_rating"] == 1265
    assert rows[0]["mastered_concepts"] == 2
    assert rows[0]["total_wins"] == 1
    assert rows[0]["total_matches"] == 2
    assert rows[1]["mastered_concepts"] == 0


@pytest.mark.asyncio
async def test_skill_tree_respects_codemon_unlock_all_nodes_flag(
    feature5_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Default in Settings class must be False so prerequisite locking works
    assert Settings.model_fields["CODEMON_UNLOCK_ALL_NODES"].default is False

    client, session_factory, _ = feature5_env
    async with session_factory() as session:
        async with session.begin():
            user = User(username="tree_tester", email="tree@codemon.dev")
            session.add(user)

    monkeypatch.setattr(settings, "CODEMON_UNLOCK_ALL_NODES", False)
    locked_resp = await client.get(
        f"/api/v1/skill-tree/{user.id}",
        headers=auth_headers(user.id),
    )
    assert locked_resp.status_code == 200
    locked_data = locked_resp.json()
    assert locked_data["summary"] == {
        "total_nodes": 22,
        "mastered_count": 0,
        "unlocked_count": 1,
        "locked_count": 21,
    }

    monkeypatch.setattr(settings, "CODEMON_UNLOCK_ALL_NODES", True)
    unlocked_resp = await client.get(
        f"/api/v1/skill-tree/{user.id}",
        headers=auth_headers(user.id),
    )
    assert unlocked_resp.status_code == 200
    unlocked_data = unlocked_resp.json()
    assert unlocked_data["summary"] == {
        "total_nodes": 22,
        "mastered_count": 0,
        "unlocked_count": 22,
        "locked_count": 0,
    }
