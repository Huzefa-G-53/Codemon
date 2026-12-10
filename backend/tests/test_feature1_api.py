from collections.abc import AsyncGenerator
import json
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
from app.models.cognitive import AttemptLog, LearnerBktState, MentorInteractionLog
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.services.bkt_engine import BASE_P_TRANSIT, compute_bkt_step, get_difficulty_params
from app.services.domain_types import ExecutionResult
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


@pytest_asyncio.fixture
async def api_env() -> AsyncGenerator[
    tuple[AsyncClient, async_sessionmaker[AsyncSession], User, ConceptNode, list[Question]],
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
                username=f"api_user_{uuid.uuid4().hex[:8]}",
                email=f"api_{uuid.uuid4().hex[:8]}@codemon.dev",
            )
            concept = ConceptNode(
                slug="pointers-references",
                title="Pointers, Addresses & Dereferencing",
                description="Memory addresses, pointer arithmetic, and null safety.",
                difficulty_tier=2,
                mastery_threshold=0.80,
                bkt_p_l0=0.25,
                bkt_p_t=0.08,
                bkt_p_g=0.15,
                bkt_p_s=0.10,
            )
            seed_session.add_all([user, concept])
            await seed_session.flush()

            questions = [
                Question(
                    id=f"pointers-q{i}",
                    concept_node_id=concept.id,
                    title=f"Pointer Challenge {i}",
                    difficulty=i,
                    supported_languages=["c"],
                    test_cases_json=[
                        {"stdin": "1\n", "expected_stdout": "1\n", "is_hidden": False}
                    ],
                )
                for i in range(1, 6)
            ]
            seed_session.add_all(questions)

    class _OfflineRedis:
        def pipeline(self, transaction: bool = True):
            raise ConnectionError("offline")

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    async def override_get_redis() -> AsyncGenerator[_OfflineRedis, None]:
        yield _OfflineRedis()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    workspace_api._memory_rate_buckets.clear()
    app.state.session_factory = session_factory
    app.state.mentor_client = MentorLLMClient(Settings(MENTOR_MODE="mock"))

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            headers=auth_headers(user.id),
        ) as client:
            yield client, session_factory, user, concept, questions
    finally:
        await app.state.mentor_client.close()
        app.dependency_overrides.clear()
        workspace_api._memory_rate_buckets.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_evaluate_attempt_exact_bkt_and_attempt_log(
    api_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    client, session_factory, user, concept, questions = api_env

    expected_p = 0.25
    responses = []
    for idx in range(4):
        expected_predicted = expected_p * (1.0 - 0.10) + (1.0 - expected_p) * 0.15
        p_g, p_s = get_difficulty_params(questions[idx].difficulty)
        weight = 1.15 if questions[idx].difficulty >= 3 else 1.0
        expected_next = compute_bkt_step(
            p_l=expected_p,
            is_correct=True,
            p_t=BASE_P_TRANSIT,
            p_g=p_g,
            p_s=p_s,
            weight=weight,
        )

        resp = await client.post(
            "/api/v1/workspace/submit",
            json={
                "user_id": str(user.id),
                "concept_slug": concept.slug,
                "question_id": questions[idx].id,
                "language": "c",
                "source_code": "// __MOCK_PASS__\nint main() { return 0; }",
                "keystroke_count": 30,
            },
        )
        assert resp.status_code == 200
        data = resp.json()["cognitive"]
        assert data["p_mastery_before"] == pytest.approx(expected_p)
        assert data["p_mastery_after"] == pytest.approx(expected_next)
        assert data["predicted_p_correct"] == pytest.approx(expected_predicted)
        assert data["valid_attempts_count"] == idx + 1
        responses.append(data)
        expected_p = expected_next

    assert responses[0]["newly_mastered"] is False
    assert responses[1]["newly_mastered"] is False
    assert responses[2]["newly_mastered"] is False
    assert responses[3]["is_mastered"] is True
    assert responses[3]["newly_mastered"] is True

    async with session_factory() as session:
        logs = (
            await session.execute(
                select(AttemptLog).order_by(AttemptLog.created_at.asc())
            )
        ).scalars().all()
        assert len(logs) == 4
        assert logs[0].strategy_at_attempt == "analogy_first"
        assert logs[0].predicted_p_correct == pytest.approx(
            0.25 * 0.90 + 0.75 * 0.15
        )


@pytest.mark.asyncio
async def test_hint_assisted_and_repeat_question_discounting(
    api_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    client, _, user, concept, questions = api_env

    chat_resp = await client.post(
        "/api/v1/mentor/chat",
        json={
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "language": "c",
            "message": "How do pointers work?",
            "stream": False,
        },
    )
    assert chat_resp.status_code == 200

    p_before = 0.25
    p_g, p_s = get_difficulty_params(questions[0].difficulty)
    expected_hint_p = compute_bkt_step(
        p_l=p_before, is_correct=True, p_t=BASE_P_TRANSIT, p_g=p_g, p_s=p_s, weight=0.25
    )

    first_pass = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "question_id": questions[0].id,
            "language": "c",
            "source_code": "// __MOCK_PASS__\nint main() { return 0; }",
            "keystroke_count": 30,
        },
    )
    assert first_pass.status_code == 200
    d1 = first_pass.json()["cognitive"]
    assert d1["hint_assisted"] is True
    assert d1["is_repeat_question"] is False
    assert d1["p_mastery_after"] == pytest.approx(expected_hint_p)
    assert d1["valid_attempts_count"] == 1

    repeat_pass = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "question_id": questions[0].id,
            "language": "c",
            "source_code": "// __MOCK_PASS__\nint main() { return 0; }",
            "keystroke_count": 30,
        },
    )
    assert repeat_pass.status_code == 200
    d2 = repeat_pass.json()["cognitive"]
    assert d2["is_repeat_question"] is True
    assert d2["p_mastery_after"] == pytest.approx(expected_hint_p)
    assert d2["valid_attempts_count"] == 1


