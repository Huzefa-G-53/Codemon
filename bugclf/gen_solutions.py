"""Generate, verify, dedupe, and cache multi-style solutions per problem and language."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
import re
from typing import Any

from dotenv import load_dotenv
import yaml

from bugclf.fallback_solutions import FALLBACK_SOLUTIONS, STYLES
from bugclf.sandbox import SandboxTestCase, run_in_sandbox
from bugclf.topic_solutions import TOPIC_FALLBACK_SOLUTIONS

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROBLEMS_PATH = REPO_ROOT / "data" / "topics" / "recursion" / "problems.yaml"
DEFAULT_OUTPUT_PATH = REPO_ROOT / "data" / "topics" / "recursion" / "solutions.jsonl"

logger = logging.getLogger(__name__)

_STYLE_GUIDANCE: dict[str, str] = {
    "helper_function": "Use a clean standalone recursive helper function called from main().",
    "index_based": "Use explicit index/bound parameters (such as i, lo, hi, or l, r) in the recursive function.",
    "slicing_or_pointer": (
        "In Python use slicing or divide-and-conquer splitting; in C use pointer arithmetic "
        "or pointer output parameters."
    ),
    "accumulator_param": "Use an explicit accumulator parameter (such as acc) carried through recursive calls.",
}

_FENCE_RE = re.compile(r"^```[a-zA-Z0-9_+-]*\s*\n(.*?)\n```$", re.DOTALL)


def load_problems(path: Path = DEFAULT_PROBLEMS_PATH) -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return list(data.get("problems", []))


def normalize_code(code: str, language: str) -> str:
    """Normalize source code for deduplication (strip comments, blank lines, trailing spaces)."""
    lines: list[str] = []
    for raw in code.replace("\r\n", "\n").splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        if language == "python" and stripped.startswith("#"):
            continue
        if language == "c" and stripped.startswith("//"):
            continue
        lines.append(re.sub(r"[ \t]+", " ", line))
    return "\n".join(lines).strip()


def code_hash(code: str, language: str) -> str:
    norm = normalize_code(code, language)
    return hashlib.sha256(f"{language}:{norm}".encode("utf-8")).hexdigest()[:16]


def strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    m = _FENCE_RE.match(cleaned)
    if m:
        return m.group(1).strip() + "\n"
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            return "\n".join(lines[1:-1]).strip() + "\n"
    return cleaned + ("\n" if cleaned and not cleaned.endswith("\n") else "")


def _is_placeholder_key(api_key: str | None) -> bool:
    if not api_key:
        return True
    lowered = api_key.strip().lower()
    return (
        not lowered
        or "your_omniroute_api_key" in lowered
        or lowered in ("changeme", "placeholder", "none", "null")
    )


def _build_llm_client() -> tuple[Any | None, str]:
    load_dotenv(REPO_ROOT / ".env", override=False)
    base_url = (os.environ.get("OMNIROUTE_BASE_URL") or "").strip()
    api_key = (os.environ.get("OMNIROUTE_API_KEY") or "").strip()
    model = (os.environ.get("OMNIROUTE_MODEL") or "qwen/qwen-2.5-coder-32b-instruct").strip()

    if not base_url or _is_placeholder_key(api_key):
        logger.warning(
            "LLM gateway unavailable (OMNIROUTE_BASE_URL or OMNIROUTE_API_KEY missing/placeholder); "
            "falling back to hand-written reference solutions."
        )
        return None, model

    try:
        from openai import OpenAI
    except ImportError as exc:
        logger.warning("openai SDK not installed (%s); falling back to hand-written solutions.", exc)
        return None, model

    client = OpenAI(base_url=base_url, api_key=api_key, timeout=30.0)
    try:
        client.models.list()
    except Exception as exc:
        logger.warning(
            "LLM gateway unreachable or rejected credentials (%s); "
            "falling back to hand-written reference solutions.",
            type(exc).__name__,
        )
        return None, model

    return client, model


def _request_llm_solution(
    client: Any,
    model: str,
    problem: dict[str, Any],
    language: str,
    style: str,
) -> str | None:
    lang_label = "Python 3" if language == "python" else "C (C17, gcc with ASan/UBSan)"
    prompt = (
        f"Write a standalone, complete, correct recursive {lang_label} program for the problem below.\n"
        f"Coding style requirement ({style}): {_STYLE_GUIDANCE[style]}\n"
        f"Problem: {problem['title']}\n"
        f"{problem['statement'].strip()}\n"
        f"Input format:\n{problem['stdin_format'].strip()}\n"
        f"Output format:\n{problem['stdout_format'].strip()}\n"
        "Constraints:\n"
        "- Must use recursion (not an iterative loop for the core logic).\n"
        "- Must read from stdin and print exact output to stdout.\n"
        "- Must not contain TODO, FIXME, or BUG comments.\n"
        "- Return code only. No markdown fences or explanations."
    )
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You output only clean, compilable, bug-free source code without markdown.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.4,
            max_tokens=1000,
        )
        content = resp.choices[0].message.content or ""
        cleaned = strip_code_fences(content)
        return cleaned if cleaned.strip() else None
    except Exception as exc:
        logger.warning(
            "LLM request failed for %s (%s/%s): %s",
            problem["problem_id"],
            language,
            style,
            type(exc).__name__,
        )
        return None


def _all_test_cases(problem: dict[str, Any]) -> list[SandboxTestCase]:
    cases: list[SandboxTestCase] = []
    for tc in problem.get("visible_tests", []):
        cases.append(SandboxTestCase(stdin=tc["stdin"], expected_stdout=tc["expected_stdout"], is_hidden=False))
    for tc in problem.get("hidden_tests", []):
        cases.append(SandboxTestCase(stdin=tc["stdin"], expected_stdout=tc["expected_stdout"], is_hidden=True))
    return cases


async def generate_and_verify_solutions(
    *,
    topic: str = "recursion",
    problems_path: Path = DEFAULT_PROBLEMS_PATH,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    use_llm: bool = True,
    max_concurrency: int = 4,
) -> list[dict[str, Any]]:
    problems = load_problems(problems_path)
    client, model_name = _build_llm_client() if use_llm else (None, "fallback-reference")
    sem = asyncio.Semaphore(max_concurrency)

    candidates: list[tuple[dict[str, Any], str, str, str, str]] = []
    topic_fallbacks = FALLBACK_SOLUTIONS if topic == "recursion" else TOPIC_FALLBACK_SOLUTIONS.get(topic, {})
    for prob in problems:
        pid = prob["problem_id"]
        for lang in ("python", "c"):
            styles_for_lang = STYLES if topic == "recursion" else tuple(topic_fallbacks.get(pid, {}).get(lang, {}).keys())
            for style in styles_for_lang:
                code: str | None = None
                used_model = "fallback-reference"
                if client is not None:
                    code = _request_llm_solution(client, model_name, prob, lang, style)
                    if code:
                        used_model = model_name
                if code is None:
                    code = topic_fallbacks.get(pid, {}).get(lang, {}).get(style)
                    used_model = "fallback-reference"
                if code:
                    candidates.append((prob, lang, style, used_model, code))

    async def _verify(
        prob: dict[str, Any],
        lang: str,
        style: str,
        used_model: str,
        code: str,
    ) -> dict[str, Any] | None:
        cases = _all_test_cases(prob)
        async with sem:
            res = await run_in_sandbox(lang, code, cases, sanitize=True, stop_on_fail=True)
        if not res.passed:
            # If an LLM solution failed tests, fall back to the hand-written reference for this slot
            if used_model != "fallback-reference":
                fb_code = topic_fallbacks.get(prob["problem_id"], {}).get(lang, {}).get(style)
                if fb_code:
                    async with sem:
                        fb_res = await run_in_sandbox(lang, fb_code, cases, sanitize=True, stop_on_fail=True)
                    if fb_res.passed:
                        code = fb_code
                        used_model = "fallback-reference"
                    else:
                        logger.warning("Fallback solution failed %s (%s/%s): %s", prob["problem_id"], lang, style, fb_res.stderr[:200])
                        return None
                else:
                    return None
            else:
                logger.warning("Fallback solution failed %s (%s/%s): %s", prob["problem_id"], lang, style, res.stderr[:200])
                return None

        return {
            "topic": topic,
            "problem_id": prob["problem_id"],
            "language": lang,
            "style": style,
            "model": used_model,
            "code_hash": code_hash(code, lang),
            "code": code,
        }

    verified = await asyncio.gather(*(_verify(*c) for c in candidates))

    seen_hashes: set[tuple[str, str, str]] = set()
    kept: list[dict[str, Any]] = []
    for entry in verified:
        if entry is None:
            continue
        key = (entry["problem_id"], entry["language"], entry["code_hash"])
        if key in seen_hashes:
            continue
        seen_hashes.add(key)
        kept.append(entry)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="\n") as fh:
        for entry in kept:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    logger.info("Cached %d verified solution variants to %s", len(kept), output_path)
    return kept


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Generate and verify multi-style recursion solutions.")
    parser.add_argument("--topic", default="recursion")
    parser.add_argument("--problems", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--no-llm", action="store_true", help="Skip LLM gateway and use hand-written fallbacks.")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    problems_path = args.problems or (REPO_ROOT / "data" / "topics" / args.topic / "problems.yaml")
    out_path = args.out or (REPO_ROOT / "data" / "topics" / args.topic / "solutions.jsonl")

    kept = asyncio.run(
        generate_and_verify_solutions(
            topic=args.topic,
            problems_path=problems_path,
            output_path=out_path,
            use_llm=not args.no_llm,
            max_concurrency=args.workers,
        )
    )
    print(f"Verified and cached {len(kept)} solution variants -> {out_path}")


if __name__ == "__main__":
    main()
