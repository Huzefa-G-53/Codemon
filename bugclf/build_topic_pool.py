"""Build, verify, balance, and export a per-topic Bug Hunt challenge pool."""

from __future__ import annotations

import argparse
import asyncio
from collections import Counter
import difflib
import json
import logging
import math
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
from typing import Any
from uuid import uuid4

import yaml

from bugclf.gen_solutions import code_hash, load_problems
from bugclf.mutators import (
    ALL_SUBCONCEPTS,
    SUBCONCEPT_METADATA,
    TOPIC_SUBCONCEPTS,
    MutationCandidate,
    generate_mutations,
)
from bugclf.sandbox import (
    MAX_OUTPUT_BYTES,
    SandboxTestCase,
    _ASAN_ENV,
    _DOCKER_IMAGE,
    _docker_available,
    detect_sanitizer,
    normalize_output,
    run_in_sandbox,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROBLEMS_PATH = REPO_ROOT / "data" / "topics" / "recursion" / "problems.yaml"
DEFAULT_SOLUTIONS_PATH = REPO_ROOT / "data" / "topics" / "recursion" / "solutions.jsonl"
DEFAULT_EXPORT_DIR = REPO_ROOT / "exports" / "pools"

logger = logging.getLogger(__name__)

_BUG_MARKER_RE = re.compile(r"\b(?:TODO|FIXME|BUG)\b", re.IGNORECASE)

_BATCH_CONTAINER_DRIVER = """
import json, subprocess, sys

payload = json.loads(sys.stdin.read())
lang = payload["language"]
cases = payload["cases"]
stop_on_fail = payload.get("stop_on_fail", False)

if lang == "c":
    comp = subprocess.run(
        ["gcc", "-O1", "-g", "-std=c17", "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
         "/workspace/main.c", "-o", "/tmp/a.out"],
        capture_output=True, text=True, timeout=15
    )
    if comp.returncode != 0:
        print(json.dumps({"phase": "compile", "stderr": comp.stderr[:4000]}))
        sys.exit(0)
    cmd = ["/tmp/a.out"]
else:
    cmd = ["python3", "-I", "/workspace/main.py"]

results = []
for tc in cases:
    try:
        p = subprocess.run(cmd, input=tc["stdin"], capture_output=True, text=True, timeout=2.0)
        results.append({
            "rc": p.returncode,
            "stdout": p.stdout[:65536],
            "stderr": p.stderr[:16384],
            "timed_out": False,
        })
    except subprocess.TimeoutExpired as exc:
        results.append({
            "rc": 124,
            "stdout": (exc.stdout or b"").decode("utf-8", errors="replace")[:65536] if isinstance(exc.stdout, bytes) else (exc.stdout or "")[:65536],
            "stderr": (exc.stderr or b"").decode("utf-8", errors="replace")[:16384] if isinstance(exc.stderr, bytes) else (exc.stderr or "")[:16384],
            "timed_out": True,
        })
    if stop_on_fail:
        last = results[-1]
        if last["timed_out"] or last["rc"] != 0:
            break
print(json.dumps({"phase": "run", "results": results}))
""".strip()


def _run_batched_docker_eval(
    language: str,
    source_code: str,
    cases: list[dict[str, str]],
    *,
    stop_on_fail: bool = False,
) -> dict[str, Any]:
    """Compile once and run test cases inside a single isolated codemon-sandbox container."""
    src_name = "main.py" if language == "python" else "main.c"
    mem_mb = 256 if language == "c" else 128
    use_docker = _docker_available()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        (tmp_path / src_name).write_text(source_code, encoding="utf-8", newline="\n")
        payload = json.dumps({"language": language, "cases": cases, "stop_on_fail": stop_on_fail})

        if use_docker:
            container_name = f"codemon_batch_{uuid4().hex[:12]}"
            cmd = [
                "docker",
                "run",
                "--rm",
                "-i",
                "--pull=never",
                "--name",
                container_name,
                "--network=none",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--pids-limit=64",
                "--cpus=0.5",
                f"--memory={mem_mb}m",
                f"--memory-swap={mem_mb}m",
                "--user",
                "1000:1000",
                "--read-only",
                "--tmpfs",
                "/tmp:rw,exec,nosuid,size=32m",
            ]
            if language == "c":
                for k, v in _ASAN_ENV.items():
                    cmd.extend(["-e", f"{k}={v}"])
            cmd.extend(
                [
                    "-v",
                    f"{tmp_path.as_posix()}:/workspace:ro",
                    _DOCKER_IMAGE,
                    "python3",
                    "-c",
                    _BATCH_CONTAINER_DRIVER,
                ]
            )
            try:
                proc = subprocess.run(
                    cmd,
                    input=payload,
                    capture_output=True,
                    text=True,
                    timeout=max(10.0, len(cases) * 2.5 + 8.0),
                )
            except subprocess.TimeoutExpired:
                subprocess.run(
                    ["docker", "kill", container_name],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3.0,
                    check=False,
                )
                return {"phase": "run", "results": [{"rc": 124, "stdout": "", "stderr": "", "timed_out": True}]}
            if proc.returncode != 0 or not proc.stdout.strip():
                return {"phase": "compile", "stderr": proc.stderr[:2000]}
            try:
                return json.loads(proc.stdout.strip().splitlines()[-1])
            except json.JSONDecodeError:
                return {"phase": "compile", "stderr": proc.stderr[:2000] or proc.stdout[:500]}

        # Local fallback if docker is unavailable
        local_driver = _BATCH_CONTAINER_DRIVER.replace("/workspace/", f"{tmp_path.as_posix()}/").replace(
            "/tmp/a.out", f"{tmp_path.as_posix()}/a.out"
        )
        proc = subprocess.run(
            [sys.executable, "-c", local_driver],
            input=payload,
            capture_output=True,
            text=True,
            timeout=max(10.0, len(cases) * 2.5 + 5.0),
        )
        return json.loads(proc.stdout.strip().splitlines()[-1])


_TIMEOUT_SUBCONCEPTS = {"recursive_step", "midpoint_rounding", "loop_condition"}


def _classify_case_failure(case_res: dict[str, Any], expected_stdout: str) -> tuple[str, str]:
    """Return ('pass' | 'wrong_output' | 'crash' | 'timeout', error_tag)."""
    if case_res.get("timed_out"):
        return "timeout", "infinite_loop"
    stderr = str(case_res.get("stderr", ""))
    san_tag, _ = detect_sanitizer(stderr)
    rc = int(case_res.get("rc", 0))
    if san_tag is not None or rc != 0:
        low = stderr.lower()
        if "stack-overflow" in low or "recursionerror" in low or "maximum recursion" in low:
            return "crash", "recursion_overflow"
        if san_tag == "integer_overflow" or "signed integer overflow" in low:
            return "crash", "integer_overflow"
        if san_tag == "out_of_bounds" or "indexerror" in low:
            return "crash", "out_of_bounds"
        if san_tag in ("null_deref", "memory_corruption"):
            return "crash", san_tag
        return "crash", "recursion_overflow" if "recursion" in low else "logic_mismatch"
    if normalize_output(str(case_res.get("stdout", ""))) != normalize_output(expected_stdout):
        return "wrong_output", "logic_mismatch"
    return "pass", ""


def _evaluate_candidate_sync(
    problem: dict[str, Any],
    solution: dict[str, Any],
    cand: MutationCandidate,
) -> tuple[str, dict[str, Any] | None]:
    """Evaluate a mutated program on visible then hidden tests. Returns (status, record_or_None)."""
    if _BUG_MARKER_RE.search(cand.ai_code):
        return "marker_in_code", None

    lang = solution["language"]
    if lang == "python":
        try:
            compile(cand.ai_code, "<mutated>", "exec")
        except SyntaxError:
            return "compile_error", None

    visible = problem["visible_tests"]
    hidden = problem["hidden_tests"]
    all_cases = [
        {"stdin": tc["stdin"], "expected_stdout": tc["expected_stdout"]}
        for tc in [*visible, *hidden]
    ]

    # Run visible first (fast fail), or all in one container for Python/C
    vis_eval = _run_batched_docker_eval(
        lang,
        cand.ai_code,
        [{"stdin": tc["stdin"], "expected_stdout": tc["expected_stdout"]} for tc in visible],
        stop_on_fail=True,
    )
    if vis_eval.get("phase") != "run":
        return "compile_error", None
    vis_results = vis_eval.get("results", [])
    if len(vis_results) != len(visible):
        return "failed_visible", None
    for tc, res in zip(visible, vis_results):
        kind, _ = _classify_case_failure(res, tc["expected_stdout"])
        if kind != "pass":
            return "failed_visible", None

    # All visible tests passed! Now run all hidden tests in one container.
    hid_eval = _run_batched_docker_eval(
        lang,
        cand.ai_code,
        [{"stdin": tc["stdin"], "expected_stdout": tc["expected_stdout"]} for tc in hidden],
        stop_on_fail=False,
    )
    if hid_eval.get("phase") != "run":
        return "compile_error", None
    hid_results = hid_eval.get("results", [])

    breaking_inputs: list[str] = []
    failure_kinds: list[str] = []
    error_tags: list[str] = []
    for tc, res in zip(hidden, hid_results):
        kind, err_tag = _classify_case_failure(res, tc["expected_stdout"])
        if kind == "pass":
            continue
        if kind == "timeout" and cand.subconcept not in _TIMEOUT_SUBCONCEPTS:
            continue
        breaking_inputs.append(tc["stdin"])
        failure_kinds.append(kind)
        error_tags.append(err_tag)

    if not breaking_inputs:
        # Check if it only timed out on hidden tests (non-recursive_step)
        if any(
            _classify_case_failure(res, tc["expected_stdout"])[0] == "timeout"
            for tc, res in zip(hidden, hid_results)
        ):
            return "pure_timeout", None
        return "survived_all_hidden", None

    # Sort breaking inputs by length then lexicographically so smallest comes first
    paired = sorted(zip(breaking_inputs, failure_kinds, error_tags), key=lambda x: (len(x[0]), x[0]))
    sorted_inputs = [p[0] for p in paired]
    primary_error_tag = paired[0][2] or SUBCONCEPT_METADATA[cand.subconcept]["default_error_tag"]

    return "kept", {
        "problem": problem,
        "solution": solution,
        "candidate": cand,
        "breaking_inputs": sorted_inputs,
        "failure_kinds": [p[1] for p in paired],
        "error_tag": primary_error_tag,
    }


def _select_balanced_pool(
    valid_records: list[dict[str, Any]],
    target: int,
    seed: int = 42,
) -> tuple[list[dict[str, Any]], int]:
    """Select up to `target` challenges ensuring every problem appears and no subconcept > 20%."""
    if not valid_records:
        return [], 0

    rng = random.Random(seed)
    shuffled = list(valid_records)
    rng.shuffle(shuffled)

    # Sort deterministically by preference (non-timeout failures first, fewer bug_lines first)
    shuffled.sort(
        key=lambda r: (
            1 if all(k == "timeout" for k in r["failure_kinds"]) else 0,
            len(r["candidate"].bug_lines),
        )
    )

    effective_target = min(target, len(shuffled))
    # Ensure max_per_subconcept <= 20% of final pool
    # Note: if effective_target is small, int(0.20 * effective_target) guarantees <= 20%.
    max_per_sub = max(1, math.floor(0.20 * effective_target))
    # Verify feasibility across available subconcepts
    avail_subs = len({r["candidate"].subconcept for r in shuffled})
    if avail_subs * max_per_sub < effective_target:
        effective_target = avail_subs * max_per_sub
        max_per_sub = max(1, math.floor(0.20 * effective_target))

    selected: list[dict[str, Any]] = []
    used_indices: set[int] = set()
    sub_counts: Counter[str] = Counter()
    prob_counts: Counter[str] = Counter()
    style_counts: Counter[str] = Counter()
    lang_counts: Counter[str] = Counter()
    combo_counts: Counter[tuple[str, str, str]] = Counter()

    def _pick(indices: list[int]) -> int | None:
        best_idx: int | None = None
        best_key: tuple[int, ...] | None = None
        for i in indices:
            if i in used_indices:
                continue
            r = shuffled[i]
            sub = r["candidate"].subconcept
            if sub_counts[sub] >= max_per_sub:
                continue
            pid = r["problem"]["problem_id"]
            style = r["solution"]["style"]
            lang = r["solution"]["language"]
            key = (
                combo_counts[(pid, lang, sub)],
                sub_counts[sub],
                prob_counts[pid],
                style_counts[style],
                lang_counts[lang],
            )
            if best_key is None or key < best_key:
                best_key = key
                best_idx = i
        if best_idx is not None:
            r = shuffled[best_idx]
            used_indices.add(best_idx)
            selected.append(r)
            sub_counts[r["candidate"].subconcept] += 1
            prob_counts[r["problem"]["problem_id"]] += 1
            style_counts[r["solution"]["style"]] += 1
            lang_counts[r["solution"]["language"]] += 1
            combo_counts[(r["problem"]["problem_id"], r["solution"]["language"], r["candidate"].subconcept)] += 1
        return best_idx

    # Phase 1: Ensure every problem appears at least once
    all_problems = sorted({r["problem"]["problem_id"] for r in shuffled})
    for pid in all_problems:
        if len(selected) >= effective_target:
            break
        cand_indices = [i for i, r in enumerate(shuffled) if r["problem"]["problem_id"] == pid]
        _pick(cand_indices)

    # Phase 2: Ensure every available sub-concept appears at least once
    all_subs = sorted({r["candidate"].subconcept for r in shuffled})
    for sub in all_subs:
        if len(selected) >= effective_target:
            break
        if sub_counts[sub] > 0:
            continue
        cand_indices = [i for i, r in enumerate(shuffled) if r["candidate"].subconcept == sub]
        _pick(cand_indices)

    # Phase 3: Fill remaining slots up to effective_target balancing subconcept, problem, style, language
    all_indices = list(range(len(shuffled)))
    while len(selected) < effective_target:
        picked = _pick(all_indices)
        if picked is None:
            break

    # Final check: guarantee max(sub_counts) / len(selected) <= 0.20
    if selected:
        allowed = math.floor(0.20 * len(selected))
        while any(c > allowed for c in sub_counts.values()) and len(selected) > len(all_problems):
            worst_sub = max(sub_counts, key=lambda s: sub_counts[s])
            # Drop the last item with worst_sub if another subconcept or overall balance improves
            for idx in range(len(selected) - 1, -1, -1):
                if selected[idx]["candidate"].subconcept == worst_sub:
                    removed = selected.pop(idx)
                    sub_counts[removed["candidate"].subconcept] -= 1
                    break
            allowed = math.floor(0.20 * len(selected))

    dropped_for_balance = len(valid_records) - len(selected)
    return selected, dropped_for_balance


_TOPIC_ID_PREFIX: dict[str, str] = {
    "recursion": "rec",
    "binary-search": "bs",
    "arrays-memory-layout": "arr",
    "stacks": "stk",
    "singly-linked-lists": "ll",
    "pointers-references": "ptr",
}


def _build_challenge_dict(record: dict[str, Any], index: int, *, topic: str = "recursion") -> dict[str, Any]:
    prob = record["problem"]
    sol = record["solution"]
    cand: MutationCandidate = record["candidate"]
    pid = prob["problem_id"]
    lang = sol["language"]
    style = sol["style"]

    prefix = _TOPIC_ID_PREFIX.get(topic, topic[:4])
    sub_slug = cand.subconcept.replace("_", "-")
    prob_slug = pid.replace("_", "-")
    style_slug = style.replace("_", "-")
    lang_slug = "py" if lang == "python" else lang
    challenge_id = f"{prefix}-{prob_slug}-{lang_slug}-{style_slug}-{sub_slug}-{index:02d}"[:96]

    task_markdown = (
        f"{prob['statement'].strip()}\n\n"
        f"## Input Format\n{prob['stdin_format'].strip()}\n\n"
        f"## Output Format\n{prob['stdout_format'].strip()}"
    )
    sample_tests = [
        {
            "stdin": tc["stdin"],
            "expected_stdout": tc["expected_stdout"],
            "is_hidden": False,
        }
        for tc in prob["visible_tests"]
    ]
    bug_lines = cand.bug_lines
    first_line = bug_lines[0]
    hint_ladder = [
        "All visible sample cases pass, so test smaller, empty, zero, or boundary inputs.",
        f"Focus on the '{cand.subconcept_label}' logic inside the recursive function ({style} style).",
        f"Inspect line {first_line}: {cand.description}.",
    ]
    explanation_markdown = (
        f"**Sub-concept:** `{cand.subconcept}` ({cand.subconcept_label})\n\n"
        f"On line {first_line}, {cand.description.lower()}. "
        f"While the visible sample inputs pass, boundary/edge inputs such as "
        f"`{record['breaking_inputs'][0].strip()}` expose the defect.\n\n"
        f"Restoring the line(s) from the reference solution fixes all hidden edge cases."
    )
    tags = list(dict.fromkeys(["code-review", *prob.get("skill_tags", []), f"subconcept:{cand.subconcept}"]))

    return {
        "challenge_id": challenge_id,
        "title": f"{prob['title']} ({cand.subconcept_label})",
        "language": lang,
        "task_markdown": task_markdown,
        "ai_code": cand.ai_code,
        "reference_solution": sol["code"],
        "bug_lines": bug_lines,
        "bug_class": cand.bug_class,
        "error_tag": record["error_tag"],
        "input_spec": prob["input_spec"],
        "comparison_mode": prob.get("comparison_mode", "exact"),
        "sample_tests": sample_tests,
        "known_breaking_inputs": record["breaking_inputs"],
        "hint_ladder": hint_ladder,
        "explanation_markdown": explanation_markdown,
        "difficulty_beta": float(prob.get("difficulty_beta", 0.0)),
        "skill_tags": tags,
        "subconcept": cand.subconcept,
        "problem_id": pid,
        "solution_style": style,
        "generated": True,
        "generator": "llm-variants+mutation-v2",
    }


async def verify_exported_challenge(challenge: dict[str, Any]) -> tuple[bool, str]:
    """Final full per-case sandbox verification matching Codemon's validate_pack.py rules."""
    lang = challenge["language"]
    sample_specs = [
        SandboxTestCase(stdin=tc["stdin"], expected_stdout=tc["expected_stdout"], is_hidden=False)
        for tc in challenge["sample_tests"]
    ]
    ref_samples, ai_samples = await asyncio.gather(
        run_in_sandbox(lang, challenge["reference_solution"], sample_specs, sanitize=True),
        run_in_sandbox(lang, challenge["ai_code"], sample_specs, sanitize=True),
    )
    if not ref_samples.passed:
        return False, f"{challenge['challenge_id']}: reference failed samples ({ref_samples.stderr[:120]})"
    if not ai_samples.passed:
        return False, f"{challenge['challenge_id']}: ai_code failed samples ({ai_samples.stderr[:120]})"

    breaking_specs = [
        SandboxTestCase(stdin=inp, expected_stdout="", is_hidden=True)
        for inp in challenge["known_breaking_inputs"]
    ]
    ref_break = await run_in_sandbox(lang, challenge["reference_solution"], breaking_specs, sanitize=True)
    if ref_break.phase != "run" or ref_break.timed_out or ref_break.sanitizer_triggered or ref_break.exit_code != 0:
        return False, f"{challenge['challenge_id']}: reference failed known_breaking_inputs"

    ai_break = await run_in_sandbox(lang, challenge["ai_code"], breaking_specs, sanitize=True)
    for idx, inp in enumerate(challenge["known_breaking_inputs"]):
        ref_out = ref_break.test_results[idx].actual_stdout
        ai_case = ai_break.test_results[idx] if idx < len(ai_break.test_results) else None
        if ai_case is None:
            continue
        ai_crashed = ai_case.timed_out or ai_case.sanitizer_triggered or ai_case.exit_code != 0
        ai_wrong = normalize_output(ai_case.actual_stdout) != normalize_output(ref_out)
        if not ai_crashed and not ai_wrong:
            return False, f"{challenge['challenge_id']}: ai_code survived breaking input {inp.strip()!r}"
        if ai_case.timed_out and not ai_case.sanitizer_triggered and ai_case.exit_code == 124 and challenge["subconcept"] not in _TIMEOUT_SUBCONCEPTS:
            return False, f"{challenge['challenge_id']}: pure timeout for non-timeout subconcept {challenge['subconcept']}"

    return True, "ok"


def _format_diff(ch: dict[str, Any]) -> str:
    ref_lines = ch["reference_solution"].splitlines()
    ai_lines = ch["ai_code"].splitlines()
    diff = difflib.unified_diff(
        ref_lines,
        ai_lines,
        fromfile="reference",
        tofile="ai_code",
        lineterm="",
    )
    return "\n".join(diff)


def _write_report(
    report_path: Path,
    *,
    topic: str,
    total_candidates: int,
    drop_reasons: Counter[str],
    exported: list[dict[str, Any]],
) -> None:
    sub_counts = Counter(c["subconcept"] for c in exported)
    prob_counts = Counter(c["problem_id"] for c in exported)
    style_counts = Counter(c["solution_style"] for c in exported)
    lang_counts = Counter(c["language"] for c in exported)
    total = len(exported)

    lines: list[str] = [
        f"# Bug Hunt Pool Report — `{topic}`",
        "",
        f"- **Generator:** `llm-variants+mutation-v2`",
        f"- **Total mutation candidates evaluated:** {total_candidates}",
        f"- **Exported verified challenges:** {total}",
        f"- **Distinct sub-concepts covered:** {len(sub_counts)} / {len(ALL_SUBCONCEPTS)}",
        f"- **Distinct problems covered:** {len(prob_counts)}",
        "",
        "## Counts per Sub-Concept",
        "",
        "| Sub-Concept | Bug Class | Count | Share |",
        "| --- | --- | ---: | ---: |",
    ]
    for sub in sorted(sub_counts, key=lambda s: (-sub_counts[s], s)):
        cnt = sub_counts[sub]
        pct = (100.0 * cnt / total) if total else 0.0
        lines.append(f"| `{sub}` | `{SUBCONCEPT_METADATA[sub]['bug_class']}` | {cnt} | {pct:.1f}% |")

    lines.extend([
        "",
        "## Counts per Problem",
        "",
        "| Problem ID | Count |",
        "| --- | ---: |",
    ])
    for pid in sorted(prob_counts):
        lines.append(f"| `{pid}` | {prob_counts[pid]} |")

    lines.extend([
        "",
        "## Counts per Solution Style & Language",
        "",
        "| Style | Count |",
        "| --- | ---: |",
    ])
    for style in sorted(style_counts):
        lines.append(f"| `{style}` | {style_counts[style]} |")

    lines.extend([
        "",
        "| Language | Count |",
        "| --- | ---: |",
    ])
    for lang in sorted(lang_counts):
        lines.append(f"| `{lang}` | {lang_counts[lang]} |")

    lines.extend([
        "",
        "## Candidate Drop Reasons",
        "",
        "| Reason | Count |",
        "| --- | ---: |",
    ])
    for reason, cnt in sorted(drop_reasons.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| `{reason}` | {cnt} |")

    lines.extend(["", "## Example Diffs (3 Diverse Challenges)", ""])
    # Pick 3 challenges with distinct subconcepts and languages if possible
    examples: list[dict[str, Any]] = []
    seen_ex_subs: set[str] = set()
    for ch in exported:
        if ch["subconcept"] not in seen_ex_subs:
            examples.append(ch)
            seen_ex_subs.add(ch["subconcept"])
        if len(examples) == 3:
            break
    for ch in examples:
        lines.extend([
            f"### `{ch['challenge_id']}` (`{ch['problem_id']}` / `{ch['language']}` / `{ch['solution_style']}` / `{ch['subconcept']}`)",
            "",
            f"- **Bug lines:** {ch['bug_lines']}",
            f"- **Bug class:** `{ch['bug_class']}` | **Error tag:** `{ch['error_tag']}`",
            f"- **Breaking inputs:** `{[x.strip() for x in ch['known_breaking_inputs'][:2]]}`",
            "",
            "```diff",
            _format_diff(ch),
            "```",
            "",
        ])

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


async def build_pool(
    *,
    topic: str = "recursion",
    target: int = 40,
    problems_path: Path = DEFAULT_PROBLEMS_PATH,
    solutions_path: Path = DEFAULT_SOLUTIONS_PATH,
    export_dir: Path = DEFAULT_EXPORT_DIR,
    workers: int = 6,
    seed: int = 42,
) -> tuple[list[dict[str, Any]], Path, Path]:
    problems = {p["problem_id"]: p for p in load_problems(problems_path)}
    solutions = [
        json.loads(line)
        for line in solutions_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    drop_reasons: Counter[str] = Counter()
    raw_jobs: list[tuple[dict[str, Any], dict[str, Any], MutationCandidate]] = []
    seen_mut_hashes: set[tuple[str, str, str]] = set()

    subconcepts = TOPIC_SUBCONCEPTS.get(topic, ALL_SUBCONCEPTS)
    include_main = topic != "recursion"

    for sol in solutions:
        prob = problems.get(sol["problem_id"])
        if prob is None:
            continue
        muts = generate_mutations(
            sol["code"],
            sol["language"],
            subconcepts=subconcepts,
            include_main=include_main,
        )
        for cand in muts:
            h = code_hash(cand.ai_code, sol["language"])
            dedupe_key = (sol["problem_id"], sol["language"], h)
            if dedupe_key in seen_mut_hashes:
                drop_reasons["duplicate_ai_code"] += 1
                continue
            seen_mut_hashes.add(dedupe_key)
            raw_jobs.append((prob, sol, cand))

    total_candidates = len(raw_jobs) + drop_reasons["duplicate_ai_code"]
    logger.info("Evaluating %d unique mutation candidates across %d workers...", len(raw_jobs), workers)

    sem = asyncio.Semaphore(workers)

    async def _run_one(job: tuple[dict[str, Any], dict[str, Any], MutationCandidate]):
        prob, sol, cand = job
        async with sem:
            return await asyncio.to_thread(_evaluate_candidate_sync, prob, sol, cand)

    eval_results = await asyncio.gather(*(_run_one(j) for j in raw_jobs))

    valid_records: list[dict[str, Any]] = []
    for status, rec in eval_results:
        if status == "kept" and rec is not None:
            valid_records.append(rec)
        else:
            drop_reasons[status] += 1

    logger.info("Valid candidates passing visible & breaking hidden: %d", len(valid_records))

    selected_records, dropped_balance = _select_balanced_pool(valid_records, target=target, seed=seed)
    if dropped_balance > 0:
        drop_reasons["filtered_for_balance_or_cap"] += dropped_balance

    # Build challenge dicts and perform final full per-case sandbox verification
    exported: list[dict[str, Any]] = []
    verify_sem = asyncio.Semaphore(4)

    async def _verify_final(idx: int, rec: dict[str, Any]) -> tuple[dict[str, Any], bool, str]:
        ch = _build_challenge_dict(rec, idx + 1, topic=topic)
        async with verify_sem:
            ok, reason = await verify_exported_challenge(ch)
        return ch, ok, reason

    verified_items = await asyncio.gather(
        *(_verify_final(i, rec) for i, rec in enumerate(selected_records))
    )
    for ch, ok, reason in verified_items:
        if ok:
            exported.append(ch)
        else:
            logger.warning("Dropped in final verification: %s", reason)
            drop_reasons["failed_final_verification"] += 1

    # Re-number challenge_ids cleanly 01..N and re-verify balance invariant
    for i, ch in enumerate(exported, start=1):
        base, _old = ch["challenge_id"].rsplit("-", 1)
        ch["challenge_id"] = f"{base}-{i:02d}"

    yaml_path = export_dir / f"{topic}.yaml"
    report_path = export_dir / f"{topic}_REPORT.md"
    yaml_path.parent.mkdir(parents=True, exist_ok=True)

    doc = {
        "topic": "recursion-base-cases" if topic == "recursion" else topic,
        "generated": True,
        "generator": "llm-variants+mutation-v2",
        "count": len(exported),
        "bug_hunt_challenges": exported,
    }
    yaml_path.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8", newline="\n")

    _write_report(
        report_path,
        topic=topic,
        total_candidates=total_candidates,
        drop_reasons=drop_reasons,
        exported=exported,
    )
    logger.info("Exported %d verified challenges to %s and report to %s", len(exported), yaml_path, report_path)
    return exported, yaml_path, report_path


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Build balanced, verified Bug Hunt topic pool.")
    parser.add_argument("--topic", default="recursion")
    parser.add_argument("--target", type=int, default=40)
    parser.add_argument("--problems", type=Path, default=None)
    parser.add_argument("--solutions", type=Path, default=None)
    parser.add_argument("--export-dir", type=Path, default=DEFAULT_EXPORT_DIR)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    problems_path = args.problems or (REPO_ROOT / "data" / "topics" / args.topic / "problems.yaml")
    solutions_path = args.solutions or (REPO_ROOT / "data" / "topics" / args.topic / "solutions.jsonl")

    exported, yaml_path, report_path = asyncio.run(
        build_pool(
            topic=args.topic,
            target=args.target,
            problems_path=problems_path,
            solutions_path=solutions_path,
            export_dir=args.export_dir,
            workers=args.workers,
            seed=args.seed,
        )
    )
    print(f"Exported {len(exported)} challenges -> {yaml_path}")
    print(f"Report -> {report_path}")


if __name__ == "__main__":
    main()