@pytest.mark.asyncio
async def test_adaptive_strategy_rotation_and_clear(
    api_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    client, session_factory, user, concept, questions = api_env

    for i in range(2):
        fail_resp = await client.post(
            "/api/v1/workspace/submit",
            json={
                "user_id": str(user.id),
                "concept_slug": concept.slug,
                "question_id": questions[i].id,
                "language": "c",
                "source_code": "// __MOCK_SEGFAULT__\nint *p = 0; *p = 1;",
            },
        )
        assert fail_resp.status_code == 200

    async with client.stream(
        "POST",
        "/api/v1/mentor/chat",
        json={
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "language": "c",
            "message": "Why did it segfault?",
            "stderr_snapshot": "SIGSEGV: Segmentation fault",
            "stream": True,
        },
    ) as stream1:
        assert stream1.status_code == 200
        body1 = (await stream1.aread()).decode("utf-8")
    assert "[mock:step_trace]" in body1

    fail_3 = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "question_id": questions[2].id,
            "language": "c",
            "source_code": "// __MOCK_SEGFAULT__\nint *p = 0; *p = 1;",
        },
    )
    assert fail_3.status_code == 200
    assert fail_3.json()["cognitive"]["hint_assisted"] is True
    assert fail_3.json()["cognitive"]["preferred_pedagogy"] == "socratic_hint"

    async with session_factory() as session:
        bkt = (
            await session.execute(
                select(LearnerBktState).where(
                    LearnerBktState.user_id == user.id,
                    LearnerBktState.concept_node_id == concept.id,
                )
            )
        ).scalar_one()
        assert bkt.last_strategy_helped is False
        assert bkt.last_strategy_used is None

    async with client.stream(
        "POST",
        "/api/v1/mentor/chat",
        json={
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "language": "c",
            "message": "Still crashing",
            "stream": True,
        },
    ) as stream2:
        assert stream2.status_code == 200
        body2 = (await stream2.aread()).decode("utf-8")
    assert "[mock:socratic_hint]" in body2


