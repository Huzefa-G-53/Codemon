from collections.abc import AsyncGenerator
from typing import Literal
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import select, text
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
from app.models.cognitive import LearnerDoubt
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.models.user import User
from app.seed import SEED_CONCEPTS, SEED_PREREQUISITE_EDGES, SEED_QUESTIONS
from app.services.bkt_engine import BASE_P_TRANSIT, compute_bkt_step, get_difficulty_params
from app.services.doubt_extractor import classify_doubt
from app.services.error_classifier import classify_error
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
        if not exists:
            await conn.execute(text("CREATE DATABASE codemon_test"))
    await admin_engine.dispose()


@pytest_asyncio.fixture
async def phase1_env() -> AsyncGenerator[
    tuple[AsyncClient, async_sessionmaker[AsyncSession], User, dict[str, ConceptNode]],
    None,
]:
    await _ensure_test_database()
    engine: AsyncEngine = create_async_engine(_test_db_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as session:
        async with session.begin():
            user = User(
                username=f"phase1_{uuid.uuid4().hex[:6]}",
                email=f"phase1_{uuid.uuid4().hex[:6]}@codemon.dev",
                unlock_all=True,
            )
            session.add(user)

            concept_by_slug: dict[str, ConceptNode] = {}
            for c_data in SEED_CONCEPTS:
                node = ConceptNode(**c_data)
                session.add(node)
                concept_by_slug[node.slug] = node
            await session.flush()

            for parent_slug, child_slug in SEED_PREREQUISITE_EDGES:
                session.add(
                    PrerequisiteEdge(
                        parent_node_id=concept_by_slug[parent_slug].id,
                        child_node_id=concept_by_slug[child_slug].id,
                    )
                )

            for q_data in SEED_QUESTIONS:
                node = concept_by_slug[str(q_data["concept_slug"])]
                session.add(
                    Question(
                        id=str(q_data["id"]),
                        concept_node_id=node.id,
                        title=str(q_data["title"]),
                        difficulty=int(q_data["difficulty"]),  # type: ignore[arg-type]
                        supported_languages=list(q_data["supported_languages"]),  # type: ignore[arg-type]
                        prompt_markdown=str(q_data["prompt_markdown"]),
                        starter_code_json=dict(q_data["starter_code_json"]),  # type: ignore[arg-type]
                        reference_solution_json=dict(q_data["reference_solution_json"]),  # type: ignore[arg-type]
                        test_cases_json=list(q_data["test_cases_json"]),  # type: ignore[arg-type]
                    )
                )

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
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
            headers=auth_headers(user.id),
        ) as client:
            yield client, session_factory, user, concept_by_slug
    finally:
        await app.state.mentor_client.close()
        app.dependency_overrides.clear()
        workspace_api._memory_rate_buckets.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_failures_never_pad_valid_attempts_and_q1_to_q4_unlock_mastery(
    phase1_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    client, _, user, _ = phase1_env
    slug = "variables-control-flow"

    # 4 failed submissions must keep valid_attempts_count == 0
    for idx in range(1, 5):
        fail_resp = await client.post(
            "/api/v1/workspace/submit",
            json={
                "user_id": str(user.id),
                "concept_slug": slug,
                "question_id": f"{slug}-q{idx}",
                "language": "c",
                "source_code": "// __MOCK_COMPILE_ERROR__\nint main(void) { missing_semicolon }",
            },
        )
        assert fail_resp.status_code == 200
        cog = fail_resp.json()["cognitive"]
        assert cog["valid_attempts_count"] == 0
        assert cog["is_mastered"] is False

    # Now solve Q1..Q4 cleanly with authentic keystrokes
    fresh_slug = "functions-call-stack"
    last_data = None
    for idx in range(1, 5):
        pass_resp = await client.post(
            "/api/v1/workspace/submit",
            json={
                "user_id": str(user.id),
                "concept_slug": fresh_slug,
                "question_id": f"{fresh_slug}-q{idx}",
                "language": "python",
                "source_code": "# __MOCK_PASS__\nprint(0)",
                "keystroke_count": 30,
            },
        )
        assert pass_resp.status_code == 200
        last_data = pass_resp.json()["cognitive"]
        assert last_data["valid_attempts_count"] == idx

    assert last_data is not None
    assert last_data["p_mastery_after"] >= 0.80
    assert last_data["transfer_passes_count"] >= 1
    assert last_data["is_mastered"] is True
    assert last_data["newly_mastered"] is True


@pytest.mark.asyncio
async def test_teach_mode_messages_do_not_trigger_hint_assisted_penalty(
    phase1_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    client, _, user, _ = phase1_env
    slug = "arrays-memory-layout"

    # Ask a Teach-mode question in Learn stage
    teach_chat = await client.post(
        "/api/v1/mentor/chat",
        json={
            "user_id": str(user.id),
            "concept_slug": slug,
            "language": "c",
            "mode": "teach",
            "message": "Why are C arrays contiguous in memory?",
            "stream": False,
        },
    )
    assert teach_chat.status_code == 200

    # First Practice submission should NOT be penalized as hint_assisted
    q1_resp = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user.id),
            "concept_slug": slug,
            "question_id": f"{slug}-q1",
            "language": "c",
            "source_code": "// __MOCK_PASS__\nint main(void) { return 0; }",
            "keystroke_count": 30,
        },
    )
    assert q1_resp.status_code == 200
    q1_json = q1_resp.json()["cognitive"]
    assert q1_json["hint_assisted"] is False
    p_g, p_s = get_difficulty_params(1)
    expected_full = compute_bkt_step(
        p_l=0.25, is_correct=True, p_t=BASE_P_TRANSIT, p_g=p_g, p_s=p_s
    )
    assert q1_json["p_mastery_after"] == pytest.approx(expected_full)

    # Asking a Coach-mode question MUST still apply 0.25x hint_assisted discounting
    coach_chat = await client.post(
        "/api/v1/mentor/chat",
        json={
            "user_id": str(user.id),
            "concept_slug": slug,
            "language": "c",
            "mode": "coach",
            "message": "Why does my loop go out of bounds?",
            "stream": False,
        },
    )
    assert coach_chat.status_code == 200

    q2_resp = await client.post(
        "/api/v1/workspace/submit",
        json={
            "user_id": str(user.id),
            "concept_slug": slug,
            "question_id": f"{slug}-q2",
            "language": "c",
            "source_code": "// __MOCK_PASS__\nint main(void) { return 0; }",
            "keystroke_count": 30,
        },
    )
    assert q2_resp.status_code == 200
    assert q2_resp.json()["cognitive"]["hint_assisted"] is True


