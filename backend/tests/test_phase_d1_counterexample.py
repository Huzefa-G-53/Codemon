"""Phase D1A tests: per-concept BKT p_t, Java StackOverflow routing, paste gate, and counterexample finder."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.services.bkt_engine import (
    BASE_P_TRANSIT,
    compute_bkt_step,
    evaluate_learner_transition,
    get_difficulty_params,
)
from app.services.counterexample_finder import (
    find_minimal_counterexample,
    outputs_match,
)
from app.services.domain_types import (
    ConceptSnapshot,
    LearnerStateSnapshot,
    TestCaseSpec,
)
from app.services.error_classifier import classify_error
from app.services.learner_profile import select_optimal_strategy
from app.services.pack_loader import CounterexampleSpec


def _make_state(p_mastery: float = 0.25) -> LearnerStateSnapshot:
    return LearnerStateSnapshot(
        p_mastery=p_mastery,
        error_taxonomy_counts={},
        consecutive_failures=0,
        valid_attempts_count=0,
        preferred_pedagogy="analogy_first",
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag=None,
    )


def test_bkt_honors_per_concept_p_t_and_falls_back_to_0_08() -> None:
    p_g, p_s = get_difficulty_params(2)

    low_concept = ConceptSnapshot(
        slug="hard-dp",
        title="DP",
        description="DP",
        mastery_threshold=0.80,
        bkt_p_t=0.05,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
    )
    high_concept = ConceptSnapshot(
        slug="easy-vars",
        title="Vars",
        description="Vars",
        mastery_threshold=0.80,
        bkt_p_t=0.30,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
    )
    fallback_concept = ConceptSnapshot(
        slug="unset-pt",
        title="Unset",
        description="Unset",
        mastery_threshold=0.80,
        bkt_p_t=0.0,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
    )

    res_low = evaluate_learner_transition(
        concept=low_concept,
        state=_make_state(0.25),
        passed=True,
        error_tag=None,
        difficulty=2,
        keystroke_count=30,
    )
    res_high = evaluate_learner_transition(
        concept=high_concept,
        state=_make_state(0.25),
        passed=True,
        error_tag=None,
        difficulty=2,
        keystroke_count=30,
    )
    res_fallback = evaluate_learner_transition(
        concept=fallback_concept,
        state=_make_state(0.25),
        passed=True,
        error_tag=None,
        difficulty=2,
        keystroke_count=30,
    )

    assert res_low.p_mastery_after == pytest.approx(
        compute_bkt_step(0.25, True, p_t=0.05, p_g=p_g, p_s=p_s)
    )
    assert res_high.p_mastery_after == pytest.approx(
        compute_bkt_step(0.25, True, p_t=0.30, p_g=p_g, p_s=p_s)
    )
    assert res_low.p_mastery_after < res_high.p_mastery_after
    assert BASE_P_TRANSIT == pytest.approx(0.08)
    assert res_fallback.p_mastery_after == pytest.approx(
        compute_bkt_step(0.25, True, p_t=0.08, p_g=p_g, p_s=p_s)
    )


def test_java_stackoverflow_routes_mentor_to_visual_trace() -> None:
    tag = classify_error(
        language="java",
        phase="run",
        exit_code=1,
        stderr='Exception in thread "main" java.lang.StackOverflowError\n\tat Main.dfs(Main.java:12)',
        passed=False,
    )
    assert tag in ("infinite_loop", "recursion_overflow")

    decision = select_optimal_strategy(
        interaction_logs=[],
        error_taxonomy_counts={tag: 2},
        default_strategy="socratic_question",
    )
    assert decision.recommended_strategy == "visual_trace"

    decision_rec = select_optimal_strategy(
        interaction_logs=[],
        error_taxonomy_counts={"recursion_overflow": 2},
        default_strategy="socratic_question",
    )
    assert decision_rec.recommended_strategy == "visual_trace"


def test_single_trace_run_does_not_clear_suspicious_paste() -> None:
    concept = ConceptSnapshot(
        slug="arrays-memory-layout",
        title="Arrays",
        description="Arrays",
        mastery_threshold=0.80,
        bkt_p_t=0.08,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
    )
    # High paste burst + 0 keystrokes + 1 trace run MUST remain flagged as suspicious paste
    flagged = evaluate_learner_transition(
        concept=concept,
        state=_make_state(0.30),
        passed=True,
        error_tag=None,
        difficulty=3,
        compile_iterations=0,
        trace_runs_before_pass=1,
        paste_burst_ratio=0.95,
        keystroke_count=0,
        code_length=160,
    )
    assert flagged.is_suspicious_paste is True
    assert flagged.evidence_weight == pytest.approx(0.20)
    assert flagged.transfer_passes_count == 0

    # Genuine incremental editing (keystrokes >= max(20, len(code)//4)) clears suspicion
    genuine = evaluate_learner_transition(
        concept=concept,
        state=_make_state(0.30),
        passed=True,
        error_tag=None,
        difficulty=3,
        compile_iterations=0,
        trace_runs_before_pass=1,
        paste_burst_ratio=0.75,
        keystroke_count=50,
        code_length=160,
    )
    assert genuine.is_suspicious_paste is False


@pytest.mark.asyncio
async def test_find_minimal_counterexample_returns_smallest_failing_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")

    ref_code = """import sys
