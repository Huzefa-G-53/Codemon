from collections.abc import AsyncGenerator
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.models.cognitive import LearnerBktState
from app.models.concept import ConceptNode, PrerequisiteEdge
from app.models.user import User
from app.seed import SEED_CONCEPTS, SEED_PREREQUISITE_EDGES
from app.services.domain_types import SkillEdgeInput, SkillNodeInput
from app.services.learner_profile import fetch_cross_concept_profile
from app.services.skill_tree_engine import compute_skill_tree, validate_dag_acyclic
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
        if exists is None:
            await conn.execute(text("CREATE DATABASE codemon_test"))
    await admin_engine.dispose()


@pytest_asyncio.fixture
async def skill_tree_env() -> AsyncGenerator[
    tuple[AsyncClient, async_sessionmaker[AsyncSession], User, dict[str, ConceptNode]],
    None,
]:
    await _ensure_test_database()
    engine: AsyncEngine = create_async_engine(_test_db_url(), poolclass=NullPool)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )

    concept_by_slug: dict[str, ConceptNode] = {}
    async with session_factory() as seed_session:
        async with seed_session.begin():
            user = User(
                username=f"tree_user_{uuid.uuid4().hex[:8]}",
                email=f"tree_{uuid.uuid4().hex[:8]}@codemon.dev",
            )
            seed_session.add(user)

            for c_data in SEED_CONCEPTS:
                node = ConceptNode(**c_data)
                seed_session.add(node)
                concept_by_slug[str(c_data["slug"])] = node
            await seed_session.flush()

            for parent_slug, child_slug in SEED_PREREQUISITE_EDGES:
                seed_session.add(
                    PrerequisiteEdge(
                        parent_node_id=concept_by_slug[parent_slug].id,
                        child_node_id=concept_by_slug[child_slug].id,
                    )
                )

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            headers=auth_headers(user.id),
        ) as client:
            yield client, session_factory, user, concept_by_slug
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def test_validate_dag_acyclic_rejects_cycles() -> None:
    with pytest.raises(ValueError, match="Cycle detected"):
        validate_dag_acyclic(
            ["a", "b"],
            [SkillEdgeInput("a", "b"), SkillEdgeInput("b", "a")],
        )

    with pytest.raises(ValueError, match="Cycle detected"):
        validate_dag_acyclic(
            ["a", "b", "c"],
            [
                SkillEdgeInput("a", "b"),
                SkillEdgeInput("b", "c"),
                SkillEdgeInput("c", "a"),
            ],
        )


def test_compute_skill_tree_enforces_4_attempt_gate() -> None:
    def _node(
        nid: str, p_mastery: float, attempts: int, transfer: int = 1
    ) -> SkillNodeInput:
        return SkillNodeInput(
            id=nid,
            slug=f"slug-{nid}",
            title=f"Title {nid}",
            description="Desc",
            concept_type="foundational_logic",
            difficulty_tier=1,
            mastery_threshold=0.80,
            p_mastery=p_mastery,
            valid_attempts_count=attempts,
            transfer_passes_count=transfer,
            preferred_pedagogy="analogy_first",
        )

    edges = [SkillEdgeInput(parent_node_id="p", child_node_id="c")]

    # Parent has p_mastery=0.85 >= 0.80, but valid_attempts_count=3 < 4 -> child LOCKED
    res_gated = compute_skill_tree(
        [_node("p", 0.85, 3), _node("c", 0.25, 0)],
        edges,
    )
    by_id_gated = {n.id: n for n in res_gated}
    assert by_id_gated["p"].status == "UNLOCKED"
    assert by_id_gated["c"].status == "LOCKED"
    assert by_id_gated["c"].missing_prerequisite_titles == ["Title p"]
    assert by_id_gated["c"].unlock_progress == 0.0

    # Once valid_attempts_count reaches 4 -> parent MASTERED, child UNLOCKED
    res_unlocked = compute_skill_tree(
        [_node("p", 0.85, 4), _node("c", 0.25, 0)],
        edges,
    )
    by_id_unlocked = {n.id: n for n in res_unlocked}
    assert by_id_unlocked["p"].status == "MASTERED"
    assert by_id_unlocked["c"].status == "UNLOCKED"
    assert by_id_unlocked["c"].missing_prerequisite_titles == []
    assert by_id_unlocked["c"].unlock_progress == 1.0


@pytest.mark.asyncio
async def test_get_skill_tree_fresh_user_no_writes_and_404(
    skill_tree_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "CODEMON_UNLOCK_ALL_NODES", False)
    client, session_factory, user, _ = skill_tree_env

    missing_resp = await client.get(f"/api/v1/skill-tree/{uuid.uuid4()}")
    assert missing_resp.status_code == 403

    resp = await client.get(f"/api/v1/skill-tree/{user.id}")
    assert resp.status_code == 200
    data = resp.json()

    assert data["summary"] == {
        "total_nodes": 22,
        "mastered_count": 0,
        "unlocked_count": 1,
        "locked_count": 21,
    }

    statuses = {n["slug"]: n["status"] for n in data["nodes"]}
    assert statuses["variables-control-flow"] == "UNLOCKED"
    for slug in (
        "functions-call-stack",
        "arrays-memory-layout",
        "pointers-references",
        "recursion-base-cases",
        "singly-linked-lists",
    ):
        assert statuses[slug] == "LOCKED"

    # Read-only GET must not insert any LearnerBktState rows
    async with session_factory() as session:
        bkt_count = (
            await session.execute(select(func.count(LearnerBktState.id)))
        ).scalar_one()
        assert bkt_count == 0


@pytest.mark.asyncio
async def test_fetch_cross_concept_profile_reads_real_prerequisite_edges(
    skill_tree_env,
) -> None:
    _, session_factory, user, concept_by_slug = skill_tree_env
    pointers = concept_by_slug["pointers-references"]

    async with session_factory() as session:
        profile = await fetch_cross_concept_profile(session, user.id, pointers)

    assert profile.prior_concept_status == [
        ("Arrays & Contiguous Memory Layout", 0.25)
    ]