@pytest.mark.asyncio
async def test_mentor_chat_forwards_last_8_history_turns(phase1_env) -> None:
    client, _, user, _ = phase1_env
    captured_histories: list[list[tuple[Literal["user", "assistant"], str]]] = []

    class _RecordingMentorClient:
        async def complete_chat(self, **kwargs) -> str:
            captured_histories.append(list(kwargs.get("history") or []))
            return "Remembering your earlier check-in answer!"

        async def stream_chat(self, **kwargs):
            captured_histories.append(list(kwargs.get("history") or []))
            yield "Streaming with multi-turn memory."

        async def close(self) -> None:
            return None

    original_client = app.state.mentor_client
    app.state.mentor_client = _RecordingMentorClient()
    try:
        ten_turns = [
            {
                "role": "user" if i % 2 == 0 else "assistant",
                "content": f"turn-{i}",
            }
            for i in range(10)
        ]
        resp = await client.post(
            "/api/v1/mentor/chat",
            json={
                "user_id": str(user.id),
                "concept_slug": "pointers-references",
                "language": "c",
                "mode": "teach",
                "message": "My answer is 0x1004",
                "history": ten_turns,
                "stream": False,
            },
        )
        assert resp.status_code == 200
        assert len(captured_histories) == 1
        assert len(captured_histories[0]) == 8
        assert captured_histories[0][0] == ("user", "turn-2")
        assert captured_histories[0][-1] == ("assistant", "turn-9")
    finally:
        app.state.mentor_client = original_client


@pytest.mark.asyncio
async def test_doubt_extractor_meta_prompt_filtering_and_lowercase_status(
    phase1_env,
) -> None:
    for meta in (
        "hint",
        "Give me a hint please?",
        "Socratic hint",
        "Can you help?",
        "Show solution",
        "What next?",
        "continue",
    ):
        assert classify_doubt(meta) is None, f"Expected meta-prompt ignored: {meta}"

    genuine = classify_doubt("Why do we need a base case in recursion?")
    assert genuine is not None
    assert genuine[0] == "why_needed"

    client, session_factory, user, concept_by_slug = phase1_env
    concept = concept_by_slug["recursion-base-cases"]

    async with session_factory() as session:
        async with session.begin():
            legacy_doubt = LearnerDoubt(
                user_id=user.id,
                concept_node_id=concept.id,
                doubt_tag="terminology",
                summary="Legacy uppercase resolved doubt",
                status="RESOLVED",
            )
            open_doubt = LearnerDoubt(
                user_id=user.id,
                concept_node_id=concept.id,
                doubt_tag="mental_model",
                summary="How do recursive frames unwind?",
                status="open",
            )
            session.add_all([legacy_doubt, open_doubt])

    resolve_resp = await client.patch(
        f"/api/v1/cognitive/doubts/{open_doubt.id}/resolve"
    )
    assert resolve_resp.status_code == 200
    assert resolve_resp.json()["status"] == "resolved"

    async with session_factory() as session:
        rows = (
            await session.execute(
                select(LearnerDoubt).where(LearnerDoubt.user_id == user.id)
            )
        ).scalars().all()
        assert {r.status for r in rows} == {"resolved"}


def test_error_classifier_broadened_gcc_and_python_windows() -> None:
    # GCC diagnostic past line 15 (on line 24) must still classify as type_or_symbol
    padding = "\n".join(
        f"main.c:{i}:1: note: in expansion of macro 'M{i}'" for i in range(1, 23)
    )
    gcc_stderr = f"{padding}\nmain.c:25:9: error: 'undeclared_ptr' undeclared (first use in this function)"
    assert classify_error("c", "compile", 1, gcc_stderr, passed=False) == "type_or_symbol"

    # Multi-line Python traceback with trailing context and indented echoed fake string
    py_stderr = (
        "Traceback (most recent call last):\n"
        '  File "main.py", line 5, in helper\n'
        '    msg = "KeyError: fake echoed literal"\n'
        "  File \"main.py\", line 9, in <module>\n"
        "IndentationError: unindent does not match any outer indentation level\n"
    )
    assert classify_error("python", "compile", 1, py_stderr, passed=False) == "syntax_error"
