from collections.abc import AsyncGenerator
import shutil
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
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from app.models.cognitive import (
    AttemptLog,
    LearnerBktState,
    LearnerDiagnosticEvent,
    WorkspaceProcessEvent,
)
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.services import sandbox_runner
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
    def pipeline(self, transaction: bool = True):
        raise ConnectionError("Test offline Redis")


@pytest_asyncio.fixture
async def free_run_env(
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
                username=f"freerun_{uuid.uuid4().hex[:8]}",
                email=f"freerun_{uuid.uuid4().hex[:8]}@codemon.dev",
            )
            concept = ConceptNode(
                slug="variables-control-flow",
                title="Variables, Types & Control Flow",
                description="Loops and conditionals.",
                difficulty_tier=1,
            )
            seed_session.add_all([user, concept])
            await seed_session.flush()

            question = Question(
                id="free-run-test-q1",
                concept_node_id=concept.id,
                title="Double Input",
                difficulty=1,
                supported_languages=["python", "c"],
                prompt_markdown="Print 2 * n.",
                starter_code_json={"python": "n = int(input())\nprint(n * 2)\n"},
                reference_solution_json={"python": "n = int(input())\nprint(n * 2)\n"},
                test_cases_json=[
                    {"stdin": "5\n", "expected_stdout": "10\n", "is_hidden": False},
                    {"stdin": "9\n", "expected_stdout": "18\n", "is_hidden": True},
                ],
            )
            seed_session.add(question)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    async def override_get_redis() -> AsyncGenerator[_OfflineRedis, None]:
        yield _OfflineRedis()

    async def _local_wrapper(
        *,
        language,
        source_code,
        test_cases,
        time_limit_ms: int = 2000,
        memory_limit_mb: int = 128,
        sanitize: bool = True,
        free_run: bool = False,
        custom_stdin: str = "",
    ):
        del memory_limit_mb
        return await sandbox_runner._execute_local_async(
            language=language,
            source_code=source_code,
            test_cases=test_cases,
            time_limit_ms=time_limit_ms,
            sanitize=sanitize,
            free_run=free_run,
            custom_stdin=custom_stdin,
        )

    monkeypatch.setattr(settings, "SANDBOX_MODE", "local")
    monkeypatch.setattr(sandbox_runner, "_execute_docker_async", _local_wrapper)
    workspace_api._memory_rate_buckets.clear()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    app.state.session_factory = session_factory

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            headers=auth_headers(user.id),
        ) as client:
            yield client, session_factory, user, concept, question
    finally:
        app.dependency_overrides.clear()
        workspace_api._memory_rate_buckets.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_learning_mode_free_run_python_and_c_succeed_with_zero_test_cases(
    free_run_env,
) -> None:
    client, _, user, concept, _ = free_run_env

    resp = await client.post(
        "/api/v1/workspace/run",
        json={
            "language": "python",
            "source_code": 'print("Hi")\n',
            "custom_stdin": "",
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "execution_mode": "free_run",
            "mode": "teach",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["execution_mode"] == "free_run"
    assert data["status"] == "ran"
    assert data["passed"] is True
    assert data["exit_code"] == 0
    assert data["stdout"] == "Hi\n"
    assert data["stderr"] == ""
    assert data["test_results"] == []
    assert data["passed_cases"] == 0
    assert data["total_cases"] == 0

    if shutil.which("gcc") is not None:
        c_resp = await client.post(
            "/api/v1/workspace/run",
            json={
                "language": "c",
                "source_code": '#include <stdio.h>\nint main(void) { printf("Hi\\n"); return 0; }\n',
                "custom_stdin": "",
                "user_id": str(user.id),
                "concept_slug": concept.slug,
                "mode": "learn",
            },
        )
        assert c_resp.status_code == 200
        c_data = c_resp.json()
        assert c_data["execution_mode"] == "free_run"
        assert c_data["status"] == "ran"
        assert c_data["passed"] is True
        assert c_data["stdout"] == "Hi\n"
        assert c_data["test_results"] == []


@pytest.mark.asyncio
async def test_learning_mode_free_run_custom_stdin_works_cleanly(free_run_env) -> None:
    client, _, user, concept, _ = free_run_env

    resp = await client.post(
        "/api/v1/workspace/run",
        json={
            "language": "python",
            "source_code": 'name = input().strip()\nprint(f"Hello, {name}!")\n',
            "custom_stdin": "Codemon\n",
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "execution_mode": "free_run",
            "mode": "teach",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["execution_mode"] == "free_run"
    assert data["status"] == "ran"
    assert data["passed"] is True
    assert data["exit_code"] == 0
    assert data["stdout"] == "Hello, Codemon!\n"
    assert data["test_results"] == []


@pytest.mark.asyncio
async def test_learning_mode_free_run_real_runtime_and_compile_errors_fail(
    free_run_env,
) -> None:
    client, _, user, concept, _ = free_run_env

    rt_resp = await client.post(
        "/api/v1/workspace/run",
        json={
            "language": "python",
            "source_code": "print(1 / 0)\n",
            "custom_stdin": "",
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "execution_mode": "free_run",
        },
    )
    assert rt_resp.status_code == 200
    rt_data = rt_resp.json()
    assert rt_data["execution_mode"] == "free_run"
    assert rt_data["status"] == "runtime_error"
    assert rt_data["passed"] is False
    assert rt_data["exit_code"] != 0
    assert "ZeroDivisionError" in rt_data["stderr"]
    assert rt_data["test_results"] == []

    if shutil.which("gcc") is not None:
        comp_resp = await client.post(
            "/api/v1/workspace/run",
            json={
                "language": "c",
                "source_code": "int main(void) { return 0 }\n",
                "custom_stdin": "",
                "user_id": str(user.id),
                "concept_slug": concept.slug,
                "execution_mode": "free_run",
            },
        )
        assert comp_resp.status_code == 200
        comp_data = comp_resp.json()
        assert comp_data["execution_mode"] == "free_run"
        assert comp_data["phase"] == "compile"
        assert comp_data["status"] == "compile_error"
        assert comp_data["passed"] is False
        assert comp_data["test_results"] == []


@pytest.mark.asyncio
async def test_practice_evaluate_mode_preserves_case_diffs_and_masking(
    free_run_env,
) -> None:
    client, _, user, concept, question = free_run_env

    fail_resp = await client.post(
        "/api/v1/workspace/run",
        json={
            "language": "python",
            "source_code": 'n = int(input())\nprint(n + 1)\n',
            "custom_stdin": "",
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "question_id": question.id,
            "execution_mode": "evaluate",
            "mode": "practice",
        },
    )
    assert fail_resp.status_code == 200
    fail_data = fail_resp.json()
    assert fail_data["execution_mode"] == "evaluate"
    assert fail_data["status"] == "failed"
    assert fail_data["passed"] is False
    assert fail_data["total_cases"] == 1
    assert fail_data["passed_cases"] == 0
    assert len(fail_data["test_results"]) == 1
    assert fail_data["test_results"][0]["expected_stdout"] == "10\n"
    assert fail_data["test_results"][0]["actual_stdout"] == "6\n"

    pass_resp = await client.post(
        "/api/v1/workspace/run",
        json={
            "language": "python",
            "source_code": 'n = int(input())\nprint(n * 2)\n',
            "custom_stdin": "",
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "question_id": question.id,
            "execution_mode": "evaluate",
            "mode": "practice",
        },
    )
    assert pass_resp.status_code == 200
    pass_data = pass_resp.json()
    assert pass_data["execution_mode"] == "evaluate"
    assert pass_data["status"] == "passed"
    assert pass_data["passed"] is True
    assert pass_data["passed_cases"] == 1
    assert pass_data["total_cases"] == 1


@pytest.mark.asyncio
async def test_learning_mode_free_run_causes_zero_cognitive_telemetry_pollution(
    free_run_env,
) -> None:
    client, session_factory, user, concept, _ = free_run_env

    # Run both successful and failing scratchpad code in Learning Mode
    for code in ('print("Hi")\n', "print(1 / 0)\n"):
        resp = await client.post(
            "/api/v1/workspace/run",
            json={
                "language": "python",
                "source_code": code,
                "custom_stdin": "",
                "user_id": str(user.id),
                "concept_slug": concept.slug,
                "execution_mode": "free_run",
                "mode": "teach",
            },
        )
        assert resp.status_code == 200

    async with session_factory() as session:
        bkt_count = (
            await session.execute(select(func.count(LearnerBktState.id)))
        ).scalar_one()
        attempt_count = (
            await session.execute(select(func.count(AttemptLog.id)))
        ).scalar_one()
        diag_count = (
            await session.execute(select(func.count(LearnerDiagnosticEvent.id)))
        ).scalar_one()
        proc_count = (
            await session.execute(select(func.count(WorkspaceProcessEvent.id)))
        ).scalar_one()

    assert bkt_count == 0
    assert attempt_count == 0
    assert diag_count == 0
    assert proc_count == 0