data = sys.stdin.read().split()
n = int(data[0])
arr = sorted(int(x) for x in data[1:1 + n])
print(" ".join(str(x) for x in arr))
"""
    # Off-by-one bubble sort: fails to sort any 2-element descending array, passes n=1
    buggy_code = """import sys
data = sys.stdin.read().split()
n = int(data[0])
arr = [int(x) for x in data[1:1 + n]]
for i in range(n - 1):
    for j in range(n - 2):
        if arr[j] > arr[j + 1]:
            arr[j], arr[j + 1] = arr[j + 1], arr[j]
print(" ".join(str(x) for x in arr))
"""
    question = SimpleNamespace(id="test-sort-q1", time_limit_ms=1000, memory_limit_mb=128)
    spec = CounterexampleSpec(
        input_kind="int_list",
        comparison_mode="exact",
        candidate_inputs=["1\n5\n", "2\n3 1\n", "4\n5 2 9 1\n"],
    )
    existing = [
        TestCaseSpec(stdin="4\n5 2 9 1\n", expected_stdout="1 2 5 9", is_hidden=True),
    ]

    ce = await find_minimal_counterexample(
        learner_code=buggy_code,
        reference_solution=ref_code,
        language="python",
        question=question,
        existing_test_cases=existing,
        spec=spec,
        total_budget_sec=4.0,
    )
    assert ce is not None
    assert ce.input_size_label == "n = 2"
    assert ce.stdin.strip() in ("2\n2 1", "2\n3 1", "2\n0 -1")
    if ce.stdin.strip() == "2\n3 1":
        assert ce.expected_output == "1 3"
        assert ce.actual_output == "3 1"
    elif ce.stdin.strip() == "2\n2 1":
        assert ce.expected_output == "1 2"
        assert ce.actual_output == "2 1"
    else:
        assert ce.expected_output == "-1 0"
        assert ce.actual_output == "0 -1"


@pytest.mark.asyncio
async def test_unordered_lines_comparison_mode_does_not_flag_valid_permutations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")

    assert outputs_match("alpha\nbeta\ngamma", "gamma\nalpha\nbeta", "unordered_lines") is True
    assert outputs_match("alpha\nbeta", "alpha\ngamma", "unordered_lines") is False

    ref_code = """print("apple")
print("banana")
"""
    learner_code = """print("banana")
print("apple")
"""
    question = SimpleNamespace(id="test-unordered-q1", time_limit_ms=1000, memory_limit_mb=128)
    spec = CounterexampleSpec(
        input_kind="custom_cases",
        comparison_mode="unordered_lines",
        candidate_inputs=[""],
    )
    ce = await find_minimal_counterexample(
        learner_code=learner_code,
        reference_solution=ref_code,
        language="python",
        question=question,
        existing_test_cases=[TestCaseSpec(stdin="", expected_stdout="apple\nbanana", is_hidden=False)],
        spec=spec,
        total_budget_sec=4.0,
    )
    assert ce is None
