"""Comprehensive tests for Bug Hunt Live Generation (mocked LLM, zero network)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
import json
import subprocess
import sys
from types import SimpleNamespace
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core import database as core_db
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.rate_limit import _memory_rate_buckets
from app.core.redis import get_redis
from app.main import app
from app.models.bug_hunt import BugHuntAttempt, BugHuntGeneratedChallenge
from app.models.concept import ConceptNode
from app.models.user import User
from app.services import bug_hunt_live_service
from app.services.analytics_engine import compute_analytics_overview
from app.services.bug_hunt_live_generator import (
    GeneratedChallenge,
    generate_live_challenge,
)
from app.services.bug_mutation import (
    ALL_SUBCONCEPTS,
    load_topic_problems,
)
from app.services.domain_types import Language, TestCaseSpec
from app.services.sandbox_runner import (
    BatchedCandidateInput,
    BatchedCandidateOutcome,
    BatchedCaseOutcome,
    normalize_output,
)
from tests.conftest import auth_headers


def _test_db_url() -> str:
    base, _, _ = settings.DATABASE_URL.rpartition("/")
    return f"{base}/codemon_test"


class _FakeRedis:
    """In-memory async Redis double with TTL tracking and zero network."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.ttls: dict[str, int | None] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.store[key] = value
        self.ttls[key] = ex
        return True

    async def delete(self, *keys: str) -> int:
        removed = 0
        for k in keys:
            if k in self.store:
                del self.store[k]
                self.ttls.pop(k, None)
                removed += 1
        return removed

    async def getdel(self, key: str) -> str | None:
        val = self.store.pop(key, None)
        self.ttls.pop(key, None)
        return val

    def pipeline(self, transaction: bool = True):
        raise ConnectionError("offline rate limiter fallback")

    async def aclose(self) -> None:
        return None


class _FakeLLMClient:
    """Mock AsyncOpenAI-compatible client returning scripted responses."""

    def __init__(self, responses: list[str], *, delay_s: float = 0.0) -> None:
        self.responses = list(responses)
        self.delay_s = delay_s
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create)
        )

    async def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self.delay_s > 0:
            await asyncio.sleep(self.delay_s)
        idx = min(len(self.calls) - 1, len(self.responses) - 1)
        content = self.responses[idx] if self.responses else ""
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )


_KNOWN_CORRECT_PYTHON_BY_PROBLEM: dict[str, str] = {
    "factorial": (
        "import sys\n\n"
        "def factorial(n: int) -> int:\n"
        "    if n <= 1:\n"
        "        return 1\n"
        "    return n * factorial(n - 1)\n\n"
        "def main() -> None:\n"
        "    n = int(sys.stdin.read().strip())\n"
        "    print(factorial(n))\n\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
    ),
    "power": (
        "import sys\n\n"
        "def power(base: int, exp: int) -> int:\n"
        "    if exp == 0:\n"
        "        return 1\n"
        "    return base * power(base, exp - 1)\n\n"
        "def main() -> None:\n"
        "    a, b = map(int, sys.stdin.read().split())\n"
        "    print(power(a, b))\n\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
    ),
    "sum_of_digits": (
        "import sys\n\n"
        "def sum_digits(n: int) -> int:\n"
        "    if n < 10:\n"
        "        return n\n"
        "    return (n % 10) + sum_digits(n // 10)\n\n"
        "def main() -> None:\n"
        "    n = int(sys.stdin.read().strip())\n"
        "    print(sum_digits(n))\n\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
    ),
    "reverse_string": (
        "import sys\n\n"
        "def rev(s: str) -> str:\n"
        "    if len(s) <= 1:\n"
        "        return s\n"
        "    return rev(s[1:]) + s[0]\n\n"
        "def main() -> None:\n"
        "    s = sys.stdin.read().rstrip('\\n')\n"
        "    print(rev(s))\n\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
    ),
    "palindrome": (
        "import sys\n\n"
        "def is_pal(s: str, l: int, r: int) -> bool:\n"
        "    if l >= r:\n"
        "        return True\n"
        "    if s[l] != s[r]:\n"
        "        return False\n"
        "    return is_pal(s, l + 1, r - 1)\n\n"
        "def main() -> None:\n"
        "    s = sys.stdin.read().rstrip('\\n')\n"
        "    print('YES' if is_pal(s, 0, len(s) - 1) else 'NO')\n\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
    ),
    "array_sum": (
        "import sys\n\n"
        "def sum_range(arr: list[int], l: int, r: int) -> int:\n"
        "    if l > r:\n"
        "        return 0\n"
        "    if l == r:\n"
        "        return arr[l]\n"
        "    mid = (l + r) // 2\n"
        "    return sum_range(arr, l, mid) + sum_range(arr, mid + 1, r)\n\n"
        "def main() -> None:\n"
        "    tokens = list(map(int, sys.stdin.read().split()))\n"
        "    n = tokens[0]\n"
        "    arr = tokens[1 : 1 + n]\n"
        "    print(sum_range(arr, 0, n - 1))\n\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
    ),
    "binary_search": (
        "import sys\n\n"
        "def bsearch(arr: list[int], lo: int, hi: int, target: int) -> int:\n"
        "    if lo > hi:\n"
        "        return -1\n"
        "    mid = (lo + hi) // 2\n"
        "    if arr[mid] == target:\n"
        "        return mid\n"
        "    if arr[mid] < target:\n"
        "        return bsearch(arr, mid + 1, hi, target)\n"
        "    return bsearch(arr, lo, mid - 1, target)\n\n"
        "def main() -> None:\n"
        "    tokens = list(map(int, sys.stdin.read().split()))\n"
        "    n, target = tokens[0], tokens[1]\n"
        "    arr = tokens[2 : 2 + n]\n"
        "    print(bsearch(arr, 0, n - 1, target))\n\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
    ),
    "gcd": (
        "import sys\n\n"
        "def gcd(a: int, b: int) -> int:\n"
        "    if b == 0:\n"
        "        return a\n"
        "    return gcd(b, a % b)\n\n"
        "def main() -> None:\n"
        "    a, b = map(int, sys.stdin.read().split())\n"
        "    print(gcd(a, b))\n\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
    ),
    "count_occurrences": (
        "import sys\n\n"
        "def count_x(arr: list[int], idx: int, target: int) -> int:\n"
        "    if idx >= len(arr):\n"
        "        return 0\n"
        "    return (1 if arr[idx] == target else 0) + count_x(arr, idx + 1, target)\n\n"
        "def main() -> None:\n"
        "    tokens = list(map(int, sys.stdin.read().split()))\n"
        "    n, target = tokens[0], tokens[1]\n"
        "    arr = tokens[2 : 2 + n]\n"
        "    print(count_x(arr, 0, target))\n\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
    ),
    "max_element": (
        "import sys\n\n"
        "def max_range(arr: list[int], l: int, r: int) -> int:\n"
        "    if l == r:\n"
        "        return arr[l]\n"
        "    mid = (l + r) // 2\n"
        "    left_m = max_range(arr, l, mid)\n"
        "    right_m = max_range(arr, mid + 1, r)\n"
        "    return left_m if left_m >= right_m else right_m\n\n"
        "def main() -> None:\n"
        "    tokens = list(map(int, sys.stdin.read().split()))\n"
        "    n = tokens[0]\n"
        "    arr = tokens[1 : 1 + n]\n"
        "    print(max_range(arr, 0, n - 1))\n\n"
        "if __name__ == '__main__':\n"
        "    main()\n"
    ),
}


