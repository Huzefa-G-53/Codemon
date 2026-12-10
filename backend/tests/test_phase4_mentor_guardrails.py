from datetime import datetime, timezone
import json
from types import SimpleNamespace
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from app.models.cognitive import LearnerDoubt, MentorInteractionLog
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.services.attempt_evaluator import record_evaluated_attempt
from app.services.doubt_extractor import (
    classify_learner_doubt,
    extract_and_store_doubt,
)
from app.services.learner_profile import select_optimal_strategy
from app.services.solution_guard import (
    compute_structural_similarity,
    inspect_coach_response,
)
from tests.conftest import auth_headers


class _OfflineRedis:
    def pipeline(self, transaction: bool = True):
        raise ConnectionError("offline")


def test_solution_guard_redacts_renamed_python_and_c_solutions_but_allows_hints() -> None:
    """AST guardrail catches renamed-variable Python & C17 reference solutions while allowing hints."""
    py_ref = (
        "def reverse_list(nums):\n"
        "    left, right = 0, len(nums) - 1\n"
        "    while left < right:\n"
        "        nums[left], nums[right] = nums[right], nums[left]\n"
        "        left += 1\n"
        "        right -= 1\n"
        "    return nums\n"
    )
    py_renamed_leak = (
        "Here is how you can fix it:\n"
        "```python\n"
        "def flip_arr(arr):\n"
        "    i, j = 0, len(arr) - 1\n"
        "    while i < j:\n"
        "        arr[i], arr[j] = arr[j], arr[i]\n"
        "        i += 1\n"
        "        j -= 1\n"
        "    return arr\n"
        "```\n"
    )
    sim_py = compute_structural_similarity(
        py_renamed_leak.split("```python\n")[1].split("```")[0], py_ref, "python"
    )
    assert sim_py > 0.58
    verdict_py = inspect_coach_response(
        py_renamed_leak, py_ref, "python", error_tag="out_of_bounds", question_title="Reverse Array"
    )
    assert verdict_py.leaked is True
    assert "CodeMon Guardrail: Solution structure redacted" in verdict_py.sanitized_text
    assert "flip_arr" not in verdict_py.sanitized_text

    # Different conceptual example or hint passes without redaction
    py_hint = (
        "Think about two indices moving inward.\n"
        "```python\n"
        "total = sum(x for x in range(5))\n"
        "print(total)\n"
        "```\n"
        "When should your two pointers stop?"
    )
    verdict_hint = inspect_coach_response(py_hint, py_ref, "python")
    assert verdict_hint.leaked is False
    assert verdict_hint.sanitized_text == py_hint

    # C17 pointer swap with renamed variables
    c_ref = (
        "#include <stdio.h>\n"
        "void swap(int *a, int *b) {\n"
        "    int tmp = *a;\n"
        "    *a = *b;\n"
        "    *b = tmp;\n"
        "}\n"
        "int main(void) {\n"
        "    int x, y;\n"
        "    scanf(\"%d %d\", &x, &y);\n"
        "    swap(&x, &y);\n"
        "    printf(\"%d %d\\n\", x, y);\n"
        "    return 0;\n"
        "}\n"
    )
    c_renamed_leak = (
        "Try this code:\n"
        "```c\n"
        "#include <stdio.h>\n"
        "void exchange(int *p, int *q) {\n"
        "    int hold = *p;\n"
        "    *p = *q;\n"
        "    *q = hold;\n"
        "}\n"
        "int main(void) {\n"
        "    int u, v;\n"
        "    scanf(\"%d %d\", &u, &v);\n"
        "    exchange(&u, &v);\n"
        "    printf(\"%d %d\\n\", u, v);\n"
        "    return 0;\n"
        "}\n"
        "```\n"
    )
    verdict_c = inspect_coach_response(c_renamed_leak, c_ref, "c", error_tag="null_deref")
    assert verdict_c.leaked is True
    assert verdict_c.max_similarity > 0.58
    assert "CodeMon Guardrail: Solution structure redacted" in verdict_c.sanitized_text


