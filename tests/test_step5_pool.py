"""Verification tests for Step 5: Per-Topic Bug Hunt Pool with Sub-Concept Diversity."""

from __future__ import annotations

import asyncio
from collections import Counter
import json
from pathlib import Path
import re
import sys

from dotenv import dotenv_values
import pytest
import yaml

from bugclf.build_topic_pool import verify_exported_challenge
from bugclf.gen_solutions import load_problems
from bugclf.pool_selector import select_next

REPO_ROOT = Path(__file__).resolve().parent.parent
PROBLEMS_PATH = REPO_ROOT / "data" / "topics" / "recursion" / "problems.yaml"
SOLUTIONS_PATH = REPO_ROOT / "data" / "topics" / "recursion" / "solutions.jsonl"
POOL_YAML_PATH = REPO_ROOT / "exports" / "pools" / "recursion.yaml"
POOL_REPORT_PATH = REPO_ROOT / "exports" / "pools" / "recursion_REPORT.md"

_BUG_MARKER_RE = re.compile(r"\b(?:TODO|FIXME|BUG)\b", re.IGNORECASE)
_API_KEY_PATTERN_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")


def _load_exported_pool() -> tuple[dict, list[dict]]:
    doc = yaml.safe_load(POOL_YAML_PATH.read_text(encoding="utf-8"))
    challenges = list(doc.get("bug_hunt_challenges", []))
    return doc, challenges


def test_problems_yaml_completeness() -> None:
    problems = load_problems(PROBLEMS_PATH)
    assert 8 <= len(problems) <= 10
    expected_ids = {
        "factorial",
        "power",
        "sum_of_digits",
        "reverse_string",
        "palindrome",
        "count_occurrences",
        "array_sum",
        "binary_search",
        "fibonacci",
        "gcd",
    }
    assert {p["problem_id"] for p in problems} == expected_ids
    for p in problems:
        assert p["statement"].strip()
        assert p["stdin_format"].strip()
        assert p["stdout_format"].strip()
        assert "input_kind" in p["input_spec"]
        assert "constraints" in p["input_spec"]
        assert len(p["visible_tests"]) == 3
        assert len(p["hidden_tests"]) == 6


def test_solutions_cache_structure_and_dedupe() -> None:
    assert SOLUTIONS_PATH.exists()
    rows = [json.loads(ln) for ln in SOLUTIONS_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(rows) >= 20
    seen_keys = set()
    styles = set()
    langs = set()
    for row in rows:
        assert row["topic"] == "recursion"
        assert row["model"]
        assert row["style"] in ("helper_function", "index_based", "slicing_or_pointer", "accumulator_param")
        assert row["language"] in ("python", "c")
        assert row["code"].strip()
        key = (row["problem_id"], row["language"], row["code_hash"])
        assert key not in seen_keys
        seen_keys.add(key)
        styles.add(row["style"])
        langs.add(row["language"])
    assert styles == {"helper_function", "index_based", "slicing_or_pointer", "accumulator_param"}
    assert langs == {"python", "c"}


def test_exported_pool_schema_and_balance() -> None:
    assert POOL_YAML_PATH.exists()
    assert POOL_REPORT_PATH.exists()

    doc, challenges = _load_exported_pool()
    assert doc["generated"] is True
    assert doc["generator"] == "llm-variants+mutation-v2"
    assert len(challenges) >= 30

    # Unique challenge IDs
    ids = [c["challenge_id"] for c in challenges]
    assert len(ids) == len(set(ids))

    # Every problem appears
    problems = {p["problem_id"] for p in load_problems(PROBLEMS_PATH)}
    pool_problems = {c["problem_id"] for c in challenges}
    assert pool_problems == problems

    # Sub-concept diversity and <= 20% cap
    sub_counts = Counter(c["subconcept"] for c in challenges)
    assert len(sub_counts) >= 6
    max_allowed = 0.20 * len(challenges)
    for sub, cnt in sub_counts.items():
        assert cnt <= max_allowed + 1e-9, f"Sub-concept {sub} has {cnt}/{len(challenges)} (> 20%)"

    # Schema checks (Step 4 + Step 5 fields)
    required_fields = {
        "challenge_id",
        "title",
        "language",
        "task_markdown",
        "ai_code",
        "reference_solution",
        "bug_lines",
        "bug_class",
        "error_tag",
        "input_spec",
        "comparison_mode",
        "sample_tests",
        "known_breaking_inputs",
        "hint_ladder",
        "explanation_markdown",
        "difficulty_beta",
        "skill_tags",
        "subconcept",
        "problem_id",
        "solution_style",
        "generated",
        "generator",
    }
    for ch in challenges:
        missing = required_fields - set(ch.keys())
        assert not missing, f"{ch['challenge_id']} missing fields: {missing}"
        assert ch["generated"] is True
        assert ch["generator"] == "llm-variants+mutation-v2"
        assert 1 <= len(ch["bug_lines"]) <= 3
        total_lines = len(ch["ai_code"].splitlines())
        assert all(1 <= ln <= total_lines for ln in ch["bug_lines"])
        assert not _BUG_MARKER_RE.search(ch["ai_code"])
        assert len(ch["hint_ladder"]) == 3
        assert "code-review" in ch["skill_tags"]
        assert len(ch["sample_tests"]) == 3
        assert len(ch["known_breaking_inputs"]) >= 1

    # Also validate against Codemon's PackBugHuntChallengeSpec if backend deps are available
    backend_dir = REPO_ROOT / "backend"
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))
    try:
        from app.services.pack_loader import PackBugHuntChallengeSpec

        for ch in challenges:
            PackBugHuntChallengeSpec.model_validate(ch)
    except ImportError:
        pass

    report_text = POOL_REPORT_PATH.read_text(encoding="utf-8")
    assert "```diff" in report_text
    assert report_text.count("```diff") >= 3