async def _python_fixture_sandbox_eval(
    language: Language,
    candidates: list[BatchedCandidateInput],
    visible_tests: list[TestCaseSpec],
    hidden_tests: list[TestCaseSpec],
    *,
    stop_on_visible_fail: bool = True,
    run_hidden_on_visible_fail: bool = False,
    per_case_timeout_s: float = 1.5,
    wall_timeout_s: float = 16.0,
    outputs_match_fn=None,
) -> list[BatchedCandidateOutcome]:
    """Deterministic Python-only test evaluator for unit tests running with SANDBOX_MODE='mock'."""
    _ = (per_case_timeout_s, wall_timeout_s)
    assert language == "python"
    outcomes: list[BatchedCandidateOutcome] = []

    def _run_one(code: str, cases: list[TestCaseSpec], stop_early: bool):
        res_list: list[BatchedCaseOutcome] = []
        all_ok = True
        for tc in cases:
            try:
                proc = subprocess.run(
                    [sys.executable, "-I", "-c", code],
                    input=tc.stdin,
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                )
                if proc.returncode != 0:
                    all_ok = False
                    res_list.append(
                        BatchedCaseOutcome(
                            passed=False,
                            kind="crash",
                            error_tag="recursion_overflow"
                            if "RecursionError" in proc.stderr
                            else "logic_mismatch",
                            stdout=proc.stdout,
                            stderr=proc.stderr,
                        )
                    )
                else:
                    matched = (
                        outputs_match_fn(proc.stdout, tc.expected_stdout)
                        if outputs_match_fn
                        else normalize_output(proc.stdout) == normalize_output(tc.expected_stdout)
                    )
                    if not matched:
                        all_ok = False
                    res_list.append(
                        BatchedCaseOutcome(
                            passed=matched,
                            kind="pass" if matched else "wrong_output",
                            error_tag=None if matched else "logic_mismatch",
                            stdout=proc.stdout,
                            stderr=proc.stderr,
                        )
                    )
            except subprocess.TimeoutExpired:
                all_ok = False
                res_list.append(
                    BatchedCaseOutcome(
                        passed=False,
                        kind="timeout",
                        error_tag="infinite_loop",
                        stdout="",
                        stderr="",
                    )
                )
            if not res_list[-1].passed and stop_early:
                break
        return all_ok, res_list

    for cand in candidates:
        try:
            compile(cand.source_code, "<test>", "exec")
        except SyntaxError as exc:
            outcomes.append(
                BatchedCandidateOutcome(
                    candidate_id=cand.candidate_id,
                    compiled=False,
                    compile_stderr=str(exc),
                )
            )
            continue
        vis_ok, vis_res = _run_one(cand.source_code, visible_tests, stop_on_visible_fail)
        hid_res: list[BatchedCaseOutcome] = []
        if vis_ok or run_hidden_on_visible_fail:
            _, hid_res = _run_one(cand.source_code, hidden_tests, False)
        outcomes.append(
            BatchedCandidateOutcome(
                candidate_id=cand.candidate_id,
                compiled=True,
                visible_passed=vis_ok,
                visible_outcomes=vis_res,
                hidden_outcomes=hid_res,
            )
        )
    return outcomes


def _assert_no_answer_leaks(payload_obj: object, ref_solution: str | None = None) -> None:
    raw = json.dumps(payload_obj)
    for forbidden_key in (
        "reference_solution",
        "bug_lines",
        "bug_class",
        "subconcept",
        "solution_style",
        "code_diff",
        "known_breaking_inputs",
        "explanation_markdown",
        "llm_prompt",
    ):
        assert forbidden_key not in raw, f"Leaked field {forbidden_key!r} in response"
    if ref_solution:
        assert ref_solution.strip() not in raw


