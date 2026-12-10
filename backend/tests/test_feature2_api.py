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

from app.api.v1 import workspace as workspace_api
from app.core.config import Settings, settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from app.models.cognitive import AttemptLog, LearnerBktState
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.services.domain_types import ExecutionResult, TestCaseResult
from app.services.mentor_service import MentorLLMClient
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


class _OfflineRedis:
    """Forces workspace rate limiter onto its deterministic in-memory fallback."""

    def pipeline(self, transaction: bool = True):
        raise ConnectionError("Test offline Redis")


@pytest_asyncio.fixture
async def workspace_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[
    tuple[AsyncClient, async_sessionmaker[AsyncSession], User, ConceptNode, Question],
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

    async with session_factory() as seed_session:
        async with seed_session.begin():
            user = User(
                username=f"ws_user_{uuid.uuid4().hex[:8]}",
                email=f"ws_{uuid.uuid4().hex[:8]}@codemon.dev",
            )
            ptr_concept = ConceptNode(
                slug="pointers-references",
                title="Pointers, Addresses & Dereferencing",
                description="Memory addresses, pointer arithmetic, null safety.",
                difficulty_tier=2,
            )
            var_concept = ConceptNode(
                slug="variables-control-flow",
                title="Variables, Types & Control Flow",
                description="Loops and conditionals.",
                difficulty_tier=1,
            )
            seed_session.add_all([user, ptr_concept, var_concept])
            await seed_session.flush()

            ptr_q1 = Question(
                id="pointers-references-q1",
                concept_node_id=ptr_concept.id,
                title="Swap Two Integers via Pointers",
                difficulty=1,
                supported_languages=["c"],
                prompt_markdown="## Problem\nSwap.\n\n## Input Format\nx y\n\n## Output Format\ny x",
                starter_code_json={"c": "int main(void) { return 0; }"},
                reference_solution_json={"c": "// secret solution"},
                test_cases_json=[
                    {"stdin": "3 9\n", "expected_stdout": "9 3\n", "is_hidden": False},
                    {"stdin": "1 2\n", "expected_stdout": "2 1\n", "is_hidden": True},
                ],
            )
            var_q1 = Question(
                id="variables-control-flow-q1",
                concept_node_id=var_concept.id,
                title="Even Sum",
                difficulty=1,
                supported_languages=["python", "c"],
                prompt_markdown="## Problem\nSum.\n\n## Input Format\nN\n\n## Output Format\nsum",
                starter_code_json={"python": "print(0)", "c": "int main(){return 0;}"},
                reference_solution_json={"python": "secret", "c": "secret"},
                test_cases_json=[
                    {"stdin": "0\n", "expected_stdout": "0\n", "is_hidden": False},
                    {"stdin": "1\n2\n", "expected_stdout": "2\n", "is_hidden": True},
                ],
            )
            seed_session.add_all([ptr_q1, var_q1])

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    async def override_get_redis() -> AsyncGenerator[_OfflineRedis, None]:
        yield _OfflineRedis()

    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    workspace_api._memory_rate_buckets.clear()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    app.state.session_factory = session_factory
    app.state.mentor_client = MentorLLMClient(Settings(MENTOR_MODE="mock"))

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            headers=auth_headers(user.id),
        ) as client:
            yield client, session_factory, user, ptr_concept, ptr_q1
    finally:
        await app.state.mentor_client.close()
        app.dependency_overrides.clear()
        workspace_api._memory_rate_buckets.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_get_concept_workspace_masks_hidden_tests_and_solutions(
    workspace_env,
) -> None:
    client, _, _, _, _ = workspace_env

    resp = await client.get("/api/v1/workspace/concepts/pointers-references")
    assert resp.status_code == 200
    data = resp.json()

    assert data["slug"] == "pointers-references"
    assert len(data["questions"]) == 1
    q = data["questions"][0]
    assert q["supported_languages"] == ["c"]
    assert "reference_solution_json" not in q
    assert len(q["sample_test_cases"]) == 1
    assert q["sample_test_cases"][0]["stdin"] == "3 9\n"


