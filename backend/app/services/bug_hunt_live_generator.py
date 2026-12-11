"""Pure live Bug Hunt challenge generation pipeline (LLM + mutation + batched sandbox)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
import inspect
import json
import logging
import random
import re
import time
from typing import Any, Literal
from urllib.parse import urlparse
from uuid import uuid4
from xml.sax.saxutils import escape as xml_escape

import httpx
from openai import AsyncOpenAI
import redis.asyncio as aioredis

from app.core.config import settings
from app.services.bug_mutation import (
    ALL_SUBCONCEPTS,
    STYLE_GUIDANCE,
    STYLES,
    SUBCONCEPT_METADATA,
    TOPIC_SUBCONCEPTS,
    MutationCandidate,
    TopicProblem,
    generate_mutations,
    load_topic_problems,
    strip_code_fences,
)
from app.services.counterexample_finder import ComparisonMode, outputs_match
from app.services.domain_types import BugClass, ErrorTag, Language, TestCaseSpec
from app.services.sandbox_runner import (
    BatchedCandidateInput,
    BatchedCandidateOutcome,
    evaluate_candidates_batched,
)

logger = logging.getLogger(__name__)

MAX_CODE_CHARS = 6000
MAX_PROMPT_CODE_LINES = 150
MAX_PROMPT_STDERR_LINES = 40
MAX_PROMPT_STDERR_CHARS = 2000
SOLUTION_CACHE_TTL_SECONDS = 86400
_BUG_MARKER_RE = re.compile(r"\b(?:TODO|FIXME|BUG)\b", re.IGNORECASE)
_THINK_BLOCK_RE = re.compile(r"<think>.*?(?:</think>|$)", re.DOTALL | re.IGNORECASE)
_ANY_FENCE_RE = re.compile(r"```[a-zA-Z0-9_+-]*\s*\n(.*?)```", re.DOTALL)


@dataclass(frozen=True)
class GeneratedChallenge:
    """Plain dataclass representing a verified live-generated Bug Hunt challenge."""

    challenge_id: str
    concept_slug: str
    problem_id: str
    title: str
    language: Literal["python", "c"]
    task_markdown: str
    ai_code: str
    reference_solution: str
    bug_lines: list[int]
    bug_class: BugClass
    error_tag: ErrorTag
    subconcept: str
    input_spec: dict[str, Any]
    comparison_mode: ComparisonMode
    sample_tests: list[dict[str, Any]]
    known_breaking_inputs: list[str]
    hint_ladder: list[str]
    explanation_markdown: str
    difficulty_beta: float
    skill_tags: list[str]
    solution_style: str
    llm_model: str
    generation_ms: int
    generated: bool = True
    generated_live: bool = True


def _is_placeholder_key(api_key: str | None) -> bool:
    if not api_key:
        return True
    lowered = api_key.strip().lower()
    return (
        not lowered
        or "your_omniroute_api_key" in lowered
        or lowered in ("changeme", "placeholder", "none", "null")
    )


def _solution_cache_key(
    problem_id: str,
    style: str,
    language: str,
    model_name: str,
) -> str:
    return f"bughunt:live:sol:{problem_id}:{style}:{language}:{model_name}"


def _format_xml_numbered_code(code: str) -> str:
    """Truncate (<=150 lines / 6000 chars), number lines, and XML-escape untrusted code."""
    clipped = (code or "")[:MAX_CODE_CHARS]
    lines = clipped.splitlines()[:MAX_PROMPT_CODE_LINES]
    numbered = "\n".join(f"{idx + 1} | {line}" for idx, line in enumerate(lines))
    return xml_escape(numbered)


def _format_xml_stderr(stderr: str) -> str:
    """Truncate (<=40 lines / 2000 chars) and XML-escape untrusted stderr."""
    clipped = (stderr or "")[:MAX_PROMPT_STDERR_CHARS]
    lines = clipped.splitlines()[:MAX_PROMPT_STDERR_LINES]
    return xml_escape("\n".join(lines))


def _sanitize_llm_code(raw_content: str) -> str | None:
    """Strip reasoning tags and markdown fences, enforce 6,000-char cap, and reject bug markers."""
    without_think = _THINK_BLOCK_RE.sub("", raw_content or "").strip()
    fence_match = _ANY_FENCE_RE.search(without_think)
    candidate = fence_match.group(1) if fence_match else without_think
    cleaned = strip_code_fences(candidate)
    if not cleaned.strip():
        return None
    if len(cleaned) > MAX_CODE_CHARS:
        return None
    if _BUG_MARKER_RE.search(cleaned):
        return None
    return cleaned


def _build_llm_http_client(base_url: str, timeout_s: float) -> httpx.AsyncClient:
    """Bypass ambient HTTP(S)_PROXY env vars for local OmniRoute gateways."""
    host = (urlparse(base_url).hostname or "").lower()
    is_local = host in {"localhost", "127.0.0.1", "::1"}
    return httpx.AsyncClient(
        trust_env=not is_local,
        timeout=max(2.0, float(timeout_s)),
    )


_NON_RECURSIVE_STYLE_GUIDANCE: dict[str, str] = {
    "helper_function": "Use a clean standalone helper function called from main().",
    "index_based": "Use explicit index/bound variables (such as i, lo, hi, or l, r) in the helper function.",
    "slicing_or_pointer": (
        "In Python use slicing or clean list indexing; in C use pointer arithmetic "
        "or explicit pointer parameters."
    ),
    "accumulator_param": "Keep state cleanly in explicit local variables or helper parameters.",
}

_AVOID_STYLE_BY_PROBLEM: dict[str, set[str]] = {
    "gcd": {"index_based"},
    "sum_of_digits": {"accumulator_param"},
    "factorial": {"index_based"},
}


def _build_initial_prompt(
    problem: TopicProblem,
    language: Literal["python", "c"],
    style: str,
) -> str:
    lang_label = "Python 3" if language == "python" else "C (C17, gcc with ASan/UBSan)"
    is_recursion = problem.topic == "recursion-base-cases"
    style_hint = (
        STYLE_GUIDANCE[style]
        if is_recursion
        else _NON_RECURSIVE_STYLE_GUIDANCE[style]
    )
    algo_line = (
        "- Must use recursion (not an iterative loop for the core logic).\n"
        if is_recursion
        else "- Solve cleanly inside a well-structured helper function called from main().\n"
    )
    prog_adj = "recursive " if is_recursion else ""
    return (
        f"Write a standalone, complete, correct {prog_adj}{lang_label} program for the problem below.\n"
        f"Coding style requirement ({style}): {style_hint}\n"
        f"Problem: {problem.title}\n"
        f"{problem.statement.strip()}\n"
        f"Input format:\n{problem.stdin_format.strip()}\n"
        f"Output format:\n{problem.stdout_format.strip()}\n"
        "Constraints:\n"
        f"{algo_line}"
        "- Must read from stdin and print exact output to stdout.\n"
        "- Must not contain TODO, FIXME, or BUG comments.\n"
        "- Keep total size well under 6,000 characters.\n"
        "- Return code only. No markdown fences or explanations."
    )


def _build_retry_prompt(
    problem: TopicProblem,
    language: Literal["python", "c"],
    style: str,
    previous_code: str,
    failure_summary: str,
) -> str:
    base = _build_initial_prompt(problem, language, style)
    safe_code = _format_xml_numbered_code(previous_code)
    safe_summary = _format_xml_stderr(failure_summary)
    return (
        f"{base}\n\n"
        "Your previous attempt failed verification. Fix the defect and return ONLY the corrected source code.\n"
        f"<previous_attempt>\n{safe_code}\n</previous_attempt>\n"
        f"<failure_summary>\n{safe_summary}\n</failure_summary>"
    )


def _summarize_verification_failure(
    outcome: BatchedCandidateOutcome,
    visible_tests: list[TestCaseSpec],
    hidden_tests: list[TestCaseSpec],
) -> str:
    if not outcome.compiled:
        return f"Compilation/syntax error:\n{outcome.compile_stderr}"

    lines: list[str] = []
    for idx, case_res in enumerate(outcome.visible_outcomes):
        if not case_res.passed:
            tc = visible_tests[idx] if idx < len(visible_tests) else None
            lines.append(
                f"Visible test #{idx + 1} failed ({case_res.kind}): "
                f"expected={tc.expected_stdout.strip() if tc else '?'} "
                f"actual={case_res.stdout.strip()[:120]}"
            )
            if case_res.stderr:
                lines.append(case_res.stderr)
            break

    for idx, case_res in enumerate(outcome.hidden_outcomes):
        if not case_res.passed:
            edge = (
                f" ({hidden_tests[idx].is_hidden and 'edge/hidden case'})"
                if idx < len(hidden_tests)
                else ""
            )
            lines.append(f"Hidden test #{idx + 1}{edge} failed ({case_res.kind}).")
            if case_res.stderr:
                lines.append(case_res.stderr)
            break

    return "\n".join(lines) or "One or more verification tests failed."


def _pick_problem_style_language(
    problems: tuple[TopicProblem, ...],
    seen_problem_ids: Sequence[str],
    rng: random.Random,
) -> tuple[TopicProblem, str, Literal["python", "c"]]:
    last_pid = seen_problem_ids[-1] if seen_problem_ids else None
    pool = [p for p in problems if p.problem_id != last_pid] if len(problems) > 1 else list(problems)
    seen_set = set(seen_problem_ids)
    unseen = [p for p in pool if p.problem_id not in seen_set]
    candidates = unseen if unseen else pool
    problem = rng.choice(candidates)
    avoid = _AVOID_STYLE_BY_PROBLEM.get(problem.problem_id, set())
    allowed_styles = [s for s in STYLES if s not in avoid] or list(STYLES)
    style = rng.choice(allowed_styles)
    language: Literal["python", "c"] = rng.choice(("python", "c"))
    return problem, style, language


async def _call_llm_completion(
    client: Any,
    *,
    model_name: str,
    prompt: str,
    timeout_s: float,
) -> str | None:
    resp = await asyncio.wait_for(
        client.chat.completions.create(
            model=model_name,
            messages=[
                {
                    "role": "system",
                    "content": "You output only clean, compilable, bug-free source code without markdown.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.35,
            max_tokens=2000,
        ),
        timeout=max(0.5, timeout_s),
    )
    content = ""
    if resp and getattr(resp, "choices", None):
        content = getattr(resp.choices[0].message, "content", None) or ""
    return _sanitize_llm_code(content)


async def _read_cached_solution(
    redis_client: aioredis.Redis | None,
    key: str,
) -> str | None:
    if redis_client is None:
        return None
    try:
        raw = await redis_client.get(key)
        if not raw:
            return None
        parsed = json.loads(raw)
        code = parsed.get("code") if isinstance(parsed, dict) else None
        if isinstance(code, str) and 0 < len(code) <= MAX_CODE_CHARS and not _BUG_MARKER_RE.search(code):
            return code
    except Exception:
        return None
    return None


async def _write_cached_solution(
    redis_client: aioredis.Redis | None,
    key: str,
    code: str,
    model_name: str,
) -> None:
    if redis_client is None:
        return
    try:
        payload = json.dumps({"code": code, "model": model_name})
        await redis_client.set(key, payload, ex=SOLUTION_CACHE_TTL_SECONDS)
    except Exception:
        return


async def _delete_cached_solution(
    redis_client: aioredis.Redis | None,
    key: str,
) -> None:
    if redis_client is None:
        return
    try:
        await redis_client.delete(key)
    except Exception:
        return


def _build_generated_challenge(
    *,
    problem: TopicProblem,
    language: Literal["python", "c"],
    style: str,
    model_name: str,
    reference_code: str,
    candidate: MutationCandidate,
    breaking_inputs: list[str],
    primary_error_tag: ErrorTag,
    generation_ms: int,
) -> GeneratedChallenge:
    prob_slug = problem.problem_id.replace("_", "-")[:18]
    sub_slug = candidate.subconcept.replace("_", "-")[:18]
    lang_slug = "py" if language == "python" else language
    challenge_id = f"live-rec-{prob_slug}-{lang_slug}-{sub_slug}-{uuid4().hex[:8]}"

    task_markdown = (
        f"{problem.statement.strip()}\n\n"
        f"## Input Format\n{problem.stdin_format.strip()}\n\n"
        f"## Output Format\n{problem.stdout_format.strip()}"
    )
    sample_tests = [
        {
            "stdin": tc.stdin,
            "expected_stdout": tc.expected_stdout,
            "is_hidden": False,
        }
        for tc in problem.visible_tests
    ]
    first_line = candidate.bug_lines[0]
    fn_kind = "recursive function" if problem.topic == "recursion-base-cases" else "helper function"
    hint_ladder = [
        "All visible sample cases pass, so test smaller, empty, zero, or boundary inputs.",
        f"Focus on the '{candidate.subconcept_label}' logic inside the {fn_kind} ({style} style).",
        f"Inspect line {first_line}: {candidate.description}.",
    ]
    explanation_markdown = (
        f"**Sub-concept:** `{candidate.subconcept}` ({candidate.subconcept_label})\n\n"
        f"On line {first_line}, {candidate.description.lower()}. "
        f"While the visible sample inputs pass, boundary/edge inputs such as "
        f"`{breaking_inputs[0].strip()}` expose the defect.\n\n"
        f"Restoring the line(s) from the reference solution fixes all hidden edge cases."
    )
    skill_tags = list(
        dict.fromkeys(
            [
                "code-review",
                *problem.skill_tags,
                f"subconcept:{candidate.subconcept}",
            ]
        )
    )
    input_spec = {
        "input_kind": problem.input_spec.input_kind,
        "max_stdin_chars": problem.input_spec.max_stdin_chars,
        "constraints": dict(problem.input_spec.constraints),
    }

    return GeneratedChallenge(
        challenge_id=challenge_id,
        concept_slug=problem.topic,
        problem_id=problem.problem_id,
        title=problem.title,
        language=language,
        task_markdown=task_markdown,
        ai_code=candidate.ai_code,
        reference_solution=reference_code,
        bug_lines=list(candidate.bug_lines),
        bug_class=candidate.bug_class,  # type: ignore[arg-type]
        error_tag=primary_error_tag,
        subconcept=candidate.subconcept,
        input_spec=input_spec,
        comparison_mode=problem.comparison_mode,
        sample_tests=sample_tests,
        known_breaking_inputs=breaking_inputs,
        hint_ladder=hint_ladder,
        explanation_markdown=explanation_markdown,
        difficulty_beta=float(problem.difficulty_beta),
        skill_tags=skill_tags,
        solution_style=style,
        llm_model=model_name,
        generation_ms=generation_ms,
        generated=True,
        generated_live=True,
    )


async def generate_live_challenge(
    concept_slug: str,
    recent_subconcepts: Sequence[str],
    seen_problem_ids: Sequence[str],
    *,
    deadline_s: float = 20.0,
    redis_client: aioredis.Redis | None = None,
    on_stage: Callable[[str, dict[str, Any]], Awaitable[None] | None] | None = None,
    llm_client: Any | None = None,
    sandbox_evaluator: Callable[..., Awaitable[list[BatchedCandidateOutcome]]] | None = None,
    rng_seed: int | None = None,
) -> GeneratedChallenge | None:
    """Generate, mutate, and sandbox-verify one live Bug Hunt challenge within `deadline_s`."""
    start_ts = time.monotonic()
    effective_deadline = max(0.05, float(deadline_s))
    deadline_ts = start_ts + effective_deadline

    async def _emit(stage: str, **extra: Any) -> None:
        if on_stage is None:
            return
        payload = {
            "stage": stage,
            "elapsed_ms": max(0, int((time.monotonic() - start_ts) * 1000)),
            **extra,
        }
        try:
            maybe = on_stage(stage, payload)
            if inspect.isawaitable(maybe):
                await maybe
        except Exception:
            pass

    def _remaining_s() -> float:
        return max(0.0, deadline_ts - time.monotonic())

    created_client: AsyncOpenAI | None = None
    created_http_client: httpx.AsyncClient | None = None

    async def _pipeline() -> GeneratedChallenge | None:
        nonlocal created_client, created_http_client
        problems = load_topic_problems(concept_slug)
        if not problems:
            await _emit("fallback", reason="no_topic_problems")
            return None

        rng = random.Random(rng_seed) if rng_seed is not None else random.Random()
        problem, style, language = _pick_problem_style_language(
            problems, seen_problem_ids, rng
        )
        model_name = (
            settings.BUG_HUNT_LIVE_MODEL
            or settings.OMNIROUTE_MODEL
            or "qwen/qwen-2.5-coder-32b-instruct"
        ).strip()

        visible_cases = [
            TestCaseSpec(
                stdin=tc.stdin,
                expected_stdout=tc.expected_stdout,
                is_hidden=False,
            )
            for tc in problem.visible_tests
        ]
        hidden_cases = [
            TestCaseSpec(
                stdin=tc.stdin,
                expected_stdout=tc.expected_stdout,
                is_hidden=True,
            )
            for tc in problem.hidden_tests
        ]
        eval_fn = sandbox_evaluator or evaluate_candidates_batched

        def _match_fn(actual: str, expected: str) -> bool:
            return outputs_match(actual, expected, problem.comparison_mode)

        # Stage 1: writing_code (cache check -> LLM -> verify -> 1 retry)
        await _emit(
            "writing_code",
            problem_id=problem.problem_id,
            language=language,
            style=style,
        )

        cache_key = _solution_cache_key(problem.problem_id, style, language, model_name)
        ref_code = await _read_cached_solution(redis_client, cache_key)
        cache_hit = ref_code is not None

        async def _verify_reference(code: str) -> BatchedCandidateOutcome | None:
            rem = _remaining_s()
            if rem <= 0.05:
                return None
            if language == "python":
                try:
                    compile(code, "<reference>", "exec")
                except SyntaxError as exc:
                    return BatchedCandidateOutcome(
                        candidate_id="ref",
                        compiled=False,
                        compile_stderr=f"SyntaxError: {exc}",
                    )
            outcomes = await eval_fn(
                language,
                [BatchedCandidateInput(candidate_id="ref", source_code=code)],
                visible_cases,
                hidden_cases,
                stop_on_visible_fail=False,
                run_hidden_on_visible_fail=True,
                per_case_timeout_s=min(1.5, max(0.5, rem / 3)),
                wall_timeout_s=min(12.0, rem),
                outputs_match_fn=_match_fn,
            )
            return outcomes[0] if outcomes else None

        if cache_hit and ref_code is not None:
            verdict = await _verify_reference(ref_code)
            all_hidden_ok = (
                verdict is not None
                and verdict.compiled
                and verdict.visible_passed
                and len(verdict.hidden_outcomes) == len(hidden_cases)
                and all(o.passed for o in verdict.hidden_outcomes)
            )
            if not all_hidden_ok:
                await _delete_cached_solution(redis_client, cache_key)
                ref_code = None
                cache_hit = False

        if ref_code is None:
            client = llm_client
            if client is None:
                api_key = (settings.OMNIROUTE_API_KEY or "").strip()
                base_url = (settings.OMNIROUTE_BASE_URL or "").strip()
                if not base_url or _is_placeholder_key(api_key):
                    await _emit("fallback", reason="llm_unconfigured")
                    return None
                req_timeout = max(2.0, _remaining_s())
                created_http_client = _build_llm_http_client(base_url, req_timeout)
                created_client = AsyncOpenAI(
                    base_url=base_url,
                    api_key=api_key,
                    timeout=req_timeout,
                    http_client=created_http_client,
                )
                client = created_client

            prompt = _build_initial_prompt(problem, language, style)
            llm_budget = max(1.0, _remaining_s() - 1.5) if _remaining_s() > 3.0 else _remaining_s()
            candidate_code = await _call_llm_completion(
                client,
                model_name=model_name,
                prompt=prompt,
                timeout_s=llm_budget,
            )

            verified = False
            failure_summary = "LLM returned empty or oversized code."
            if candidate_code is not None:
                verdict = await _verify_reference(candidate_code)
                if (
                    verdict is not None
                    and verdict.compiled
                    and verdict.visible_passed
                    and len(verdict.hidden_outcomes) == len(hidden_cases)
                    and all(o.passed for o in verdict.hidden_outcomes)
                ):
                    ref_code = candidate_code
                    verified = True
                elif verdict is not None:
                    failure_summary = _summarize_verification_failure(
                        verdict, visible_cases, hidden_cases
                    )

            # Retry once with failing test summary
            if not verified and _remaining_s() > 0.2:
                retry_prompt = _build_retry_prompt(
                    problem,
                    language,
                    style,
                    candidate_code or "",
                    failure_summary,
                )
                retry_code = await _call_llm_completion(
                    client,
                    model_name=model_name,
                    prompt=retry_prompt,
                    timeout_s=min(10.0, _remaining_s()),
                )
                if retry_code is not None:
                    retry_verdict = await _verify_reference(retry_code)
                    if (
                        retry_verdict is not None
                        and retry_verdict.compiled
                        and retry_verdict.visible_passed
                        and len(retry_verdict.hidden_outcomes) == len(hidden_cases)
                        and all(o.passed for o in retry_verdict.hidden_outcomes)
                    ):
                        ref_code = retry_code
                        verified = True

            if not verified or ref_code is None:
                await _emit("fallback", reason="solution_verification_failed")
                return None

            await _write_cached_solution(redis_client, cache_key, ref_code, model_name)

        # Stage 2: planting_bug — pick sub-concepts not in last 3
        await _emit("planting_bug")
        topic_key = "recursion" if concept_slug == "recursion-base-cases" else concept_slug
        topic_subconcepts = tuple(TOPIC_SUBCONCEPTS.get(topic_key) or ALL_SUBCONCEPTS)
        blocked = set(list(recent_subconcepts)[-3:])
        available_subconcepts = [s for s in topic_subconcepts if s not in blocked]
        if not available_subconcepts:
            available_subconcepts = list(topic_subconcepts)
        # Keep destructive operators that almost always break visible tests last
        low_subtlety = {"missing_base_case", "missing_return"}
        primary_subs = [s for s in available_subconcepts if s not in low_subtlety]
        secondary_subs = [s for s in available_subconcepts if s in low_subtlety]
        rng.shuffle(primary_subs)
        rng.shuffle(secondary_subs)
        available_subconcepts = [*primary_subs, *secondary_subs]

        accepted_cand: MutationCandidate | None = None
        accepted_breaking: list[str] = []
        accepted_err_tag: ErrorTag = "logic_mismatch"
        tried_subconcepts = 0

        for sub in available_subconcepts:
            if tried_subconcepts >= 3 or _remaining_s() <= 0.1:
                break

            raw_sites = generate_mutations(ref_code, language, subconcepts=(sub,))
            valid_sites: list[MutationCandidate] = []
            for site in raw_sites:
                if len(site.ai_code) > MAX_CODE_CHARS or _BUG_MARKER_RE.search(site.ai_code):
                    continue
                if language == "python":
                    try:
                        compile(site.ai_code, "<mutant>", "exec")
                    except SyntaxError:
                        continue
                valid_sites.append(site)

            if not valid_sites:
                continue

            tried_subconcepts += 1
            rng.shuffle(valid_sites)
            batch = valid_sites[:8]

            await _emit("verifying", subconcept=sub, candidates=len(batch))
            rem = _remaining_s()
            if rem <= 0.05:
                break

            batch_inputs = [
                BatchedCandidateInput(candidate_id=f"m{i}", source_code=c.ai_code)
                for i, c in enumerate(batch)
            ]
            outcomes = await eval_fn(
                language,
                batch_inputs,
                visible_cases,
                hidden_cases,
                stop_on_visible_fail=True,
                run_hidden_on_visible_fail=False,
                per_case_timeout_s=min(1.5, max(0.5, rem / 4)),
                wall_timeout_s=min(14.0, rem),
                outputs_match_fn=_match_fn,
            )

            for cand, out in zip(batch, outcomes):
                if not out.compiled or not out.visible_passed:
                    continue
                failing_hidden: list[tuple[str, ErrorTag]] = []
                for h_idx, h_res in enumerate(out.hidden_outcomes):
                    if not h_res.passed and h_idx < len(hidden_cases):
                        tag: ErrorTag = h_res.error_tag or SUBCONCEPT_METADATA[sub][
                            "default_error_tag"
                        ]  # type: ignore[assignment]
                        failing_hidden.append((hidden_cases[h_idx].stdin, tag))
                if failing_hidden:
                    failing_hidden.sort(key=lambda pair: (len(pair[0]), pair[0]))
                    accepted_cand = cand
                    accepted_breaking = [p[0] for p in failing_hidden]
                    accepted_err_tag = failing_hidden[0][1]
                    break

            if accepted_cand is not None:
                break

        if accepted_cand is None or time.monotonic() > deadline_ts:
            await _emit("fallback", reason="no_subtle_mutant_or_deadline")
            return None

        elapsed_ms = max(1, int((time.monotonic() - start_ts) * 1000))
        challenge = _build_generated_challenge(
            problem=problem,
            language=language,
            style=style,
            model_name=model_name,
            reference_code=ref_code,
            candidate=accepted_cand,
            breaking_inputs=accepted_breaking,
            primary_error_tag=accepted_err_tag,
            generation_ms=elapsed_ms,
        )
        await _emit("ready", challenge_id=challenge.challenge_id)
        return challenge

    try:
        return await asyncio.wait_for(_pipeline(), timeout=effective_deadline)
    except asyncio.TimeoutError:
        await _emit("fallback", reason="deadline_exceeded")
        return None
    except Exception as exc:
        logger.warning(
            "Live Bug Hunt generation failed for %s: %s",
            concept_slug,
            type(exc).__name__,
        )
        await _emit("fallback", reason=type(exc).__name__)
        return None
    finally:
        if created_client is not None:
            try:
                await created_client.close()
            except Exception:
                pass
        if created_http_client is not None:
            try:
                await created_http_client.aclose()
            except Exception:
                pass