@pytest_asyncio.fixture
async def live_api_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[
    tuple[AsyncClient, async_sessionmaker[AsyncSession], _FakeRedis, User, User, ConceptNode],
    None,
]:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    monkeypatch.setattr(settings, "BUG_HUNT_LIVE_ENABLED", False)
    monkeypatch.setattr(settings, "BUG_HUNT_LIVE_DEADLINE_S", 20.0)

    engine: AsyncEngine = create_async_engine(_test_db_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )
    monkeypatch.setattr(core_db, "async_session_factory", session_factory)

    fake_redis = _FakeRedis()
    monkeypatch.setattr(bug_hunt_live_service, "_new_redis_client", lambda: fake_redis)

    # Reset in-process live coordination state between tests
    await bug_hunt_live_service.shutdown_live_generation_tasks()
    bug_hunt_live_service._IN_MEMORY_BUFFERS.clear()
    bug_hunt_live_service._JOB_STATES.clear()
    bug_hunt_live_service._JOB_SUBSCRIBERS.clear()
    bug_hunt_live_service._JOB_CLAIM_LOCKS.clear()

    async with session_factory() as seed_session:
        async with seed_session.begin():
            user = User(
                username=f"bhlive_{uuid.uuid4().hex[:8]}",
                email=f"bhlive_{uuid.uuid4().hex[:8]}@codemon.dev",
            )
            other_user = User(
                username=f"bhother_{uuid.uuid4().hex[:8]}",
                email=f"bhother_{uuid.uuid4().hex[:8]}@codemon.dev",
            )
            concept = ConceptNode(
                slug="recursion-base-cases",
                title="Recursion & Base Case Termination",
                description="Recursion and base cases",
                difficulty_tier=3,
                mastery_threshold=0.80,
                bkt_p_l0=0.25,
                bkt_p_t=0.08,
                bkt_p_g=0.15,
                bkt_p_s=0.10,
            )
            seed_session.add_all([user, other_user, concept])

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    async def override_get_redis() -> AsyncGenerator[_FakeRedis, None]:
        yield fake_redis

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    _memory_rate_buckets.clear()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        yield client, session_factory, fake_redis, user, other_user, concept

    await bug_hunt_live_service.shutdown_live_generation_tasks()
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_pipeline_known_correct_solution_and_redis_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mocked LLM returning known-correct code yields a verified challenge; repeats skip LLM via cache."""
    # Force python + binary_search deterministically so multiple subtle subconcepts exist
    problems = load_topic_problems("recursion-base-cases")
    bs_prob = next(p for p in problems if p.problem_id == "binary_search")
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator._pick_problem_style_language",
        lambda _probs, _seen, _rng: (bs_prob, "index_based", "python"),
    )

    fenced_code = f"```python\n{_KNOWN_CORRECT_PYTHON_BY_PROBLEM['binary_search']}```"
    llm = _FakeLLMClient([fenced_code])
    redis = _FakeRedis()
    stages: list[str] = []

    async def _collect_stage(stage: str, _payload: dict) -> None:
        stages.append(stage)

    challenge = await generate_live_challenge(
        "recursion-base-cases",
        recent_subconcepts=[],
        seen_problem_ids=["factorial"],
        deadline_s=20.0,
        redis_client=redis,  # type: ignore[arg-type]
        on_stage=_collect_stage,
        llm_client=llm,
        sandbox_evaluator=_python_fixture_sandbox_eval,
        rng_seed=7,
    )

    assert challenge is not None
    assert len(llm.calls) == 1
    assert stages[0] == "writing_code"
    assert "planting_bug" in stages
    assert "verifying" in stages
    assert stages[-1] == "ready"

    # Challenge invariants
    assert challenge.generated_live is True
    assert challenge.generated is True
    assert challenge.problem_id == "binary_search"
    assert challenge.language == "python"
    assert challenge.solution_style == "index_based"
    assert challenge.llm_model == settings.OMNIROUTE_MODEL
    assert challenge.generation_ms >= 1
    assert challenge.ai_code != challenge.reference_solution
    assert len(challenge.hint_ladder) == 3
    assert len(challenge.known_breaking_inputs) >= 1
    total_lines = len(challenge.ai_code.splitlines())
    assert all(1 <= ln <= total_lines for ln in challenge.bug_lines)

    # Verify the mutated ai_code actually passes ALL visible tests and fails >= 1 hidden test
    vis_specs = [
        TestCaseSpec(stdin=tc.stdin, expected_stdout=tc.expected_stdout, is_hidden=False)
        for tc in bs_prob.visible_tests
    ]
    hid_specs = [
        TestCaseSpec(stdin=tc.stdin, expected_stdout=tc.expected_stdout, is_hidden=True)
        for tc in bs_prob.hidden_tests
    ]
    eval_out = await _python_fixture_sandbox_eval(
        "python",
        [BatchedCandidateInput("check", challenge.ai_code)],
        vis_specs,
        hid_specs,
        stop_on_visible_fail=False,
        run_hidden_on_visible_fail=True,
    )
    assert eval_out[0].compiled is True
    assert eval_out[0].visible_passed is True
    assert any(not h.passed for h in eval_out[0].hidden_outcomes)

    # Repeat call for the same (problem, style, language, model) skips LLM using Redis cache
    challenge2 = await generate_live_challenge(
        "recursion-base-cases",
        recent_subconcepts=[challenge.subconcept],
        seen_problem_ids=["factorial"],
        deadline_s=20.0,
        redis_client=redis,  # type: ignore[arg-type]
        llm_client=llm,
        sandbox_evaluator=_python_fixture_sandbox_eval,
        rng_seed=9,
    )
    assert challenge2 is not None
    assert len(llm.calls) == 1  # LLM skipped via cache!
    assert challenge2.subconcept != challenge.subconcept


@pytest.mark.asyncio
async def test_llm_wrong_code_retry_then_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Wrong code twice returns None and emits fallback; retry with valid code recovers."""
    problems = load_topic_problems("recursion-base-cases")
    fac_prob = next(p for p in problems if p.problem_id == "factorial")
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator._pick_problem_style_language",
        lambda _probs, _seen, _rng: (fac_prob, "helper_function", "python"),
    )

    bad_code = "import sys\nprint(999999)\n"
    llm_fail = _FakeLLMClient([bad_code, bad_code])
    stages: list[str] = []

    res_none = await generate_live_challenge(
        "recursion-base-cases",
        recent_subconcepts=[],
        seen_problem_ids=[],
        deadline_s=20.0,
        on_stage=lambda st, _: stages.append(st),
        llm_client=llm_fail,
        sandbox_evaluator=_python_fixture_sandbox_eval,
    )
    assert res_none is None
    assert len(llm_fail.calls) == 2  # Initial attempt + 1 retry
    assert stages[-1] == "fallback"
    # Retry prompt XML-escaped the previous attempt & failure summary
    retry_user_prompt = llm_fail.calls[1]["messages"][1]["content"]
    assert "<previous_attempt>" in retry_user_prompt
    assert "<failure_summary>" in retry_user_prompt

    # Now test recovery on 2nd attempt
    llm_recover = _FakeLLMClient(
        [bad_code, _KNOWN_CORRECT_PYTHON_BY_PROBLEM["factorial"]]
    )
    res_ok = await generate_live_challenge(
        "recursion-base-cases",
        recent_subconcepts=[],
        seen_problem_ids=[],
        deadline_s=20.0,
        llm_client=llm_recover,
        sandbox_evaluator=_python_fixture_sandbox_eval,
        rng_seed=3,
    )
    assert res_ok is not None
    assert len(llm_recover.calls) == 2