@pytest.mark.asyncio
async def test_streaming_chat_json_framing_and_persistence(api_env) -> None:
    client, session_factory, user, concept, _ = api_env

    deltas: list[str] = []
    saw_done = False

    async with client.stream(
        "POST",
        "/api/v1/mentor/chat",
        json={
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "language": "python",
            "message": "Explain dereferencing",
            "stream": True,
        },
    ) as resp:
        assert resp.status_code == 200
        async for line in resp.aiter_lines():
            if not line.startswith("data: "):
                continue
            payload = line[len("data: ") :]
            if payload == "[DONE]":
                saw_done = True
                break
            parsed = json.loads(payload)
            deltas.append(parsed["delta"])

    assert saw_done is True
    assert len(deltas) >= 3

    async with session_factory() as session:
        logs = (
            await session.execute(
                select(MentorInteractionLog).where(
                    MentorInteractionLog.user_id == user.id
                )
            )
        ).scalars().all()
        assert len(logs) == 1
        assert logs[0].assistant_response == "".join(deltas)

        bkt = (
            await session.execute(
                select(LearnerBktState).where(
                    LearnerBktState.user_id == user.id,
                    LearnerBktState.concept_node_id == concept.id,
                )
            )
        ).scalar_one()
        assert bkt.last_strategy_used == "analogy_first"


@pytest.mark.asyncio
async def test_get_state_404_422_and_llm_failure_no_log(api_env) -> None:
    client, session_factory, user, concept, questions = api_env

    state_resp = await client.get(
        f"/api/v1/cognitive/state/{user.id}/{concept.slug}"
    )
    assert state_resp.status_code == 200
    assert state_resp.json()["p_mastery"] == pytest.approx(0.25)

    async with session_factory() as session:
        bkt_count = (
            await session.execute(select(func.count(LearnerBktState.id)))
        ).scalar_one()
        assert bkt_count == 0

    missing_user = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(uuid.uuid4()),
            "concept_slug": concept.slug,
            "question_id": questions[0].id,
            "language": "c",
            "source_code": "int main() { return 0; }",
        },
    )
    assert missing_user.status_code == 403

    missing_question = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "question_id": "nonexistent-q99",
            "language": "c",
            "source_code": "int main() { return 0; }",
        },
    )
    assert missing_question.status_code == 404

    disabled_eval = await client.post(
        "/api/v1/cognitive/evaluate",
        json={"user_id": str(user.id)},
    )
    assert disabled_eval.status_code == 410

    class _FailingClient:
        async def stream_chat(self, **kwargs):
            raise RuntimeError("Upstream OmniRoute 503")
            yield ""  # pragma: no cover

        async def complete_chat(self, **kwargs):
            raise RuntimeError("Upstream OmniRoute 503")

        async def close(self):
            return None

    app.state.mentor_client = _FailingClient()

    non_stream_fail = await client.post(
        "/api/v1/mentor/chat",
        json={
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "language": "c",
            "message": "Help",
            "stream": False,
        },
    )
    assert non_stream_fail.status_code == 502

    async with client.stream(
        "POST",
        "/api/v1/mentor/chat",
        json={
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "language": "c",
            "message": "Help",
            "stream": True,
        },
    ) as stream_fail:
        assert stream_fail.status_code == 200
        err_body = (await stream_fail.aread()).decode("utf-8")
    assert "event: error" in err_body
    assert "Upstream OmniRoute 503" in err_body

    async with session_factory() as session:
        mentor_log_count = (
            await session.execute(select(func.count(MentorInteractionLog.id)))
        ).scalar_one()
        assert mentor_log_count == 0
