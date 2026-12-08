from collections.abc import AsyncGenerator
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.api.v1 import skill_tree as skill_tree_api
from app.api.v1 import workspace as workspace_api
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from app.models.cognitive import AttemptLog, LearnerBktState
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.models.user import User
from app.seed import SEED_CONCEPTS, SEED_PREREQUISITE_EDGES, SEED_QUESTIONS


class _OfflineRedis:
    def pipeline(self, transaction: bool = True):
        raise ConnectionError("offline")

    async def set(self, *args, **kwargs):
        raise ConnectionError("offline")

    async def getdel(self, *args, **kwargs):
        raise ConnectionError("offline")


@pytest_asyncio.fixture
async def phase5_env(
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
        huzefa = User(username="huzefa", email="huzefa@codemon.dev")
        db.add(huzefa)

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
            slug = str(q_copy.pop("concept_slug"))
            db.add(Question(concept_node_id=concept_by_slug[slug].id, **q_copy))
        await db.commit()

    async def override_get_db():
        async with session_factory() as session:
            yield session

    async def override_get_redis():
        yield _OfflineRedis()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    workspace_api._memory_rate_buckets.clear()
    skill_tree_api._MEMORY_TESTOUT_STORE.clear()
    skill_tree_api._MEMORY_TESTOUT_USED.clear()

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, session_factory
    finally:
        app.dependency_overrides.clear()
        workspace_api._memory_rate_buckets.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_multi_user_auth_and_guest_bkt_isolation(phase5_env) -> None:
    """Registered users and 1-click guests maintain isolated BKT states without colliding with huzefa."""
    client, session_factory = phase5_env

    # Register alice
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "alice",
            "email": "alice@codemon.dev",
            "password": "secret-password-123",
        },
    )
    assert reg.status_code == 201
    alice_token = reg.json()["access_token"]
    alice_id = reg.json()["user"]["id"]
    assert reg.json()["user"]["is_guest"] is False

    # Duplicate registration rejected with 409
    dup = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "alice",
            "email": "alice2@codemon.dev",
            "password": "secret-password-123",
        },
    )
    assert dup.status_code == 409

    # Login succeeds & wrong password returns 401
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "alice", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    ok_login = await client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "alice@codemon.dev", "password": "secret-password-123"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["user"]["id"] == alice_id

    # Provision isolated guest
    guest_resp = await client.post("/api/v1/auth/guest")
    assert guest_resp.status_code == 201
    guest_token = guest_resp.json()["access_token"]
    guest_id = guest_resp.json()["user"]["id"]
    assert guest_resp.json()["user"]["is_guest"] is True
    assert guest_resp.json()["user"]["username"].startswith("guest_")

    # /me resolves the Bearer token's exact user
    me_alice = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {alice_token}"}
    )
    assert me_alice.status_code == 200
    assert me_alice.json()["id"] == alice_id

    me_guest = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {guest_token}"}
    )
    assert me_guest.status_code == 200
    assert me_guest.json()["id"] == guest_id

    # Alice passes Q1 on root concept -> Guest & huzefa remain untouched
    sub = await client.post(
        "/api/v1/workspace/submit",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={
            "user_id": alice_id,
            "concept_slug": "variables-control-flow",
            "question_id": "variables-control-flow-q1",
            "language": "python",
            "source_code": "# __MOCK_PASS__\nprint(1)",
            "keystroke_count": 30,
        },
    )
    assert sub.status_code == 200
    assert sub.json()["cognitive"]["valid_attempts_count"] == 1

    async with session_factory() as db:
        guest_states = (
            await db.execute(
                select(LearnerBktState).where(LearnerBktState.user_id == uuid.UUID(guest_id))
            )
        ).scalars().all()
        assert len(guest_states) == len(SEED_CONCEPTS)
        assert all(s.valid_attempts_count == 0 for s in guest_states)


@pytest.mark.asyncio
async def test_server_side_dag_enforcement_blocks_locked_concepts(phase5_env) -> None:
    """Locked downstream concepts return 403 CONCEPT_LOCKED with missing_prerequisites."""
    client, _ = phase5_env

    guest = await client.post("/api/v1/auth/guest")
    token = guest.json()["access_token"]
    uid = guest.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {token}"}

    # Tier 2 concept `pointers-references` is locked until prerequisite is mastered
    ws_resp = await client.get(
        "/api/v1/workspace/pointers-references", headers=headers
    )
    assert ws_resp.status_code == 403
    detail = ws_resp.json()["detail"]
    assert detail["code"] == "CONCEPT_LOCKED"
    assert detail["concept_slug"] == "pointers-references"
    assert len(detail["missing_prerequisites"]) >= 1

    # Submitting directly on locked concept is also blocked with 403
    sub_resp = await client.post(
        "/api/v1/workspace/submit",
        headers=headers,
        json={
            "user_id": uid,
            "concept_slug": "pointers-references",
            "question_id": "pointers-references-q1",
            "language": "c",
            "source_code": "// __MOCK_PASS__",
            "keystroke_count": 30,
        },
    )
    assert sub_resp.status_code == 403
    assert sub_resp.json()["detail"]["code"] == "CONCEPT_LOCKED"


