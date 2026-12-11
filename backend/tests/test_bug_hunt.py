"""Unit and Docker sandbox tests for Bug Hunt validation, judge, and scoring."""

from __future__ import annotations

import pytest

from app.cli.validate_pack import run_sandbox_checks, validate_pack_structure
from app.core.config import settings
from app.services.bug_hunt_judge import (
    BugHuntChallengeData,
    InputConstraints,
    InputSpec,
    judge_probe,
    score_bug_hunt_attempt,
    validate_probe_input,
)
from app.services.domain_types import SandboxInfraError, TestCaseSpec
from app.services.pack_loader import (
    CurriculumPackSpec,
    PackBugHuntChallengeSpec,
    PackConceptSpec,
    PackQuestionSpec,
    PackTestCaseSpec,
    TrackManifestSpec,
    get_bug_hunt_pool,
    has_bug_hunt_pool,
    list_bug_hunt_challenges,
    load_all_tracks,
    load_bug_hunt_pools,
)
from app.services.sandbox_runner import execute_code


def test_seeded_bug_hunt_pack_meets_curriculum_quotas() -> None:
    items = list_bug_hunt_challenges()
    assert len(items) >= 12

    by_concept: dict[str, list[PackBugHuntChallengeSpec]] = {}
    c_count = 0
    for slug, _, ch in items:
        by_concept.setdefault(slug, []).append(ch)
        if ch.language == "c":
            c_count += 1
        assert "code-review" in ch.skill_tags

    for required_slug in (
        "stacks",
        "arrays-memory-layout",
        "singly-linked-lists",
        "binary-search",
        "pointers-references",
        "recursion-base-cases",
    ):
        assert len(by_concept.get(required_slug, [])) >= 2, (
            f"Expected >= 2 Bug Hunt challenges for {required_slug}"
        )
    assert c_count >= 5

    packs = load_all_tracks()
    core = next(p for p in packs if p.track.track_id == "core-systems")
    assert validate_pack_structure(core) == []


