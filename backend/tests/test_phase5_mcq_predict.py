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

from app.api.v1 import workspace as workspace_api
from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.models.concept import ConceptNode, Question
from app.models.user import User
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
async def mcq_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[tuple[AsyncClient, uuid.UUID], None]:
    monkeypatch.setattr(settings, "CODEMON_UNLOCK_ALL_NODES", True)
    await _ensure_test_database()

    engine: AsyncEngine = create_async_engine(_test_db_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )

    user_id = uuid.uuid4()
    concept_id = uuid.uuid4()
    async with session_factory() as session:
        async with session.begin():
            session.add(
                User(
                    id=user_id,
                    username="mcq_tester",
                    email="mcq@codemon.dev",
                    elo_rating=1000,
                )
            )
            session.add(
                ConceptNode(
                    id=concept_id,
                    slug="variables-control-flow",
                    title="Variables, Types & Control Flow",
                    description="Test concept",
                    difficulty_tier=1,
                    concept_type="foundational_logic",
                )
            )
            session.add_all(
                [
                    Question(
                        id="vcf-mcq-1",
                        concept_node_id=concept_id,
                        title="Short-Circuit MCQ",
                        difficulty=1,
                        question_type="mcq",
                        supported_languages=["python", "c"],
                        prompt_markdown="## Problem\nWhy does `A && B` skip `B`?",
                        starter_code_json={},
                        reference_solution_json={},
                        test_cases_json=[],
                        options_json=[
                            "Compiler rewrites it",
                            "Short-circuit evaluation",
                            "Always evaluates right first",
                            "Never faults",
                        ],
                        correct_option_index=1,
                        explanation="Short-circuiting skips the right operand when the left operand is false.",
                    ),
                    Question(
                        id="vcf-predict-1",
                        concept_node_id=concept_id,
                        title="Predict Output (Hard-tagged)",
                        difficulty=3,
                        question_type="predict",
                        supported_languages=["python"],
                        prompt_markdown="## Problem\nPredict output.",
                        starter_code_json={"python": "print(2 + 3 * 4)\n"},
                        reference_solution_json={},
                        test_cases_json=[],
                        options_json=["20", "14", "24", "10"],
                        correct_option_index=1,
                        explanation="Multiplication binds tighter than addition: 2 + 12 = 14.",
                    ),
                    Question(
                        id="vcf-code-1",
                        concept_node_id=concept_id,
                        title="Code Question",
                        difficulty=1,
                        question_type="code",
                        supported_languages=["python"],
                        prompt_markdown="## Problem\nPrint 1.",
                        starter_code_json={"python": "print(0)\n"},
                        reference_solution_json={"python": "print(1)\n"},
                        test_cases_json=[
                            {"stdin": "", "expected_stdout": "1\n", "is_hidden": False}
                        ],
                    ),
                ]
            )

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    workspace_api._memory_rate_buckets.clear()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
            headers=auth_headers(user_id),
        ) as client:
            yield client, user_id
    finally:
        app.dependency_overrides.clear()
        workspace_api._memory_rate_buckets.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_workspace_hides_answers_and_grades_mcq_predict(mcq_env) -> None:
    client, user_id = mcq_env

    # 1. GET /workspace/{slug} exposes question_type + options, NEVER correct_option_index/explanation
    ws_resp = await client.get("/api/v1/workspace/concepts/variables-control-flow")
    assert ws_resp.status_code == 200, ws_resp.text
    qs = {q["id"]: q for q in ws_resp.json()["questions"]}
    assert qs["vcf-mcq-1"]["question_type"] == "mcq"
    assert len(qs["vcf-mcq-1"]["options"]) == 4
    assert "correct_option_index" not in qs["vcf-mcq-1"]
    assert "explanation" not in qs["vcf-mcq-1"]
    assert qs["vcf-predict-1"]["question_type"] == "predict"
    assert len(qs["vcf-predict-1"]["options"]) == 4
    assert "correct_option_index" not in qs["vcf-predict-1"]
    assert qs["vcf-code-1"]["question_type"] == "code"
    assert qs["vcf-code-1"]["options"] is None

    # 2. Validation errors: mcq without selected_option_index -> 422; code without source_code -> 422
    bad_mcq = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user_id),
            "concept_slug": "variables-control-flow",
            "question_id": "vcf-mcq-1",
            "language": "python",
        },
    )
    assert bad_mcq.status_code == 422

    bad_code = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user_id),
            "concept_slug": "variables-control-flow",
            "question_id": "vcf-code-1",
            "language": "python",
        },
    )
    assert bad_code.status_code == 422

    # 3. Wrong MCQ submission: passed=False, reveals correct_option_index + explanation, lowers/keeps BKT
    wrong_mcq = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user_id),
            "concept_slug": "variables-control-flow",
            "question_id": "vcf-mcq-1",
            "selected_option_index": 0,
        },
    )
    assert wrong_mcq.status_code == 200, wrong_mcq.text
    w_data = wrong_mcq.json()
    assert w_data["execution"]["passed"] is False
    assert w_data["correct_option_index"] == 1
    assert "Short-circuiting" in w_data["explanation"]
    assert w_data["cognitive"]["is_suspicious_paste"] is False
    p_after_wrong = w_data["cognitive"]["p_mastery_after"]

    # 4. Correct MCQ submission: passed=True, increases BKT, is_suspicious_paste=False even if paste_burst_ratio=1.0
    right_mcq = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user_id),
            "concept_slug": "variables-control-flow",
            "question_id": "vcf-mcq-1",
            "selected_option_index": 1,
            "paste_burst_ratio": 1.0,
            "keystroke_count": 0,
        },
    )
    assert right_mcq.status_code == 200, right_mcq.text
    r_data = right_mcq.json()
    assert r_data["execution"]["passed"] is True
    assert r_data["correct_option_index"] == 1
    assert r_data["cognitive"]["is_suspicious_paste"] is False
    assert r_data["cognitive"]["p_mastery_after"] > p_after_wrong
    assert r_data["cognitive"]["valid_attempts_count"] == 1

    # 5. Correct predict submission even at difficulty=3 CANNOT satisfy the code transfer gate
    right_pred = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user_id),
            "concept_slug": "variables-control-flow",
            "question_id": "vcf-predict-1",
            "selected_option_index": 1,
        },
    )
    assert right_pred.status_code == 200, right_pred.text
    p_data = right_pred.json()
    assert p_data["execution"]["passed"] is True
    assert p_data["correct_option_index"] == 1
    assert "14" in p_data["explanation"]
    assert p_data["cognitive"]["transfer_passes_count"] == 0
    assert p_data["cognitive"]["valid_attempts_count"] == 2