def test_every_exported_challenge_passes_sandbox_verification() -> None:
    _doc, challenges = _load_exported_pool()

    async def _verify_all() -> list[tuple[str, bool, str]]:
        sem = asyncio.Semaphore(4)

        async def _one(ch: dict) -> tuple[str, bool, str]:
            async with sem:
                ok, reason = await verify_exported_challenge(ch)
                return ch["challenge_id"], ok, reason

        return await asyncio.gather(*(_one(c) for c in challenges))

    results = asyncio.run(_verify_all())
    failures = [(cid, reason) for cid, ok, reason in results if not ok]
    assert not failures, f"Verification failures: {failures}"


def test_pool_selector_policy() -> None:
    _doc, challenges = _load_exported_pool()
    seen: list[str] = []
    recent_subs: list[str] = []

    # Step through entire pool; verify never repeats last 3 subconcepts when alternatives exist
    for step in range(len(challenges)):
        seen_snap = list(seen)
        subs_snap = list(recent_subs)
        chosen = select_next(challenges, seen, recent_subs, seed=100 + step)
        # Pure function check: inputs not mutated
        assert seen == seen_snap
        assert recent_subs == subs_snap

        assert chosen["challenge_id"] not in seen_snap
        last3 = set(recent_subs[-3:])
        unseen = [c for c in challenges if c["challenge_id"] not in set(seen)]
        has_alt_sub = any(c["subconcept"] not in last3 for c in unseen)
        if has_alt_sub:
            assert chosen["subconcept"] not in last3

        if seen:
            last_prob = next(c["problem_id"] for c in challenges if c["challenge_id"] == seen[-1])
            pool_after_sub = [c for c in unseen if c["subconcept"] not in last3] if has_alt_sub else unseen
            if any(c["problem_id"] != last_prob for c in pool_after_sub):
                assert chosen["problem_id"] != last_prob

        seen.append(chosen["challenge_id"])
        recent_subs.append(chosen["subconcept"])

    assert len(set(seen)) == len(challenges)

    # Everything seen -> reset seen, keep sub-concept rule!
    last3_before_reset = set(recent_subs[-3:])
    next_after_reset = select_next(challenges, seen, recent_subs, seed=999)
    assert next_after_reset["subconcept"] not in last3_before_reset

    # Deterministic seed check
    a = select_next(challenges, ["nonexistent"], ["base_case_condition"], seed=42)
    b = select_next(challenges, ["nonexistent"], ["base_case_condition"], seed=42)
    assert a["challenge_id"] == b["challenge_id"]


def test_no_api_key_in_output_files() -> None:
    env_vals = dotenv_values(REPO_ROOT / ".env") if (REPO_ROOT / ".env").exists() else {}
    api_key = (env_vals.get("OMNIROUTE_API_KEY") or "").strip()

    files_to_scan = [
        PROBLEMS_PATH,
        SOLUTIONS_PATH,
        POOL_YAML_PATH,
        POOL_REPORT_PATH,
        *(REPO_ROOT / "bugclf").glob("*.py"),
    ]
    for path in files_to_scan:
        content = path.read_text(encoding="utf-8")
        if api_key and len(api_key) >= 8:
            assert api_key not in content, f"API key leaked into {path}"
        assert "your_omniroute_api_key_here" not in content, f"Placeholder API key found in {path}"
        assert not _API_KEY_PATTERN_RE.search(content), f"sk- token pattern found in {path}"