@pytest.mark.asyncio
async def test_validate_pack_rejects_bad_bug_hunt_fixture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A challenge whose ai_code fails a sample test must be rejected by sandbox validation."""
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")

    bad_bh = PackBugHuntChallengeSpec(
        challenge_id="bad-bh1",
        title="Broken Sample AI",
        language="python",
        task_markdown="Print n+1",
        ai_code="print('wrong_output')\n",
        reference_solution="# __MOCK_PASS__\n",
        bug_lines=[1],
        bug_class="off_by_one",
        error_tag="logic_mismatch",
        input_spec={
            "input_kind": "single_int",
            "max_stdin_chars": 32,
            "constraints": {"min_value": 0, "max_value": 10},
        },
        comparison_mode="exact",
        sample_tests=[
            PackTestCaseSpec(stdin="1\n", expected_stdout="2\n", is_hidden=False)
        ],
        known_breaking_inputs=["0\n"],
        hint_ladder=["h1", "h2", "h3"],
        explanation_markdown="Bad sample.",
        difficulty_beta=0.0,
        skill_tags=["code-review"],
    )
    dummy_q = PackQuestionSpec(
        id="dummy-q1",
        title="Dummy",
        difficulty=1,
        supported_languages=["python"],
        prompt_markdown="## Problem\nP\n## Input Format\nI\n## Output Format\nO",
        starter_code_json={"python": "print(1)\n"},
        reference_solution_json={"python": "# __MOCK_PASS__\n"},
        test_cases=[PackTestCaseSpec(stdin="", expected_stdout="1\n", is_hidden=True)],
    )
    pack = CurriculumPackSpec(
        track=TrackManifestSpec(
            track_id="bad-track", version="1.0.0", title="Bad", concepts=["bad-c"]
        ),
        concepts=[
            PackConceptSpec(
                slug="bad-c",
                title="Bad Concept",
                description="Desc",
                tier=1,
                concept_type="foundational_logic",
                lecture_markdown="Lecture",
                questions=[dummy_q],
                bug_hunt_challenges=[bad_bh],
            )
        ],
    )
    errors = await run_sandbox_checks(pack, concurrency=2)
    assert any("ai_code FAILED sample_tests" in e for e in errors)


def test_validate_probe_input_constraints() -> None:
    int_spec = InputSpec(
        input_kind="single_int",
        max_stdin_chars=16,
        constraints=InputConstraints(min_value=-10, max_value=10),
    )
    assert validate_probe_input("5\n", int_spec).valid is True
    assert validate_probe_input("11\n", int_spec).valid is False
    assert validate_probe_input("-11\n", int_spec).valid is False
    assert validate_probe_input("abc\n", int_spec).valid is False
    assert validate_probe_input("1 2\n", int_spec).valid is False
    assert validate_probe_input("0" * 17, int_spec).valid is False
    assert validate_probe_input("5\x00", int_spec).valid is False

    list_spec = InputSpec(
        input_kind="int_list",
        max_stdin_chars=100,
        constraints=InputConstraints(
            min_length=1,
            max_length=5,
            min_value=0,
            max_value=50,
            sorted=True,
            distinct=True,
        ),
    )
    assert validate_probe_input("3\n1 5 10\n", list_spec).valid is True
    assert validate_probe_input("0\n", list_spec).valid is False
    assert validate_probe_input("3\n1 5\n", list_spec).valid is False
    assert validate_probe_input("3\n5 1 10\n", list_spec).valid is False
    assert validate_probe_input("2\n5 5\n", list_spec).valid is False
    assert validate_probe_input("2\n1 51\n", list_spec).valid is False

    str_spec = InputSpec(
        input_kind="string",
        max_stdin_chars=32,
        constraints=InputConstraints(
            min_length=1, max_length=6, allowed_charset="()[]{}"
        ),
    )
    assert validate_probe_input("([])\n", str_spec).valid is True
    assert validate_probe_input("", str_spec).valid is False
    assert validate_probe_input("abcdefg\n", str_spec).valid is False
    assert validate_probe_input("(a)\n", str_spec).valid is False

    mat_spec = InputSpec(
        input_kind="matrix_2d",
        max_stdin_chars=64,
        constraints=InputConstraints(
            min_rows=1, max_rows=2, min_cols=1, max_cols=2, min_value=0, max_value=9
        ),
    )
    assert validate_probe_input("2 2\n1 2\n3 4\n", mat_spec).valid is True
    assert validate_probe_input("2 2\n1 2 3\n", mat_spec).valid is False
    assert validate_probe_input("3 1\n1\n2\n3\n", mat_spec).valid is False


@pytest.mark.asyncio
async def test_judge_probe_mock_verdicts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    spec = InputSpec(
        input_kind="single_int",
        max_stdin_chars=32,
        constraints=InputConstraints(min_value=0, max_value=100),
    )

    # 1. Invalid input does not run sandbox
    ch = BugHuntChallengeData(
        challenge_id="m1",
        language="python",
        ai_code="wrong",
        reference_solution="__MOCK_PASS__",
        bug_lines=[1],
        bug_class="off_by_one",
        error_tag="logic_mismatch",
        input_spec=spec,
    )
    v_invalid = await judge_probe(ch, "999\n")
    assert v_invalid.verdict == "INVALID_INPUT"

    # 2. Output mismatch -> BROKEN_OUTPUT
    v_out = await judge_probe(ch, "5\n")
    assert v_out.verdict == "BROKEN_OUTPUT"
    assert v_out.error_tag == "logic_mismatch"

    # 3. Crash -> BROKEN_CRASH
    ch_crash = BugHuntChallengeData(
        challenge_id="m2",
        language="c",
        ai_code="__MOCK_SEGFAULT__",
        reference_solution="__MOCK_PASS__",
        bug_lines=[1],
        bug_class="use_after_free",
        error_tag="memory_corruption",
        input_spec=spec,
    )
    v_crash = await judge_probe(ch_crash, "5\n")
    assert v_crash.verdict == "BROKEN_CRASH"
    assert v_crash.error_tag == "null_deref"

    # 4. Timeout -> BROKEN_TIMEOUT
    ch_to = BugHuntChallengeData(
        challenge_id="m3",
        language="python",
        ai_code="__MOCK_TIMEOUT__",
        reference_solution="__MOCK_PASS__",
        bug_lines=[1],
        bug_class="boundary_condition",
        error_tag="infinite_loop",
        input_spec=spec,
    )
    v_to = await judge_probe(ch_to, "5\n")
    assert v_to.verdict == "BROKEN_TIMEOUT"

    # 5. Survived -> SURVIVED
    ch_ok = BugHuntChallengeData(
        challenge_id="m4",
        language="python",
        ai_code="__MOCK_PASS__",
        reference_solution="__MOCK_PASS__",
        bug_lines=[1],
        bug_class="off_by_one",
        error_tag="logic_mismatch",
        input_spec=spec,
    )
    v_surv = await judge_probe(ch_ok, "5\n")
    assert v_surv.verdict == "SURVIVED"

    # 6. Out-of-contract crash in reference -> INVALID_INPUT
    ch_ref_crash = BugHuntChallengeData(
        challenge_id="m5",
        language="c",
        ai_code="__MOCK_PASS__",
        reference_solution="__MOCK_SEGFAULT__",
        bug_lines=[1],
        bug_class="off_by_one",
        error_tag="logic_mismatch",
        input_spec=spec,
    )
    v_ref_bad = await judge_probe(ch_ref_crash, "5\n")
    assert v_ref_bad.verdict == "INVALID_INPUT"

    # 7. SandboxInfraError propagates cleanly
    ch_infra = BugHuntChallengeData(
        challenge_id="m6",
        language="c",
        ai_code="__MOCK_INFRA_ERROR__",
        reference_solution="__MOCK_PASS__",
        bug_lines=[1],
        bug_class="off_by_one",
        error_tag="logic_mismatch",
        input_spec=spec,
    )
    with pytest.raises(SandboxInfraError):
        await judge_probe(ch_infra, "5\n")


@pytest.mark.asyncio
async def test_docker_sandbox_judge_probe_and_sanitizer_only_uaf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify real Docker sandbox catches all 12 challenges and C UAF requires sanitizers."""
    monkeypatch.setattr(settings, "SANDBOX_MODE", "docker")

    items = list_bug_hunt_challenges()
    assert len(items) >= 12

    for _, _, ch in items:
        sample_verdict = await judge_probe(ch, ch.sample_tests[0].stdin)
        assert sample_verdict.verdict == "SURVIVED", (
            f"{ch.challenge_id} failed sample survival: {sample_verdict}"
        )
        for k_inp in ch.known_breaking_inputs:
            brk_verdict = await judge_probe(ch, k_inp)
            assert brk_verdict.verdict in (
                "BROKEN_OUTPUT",
                "BROKEN_CRASH",
                "BROKEN_TIMEOUT",
            ), f"{ch.challenge_id} survived {k_inp!r}: {brk_verdict}"

    # Verify C use-after-free (singly-linked-lists-bh1) passes WITHOUT sanitizers
    # and is ONLY caught because sanitizers (ASan) are on
    uaf_ch = next(ch for _, _, ch in items if ch.challenge_id == "singly-linked-lists-bh1")
    uaf_stdin = uaf_ch.known_breaking_inputs[0]
    unsanitized_uaf = await execute_code(
        language="c",
        source_code=uaf_ch.ai_code,
        test_cases=[TestCaseSpec(stdin=uaf_stdin, expected_stdout="0\n", is_hidden=False)],
        sanitize=False,
    )
    assert unsanitized_uaf.passed is True
    assert unsanitized_uaf.sanitizer_triggered is False

    uaf_verdict = await judge_probe(uaf_ch, uaf_stdin)
    assert uaf_verdict.verdict == "BROKEN_CRASH"
    assert uaf_verdict.error_tag == "memory_corruption"
    assert "use-after-free" in (uaf_verdict.stderr_excerpt or "").lower()

    # Out-of-contract reference crash -> INVALID_INPUT
    crashing_ref_ch = BugHuntChallengeData(
        challenge_id="contract-test",
        language="python",
        ai_code="print(1)\n",
        reference_solution="x = int(input())\nassert x > 0\nprint(x)\n",
        bug_lines=[1],
        bug_class="boundary_condition",
        error_tag="logic_mismatch",
        input_spec=InputSpec(
            input_kind="single_int",
            max_stdin_chars=32,
            constraints=InputConstraints(min_value=-10, max_value=10),
        ),
    )
    contract_verdict = await judge_probe(crashing_ref_ch, "0\n")
    assert contract_verdict.verdict == "INVALID_INPUT"