@pytest.mark.asyncio
async def test_deadline_exceeded_returns_none_and_persists_nothing(
    live_api_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deadline exceeded returns None, persists 0 generated rows, and API serves pool_fallback."""
    client, session_factory, _redis, user, _other, _concept = live_api_env
    headers = auth_headers(user.id)

    monkeypatch.setattr(settings, "BUG_HUNT_LIVE_ENABLED", True)
    monkeypatch.setattr(settings, "BUG_HUNT_LIVE_DEADLINE_S", 0.12)

    slow_llm = _FakeLLMClient(
        [_KNOWN_CORRECT_PYTHON_BY_PROBLEM["factorial"]],
        delay_s=0.5,
    )
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator.AsyncOpenAI",
        lambda **_kwargs: slow_llm,
    )
    monkeypatch.setattr(settings, "OMNIROUTE_API_KEY", "sk-test-mock-key")

    # Direct pipeline check
    direct = await generate_live_challenge(
        "recursion-base-cases",
        recent_subconcepts=[],
        seen_problem_ids=[],
        deadline_s=0.1,
        llm_client=slow_llm,
        sandbox_evaluator=_python_fixture_sandbox_eval,
    )
    assert direct is None

    # End-to-end API regenerate -> 202 -> SSE/poll job -> pool_fallback & 0 DB rows persisted
    regen_res = await client.post(
        "/api/v1/bug-hunt/attempts/regenerate",
        json={"concept_slug": "recursion-base-cases"},
        headers=headers,
    )
    assert regen_res.status_code == 202
    job_id = regen_res.json()["job_id"]

    # Wait briefly for deadline to trip and poll/stream completion
    sse_res = await client.get(
        f"/api/v1/bug-hunt/live/jobs/{job_id}",
        headers={**headers, "Accept": "text/event-stream"},
    )
    assert sse_res.status_code == 200
    assert "event: complete" in sse_res.text

    complete_line = [
        ln[5:].strip()
        for ln in sse_res.text.splitlines()
        if ln.startswith("data:") and '"attempt"' in ln
    ][-1]
    complete_payload = json.loads(complete_line)
    assert complete_payload["status"] == "fallback"
    assert complete_payload["source"] == "pool_fallback"
    assert complete_payload["attempt"]["source"] == "pool_fallback"
    assert complete_payload["attempt"]["generated_live"] is False
    _assert_no_answer_leaks(complete_payload["attempt"])

    async with session_factory() as db:
        gen_count = (
            await db.execute(select(func.count(BugHuntGeneratedChallenge.id)))
        ).scalar_one()
        assert gen_count == 0


@pytest.mark.asyncio
async def test_no_subtle_mutant_tries_next_subconcept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When first sub-concept yields no subtle mutants, the next sub-concept is tried."""
    problems = load_topic_problems("recursion-base-cases")
    arr_prob = next(p for p in problems if p.problem_id == "array_sum")
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator._pick_problem_style_language",
        lambda _probs, _seen, _rng: (arr_prob, "index_based", "python"),
    )

    llm = _FakeLLMClient([_KNOWN_CORRECT_PYTHON_BY_PROBLEM["array_sum"]])
    batch_call_sizes: list[int] = []

    async def _scripted_eval(
        language: Language,
        candidates: list[BatchedCandidateInput],
        visible_tests: list[TestCaseSpec],
        hidden_tests: list[TestCaseSpec],
        **kwargs,
    ) -> list[BatchedCandidateOutcome]:
        # First call is reference solution verification (1 candidate)
        if len(candidates) == 1 and candidates[0].candidate_id == "ref":
            return [
                BatchedCandidateOutcome(
                    candidate_id="ref",
                    compiled=True,
                    visible_passed=True,
                    visible_outcomes=[
                        BatchedCaseOutcome(True, "pass", None, tc.expected_stdout, "")
                        for tc in visible_tests
                    ],
                    hidden_outcomes=[
                        BatchedCaseOutcome(True, "pass", None, tc.expected_stdout, "")
                        for tc in hidden_tests
                    ],
                )
            ]

        batch_call_sizes.append(len(candidates))
        assert len(candidates) <= 8
        # First mutant batch: none are subtle (all fail visible tests)
        if len(batch_call_sizes) == 1:
            return [
                BatchedCandidateOutcome(
                    candidate_id=c.candidate_id,
                    compiled=True,
                    visible_passed=False,
                    visible_outcomes=[
                        BatchedCaseOutcome(False, "wrong_output", "logic_mismatch", "0\n", "")
                    ],
                    hidden_outcomes=[],
                )
                for c in candidates
            ]

        # Second mutant batch: first candidate is subtle (passes visible, fails 1 hidden)
        out: list[BatchedCandidateOutcome] = []
        for idx, c in enumerate(candidates):
            if idx == 0:
                out.append(
                    BatchedCandidateOutcome(
                        candidate_id=c.candidate_id,
                        compiled=True,
                        visible_passed=True,
                        visible_outcomes=[
                            BatchedCaseOutcome(True, "pass", None, tc.expected_stdout, "")
                            for tc in visible_tests
                        ],
                        hidden_outcomes=[
                            BatchedCaseOutcome(False, "wrong_output", "logic_mismatch", "1\n", "")
                            if h_i == 0
                            else BatchedCaseOutcome(True, "pass", None, tc.expected_stdout, "")
                            for h_i, tc in enumerate(hidden_tests)
                        ],
                    )
                )
            else:
                out.append(
                    BatchedCandidateOutcome(
                        candidate_id=c.candidate_id,
                        compiled=True,
                        visible_passed=False,
                    )
                )
        return out

    challenge = await generate_live_challenge(
        "recursion-base-cases",
        recent_subconcepts=[],
        seen_problem_ids=[],
        deadline_s=20.0,
        llm_client=llm,
        sandbox_evaluator=_scripted_eval,
        rng_seed=11,
    )
    assert challenge is not None
    assert len(batch_call_sizes) == 2


