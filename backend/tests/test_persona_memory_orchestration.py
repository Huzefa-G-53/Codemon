from collections.abc import AsyncGenerator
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

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from app.models.cognitive import LearnerBktState, MentorInteractionLog
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.seed import SEED_CONCEPTS, SEED_QUESTIONS
from app.services.domain_types import (
    ConceptSnapshot,
    CrossConceptProfile,
    LearnerStateSnapshot,
    PersonaId,
)
from app.services.learner_profile import build_persona_memory_hooks
from app.services.prompt_compiler import (
    PERSONA_DEFINITIONS,
    compile_mentor_system_prompt,
)
from app.services.solution_guard import inspect_coach_response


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


class _FakeRedis:
    async def pipeline(self, transaction: bool = True):
        raise RuntimeError("fallback to in-memory rate limit")


class _StubMentorClient:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.last_system_prompt: str = ""

    async def complete_chat(
        self,
        *,
        system_prompt: str,
        user_message: str,
        strategy: str,
        concept_title: str,
        mode: str = "coach",
        history=None,
        max_tokens=None,
    ) -> str:
        self.last_system_prompt = system_prompt
        return self.reply


def test_all_four_personas_compile_distinct_identity_instructions() -> None:
    concept = ConceptSnapshot(
        slug="pointers-references",
        title="Pointers, Addresses & Dereferencing",
        description="Memory addresses and null safety.",
        mastery_threshold=0.80,
        bkt_p_t=0.08,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
    )
    state = LearnerStateSnapshot(
        p_mastery=0.45,
        preferred_pedagogy="step_trace",
        consecutive_failures=2,
        valid_attempts_count=1,
        error_taxonomy_counts={"null_deref": 3},
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag="null_deref",
    )

    prompts: dict[PersonaId, str] = {}
    for pid in (
        "study_buddy",
        "oversmart_rival",
        "storyteller_prof",
        "systems_architect",
    ):
        prompt = compile_mentor_system_prompt(
            concept=concept,
            state=state,
            language="c",
            code_snapshot="int *p = NULL;\nreturn *p;\n",
            stderr_snapshot="Segmentation fault (core dumped)",
            active_error_tag="null_deref",
            video_context=None,
            mode="coach",
            persona=pid,
        )
        prompts[pid] = prompt
        assert f'<persona_identity id="{pid}"' in prompt
        assert PERSONA_DEFINITIONS[pid]["name"] in prompt
        assert "<spoken_delivery_rules>" in prompt

    assert len(set(prompts.values())) == 4


def test_persona_memory_hooks_inject_prereq_recurring_error_and_crash() -> None:
    hooks = build_persona_memory_hooks(
        concept_title="Recursion & Base Case Termination",
        mastered_prerequisites=["Functions & Call Stack Frames"],
        error_taxonomy_counts={"null_deref": 3, "syntax_error": 1},
        active_error_tag="null_deref",
        stderr_snapshot="AddressSanitizer: SEGV on unknown address 0x00000000",
        open_doubts=[("mental_model", "Why does each recursive call get its own local variable?")],
    )
    joined = "\n".join(hooks)
    assert "Functions & Call Stack Frames" in joined
    assert "null_deref" in joined
    assert "3 times" in joined
    assert "AddressSanitizer: SEGV" in joined
    assert "own local variable" in joined

    concept = ConceptSnapshot(
        slug="recursion-base-cases",
        title="Recursion & Base Case Termination",
        description="Self-referential calls.",
        mastery_threshold=0.80,
        bkt_p_t=0.08,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
    )
    state = LearnerStateSnapshot(
        p_mastery=0.4,
        preferred_pedagogy="analogy_first",
        consecutive_failures=1,
        valid_attempts_count=1,
        error_taxonomy_counts={"null_deref": 3},
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag="null_deref",
    )
    cross = CrossConceptProfile(
        is_cold_start=False,
        mastered_topics=["Functions & Call Stack Frames"],
        weak_topics=[],
        prior_concept_status=[("Functions & Call Stack Frames", 0.92)],
        top_error_patterns=[("null_deref", 3)],
        best_pedagogy="analogy_first",
        pedagogy_confidence="medium",
        open_doubts=[("mental_model", "Why does each recursive call get its own local variable?")],
    )
    compiled = compile_mentor_system_prompt(
        concept=concept,
        state=state,
        language="c",
        code_snapshot="int f(int n){ return f(n-1); }",
        stderr_snapshot="AddressSanitizer: stack-overflow",
        active_error_tag="recursion_or_loop",
        video_context=None,
        mode="teach",
        cross_profile=cross,
        persona="storyteller_prof",
    )
    assert "<persona_memory_hooks>" in compiled
    assert "Functions &amp; Call Stack Frames" in compiled
    assert "null_deref" in compiled
    assert "AddressSanitizer: stack-overflow" in compiled