@pytest.mark.parametrize(
    "kwargs,expected_break,expected_loc,expected_cls,expected_min,expected_final",
    [
        # Perfect clean break on 1st probe with minimal input, 0 hints -> 60 + 25 + 15 + 10 = 110
        (
            dict(
                broke=True,
                survived_probes=0,
                located_line=14,
                bug_lines=[14],
                bug_class_guess="off_by_one",
                expected_bug_class="off_by_one",
                breaking_stdin="1\n0\n",
                known_breaking_inputs=["1\n0\n"],
                hints_used=0,
            ),
            60,
            25,
            15,
            10,
            110,
        ),
        # 1 survived probe still gets full 60 break pts; 1 hint -> x0.75
        (
            dict(
                broke=True,
                survived_probes=1,
                located_line=14,
                bug_lines=[14, 15],
                bug_class_guess="off_by_one",
                expected_bug_class="off_by_one",
                breaking_stdin="1\n0\n",
                known_breaking_inputs=["1\n0\n"],
                hints_used=1,
            ),
            60,
            25,
            15,
            10,
            82,  # round(110 * 0.75) = 82 (banker's rounding on 82.5)
        ),
        # 3 survived probes -> 60 - 8*2 = 44; wrong line, wrong class, huge input -> 0 bonus; 2 hints -> x0.5625
        (
            dict(
                broke=True,
                survived_probes=3,
                located_line=2,
                bug_lines=[14],
                bug_class_guess="wrong_operator",
                expected_bug_class="off_by_one",
                breaking_stdin="10\n" + " ".join(["1"] * 9) + " 0\n",
                known_breaking_inputs=["1\n0\n"],
                hints_used=2,
            ),
            44,
            0,
            0,
            0,
            25,  # round(44 * 0.5625) = round(24.75) = 25
        ),
        # 10 survived probes hits floor 20
        (
            dict(
                broke=True,
                survived_probes=10,
                located_line=14,
                bug_lines=[14],
                bug_class_guess="off_by_one",
                expected_bug_class="off_by_one",
                breaking_stdin="1\n0\n",
                known_breaking_inputs=["1\n0\n"],
                hints_used=0,
            ),
            20,
            25,
            15,
            10,
            70,
        ),
        # Not broken -> 0 pts
        (
            dict(
                broke=False,
                survived_probes=4,
                located_line=None,
                bug_lines=[14],
                bug_class_guess=None,
                expected_bug_class="off_by_one",
                breaking_stdin=None,
                known_breaking_inputs=["1\n0\n"],
                hints_used=0,
            ),
            0,
            0,
            0,
            0,
            0,
        ),
    ],
)
def test_score_bug_hunt_attempt_table(
    kwargs: dict,
    expected_break: int,
    expected_loc: int,
    expected_cls: int,
    expected_min: int,
    expected_final: int,
) -> None:
    res = score_bug_hunt_attempt(**kwargs)
    assert res.break_points == expected_break
    assert res.locate_points == expected_loc
    assert res.class_points == expected_cls
    assert res.minimal_bonus == expected_min
    assert res.final_score == expected_final