def test_empirical_strategy_bandit_pivots_after_failures_and_respects_priors() -> None:
    """UCB1 strategy selector pivots away from failing socratic_question toward domain prior."""
    logs = [
        SimpleNamespace(strategy_used="socratic_question", led_to_unassisted_pass=False),
        SimpleNamespace(strategy_used="socratic_question", led_to_unassisted_pass=False),
    ]
    decision_mem = select_optimal_strategy(
        logs,  # type: ignore[arg-type]
        error_taxonomy_counts={"null_deref": 3},
    )
    assert decision_mem.recommended_strategy == "visual_trace"
    assert decision_mem.strategy_win_rates["socratic_question"] == 0.0

    decision_logic = select_optimal_strategy(
        logs,  # type: ignore[arg-type]
        error_taxonomy_counts={"logic_mismatch": 4},
    )
    assert decision_logic.recommended_strategy == "minimal_counterexample"


@pytest.mark.asyncio
async def test_structured_doubt_classifier_and_semantic_deduplication() -> None:
    """Meta-prompts are rejected, genuine doubts get categories/confidence, and duplicates collapse."""
    assert await classify_learner_doubt("give me a hint", "Linked Lists") is None
    assert await classify_learner_doubt("explain", "Linked Lists") is None

    classified = await classify_learner_doubt(
        "Why does freeing head before saving head->next corrupt the list?",
        "Linked Lists",
        active_error_tag="memory_corruption",
    )
    assert classified is not None
    assert classified.is_genuine_conceptual_doubt is True
    assert classified.category in ("memory_safety", "pointer_mental_model")
    assert classified.confidence >= 0.65
    assert classified.linked_error_tag == "memory_corruption"

    base, _, _ = settings.DATABASE_URL.rpartition("/")
    engine = create_async_engine(f"{base}/codemon_test", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    user_id = uuid.uuid4()
    concept_id = uuid.uuid4()
    try:
        async with session_factory() as db:
            db.add(User(id=user_id, username="doubt_tester", email="doubt@test.dev"))
            db.add(
                ConceptNode(
                    id=concept_id,
                    slug="linked-lists",
                    title="Linked Lists",
                    description="Dynamic node chains",
                    difficulty_tier=3,
                    concept_type="pointer_data_structures",
                )
            )
            await db.commit()

        await extract_and_store_doubt(
            session_factory,
            user_id,
            concept_id,
            "Why does freeing head before saving head->next corrupt the list?",
            None,
            concept_title="Linked Lists",
            active_error_tag="memory_corruption",
        )
        # Near-duplicate ask should be deduplicated
        await extract_and_store_doubt(
            session_factory,
            user_id,
            concept_id,
            "Why does freeing head before saving head->next corrupt the linked list?",
            None,
            concept_title="Linked Lists",
            active_error_tag="memory_corruption",
        )

        async with session_factory() as db:
            rows = (
                await db.execute(
                    select(LearnerDoubt).where(LearnerDoubt.user_id == user_id)
                )
            ).scalars().all()
            assert len(rows) == 1
            assert rows[0].category in ("memory_safety", "pointer_mental_model")
            assert rows[0].confidence >= 0.65
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_mentor_chat_persists_guardrail_strategy_and_outcome_attribution() -> None:
    """/mentor/chat persists strategy_used + leak_guard_triggered, emits SSE guardrail, and credits pass."""
    base, _, _ = settings.DATABASE_URL.rpartition("/")
    engine = create_async_engine(f"{base}/codemon_test", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    ref_py = (
        "def double_val(n):\n"
        "    result = n * 2\n"
        "    if result < 0:\n"
        "        result = -result\n"
        "    return result\n"
    )
    leaking_reply = (
        "Sure! Here is the answer:\n"
        "```python\n"
        "def calc(x):\n"
        "    out = x * 2\n"
        "    if out < 0:\n"
        "        out = -out\n"
        "    return out\n"
        "```\n"
    )

    class _LeakingMentorClient:
        async def complete_chat(self, **kwargs) -> str:
            return leaking_reply

        async def stream_chat(self, **kwargs):
            yield leaking_reply

        async def complete_json(self, *args, **kwargs):
            return None

        async def close(self) -> None:
            return None

    user_id = uuid.uuid4()
    concept_id = uuid.uuid4()
    async with session_factory() as db:
        user = User(id=user_id, username="guard_tester", email="guard@test.dev")
        concept = ConceptNode(
            id=concept_id,
            slug="variables-control-flow",
            title="Variables & Control Flow",
            description="Basics",
            difficulty_tier=1,
            concept_type="foundational_logic",
        )
        question = Question(
            id="vars-q1",
            concept_node_id=concept_id,
            title="Double Absolute",
            difficulty=1,
            supported_languages=["python"],
            prompt_markdown="Double and take abs.",
            starter_code_json={"python": "def double_val(n):\n    pass\n"},
            reference_solution_json={"python": ref_py},
            test_cases_json=[{"stdin": "-3\n", "expected_stdout": "6\n", "is_hidden": False}],
        )
        db.add_all([user, concept, question])
        await db.commit()

    async def override_get_db():
        async with session_factory() as session:
            yield session

    async def override_get_redis():
        yield _OfflineRedis()

    orig_sf = getattr(app.state, "session_factory", None)
    orig_client = getattr(app.state, "mentor_client", None)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    app.state.session_factory = session_factory
    app.state.mentor_client = _LeakingMentorClient()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=auth_headers(user_id),
        ) as client:
            # 1. Non-streaming coach chat catches leak and persists flag
            resp = await client.post(
                "/api/v1/mentor/chat",
                json={
                    "user_id": str(user_id),
                    "concept_slug": "variables-control-flow",
                    "question_id": "vars-q1",
                    "language": "python",
                    "mode": "coach",
                    "message": "Help with my sign check",
                    "stream": False,
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["leak_guard_triggered"] is True
            assert "CodeMon Guardrail: Solution structure redacted" in body["assistant_response"]
            assert body["strategy_used"] in (
                "visual_trace",
                "minimal_counterexample",
                "analogy",
                "socratic_question",
            )

            # 2. Streaming coach chat emits guardrail SSE event
            guardrail_events = []
            async with client.stream(
                "POST",
                "/api/v1/mentor/chat",
                json={
                    "user_id": str(user_id),
                    "concept_slug": "variables-control-flow",
                    "question_id": "vars-q1",
                    "language": "python",
                    "mode": "coach",
                    "message": "Still stuck on negatives",
                    "stream": True,
                },
            ) as sresp:
                assert sresp.status_code == 200
                async for line in sresp.aiter_lines():
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    ev = json.loads(line[6:])
                    if ev.get("type") == "guardrail":
                        guardrail_events.append(ev)
            assert len(guardrail_events) == 1
            assert guardrail_events[0]["leak_guard_triggered"] is True
            assert "CodeMon Guardrail" in guardrail_events[0]["sanitized_content"]

        # 3. Passing submission attributes led_to_unassisted_pass = True on latest unresolved coach log
        async with session_factory() as db:
            concept_obj = (
                await db.execute(select(ConceptNode).where(ConceptNode.id == concept_id))
            ).scalar_one()
            question_obj = (
                await db.execute(select(Question).where(Question.id == "vars-q1"))
            ).scalar_one()
            await record_evaluated_attempt(
                db=db,
                user_id=user_id,
                concept=concept_obj,
                question=question_obj,
                language="python",
                phase="run",
                source_code=ref_py,
                exit_code=0,
                stderr="",
                timed_out=False,
                passed=True,
                keystroke_count=40,
            )

            logs = (
                await db.execute(
                    select(MentorInteractionLog)
                    .where(MentorInteractionLog.user_id == user_id)
                    .order_by(MentorInteractionLog.created_at.asc())
                )
            ).scalars().all()
            assert len(logs) == 2
            assert all(log.leak_guard_triggered is True for log in logs)
            assert logs[-1].led_to_unassisted_pass is True
    finally:
        app.dependency_overrides.clear()
        if orig_sf is not None:
            app.state.session_factory = orig_sf
        if orig_client is not None:
            app.state.mentor_client = orig_client
        await engine.dispose()
