"""Phase D2A tests: misconception fingerprints, Defend Your Solution, and Mentor voice priority lock."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from types import SimpleNamespace
import uuid

from httpx import ASGITransport, AsyncClient
import pytest

from app.core.config import settings
from app.core.database import get_db
from app.core.redis import get_redis
from app.main import app
from app.services.attempt_evaluator import (
    cache_suspected_pitfall,
    create_defense_challenge,
    fetch_cached_suspected_pitfall,
    match_suspected_pitfall,
)
from app.services.domain_types import (
    ConceptSnapshot,
    LearnerStateSnapshot,
    TestCaseSpec,
)
from app.services.pack_loader import CounterexampleSpec, get_question_pitfalls
from app.services.prompt_compiler import compile_mentor_system_prompt
from app.services.sandbox_runner import _execute_local_async


class _FakeAsyncRedis:
    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self._store[key] = value
        return True

    async def get(self, key: str) -> str | None:
        return self._store.get(key)

    async def getdel(self, key: str) -> str | None:
        return self._store.pop(key, None)


class _FakeExecuteResult:
    def __init__(self, obj) -> None:
        self._obj = obj

    def scalar_one_or_none(self):
        return self._obj

    def scalar_one(self):
        return self._obj


class _FakeAsyncSession:
    def __init__(self, concept, state) -> None:
        self._concept = concept
        self._state = state
        self.commits = 0

    async def execute(self, stmt):
        text = str(stmt)
        if "concept_nodes" in text:
            return _FakeExecuteResult(self._concept)
        return _FakeExecuteResult(self._state)

    async def commit(self) -> None:
        self.commits += 1

    async def flush(self) -> None:
        pass


@pytest.mark.asyncio
async def test_misconception_fingerprint_matches_pitfall_and_injects_into_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    pitfalls = get_question_pitfalls("recursion-base-cases-q1")
    target = next(p for p in pitfalls if p.id == "factorial-base-case-returns-n")
    assert target.buggy_code is not None

    specs = [
        TestCaseSpec(stdin="0\n", expected_stdout="1", is_hidden=False),
        TestCaseSpec(stdin="5\n", expected_stdout="120", is_hidden=False),
        TestCaseSpec(stdin="10\n", expected_stdout="3628800", is_hidden=True),
    ]
    res = await _execute_local_async(
        "python", target.buggy_code, specs, time_limit_ms=1000, sanitize=False
    )
    failed_indices = [r.index for r in res.test_results if not r.passed]
    assert failed_indices == [0]

    matched = match_suspected_pitfall("recursion-base-cases-q1", failed_indices)
    assert matched is not None
    assert matched.pitfall_id == "factorial-base-case-returns-n"
    assert matched.confidence == 1.0
    assert matched.diagnostic_hint is not None

    redis_fake = _FakeAsyncRedis()
    uid = uuid.uuid4()
    await cache_suspected_pitfall(redis_fake, uid, "recursion-base-cases", matched)
    cached = await fetch_cached_suspected_pitfall(redis_fake, uid, "recursion-base-cases")
    assert cached is not None
    assert cached["pitfall_id"] == "factorial-base-case-returns-n"

    concept_snap = ConceptSnapshot(
        slug="recursion-base-cases",
        title="Recursion & Base Cases",
        description="Recursion",
        mastery_threshold=0.80,
        bkt_p_t=0.08,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
    )
    learner_snap = LearnerStateSnapshot(
        p_mastery=0.35,
        error_taxonomy_counts={"logic_mismatch": 1},
        consecutive_failures=1,
        valid_attempts_count=0,
        preferred_pedagogy="step_trace",
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag="logic_mismatch",
    )
    prompt = compile_mentor_system_prompt(
        concept=concept_snap,
        state=learner_snap,
        language="python",
        code_snapshot=target.buggy_code,
        stderr_snapshot=None,
        active_error_tag="logic_mismatch",
        video_context=None,
        recommended_strategy="minimal_counterexample",
        suspected_pitfall=cached,
    )
    assert "<background_learner_profile" in prompt
    assert "<suspected_pitfall>" in prompt
    assert "Factorial base case returns n" in prompt
    assert matched.diagnostic_hint in prompt


@pytest.mark.asyncio
async def test_defend_your_solution_unlocks_transfer_credit_blocks_replay_and_logs_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    redis_fake = _FakeAsyncRedis()
    uid = uuid.uuid4()
    concept_id = uuid.uuid4()

    concept_obj = SimpleNamespace(
        id=concept_id,
        slug="recursion-base-cases",
        bkt_p_l0=0.25,
        mastery_threshold=0.80,
    )
    bkt_state = SimpleNamespace(
        user_id=uid,
        concept_node_id=concept_id,
        p_mastery=0.72,
        valid_attempts_count=4,
        transfer_passes_count=0,
        error_taxonomy_counts={},
        card_league="bronze",
        arena_wins=0,
        arena_losses=0,
        arena_high_elo_wins=0,
    )
    fake_db = _FakeAsyncSession(concept_obj, bkt_state)

    question_obj = SimpleNamespace(
        id="recursion-base-cases-q3",
        difficulty=3,
        time_limit_ms=1000,
        memory_limit_mb=128,
    )
    passing_code = """import sys