@pytest.mark.asyncio
async def test_subconcept_rotation_respects_last_3(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sub-concept selection never repeats any of the last 3 subconcepts."""
    problems = load_topic_problems("recursion-base-cases")
    bs_prob = next(p for p in problems if p.problem_id == "binary_search")
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator._pick_problem_style_language",
        lambda _probs, _seen, _rng: (bs_prob, "index_based", "python"),
    )
    llm = _FakeLLMClient([_KNOWN_CORRECT_PYTHON_BY_PROBLEM["binary_search"]])

    recent = [
        "off_by_one",  # 4th most recent — allowed again
        "missing_base_case",
        "combine_operator",
        "missing_return",
    ]
    blocked_last_3 = set(recent[-3:])

    for seed in range(1, 8):
        ch = await generate_live_challenge(
            "recursion-base-cases",
            recent_subconcepts=recent,
            seen_problem_ids=[],
            deadline_s=20.0,
            llm_client=llm,
            sandbox_evaluator=_python_fixture_sandbox_eval,
            rng_seed=seed,
        )
        assert ch is not None
        assert ch.subconcept in ALL_SUBCONCEPTS
        assert ch.subconcept not in blocked_last_3


@pytest.mark.asyncio
async def test_api_flag_off_identical_and_flag_on_prefetch_no_leaks(
    live_api_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Flag OFF uses pool identically; flag ON prefetches, streams, persists, and never leaks answers."""
    client, session_factory, fake_redis, user, other_user, _concept = live_api_env
    headers = auth_headers(user.id)
    other_headers = auth_headers(other_user.id)

    # 1. Flag OFF (default): behaves identically to pool path and starts no prefetch
    off_res = await client.post(
        "/api/v1/bug-hunt/attempts/regenerate",
        json={"concept_slug": "recursion-base-cases"},
        headers=headers,
    )
    assert off_res.status_code == 201
    off_data = off_res.json()
    assert off_data["generated"] is True
    assert off_data["generated_live"] is False
    assert off_data["source"] == "pool"
    _assert_no_answer_leaks(off_data)
    assert len(fake_redis.store) == 0

    # 2. Turn flag ON with mocked LLM + sandbox evaluator
    monkeypatch.setattr(settings, "BUG_HUNT_LIVE_ENABLED", True)
    monkeypatch.setattr(settings, "OMNIROUTE_API_KEY", "sk-test-mock-key")
    problems = load_topic_problems("recursion-base-cases")
    bs_prob = next(p for p in problems if p.problem_id == "binary_search")
    ref_code = _KNOWN_CORRECT_PYTHON_BY_PROBLEM["binary_search"]
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator._pick_problem_style_language",
        lambda _probs, _seen, _rng: (bs_prob, "index_based", "python"),
    )
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator.evaluate_candidates_batched",
        _python_fixture_sandbox_eval,
    )
    llm = _FakeLLMClient([ref_code, ref_code, ref_code])
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator.AsyncOpenAI",
        lambda **_kwargs: llm,
    )

    # Starting an attempt schedules background prefetch into Redis buffer (TTL 1800s)
    start_res = await client.post(
        "/api/v1/bug-hunt/attempts",
        json={"challenge_id": "recursion-base-cases-bh1"},
        headers=headers,
    )
    assert start_res.status_code == 201
    _assert_no_answer_leaks(start_res.json())

    # Wait briefly for background prefetch task to populate Redis buffer
    buf_key = bug_hunt_live_service._buffer_key(user.id, "recursion-base-cases")
    for _ in range(40):
        if buf_key in fake_redis.store:
            break
        await asyncio.sleep(0.05)
    assert buf_key in fake_redis.store
    assert fake_redis.ttls[buf_key] == 1800

    # Regenerate when buffer ready -> served INSTANTLY (201, source=live, prefetched=True)
    instant_res = await client.post(
        "/api/v1/bug-hunt/attempts/regenerate",
        json={"concept_slug": "recursion-base-cases"},
        headers=headers,
    )
    assert instant_res.status_code == 201
    inst = instant_res.json()
    assert inst["source"] == "live"
    assert inst["prefetched"] is True
    assert inst["generated_live"] is True
    assert inst["llm_model"] == settings.OMNIROUTE_MODEL
    assert inst["generation_ms"] >= 1
    _assert_no_answer_leaks(inst, ref_code)

    # Clear active task & buffer to also exercise cold 202 + SSE streaming path
    await bug_hunt_live_service.shutdown_live_generation_tasks()
    await bug_hunt_live_service.pop_buffered_challenge(
        fake_redis, user.id, "recursion-base-cases"  # type: ignore[arg-type]
    )

    cold_res = await client.post(
        "/api/v1/bug-hunt/attempts/regenerate",
        json={"concept_slug": "recursion-base-cases"},
        headers=headers,
    )
    assert cold_res.status_code == 202
    cold_body = cold_res.json()
    assert cold_body["status"] == "generating"
    job_id = cold_body["job_id"]

    # Cross-user access to job must be 403
    forbid_job = await client.get(
        f"/api/v1/bug-hunt/live/jobs/{job_id}?stream=false",
        headers=other_headers,
    )
    assert forbid_job.status_code == 403

    sse_res = await client.get(
        f"/api/v1/bug-hunt/live/jobs/{job_id}",
        headers={**headers, "Accept": "text/event-stream"},
    )
    assert sse_res.status_code == 200
    assert "event: stage" in sse_res.text
    assert "event: complete" in sse_res.text

    complete_line = [
        ln[5:].strip()
        for ln in sse_res.text.splitlines()
        if ln.startswith("data:") and '"attempt"' in ln
    ][-1]
    complete_data = json.loads(complete_line)
    assert complete_data["status"] == "ready"
    assert complete_data["source"] == "live"
    live_attempt = complete_data["attempt"]
    _assert_no_answer_leaks(live_attempt, ref_code)

    # Probe + accuse on live attempt using real persisted BugHuntGeneratedChallenge
    async with session_factory() as db:
        gen_row = (
            await db.execute(
                select(BugHuntGeneratedChallenge).where(
                    BugHuntGeneratedChallenge.challenge_id == live_attempt["challenge_id"]
                )
            )
        ).scalar_one()
        att_row = (
            await db.execute(
                select(BugHuntAttempt).where(
                    BugHuntAttempt.id == uuid.UUID(live_attempt["attempt_id"])
                )
            )
        ).scalar_one()
        assert att_row.generated_challenge_id == gen_row.id

    # Patch judge_probe sandbox runner to use python fixture evaluator for probe
    monkeypatch.setattr(
        "app.services.bug_hunt_judge.execute_code",
        lambda language, source_code, test_cases, **_kw: _mock_exec_from_python_eval(
            language, source_code, test_cases
        ),
    )

    hint_res = await client.post(
        f"/api/v1/bug-hunt/attempts/{live_attempt['attempt_id']}/hint",
        headers=headers,
    )
    assert hint_res.status_code == 200
    _assert_no_answer_leaks(hint_res.json(), ref_code)

    brk_probe = await client.post(
        f"/api/v1/bug-hunt/attempts/{live_attempt['attempt_id']}/probe",
        json={"stdin": gen_row.known_breaking_inputs_json[0]},
        headers=headers,
    )
    assert brk_probe.status_code == 200
    assert brk_probe.json()["verdict"] in ("BROKEN_OUTPUT", "BROKEN_CRASH", "BROKEN_TIMEOUT")
    _assert_no_answer_leaks(brk_probe.json(), ref_code)

    acc_res = await client.post(
        f"/api/v1/bug-hunt/attempts/{live_attempt['attempt_id']}/accuse",
        json={
            "line": gen_row.bug_lines_json[0],
            "bug_class": gen_row.bug_class,
        },
        headers=headers,
    )
    assert acc_res.status_code == 200
    acc_json = acc_res.json()
    assert acc_json["subconcept"] == gen_row.subconcept
    assert acc_json["solution_style"] == gen_row.solution_style
    assert acc_json["code_diff"]
    assert "reference_solution" not in json.dumps(acc_json)

    # Analytics summary includes live-generated challenge accuracy
    async with session_factory() as db:
        summary = await compute_analytics_overview(db, user.id)
        assert summary.code_review.attempts_completed >= 1
        assert summary.code_review.location_accuracy == 1.0