@pytest.mark.asyncio
async def test_workspace_run_scratchpad_does_not_mutate_bkt(
    workspace_env,
) -> None:
    client, session_factory, _, _, _ = workspace_env

    resp = await client.post(
        "/api/v1/workspace/run",
        json={
            "language": "python",
            "source_code": "# __MOCK_PASS__\nprint(42)",
            "custom_stdin": "123\n",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["phase"] == "run"

    async with session_factory() as session:
        attempts = (
            await session.execute(select(func.count(AttemptLog.id)))
        ).scalar_one()
        bkt_rows = (
            await session.execute(select(func.count(LearnerBktState.id)))
        ).scalar_one()
        assert attempts == 0
        assert bkt_rows == 0


@pytest.mark.asyncio
async def test_workspace_submit_passes_and_updates_bkt(workspace_env) -> None:
    client, session_factory, user, _, ptr_q1 = workspace_env

    resp = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user.id),
            "concept_slug": "pointers-references",
            "question_id": ptr_q1.id,
            "language": "c",
            "source_code": "// __MOCK_PASS__",
        },
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["execution"]["passed"] is True
    results = data["execution"]["test_results"]
    assert len(results) == 2

    # Visible test case exposes outputs
    assert results[0]["is_hidden"] is False
    assert results[0]["actual_stdout"] == "9 3\n"
    assert results[0]["expected_stdout"] == "9 3\n"

    # Hidden test case masks sensitive fields
    assert results[1]["is_hidden"] is True
    assert results[1]["actual_stdout"] is None
    assert results[1]["expected_stdout"] is None
    assert results[1]["stderr"] is None

    assert data["cognitive"]["p_mastery_after"] > data["cognitive"]["p_mastery_before"]

    async with session_factory() as session:
        attempts = (
            await session.execute(select(func.count(AttemptLog.id)))
        ).scalar_one()
        assert attempts == 1


@pytest.mark.asyncio
async def test_workspace_submit_hidden_failure_masks_top_level_stderr(
    workspace_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _, user, _, ptr_q1 = workspace_env

    async def fake_execute_code(**kwargs) -> ExecutionResult:
        return ExecutionResult(
            phase="run",
            exit_code=139,
            stdout="secret_hidden_stdout",
            stderr="Segmentation fault (core dumped)",
            timed_out=False,
            runtime_ms=18,
            passed=False,
            test_results=[
                TestCaseResult(
                    index=0,
                    passed=True,
                    is_hidden=False,
                    actual_stdout="9 3\n",
                    expected_stdout="9 3\n",
                    stderr="",
                    runtime_ms=5,
                ),
                TestCaseResult(
                    index=1,
                    passed=False,
                    is_hidden=True,
                    actual_stdout="secret_hidden_stdout",
                    expected_stdout="2 1\n",
                    stderr="Segmentation fault (core dumped)",
                    runtime_ms=13,
                ),
            ],
        )

    monkeypatch.setattr(workspace_api, "execute_code", fake_execute_code)

    resp = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user.id),
            "concept_slug": "pointers-references",
            "question_id": ptr_q1.id,
            "language": "c",
            "source_code": "int *p = 0; *p = 1;",
        },
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["execution"]["passed"] is False
    assert data["execution"]["stdout"] == ""
    assert data["execution"]["stderr"] == "Hidden test case failed"
    assert data["execution"]["test_results"][1]["stderr"] is None
    assert data["execution"]["test_results"][1]["actual_stdout"] is None
    assert data["cognitive"]["classified_error_tag"] == "null_deref"


@pytest.mark.asyncio
async def test_workspace_submit_unsupported_language_and_mismatched_question(
    workspace_env,
) -> None:
    client, _, user, _, ptr_q1 = workspace_env

    unsupported_resp = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user.id),
            "concept_slug": "pointers-references",
            "question_id": ptr_q1.id,
            "language": "python",
            "source_code": "print(1)",
        },
    )
    assert unsupported_resp.status_code == 422

    mismatched_resp = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user.id),
            "concept_slug": "pointers-references",
            "question_id": "variables-control-flow-q1",
            "language": "c",
            "source_code": "int main() { return 0; }",
        },
    )
    assert mismatched_resp.status_code == 400


@pytest.mark.asyncio
async def test_workspace_submit_infra_error_returns_503_without_bkt_penalty(
    workspace_env,
) -> None:
    client, session_factory, user, _, ptr_q1 = workspace_env

    resp = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user.id),
            "concept_slug": "pointers-references",
            "question_id": ptr_q1.id,
            "language": "c",
            "source_code": "// __MOCK_INFRA_ERROR__",
        },
    )
    assert resp.status_code == 503

    async with session_factory() as session:
        attempts = (
            await session.execute(select(func.count(AttemptLog.id)))
        ).scalar_one()
        bkt_rows = (
            await session.execute(select(func.count(LearnerBktState.id)))
        ).scalar_one()
        assert attempts == 0
        assert bkt_rows == 0


@pytest.mark.asyncio
async def test_get_demo_user_endpoint(workspace_env) -> None:
    client, session_factory, _, _, _ = workspace_env

    # Unauthenticated request must return 401
    unauth_resp = await client.get("/api/v1/workspace/demo-user", headers={"Authorization": ""})
    assert unauth_resp.status_code == 401

    async with session_factory() as session:
        async with session.begin():
            huz = User(
                username="huzefa",
                email="huzefa@codemon.dev",
                elo_rating=1000,
                streak_days=1,
            )
            session.add(huz)
            await session.flush()
            huz_id = huz.id

    ok_resp = await client.get("/api/v1/workspace/demo-user", headers=auth_headers(huz_id))
    assert ok_resp.status_code == 200
    assert ok_resp.json()["username"] == "huzefa"