n = int(sys.stdin.read().strip())
res = 1
for i in range(2, n + 1):
    res *= i
print(res)
"""
    existing = [
        TestCaseSpec(stdin="0\n", expected_stdout="1", is_hidden=False),
        TestCaseSpec(stdin="4\n", expected_stdout="24", is_hidden=True),
    ]
    spec = CounterexampleSpec(
        input_kind="single_int",
        comparison_mode="exact",
        candidate_inputs=["4\n"],
    )

    challenge = await create_defense_challenge(
        redis_fake,
        user_id=uid,
        concept_slug="recursion-base-cases",
        question=question_obj,
        language="python",
        learner_code=passing_code,
        existing_test_cases=existing,
        grant_transfer_credit=True,
        spec=spec,
    )
    assert challenge is not None
    assert challenge.stdin.strip() == "4"
    assert challenge.question_id == "recursion-base-cases-q3"

    async def _override_db() -> AsyncGenerator[_FakeAsyncSession, None]:
        yield fake_db

    async def _override_redis() -> AsyncGenerator[_FakeAsyncRedis, None]:
        yield redis_fake

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis] = _override_redis
    from app.api.deps import get_current_user
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uid, username="defender", is_guest=False, unlock_all=True
    )
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            # 1. Accurate prediction unlocks held-back transfer credit + 0.05 BKT boost
            ok_resp = await client.post(
                "/api/v1/workspace/defend",
                json={
                    "defense_token": challenge.defense_token,
                    "predicted_output": "24",
                },
            )
            assert ok_resp.status_code == 200, ok_resp.text
            ok_data = ok_resp.json()
            assert ok_data["defended"] is True
            assert ok_data["expected_output"] == "24"
            assert ok_data["mastery_delta"] == pytest.approx(0.05)
            assert bkt_state.transfer_passes_count == 1
            assert bkt_state.p_mastery == pytest.approx(0.77)

            # 2. Replay of the same token MUST be rejected (404)
            replay_resp = await client.post(
                "/api/v1/workspace/defend",
                json={
                    "defense_token": challenge.defense_token,
                    "predicted_output": "24",
                },
            )
            assert replay_resp.status_code == 404

            # 3. Wrong prediction logs comprehension_defense_failed with 0.0 mastery_delta
            challenge2 = await create_defense_challenge(
                redis_fake,
                user_id=uid,
                concept_slug="recursion-base-cases",
                question=question_obj,
                language="python",
                learner_code=passing_code,
                existing_test_cases=existing,
                grant_transfer_credit=True,
                spec=spec,
            )
            assert challenge2 is not None
            bad_resp = await client.post(
                "/api/v1/workspace/defend",
                json={
                    "defense_token": challenge2.defense_token,
                    "predicted_output": "999",
                },
            )
            assert bad_resp.status_code == 200
            bad_data = bad_resp.json()
            assert bad_data["defended"] is False
            assert bad_data["expected_output"] == "24"
            assert bad_data["mastery_delta"] == 0.0
            assert bkt_state.error_taxonomy_counts.get("comprehension_defense_failed") == 1
    finally:
        app.dependency_overrides.clear()


def test_mentor_voice_priority_hierarchy_and_rival_softening() -> None:
    concept_snap = ConceptSnapshot(
        slug="pointers-references",
        title="Pointers & References",
        description="Pointers",
        mastery_threshold=0.80,
        bkt_p_t=0.08,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
    )
    low_fail_state = LearnerStateSnapshot(
        p_mastery=0.30,
        error_taxonomy_counts={"null_deref": 1},
        consecutive_failures=1,
        valid_attempts_count=0,
        preferred_pedagogy="step_trace",
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag="null_deref",
    )
    storyteller_prompt = compile_mentor_system_prompt(
        concept=concept_snap,
        state=low_fail_state,
        language="c",
        code_snapshot="int *p = NULL; *p = 5;",
        stderr_snapshot="SIGSEGV",
        active_error_tag="null_deref",
        video_context=None,
        recommended_strategy="visual_trace",
        persona="storyteller_prof",
    )
    assert '<immediate_turn_context priority="primary"' in storyteller_prompt
    assert '<background_learner_profile priority="secondary_advisory"' in storyteller_prompt
    assert "visual_trace" in storyteller_prompt
    assert '<persona_identity id="storyteller_prof"' in storyteller_prompt

    # Verify Over-Smart Rival drops banter after 3+ consecutive failures
    high_fail_state = LearnerStateSnapshot(
        p_mastery=0.25,
        error_taxonomy_counts={"null_deref": 3},
        consecutive_failures=3,
        valid_attempts_count=0,
        preferred_pedagogy="step_trace",
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag="null_deref",
    )
    rival_prompt = compile_mentor_system_prompt(
        concept=concept_snap,
        state=high_fail_state,
        language="c",
        code_snapshot="int *p = NULL; *p = 5;",
        stderr_snapshot="SIGSEGV",
        active_error_tag="null_deref",
        video_context=None,
        recommended_strategy="visual_trace",
        persona="oversmart_rival",
    )
    assert "Drop competitive banter immediately" in rival_prompt
    assert "calm, direct, supportive guidance" in rival_prompt
    assert "teases recurring mistakes" not in rival_prompt