def test_bug_hunt_topic_pool_loaded_and_curated_unchanged() -> None:
    pools = load_bug_hunt_pools()
    expected_topics = {
        "recursion-base-cases",
        "binary-search",
        "arrays-memory-layout",
        "stacks",
        "singly-linked-lists",
        "pointers-references",
    }
    assert expected_topics.issubset(set(pools.keys()))
    for slug in expected_topics:
        assert has_bug_hunt_pool(slug) is True
        assert len(get_bug_hunt_pool(slug)) == len(pools[slug])
        assert len(pools[slug]) >= 6

    rec_pool = pools["recursion-base-cases"]
    assert len(rec_pool) >= 30

    # Curated list excludes generated challenges by default
    curated = list_bug_hunt_challenges()
    assert all(not ch.generated for _, _, ch in curated)
    assert len(curated) >= 12

    # include_generated=True includes both curated and pool challenges
    total_pool = sum(len(items) for items in pools.values())
    all_bh = list_bug_hunt_challenges(include_generated=True)
    assert len(all_bh) == len(curated) + total_pool

    # Balance invariant holds on loaded recursion pool
    from collections import Counter

    sub_counts = Counter(ch.subconcept for ch in rec_pool)
    assert len(sub_counts) >= 6
    assert all(cnt <= 0.20 * len(rec_pool) + 1e-9 for cnt in sub_counts.values())