@pytest.mark.asyncio
async def test_source_pref_persists_pool_never_calls_llm_and_param_overrides(
    live_api_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preference persists in DB/bootstrap; pool mode skips LLM/prefetch; source param overrides pref."""
    client, _session_factory, fake_redis, user, _other, _concept = live_api_env
    headers = auth_headers(user.id)

    # Flag OFF -> bootstrap reports live_enabled=False and default pref='auto'
    boot_off = await client.get("/api/v1/bug-hunt/bootstrap", headers=headers)
    assert boot_off.status_code == 200
    b_off = boot_off.json()
    assert b_off["live_enabled"] is False
    assert b_off["bug_hunt_source_pref"] == "auto"
    assert len(b_off["challenges"]) >= 12

    # Flag OFF even with explicit source='live' serves pool with 0 LLM calls
    llm = _FakeLLMClient([_KNOWN_CORRECT_PYTHON_BY_PROBLEM["binary_search"]])
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator.AsyncOpenAI",
        lambda **_kwargs: llm,
    )
    off_live_req = await client.post(
        "/api/v1/bug-hunt/attempts/regenerate",
        json={"concept_slug": "recursion-base-cases", "source": "live"},
        headers=headers,
    )
    assert off_live_req.status_code == 201
    assert off_live_req.json()["source"] == "pool"
    assert len(llm.calls) == 0

    # Turn flag ON
    monkeypatch.setattr(settings, "BUG_HUNT_LIVE_ENABLED", True)
    monkeypatch.setattr(settings, "OMNIROUTE_API_KEY", "sk-test-mock-key")
    problems = load_topic_problems("recursion-base-cases")
    bs_prob = next(p for p in problems if p.problem_id == "binary_search")
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator._pick_problem_style_language",
        lambda _probs, _seen, _rng: (bs_prob, "index_based", "python"),
    )
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator.evaluate_candidates_batched",
        _python_fixture_sandbox_eval,
    )

    # Save preference = 'pool' and verify bootstrap persists it
    pref_res = await client.put(
        "/api/v1/bug-hunt/preferences",
        json={"bug_hunt_source_pref": "pool"},
        headers=headers,
    )
    assert pref_res.status_code == 200
    assert pref_res.json()["bug_hunt_source_pref"] == "pool"

    boot_on = await client.get("/api/v1/bug-hunt/bootstrap", headers=headers)
    assert boot_on.status_code == 200
    assert boot_on.json()["live_enabled"] is True
    assert boot_on.json()["bug_hunt_source_pref"] == "pool"

    # In pool mode: starting attempt + regenerating NEVER calls LLM or schedules prefetch
    start_res = await client.post(
        "/api/v1/bug-hunt/attempts",
        json={"challenge_id": "recursion-base-cases-bh1"},
        headers=headers,
    )
    assert start_res.status_code == 201
    assert start_res.json()["source"] == "pool"
    await asyncio.sleep(0.1)
    assert len(llm.calls) == 0
    assert len(fake_redis.store) == 0

    pool_regen = await client.post(
        "/api/v1/bug-hunt/attempts/regenerate",
        json={"concept_slug": "recursion-base-cases"},
        headers=headers,
    )
    assert pool_regen.status_code == 201
    assert pool_regen.json()["source"] == "pool"
    assert pool_regen.json()["generated_live"] is False
    assert len(llm.calls) == 0

    # Explicit source='live' overrides saved 'pool' pref
    override_live = await client.post(
        "/api/v1/bug-hunt/attempts/regenerate",
        json={"concept_slug": "recursion-base-cases", "source": "live"},
        headers=headers,
    )
    assert override_live.status_code == 202
    job_id = override_live.json()["job_id"]
    sse_res = await client.get(
        f"/api/v1/bug-hunt/live/jobs/{job_id}",
        headers={**headers, "Accept": "text/event-stream"},
    )
    assert sse_res.status_code == 200
    complete_line = [
        ln[5:].strip()
        for ln in sse_res.text.splitlines()
        if ln.startswith("data:") and '"attempt"' in ln
    ][-1]
    complete_data = json.loads(complete_line)
    assert complete_data["source"] == "live"
    assert complete_data["attempt"]["source"] == "live"
    assert len(llm.calls) >= 1

    # Save pref = 'live', then override with explicit source='pool' -> instant, 0 extra LLM calls
    await bug_hunt_live_service.shutdown_live_generation_tasks()
    calls_before_pool_override = len(llm.calls)
    await client.put(
        "/api/v1/bug-hunt/preferences",
        json={"bug_hunt_source_pref": "live"},
        headers=headers,
    )
    override_pool = await client.post(
        "/api/v1/bug-hunt/attempts/regenerate",
        json={"concept_slug": "recursion-base-cases", "source": "pool"},
        headers=headers,
    )
    assert override_pool.status_code == 201
    assert override_pool.json()["source"] == "pool"
    assert len(llm.calls) == calls_before_pool_override


@pytest.mark.asyncio
async def test_live_mode_fallback_shows_visible_notice_and_shared_rotation(
    live_api_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Live mode fallback shows explicit notice; sub-concept rotation shares history across live & pool."""
    client, session_factory, fake_redis, user, _other, _concept = live_api_env
    headers = auth_headers(user.id)

    monkeypatch.setattr(settings, "BUG_HUNT_LIVE_ENABLED", True)
    monkeypatch.setattr(settings, "OMNIROUTE_API_KEY", "sk-test-mock-key")
    problems = load_topic_problems("recursion-base-cases")
    bs_prob = next(p for p in problems if p.problem_id == "binary_search")
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator._pick_problem_style_language",
        lambda _probs, _seen, _rng: (bs_prob, "index_based", "python"),
    )
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator.evaluate_candidates_batched",
        _python_fixture_sandbox_eval,
    )

    # 1. Generate 2 live challenges and verify their subconcepts enter shared history
    llm_ok = _FakeLLMClient([_KNOWN_CORRECT_PYTHON_BY_PROBLEM["binary_search"]])
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator.AsyncOpenAI",
        lambda **_kwargs: llm_ok,
    )
    live_subconcepts: list[str] = []
    for _ in range(2):
        await bug_hunt_live_service.shutdown_live_generation_tasks()
        await bug_hunt_live_service.pop_buffered_challenge(
            fake_redis, user.id, "recursion-base-cases"  # type: ignore[arg-type]
        )
        r = await client.post(
            "/api/v1/bug-hunt/attempts/regenerate",
            json={"concept_slug": "recursion-base-cases", "source": "live"},
            headers=headers,
        )
        assert r.status_code == 202
        sse = await client.get(
            f"/api/v1/bug-hunt/live/jobs/{r.json()['job_id']}",
            headers={**headers, "Accept": "text/event-stream"},
        )
        comp = json.loads(
            [
                ln[5:].strip()
                for ln in sse.text.splitlines()
                if ln.startswith("data:") and '"attempt"' in ln
            ][-1]
        )
        assert comp["source"] == "live"
        cid = comp["attempt"]["challenge_id"]
        async with session_factory() as db:
            row = (
                await db.execute(
                    select(BugHuntGeneratedChallenge).where(
                        BugHuntGeneratedChallenge.challenge_id == cid
                    )
                )
            ).scalar_one()
            live_subconcepts.append(row.subconcept)

    # 2. Switch to pool mode -> pool_selector avoids the recent live subconcepts & last problem_id
    pool_res = await client.post(
        "/api/v1/bug-hunt/attempts/regenerate",
        json={"concept_slug": "recursion-base-cases", "source": "pool"},
        headers=headers,
    )
    assert pool_res.status_code == 201
    pool_cid = pool_res.json()["challenge_id"]
    from app.services.pack_loader import get_bug_hunt_challenge

    pool_spec = get_bug_hunt_challenge(pool_cid)[2]  # type: ignore[index]
    assert pool_spec.subconcept not in live_subconcepts[-3:]
    assert pool_spec.problem_id != "binary_search"

    # 3. Live mode failure -> fallback_notice is shown cleanly
    await bug_hunt_live_service.shutdown_live_generation_tasks()
    await bug_hunt_live_service.pop_buffered_challenge(
        fake_redis, user.id, "recursion-base-cases"  # type: ignore[arg-type]
    )
    fake_redis.store.clear()  # clear solution cache so failing LLM runs
    bad_llm = _FakeLLMClient(["print('wrong')\n", "print('wrong')\n"])
    monkeypatch.setattr(
        "app.services.bug_hunt_live_generator.AsyncOpenAI",
        lambda **_kwargs: bad_llm,
    )
    fail_live = await client.post(
        "/api/v1/bug-hunt/attempts/regenerate",
        json={"concept_slug": "recursion-base-cases", "source": "live"},
        headers=headers,
    )
    assert fail_live.status_code == 202
    fail_sse = await client.get(
        f"/api/v1/bug-hunt/live/jobs/{fail_live.json()['job_id']}",
        headers={**headers, "Accept": "text/event-stream"},
    )
    fail_comp = json.loads(
        [
            ln[5:].strip()
            for ln in fail_sse.text.splitlines()
            if ln.startswith("data:") and '"attempt"' in ln
        ][-1]
    )
    assert fail_comp["source"] == "pool_fallback"
    assert (
        fail_comp["attempt"]["fallback_notice"]
        == "Live generation failed, here's one from the pool"
    )
    assert (
        fail_comp["fallback_notice"]
        == "Live generation failed, here's one from the pool"
    )
    _assert_no_answer_leaks(fail_comp["attempt"])


