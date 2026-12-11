# Vendored from codemon-bug-classifier / Codemon bugclf
# Source commits: codemon-bug-classifier ee44e44, Codemon-experiments 80c905e, Codemon 12c137d
"""Pure dataclass loader for per-topic Bug Hunt problems and coding style guidance."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
import re
from typing import Any, Literal

import yaml

DEFAULT_BUG_HUNT_TOPICS_DIR = (
    Path(__file__).resolve().parents[3] / "content" / "bug_hunt_topics"
)

STYLES: tuple[str, ...] = (
    "helper_function",
    "index_based",
    "slicing_or_pointer",
    "accumulator_param",
)

STYLE_GUIDANCE: dict[str, str] = {
    "helper_function": "Use a clean standalone recursive helper function called from main().",
    "index_based": "Use explicit index/bound parameters (such as i, lo, hi, or l, r) in the recursive function.",
    "slicing_or_pointer": (
        "In Python use slicing or divide-and-conquer splitting; in C use pointer arithmetic "
        "or pointer output parameters."
    ),
    "accumulator_param": "Use an explicit accumulator parameter (such as acc) carried through recursive calls.",
}

_FENCE_RE = re.compile(r"^```[a-zA-Z0-9_+-]*\s*\n(.*?)\n```$", re.DOTALL)


@dataclass(frozen=True)
class ProblemTestCase:
    stdin: str
    expected_stdout: str
    is_hidden: bool = False
    edge_case: str | None = None


@dataclass(frozen=True)
class ProblemInputSpec:
    input_kind: Literal["int_list", "int_pair", "single_int", "string", "matrix_2d"]
    max_stdin_chars: int = 512
    constraints: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TopicProblem:
    topic: str
    problem_id: str
    title: str
    difficulty_beta: float
    skill_tags: tuple[str, ...]
    statement: str
    stdin_format: str
    stdout_format: str
    input_spec: ProblemInputSpec
    comparison_mode: Literal["exact", "float_tol", "unordered_lines"]
    visible_tests: tuple[ProblemTestCase, ...]
    hidden_tests: tuple[ProblemTestCase, ...]


def strip_code_fences(text: str) -> str:
    """Strip surrounding markdown code fences if present and ensure trailing newline."""
    cleaned = text.strip()
    m = _FENCE_RE.match(cleaned)
    if m:
        return m.group(1).strip() + "\n"
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            return "\n".join(lines[1:-1]).strip() + "\n"
    return cleaned + ("\n" if cleaned and not cleaned.endswith("\n") else "")


@lru_cache(maxsize=8)
def _load_all_topic_problems(
    topics_dir_str: str,
) -> dict[str, tuple[TopicProblem, ...]]:
    root = Path(topics_dir_str)
    if not root.is_dir():
        return {}

    by_topic: dict[str, list[TopicProblem]] = {}
    for problems_file in sorted(root.glob("*/problems.yaml")):
        raw = yaml.safe_load(problems_file.read_text(encoding="utf-8")) or {}
        topic_slug = str(raw.get("topic") or problems_file.parent.name).strip()
        bucket = by_topic.setdefault(topic_slug, [])
        for entry in raw.get("problems", []) or []:
            raw_spec = entry.get("input_spec") or {}
            input_spec = ProblemInputSpec(
                input_kind=raw_spec.get("input_kind", "single_int"),
                max_stdin_chars=int(raw_spec.get("max_stdin_chars", 512)),
                constraints=dict(raw_spec.get("constraints") or {}),
            )
            visible = tuple(
                ProblemTestCase(
                    stdin=str(tc["stdin"]),
                    expected_stdout=str(tc["expected_stdout"]),
                    is_hidden=False,
                )
                for tc in entry.get("visible_tests", []) or []
            )
            hidden = tuple(
                ProblemTestCase(
                    stdin=str(tc["stdin"]),
                    expected_stdout=str(tc["expected_stdout"]),
                    is_hidden=True,
                    edge_case=tc.get("edge_case"),
                )
                for tc in entry.get("hidden_tests", []) or []
            )
            bucket.append(
                TopicProblem(
                    topic=topic_slug,
                    problem_id=str(entry["problem_id"]),
                    title=str(entry["title"]),
                    difficulty_beta=float(entry.get("difficulty_beta", 0.0)),
                    skill_tags=tuple(str(t) for t in (entry.get("skill_tags") or [])),
                    statement=str(entry["statement"]),
                    stdin_format=str(entry["stdin_format"]),
                    stdout_format=str(entry["stdout_format"]),
                    input_spec=input_spec,
                    comparison_mode=entry.get("comparison_mode", "exact"),
                    visible_tests=visible,
                    hidden_tests=hidden,
                )
            )
    return {k: tuple(v) for k, v in by_topic.items()}


def load_topic_problems(
    concept_slug: str,
    *,
    topics_dir: Path | None = None,
) -> tuple[TopicProblem, ...]:
    """Return tuple of TopicProblem dataclasses for `concept_slug`, or empty tuple."""
    root = topics_dir or DEFAULT_BUG_HUNT_TOPICS_DIR
    return _load_all_topic_problems(str(root.resolve())).get(concept_slug, ())


def has_topic_problems(
    concept_slug: str,
    *,
    topics_dir: Path | None = None,
) -> bool:
    """Return True if live-generation problems exist for `concept_slug`."""
    return bool(load_topic_problems(concept_slug, topics_dir=topics_dir))
