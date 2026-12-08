"""'Break My Code' minimal counterexample finder for logic_mismatch submissions."""

from __future__ import annotations

import asyncio
import math
import time
from typing import Any, Literal

from app.core.config import settings
from app.schemas.workspace import MinimalCounterexampleDTO
from app.services.domain_types import Language, TestCaseResult, TestCaseSpec
from app.services.pack_loader import CounterexampleSpec, get_question_counterexample_spec
from app.services.sandbox_runner import _execute_local_async, execute_code

ComparisonMode = Literal["exact", "float_tol", "unordered_lines"]

_DEFAULT_CANDIDATES: dict[str, list[str]] = {
    "int_list": [
        "1\n5\n",
        "2\n2 1\n",
        "2\n1 2\n",
        "2\n0 -1\n",
        "3\n2 2 2\n",
        "3\n3 1 2\n",
    ],
    "int_pair": [
        "0 0\n",
        "1 0\n",
        "0 1\n",
        "2 1\n",
        "-1 2\n",
        "3 3\n",
    ],
    "single_int": [
        "0\n",
        "1\n",
        "2\n",
        "-1\n",
        "5\n",
        "10\n",
    ],
    "string": [
        "a\n",
        "ab\n",
        "aa\n",
        "aba\n",
        "abc\n",
    ],
    "matrix_2d": [
        "1 1\n0\n",
        "2 2\n1 0\n0 1\n",
        "2 2\n1 2\n3 4\n",
    ],
    "custom_cases": [],
}


def _normalize_lines(text: str) -> list[str]:
    return [line.rstrip() for line in text.replace("\r\n", "\n").strip().splitlines()]


def outputs_match(
    expected: str,
    actual: str,
    comparison_mode: ComparisonMode = "exact",
    tol: float = 1e-6,
) -> bool:
    """Compare two stdout strings according to the question's comparison_mode."""
    exp_norm = "\n".join(_normalize_lines(expected))
    act_norm = "\n".join(_normalize_lines(actual))

    if comparison_mode == "exact":
        return exp_norm == act_norm

    if comparison_mode == "unordered_lines":
        exp_lines = sorted(ln.strip() for ln in exp_norm.splitlines() if ln.strip())
        act_lines = sorted(ln.strip() for ln in act_norm.splitlines() if ln.strip())
        return exp_lines == act_lines

    if comparison_mode == "float_tol":
        exp_tokens = exp_norm.split()
        act_tokens = act_norm.split()
        if len(exp_tokens) != len(act_tokens):
            return False
        for et, at in zip(exp_tokens, act_tokens):
            try:
                ef = float(et)
                af = float(at)
                if not math.isclose(ef, af, rel_tol=tol, abs_tol=tol):
                    return False
            except ValueError:
                if et != at:
                    return False
        return True

    return exp_norm == act_norm


def _infer_input_size_label(stdin: str, input_kind: str) -> str:
    stripped = stdin.strip()
    if not stripped:
        return "empty input"

    tokens = stripped.split()
    if input_kind == "int_list" and tokens:
        try:
            n_val = int(tokens[0])
            if n_val >= 0 and len(tokens) >= 2:
                return f"n = {n_val}"
        except ValueError:
            pass
        return f"n = {len(tokens)}"

    if input_kind == "int_pair":
        return "2 ints"

    if input_kind == "single_int":
        return f"n = {tokens[0]}"

    if input_kind == "matrix_2d" and len(tokens) >= 2:
        return f"{tokens[0]}x{tokens[1]} matrix"

    if input_kind == "string":
        return f"{len(stripped)} chars"

    if len(tokens) <= 6 and all(t.lstrip("-").isdigit() for t in tokens):
        first = int(tokens[0])
        if len(tokens) > 1 and first == len(tokens) - 1:
            return f"n = {first}"
    return f"{len(stripped)} chars"


def _candidate_sort_key(stdin: str) -> tuple[int, int, str]:
    stripped = stdin.strip()
    return (len(stripped), stripped.count("\n"), stripped)


async def _run_batch(
    language: Language,
    source_code: str,
    specs: list[TestCaseSpec],
    time_limit_ms: int,
    memory_limit_mb: int,
):
    if settings.SANDBOX_MODE == "mock" and "__MOCK_" not in source_code:
        return await _execute_local_async(
            language=language,
            source_code=source_code,
            test_cases=specs,
            time_limit_ms=time_limit_ms,
            sanitize=False,
        )
    return await execute_code(
        language=language,
        source_code=source_code,
        test_cases=specs,
        time_limit_ms=time_limit_ms,
        memory_limit_mb=memory_limit_mb,
        sanitize=False,
    )


