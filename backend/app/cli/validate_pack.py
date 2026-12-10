"""CLI validator for declarative YAML curriculum packs.

Usage:
    python -m app.cli.validate_pack [--track core-systems] [--run-sandbox]
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from app.services.bug_hunt_judge import judge_probe, validate_probe_input
from app.services.counterexample_finder import outputs_match
from app.services.domain_types import TestCaseSpec
from app.services.pack_loader import (
    DEFAULT_TRACKS_DIR,
    CurriculumPackSpec,
    load_all_tracks,
    load_track,
)
from app.services.sandbox_runner import execute_code


def validate_pack_structure(pack: CurriculumPackSpec) -> list[str]:
    """Check Q1-Q4 difficulty coverage, hidden test cases, and non-empty Arena challenges."""
    errors: list[str] = []
    for concept in pack.concepts:
        if len(concept.questions) < 4:
            errors.append(
                f"{concept.slug}: expected at least 4 questions (Q1-Q4), found {len(concept.questions)}"
            )
        diffs = {q.difficulty for q in concept.questions}
        if not ({1, 2, 3}.issubset(diffs)):
            errors.append(
                f"{concept.slug}: questions must cover difficulties 1, 2, and 3 (found {sorted(diffs)})"
            )
        if not concept.arena_challenges:
            errors.append(f"{concept.slug}: expected at least 1 arena challenge")
        for q in concept.questions:
            if q.question_type in ("mcq", "predict"):
                if q.options is None or len(q.options) != 4:
                    errors.append(
                        f"{concept.slug}/{q.id}: {q.question_type} must have exactly 4 options"
                    )
                if q.correct_option_index is None or not (0 <= q.correct_option_index < 4):
                    errors.append(
                        f"{concept.slug}/{q.id}: {q.question_type} must have 0 <= correct_option_index < 4"
                    )
            if any(not str(t).strip() for t in q.skill_tags):
                errors.append(
                    f"{concept.slug}/{q.id}: skill_tags cannot contain blank strings"
                )
            if q.difficulty_beta is not None and not (-2.0 <= q.difficulty_beta <= 2.0):
                errors.append(
                    f"{concept.slug}/{q.id}: difficulty_beta must be in [-2.0, 2.0]"
                )
        for ch in concept.arena_challenges:
            if any(not str(t).strip() for t in ch.skill_tags):
                errors.append(
                    f"{concept.slug}/{ch.challenge_id}: skill_tags cannot contain blank strings"
                )
            if ch.difficulty_beta is not None and not (-2.0 <= ch.difficulty_beta <= 2.0):
                errors.append(
                    f"{concept.slug}/{ch.challenge_id}: difficulty_beta must be in [-2.0, 2.0]"
                )
        for bh in concept.bug_hunt_challenges:
            total_lines = len(bh.ai_code.splitlines())
            if not bh.bug_lines or any(not (1 <= ln <= total_lines) for ln in bh.bug_lines):
                errors.append(
                    f"{concept.slug}/{bh.challenge_id}: bug_lines {bh.bug_lines} out of range 1..{total_lines}"
                )
            if "code-review" not in bh.skill_tags:
                errors.append(
                    f"{concept.slug}/{bh.challenge_id}: skill_tags must include 'code-review'"
                )
            for idx, k_inp in enumerate(bh.known_breaking_inputs):
                val = validate_probe_input(k_inp, bh.input_spec)
                if not val.valid:
                    errors.append(
                        f"{concept.slug}/{bh.challenge_id}: known_breaking_inputs[{idx}] violates input_spec: {val.reason}"
                    )
            for idx, tc in enumerate(bh.sample_tests):
                val = validate_probe_input(tc.stdin, bh.input_spec)
                if not val.valid:
                    errors.append(
                        f"{concept.slug}/{bh.challenge_id}: sample_tests[{idx}] violates input_spec: {val.reason}"
                    )
    return errors


async def run_sandbox_checks(
    pack: CurriculumPackSpec,
    *,
    concurrency: int = 6,
    concept_slug: str | None = None,
) -> list[str]:
    """Execute every reference_solution (must pass) and Arena buggy_code (must fail) + reference_patch (must pass)."""
    sem = asyncio.Semaphore(max(1, concurrency))
    concepts = (
        [c for c in pack.concepts if c.slug == concept_slug]
        if concept_slug
        else list(pack.concepts)
    )
    if concept_slug and not concepts:
        return [f"Concept '{concept_slug}' not found in track '{pack.track.track_id}'"]

    async def _check_question(q, lang: str) -> str | None:
        specs = [
            TestCaseSpec(
                stdin=tc.stdin,
                expected_stdout=tc.expected_stdout,
                is_hidden=tc.is_hidden,
            )
            for tc in q.test_cases_for_language(lang)
        ]
        async with sem:
            res = await execute_code(
                language=lang,
                source_code=q.reference_solution_json[lang],
                test_cases=specs,
                time_limit_ms=q.time_limit_ms,
                memory_limit_mb=q.memory_limit_mb,
            )
        if not res.passed:
            return f"Question {q.id} ({lang}) reference_solution FAILED: {res.phase} {res.stderr[:160]}"
        return None

    async def _check_arena(ch) -> list[str]:
        specs = [
            TestCaseSpec(
                stdin=tc.stdin,
                expected_stdout=tc.expected_stdout,
                is_hidden=tc.is_hidden,
            )
            for tc in ch.test_cases
        ]

        async def _run(code: str):
            async with sem:
                return await execute_code(
                    language=ch.language,
                    source_code=code,
                    test_cases=specs,
                    time_limit_ms=2000,
                    memory_limit_mb=128,
                )

        buggy_res, patch_res = await asyncio.gather(
            _run(ch.buggy_code), _run(ch.reference_patch)
        )
        ch_errors: list[str] = []
        if buggy_res.passed:
            ch_errors.append(
                f"Arena {ch.challenge_id} ({ch.language}) buggy_code unexpectedly PASSED"
            )
        if not patch_res.passed:
            ch_errors.append(
                f"Arena {ch.challenge_id} ({ch.language}) reference_patch FAILED: {patch_res.phase} {patch_res.stderr[:160]}"
            )
        return ch_errors

    async def _check_predict(q) -> str | None:
        lang = q.supported_languages[0]
        expected = q.options[q.correct_option_index]
        specs = [
            TestCaseSpec(
                stdin="",
                expected_stdout=expected,
                is_hidden=False,
            )
        ]
        async with sem:
            res = await execute_code(
                language=lang,
                source_code=q.starter_code_json[lang],
                test_cases=specs,
                time_limit_ms=q.time_limit_ms,
                memory_limit_mb=q.memory_limit_mb,
            )
        actual = res.stdout.strip()
        if not res.passed or actual != expected.strip():
            return (
                f"Predict {q.id} ({lang}) starter_code stdout mismatch: "
                f"expected {expected.strip()!r}, got {actual!r} ({res.phase} {res.stderr[:120]})"
            )
        return None

    async def _check_pitfall(concept, pitfall) -> str | None:
        if not pitfall.buggy_code or pitfall.question_index is None:
            return None
        if not (1 <= pitfall.question_index <= len(concept.questions)):
            return (
                f"Pitfall {concept.slug}/{pitfall.id}: question_index "
                f"{pitfall.question_index} out of range"
            )
        target_q = concept.questions[pitfall.question_index - 1]
        specs = [
            TestCaseSpec(
                stdin=tc.stdin,
                expected_stdout=tc.expected_stdout,
                is_hidden=tc.is_hidden,
            )
            for tc in target_q.test_cases_for_language(pitfall.buggy_language)
        ]
        async with sem:
            res = await execute_code(
                language=pitfall.buggy_language,
                source_code=pitfall.buggy_code,
                test_cases=specs,
                time_limit_ms=target_q.time_limit_ms,
                memory_limit_mb=target_q.memory_limit_mb,
            )
        failed_indices = [r.index for r in res.test_results if not r.passed]
        if not failed_indices:
            return (
                f"Pitfall {concept.slug}/{pitfall.id}: buggy_code unexpectedly PASSED all tests "
                f"on {target_q.id}"
            )
        if pitfall.failing_test_indices and set(failed_indices) != set(
            pitfall.failing_test_indices
        ):
            return (
                f"Pitfall {concept.slug}/{pitfall.id}: expected failing_test_indices "
                f"{sorted(pitfall.failing_test_indices)}, got {sorted(failed_indices)}"
            )
        return None

    async def _check_bug_hunt(bh) -> list[str]:
        bh_errors: list[str] = []
        sample_specs = [
            TestCaseSpec(
                stdin=tc.stdin,
                expected_stdout=tc.expected_stdout,
                is_hidden=False,
            )
            for tc in bh.sample_tests
        ]

        async def _run(code: str, specs: list[TestCaseSpec]):
            async with sem:
                return await execute_code(
                    language=bh.language,
                    source_code=code,
                    test_cases=specs,
                    time_limit_ms=2000,
                    memory_limit_mb=128,
                    sanitize=True,
                )

        # 1 & 2. Both reference_solution and ai_code must pass all sample_tests cleanly
        ref_samples, ai_samples = await asyncio.gather(
            _run(bh.reference_solution, sample_specs),
            _run(bh.ai_code, sample_specs),
        )

        def _samples_ok(res) -> tuple[bool, str]:
            if res.phase != "run" or res.timed_out or res.sanitizer_triggered or res.exit_code != 0:
                return False, f"{res.phase} exit={res.exit_code} san={res.sanitizer_triggered} {res.stderr[:160]}"
            for idx, tc in enumerate(bh.sample_tests):
                if idx >= len(res.test_results):
                    return False, f"missing sample test result #{idx}"
                r = res.test_results[idx]
                if r.stderr.strip() or not outputs_match(tc.expected_stdout, r.actual_stdout, bh.comparison_mode):
                    return (
                        False,
                        f"sample #{idx} mismatch: expected {tc.expected_stdout.strip()!r}, got {r.actual_stdout.strip()!r} stderr={r.stderr[:120]!r}",
                    )
            return True, ""

        ref_ok, ref_reason = _samples_ok(ref_samples)
        if not ref_ok:
            bh_errors.append(
                f"BugHunt {bh.challenge_id} ({bh.language}) reference_solution FAILED sample_tests: {ref_reason}"
            )
        ai_ok, ai_reason = _samples_ok(ai_samples)
        if not ai_ok:
            bh_errors.append(
                f"BugHunt {bh.challenge_id} ({bh.language}) ai_code FAILED sample_tests (bug is too obvious): {ai_reason}"
            )

        # 3. Every known_breaking_inputs entry satisfies input_spec, reference passes, ai_code breaks
        for idx, inp in enumerate(bh.known_breaking_inputs):
            val = validate_probe_input(inp, bh.input_spec)
            if not val.valid:
                bh_errors.append(
                    f"BugHunt {bh.challenge_id} known_breaking_inputs[{idx}] invalid: {val.reason}"
                )
                continue
            async with sem:
                verdict = await judge_probe(bh, inp)
            if verdict.verdict == "INVALID_INPUT":
                bh_errors.append(
                    f"BugHunt {bh.challenge_id} known_breaking_inputs[{idx}] failed reference oracle: {verdict.reason}"
                )
            elif verdict.verdict == "SURVIVED":
                bh_errors.append(
                    f"BugHunt {bh.challenge_id} ai_code unexpectedly SURVIVED known_breaking_inputs[{idx}] ({inp.strip()!r})"
                )
        return bh_errors

    async def _check_concept(concept) -> list[str]:
        q_tasks = [
            _check_question(q, lang)
            for q in concept.questions
            if q.question_type == "code"
            for lang in q.supported_languages
        ]
        p_tasks = [
            _check_predict(q)
            for q in concept.questions
            if q.question_type == "predict"
        ]
        a_tasks = [_check_arena(ch) for ch in concept.arena_challenges]
        f_tasks = [
            _check_pitfall(concept, pitfall)
            for pitfall in concept.common_pitfalls
            if pitfall.buggy_code
        ]
        bh_tasks = [_check_bug_hunt(bh) for bh in concept.bug_hunt_challenges]
        q_results, p_results, a_results, f_results, bh_results = await asyncio.gather(
            asyncio.gather(*q_tasks),
            asyncio.gather(*p_tasks),
            asyncio.gather(*a_tasks),
            asyncio.gather(*f_tasks),
            asyncio.gather(*bh_tasks),
        )
        c_errors = [err for err in (*q_results, *p_results, *f_results) if err is not None]
        for errs in a_results:
            c_errors.extend(errs)
        for errs in bh_results:
            c_errors.extend(errs)
        status = "OK" if not c_errors else f"{len(c_errors)} FAIL(s)"
        print(f"  [sandbox] {concept.slug}: {status}", flush=True)
        return c_errors

    per_concept = await asyncio.gather(*(_check_concept(c) for c in concepts))
    return [err for errs in per_concept for err in errs]


async def _main_async(
    track_id: str | None,
    run_sandbox: bool,
    concurrency: int = 6,
    concept_slug: str | None = None,
) -> int:
    try:
        packs = (
            [load_track(DEFAULT_TRACKS_DIR / track_id)]
            if track_id
            else load_all_tracks()
        )
    except Exception as exc:
        print(f"ERROR loading curriculum packs: {exc}", file=sys.stderr)
        return 1

    all_errors: list[str] = []
    seen_bh_ids: set[str] = set()
    for pack in packs:
        struct_errs = validate_pack_structure(pack)
        for concept in pack.concepts:
            for bh in concept.bug_hunt_challenges:
                if bh.challenge_id in seen_bh_ids:
                    struct_errs.append(
                        f"Duplicate BugHunt challenge_id across packs: '{bh.challenge_id}'"
                    )
                seen_bh_ids.add(bh.challenge_id)
        all_errors.extend(struct_errs)
        total_q = sum(len(c.questions) for c in pack.concepts)
        total_a = sum(len(c.arena_challenges) for c in pack.concepts)
        total_bh = sum(len(c.bug_hunt_challenges) for c in pack.concepts)
        print(
            f"[pack] {pack.track.track_id} v{pack.track.version}: "
            f"{len(pack.concepts)} concepts, {total_q} questions, {total_a} arena challenges, "
            f"{total_bh} bug-hunt challenges",
            flush=True,
        )
        if run_sandbox and not struct_errs:
            sandbox_errs = await run_sandbox_checks(
                pack, concurrency=concurrency, concept_slug=concept_slug
            )
            all_errors.extend(sandbox_errs)

    if all_errors:
        for err in all_errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1

    print("Curriculum pack validation passed.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate declarative YAML curriculum packs."
    )
    parser.add_argument(
        "--track",
        default=None,
        help="Validate a specific track_id under backend/content/tracks/.",
    )
    parser.add_argument(
        "--concept",
        default=None,
        help="Only run sandbox checks for a single concept slug.",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=6,
        help="Max concurrent sandbox executions when --run-sandbox is set (default: 6).",
    )
    parser.add_argument(
        "--run-sandbox",
        action="store_true",
        help="Execute reference solutions, buggy arena code, and reference patches in sandbox.",
    )
    args = parser.parse_args()
    raise SystemExit(
        asyncio.run(
            _main_async(
                args.track,
                args.run_sandbox,
                concurrency=args.concurrency,
                concept_slug=args.concept,
            )
        )
    )


if __name__ == "__main__":
    main()