async def _mock_exec_from_python_eval(
    language: Language,
    source_code: str,
    test_cases: list[TestCaseSpec],
):
    from app.services.domain_types import ExecutionResult, TestCaseResult

    out = (
        await _python_fixture_sandbox_eval(
            language,
            [BatchedCandidateInput("probe", source_code)],
            test_cases,
            [],
            stop_on_visible_fail=False,
        )
    )[0]
    tc_results = [
        TestCaseResult(
            index=i,
            passed=r.passed,
            is_hidden=test_cases[i].is_hidden,
            actual_stdout=r.stdout,
            expected_stdout=test_cases[i].expected_stdout,
            stderr=r.stderr,
            runtime_ms=10,
        )
        for i, r in enumerate(out.visible_outcomes)
    ]
    exited_clean = all(r.kind in ("pass", "wrong_output") for r in out.visible_outcomes)
    all_ok = len(tc_results) > 0 and all(r.passed for r in tc_results)
    return ExecutionResult(
        phase="run" if out.compiled else "compile",
        exit_code=0 if (out.compiled and exited_clean) else 1,
        stdout=tc_results[0].actual_stdout if tc_results else "",
        stderr="" if (out.compiled and exited_clean) else (tc_results[0].stderr if tc_results else out.compile_stderr),
        timed_out=any(r.kind == "timeout" for r in out.visible_outcomes),
        runtime_ms=10,
        passed=all_ok,
        test_results=tc_results,
    )