async def find_minimal_counterexample(
    learner_code: str,
    reference_solution: str,
    language: Language,
    question: Any,
    existing_test_cases: list[TestCaseSpec],
    *,
    failed_test_results: list[TestCaseResult] | None = None,
    spec: CounterexampleSpec | None = None,
    total_budget_sec: float = 2.5,
) -> MinimalCounterexampleDTO | None:
    """Find the smallest input where learner_code and reference_solution disagree."""
    if not learner_code.strip() or not reference_solution.strip():
        return None

    t0 = time.monotonic()
    q_id = getattr(question, "id", "") if question is not None else ""
    resolved_spec = (
        spec
        or (get_question_counterexample_spec(str(q_id)) if q_id else None)
        or CounterexampleSpec()
    )
    cmp_mode: ComparisonMode = resolved_spec.comparison_mode
    input_kind = resolved_spec.input_kind

    # 1. Check already-failed existing test cases first
    best_existing: tuple[tuple[int, int, str], MinimalCounterexampleDTO] | None = None
    if failed_test_results:
        for res in failed_test_results:
            if res.passed or res.stderr.strip():
                continue
            if 0 <= res.index < len(existing_test_cases):
                tc = existing_test_cases[res.index]
                if outputs_match(tc.expected_stdout, res.actual_stdout, cmp_mode):
                    continue
                dto = MinimalCounterexampleDTO(
                    stdin=tc.stdin,
                    expected_output=tc.expected_stdout.strip(),
                    actual_output=res.actual_stdout.strip(),
                    input_size_label=_infer_input_size_label(tc.stdin, input_kind),
                )
                key = _candidate_sort_key(tc.stdin)
                if best_existing is None or key < best_existing[0]:
                    best_existing = (key, dto)

    # 2. Build ordered candidate pool of up to 12 compact inputs
    raw_candidates: list[str] = []
    seen_norm: set[str] = set()

    def _add(inp: str) -> None:
        norm = inp.replace("\r\n", "\n").strip()
        if norm in seen_norm:
            return
        seen_norm.add(norm)
        raw_candidates.append(inp)

    for inp in resolved_spec.candidate_inputs:
        _add(inp)
    for inp in _DEFAULT_CANDIDATES.get(input_kind, []):
        _add(inp)
    for tc in existing_test_cases:
        _add(tc.stdin)

    raw_candidates.sort(key=_candidate_sort_key)
    candidates = raw_candidates[:12]

    # If we already have a small failing existing test (<= 24 chars) and no strictly smaller candidates exist
    if best_existing is not None:
        best_key, best_dto = best_existing
        smaller = [c for c in candidates if _candidate_sort_key(c) < best_key]
        if best_key[0] <= 24 and not smaller:
            return best_dto
        if smaller:
            candidates = smaller[:12]

    if not candidates:
        return best_existing[1] if best_existing is not None else None

    remaining = total_budget_sec - (time.monotonic() - t0)
    if remaining <= 0.2:
        return best_existing[1] if best_existing is not None else None

    specs = [TestCaseSpec(stdin=c, expected_stdout="", is_hidden=False) for c in candidates]
    time_limit_ms = min(1000, int(getattr(question, "time_limit_ms", 1000) or 1000))
    memory_limit_mb = int(getattr(question, "memory_limit_mb", 128) or 128)

    try:
        ref_res, learner_res = await asyncio.wait_for(
            asyncio.gather(
                _run_batch(language, reference_solution, specs, time_limit_ms, memory_limit_mb),
                _run_batch(language, learner_code, specs, time_limit_ms, memory_limit_mb),
            ),
            timeout=max(0.5, remaining),
        )
    except (asyncio.TimeoutError, Exception):
        return best_existing[1] if best_existing is not None else None

    if ref_res.phase == "compile" or learner_res.phase == "compile":
        return best_existing[1] if best_existing is not None else None

    count = min(len(candidates), len(ref_res.test_results), len(learner_res.test_results))
    for idx in range(count):
        r_tc = ref_res.test_results[idx]
        l_tc = learner_res.test_results[idx]
        if r_tc.stderr.strip() or l_tc.stderr.strip():
            continue
        if not outputs_match(r_tc.actual_stdout, l_tc.actual_stdout, cmp_mode):
            return MinimalCounterexampleDTO(
                stdin=candidates[idx],
                expected_output=r_tc.actual_stdout.strip(),
                actual_output=l_tc.actual_stdout.strip(),
                input_size_label=_infer_input_size_label(candidates[idx], input_kind),
            )

    return best_existing[1] if best_existing is not None else None