def test_solution_guard_redacts_leaks_for_study_buddy_and_oversmart_rival() -> None:
    ref_code = (
        "def solve(nums):\n"
        "    total = 0\n"
        "    for x in nums:\n"
        "        if x % 2 == 0:\n"
        "            total += x\n"
        "    return total\n"
    )
    leaked_reply = (
        "Hey buddy, here is the full working fix:\n"
        "```python\n"
        "def solve(arr):\n"
        "    acc = 0\n"
        "    for item in arr:\n"
        "        if item % 2 == 0:\n"
        "            acc += item\n"
        "    return acc\n"
        "```\n"
    )
    for persona_id in ("study_buddy", "oversmart_rival"):
        verdict = inspect_coach_response(
            leaked_reply,
            ref_code,
            "python",
            error_tag="logic_mismatch",
            question_title=f"Even Sum ({persona_id})",
        )
        assert verdict.leaked is True
        assert "def solve" not in verdict.sanitized_text


@pytest_asyncio.fixture
async def persona_env() -> AsyncGenerator[
    tuple[AsyncClient, async_sessionmaker[AsyncSession], User, _StubMentorClient],
    None,
]:
    await _ensure_test_database()
    engine: AsyncEngine = create_async_engine(_test_db_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    user_id = uuid.uuid4()

    async with session_factory() as session:
        user = User(
            id=user_id,
            username="persona_tester",
            email="persona@codemon.dev",
            mentor_persona="study_buddy",
        )
        session.add(user)
        c_data = SEED_CONCEPTS[0]
        concept = ConceptNode(**c_data)
        session.add(concept)
        await session.flush()
        q_data = next(
            q for q in SEED_QUESTIONS if q["concept_slug"] == concept.slug
        )
        session.add(
            Question(
                id=q_data["id"],
                concept_node_id=concept.id,
                title=q_data["title"],
                difficulty=q_data["difficulty"],
                supported_languages=q_data["supported_languages"],
                prompt_markdown=q_data["prompt_markdown"],
                starter_code_json=q_data["starter_code_json"],
                reference_solution_json=q_data["reference_solution_json"],
                test_cases_json=q_data["test_cases_json"],
                time_limit_ms=2000,
                memory_limit_mb=128,
            )
        )
        session.add(
            LearnerBktState(
                user_id=user_id,
                concept_node_id=concept.id,
                p_mastery=0.35,
                valid_attempts_count=1,
            )
        )
        await session.commit()

    stub_client = _StubMentorClient(
        "Check your loop boundary on line 3. What happens when i equals n?"
    )
    app.state.mentor_client = stub_client
    app.state.session_factory = session_factory

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as s:
            yield s

    async def _override_user() -> User:
        async with session_factory() as s:
            return await s.get(User, user_id)  # type: ignore[return-value]

    async def _override_redis() -> AsyncGenerator[_FakeRedis, None]:
        yield _FakeRedis()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user
    app.dependency_overrides[get_redis] = _override_redis

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        yield client, session_factory, user, stub_client

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_patch_persona_and_mentor_chat_persist_persona(
    persona_env: tuple[
        AsyncClient, async_sessionmaker[AsyncSession], User, _StubMentorClient
    ],
) -> None:
    """PATCH /api/v1/mentor/persona, GET /api/v1/auth/me, and POST /api/v1/mentor/chat persist persona."""
    client, session_factory, user, stub_client = persona_env

    # 1. PATCH /api/v1/mentor/persona updates User.mentor_persona
    patch_resp = await client.patch(
        "/api/v1/mentor/persona", json={"persona": "oversmart_rival"}
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json() == {"persona": "oversmart_rival"}

    # 2. GET /api/v1/auth/me exposes mentor_persona
    me_resp = await client.get("/api/v1/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["mentor_persona"] == "oversmart_rival"

    # 3. POST /api/v1/mentor/chat overrides & persists persona on User and logs persona_used
    chat_resp = await client.post(
        "/api/v1/mentor/chat",
        json={
            "user_id": str(user.id),
            "concept_slug": SEED_CONCEPTS[0]["slug"],
            "language": "python",
            "message": "Why is my loop off by one?",
            "mode": "coach",
            "persona": "storyteller_prof",
            "stream": False,
        },
    )
    assert chat_resp.status_code == 200
    assert chat_resp.json()["persona_used"] == "storyteller_prof"
    assert '<persona_identity id="storyteller_prof"' in stub_client.last_system_prompt

    async with session_factory() as session:
        refreshed_user = await session.get(User, user.id)
        assert refreshed_user is not None
        assert refreshed_user.mentor_persona == "storyteller_prof"

        logs = (
            await session.execute(
                select(MentorInteractionLog).where(
                    MentorInteractionLog.user_id == user.id
                )
            )
        ).scalars().all()
        assert len(logs) == 1
        assert logs[0].persona_used == "storyteller_prof"