def test_sanitize_llm_code_strips_think_blocks_and_prose() -> None:
    """Reasoning <think> blocks and prose around fenced code must be stripped cleanly."""
    from app.services.bug_hunt_live_generator import _sanitize_llm_code

    raw = (
        "<think>Let me carefully plan a clean recursive Python solution...</think>\n"
        "Here is the solution:\n"
        "```python\n"
        "def fib(n: int) -> int:\n"
        "    return n if n <= 1 else fib(n - 1) + fib(n - 2)\n"
        "```\n"
        "Hope that helps!\n"
    )
    cleaned = _sanitize_llm_code(raw)
    assert cleaned is not None
    assert "<think>" not in cleaned
    assert "Here is the solution" not in cleaned
    assert cleaned.startswith("def fib(n: int) -> int:")
    assert _sanitize_llm_code("<think>thinking</think>\n# BUG: oops\nprint(1)\n") is None


@pytest.mark.asyncio
async def test_build_llm_http_client_bypasses_proxy_for_localhost() -> None:
    """Localhost OmniRoute gateways must disable trust_env to avoid proxy 403 errors."""
    from app.services.bug_hunt_live_generator import _build_llm_http_client

    local_client = _build_llm_http_client("http://localhost:20128/v1", 15.0)
    remote_client = _build_llm_http_client("https://api.example.com/v1", 15.0)
    try:
        assert local_client._trust_env is False
        assert remote_client._trust_env is True
    finally:
        await local_client.aclose()
        await remote_client.aclose()


@pytest.mark.asyncio
async def test_set_job_source_mode_updates_in_flight_job_copy() -> None:
    """set_job_source_mode updates the real job state rather than a get_job_state copy."""
    redis = _FakeRedis()
    job_id = "job-source-mode-check"
    await bug_hunt_live_service._save_job_state(
        redis,  # type: ignore[arg-type]
        {
            "job_id": job_id,
            "status": "generating",
            "source_mode": "auto",
        },
    )
    await bug_hunt_live_service.set_job_source_mode(
        job_id, "live", redis_client=redis  # type: ignore[arg-type]
    )
    updated = await bug_hunt_live_service.get_job_state(
        job_id, redis_client=redis  # type: ignore[arg-type]
    )
    assert updated is not None
    assert updated["source_mode"] == "live"
    bug_hunt_live_service._JOB_STATES.pop(job_id, None)