@pytest.mark.asyncio
async def test_diagnostic_test_out_promotes_mastery_unlocks_children_and_blocks_replay(
    phase5_env,
) -> None:
    """Passing Diagnostic Test-Out promotes concept to MASTERED, unlocks children, and blocks replay."""
    client, session_factory = phase5_env

    guest = await client.post("/api/v1/auth/guest")
    token = guest.json()["access_token"]
    uid = guest.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {token}"}

    start = await client.post(
        "/api/v1/skill-tree/variables-control-flow/test-out/start",
        headers=headers,
        json={},
    )
    assert start.status_code == 200
    sdata = start.json()
    test_out_token = sdata["test_out_token"]
    assert sdata["time_limit_seconds"] == 180
    assert sdata["concept_slug"] == "variables-control-flow"

    submit = await client.post(
        "/api/v1/skill-tree/variables-control-flow/test-out/submit",
        headers=headers,
        json={
            "test_out_token": test_out_token,
            "submitted_code": "# __MOCK_PASS__\nprint(1)",
            "paste_burst_ratio": 0.1,
        },
    )
    assert submit.status_code == 200
    res = submit.json()
    assert res["passed"] is True
    assert len(res["unlocked_children"]) >= 1

    # Replaying the same test_out_token is rejected with 409 Conflict
    replay = await client.post(
        "/api/v1/skill-tree/variables-control-flow/test-out/submit",
        headers=headers,
        json={
            "test_out_token": test_out_token,
            "submitted_code": "# __MOCK_PASS__\nprint(1)",
        },
    )
    assert replay.status_code == 409

    # Downstream concept is now unlocked on GET /workspace/{slug}
    unlocked_slug = res["unlocked_children"][0]
    ws_ok = await client.get(f"/api/v1/workspace/{unlocked_slug}", headers=headers)
    assert ws_ok.status_code == 200

    async with session_factory() as db:
        concept = (
            await db.execute(
                select(ConceptNode).where(ConceptNode.slug == "variables-control-flow")
            )
        ).scalar_one()
        bkt = (
            await db.execute(
                select(LearnerBktState).where(
                    LearnerBktState.user_id == uuid.UUID(uid),
                    LearnerBktState.concept_node_id == concept.id,
                )
            )
        ).scalar_one()
        assert bkt.p_mastery >= 0.85
        assert bkt.valid_attempts_count >= 4
        assert bkt.transfer_passes_count >= 1


@pytest.mark.asyncio
async def test_upstream_remediation_targets_after_three_failures(phase5_env) -> None:
    """Accumulating >=3 failed attempts on an unlocked concept populates remediation_targets."""
    client, session_factory = phase5_env

    guest = await client.post("/api/v1/auth/guest")
    token = guest.json()["access_token"]
    uid = guest.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {token}"}

    # Master root concept via Test-Out so functions-call-stack is unlocked
    st = await client.post(
        "/api/v1/skill-tree/variables-control-flow/test-out/start",
        headers=headers,
        json={},
    )
    await client.post(
        "/api/v1/skill-tree/variables-control-flow/test-out/submit",
        headers=headers,
        json={
            "test_out_token": st.json()["test_out_token"],
            "submitted_code": "# __MOCK_PASS__",
        },
    )

    # Record 3 failed attempts on functions-call-stack
    for _ in range(3):
        fail = await client.post(
            "/api/v1/workspace/submit",
            headers=headers,
            json={
                "user_id": uid,
                "concept_slug": "functions-call-stack",
                "question_id": "functions-call-stack-q1",
                "language": "python",
                "source_code": "print('wrong')",
            },
        )
        assert fail.status_code == 200

    tree = await client.get(f"/api/v1/skill-tree/{uid}", headers=headers)
    assert tree.status_code == 200
    fn_node = next(
        n for n in tree.json()["nodes"] if n["slug"] == "functions-call-stack"
    )
    assert len(fn_node["remediation_targets"]) >= 1
    assert fn_node["remediation_targets"][0]["concept_slug"] == "variables-control-flow"
    assert fn_node["remediation_targets"][0]["recommended_stage"] == "practice"
