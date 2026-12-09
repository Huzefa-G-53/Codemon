"""Deterministic verification layer for CoordinatedLessonPlan beats (syntax, inputs, multiset conservation, speech)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import logging
from pathlib import Path
import py_compile
import re
import shutil
import subprocess
import tempfile

from app.schemas.lesson_beats import BeatVisual, CoordinatedLessonPlan
from app.services.tts_service import sanitize_tts_text

logger = logging.getLogger(__name__)

_INT_ARRAY_RE = re.compile(r"[\[{]\s*(-?\d+(?:\s*,\s*-?\d+){2,11})\s*[\]}]")
_HARDCODED_LINE4_RE = re.compile(r"walk\s+me\s+through\s+line\s+4\b", re.IGNORECASE)


@dataclass(slots=True)
class LessonVerificationSummary:
    code_verified: bool | None = None
    code_checks_run: int = 0
    input_consistent: bool = True
    array_conserved: bool = True
    warnings: list[str] = field(default_factory=list)
    code_errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "code_verified": self.code_verified,
            "code_checks_run": self.code_checks_run,
            "input_consistent": self.input_consistent,
            "array_conserved": self.array_conserved,
            "warnings": list(self.warnings),
            "code_errors": list(self.code_errors),
        }


def _check_single_code_syntax(code: str, language: str) -> tuple[bool | None, str | None]:
    """Run bounded local syntax-only check (no code execution). Returns (passed_or_None_if_skipped, err)."""
    lang = (language or "").strip().lower()
    src = (code or "").strip()
    if not src:
        return None, None

    if lang == "python":
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "snippet.py"
            p.write_text(src, encoding="utf-8")
            try:
                py_compile.compile(str(p), doraise=True)
                return True, None
            except py_compile.PyCompileError as exc:
                return False, str(exc)

    if lang in {"c", "cpp", "c++"}:
        # Check runnable C/C++ snippets containing main() or #include
        if "int main" not in src and "#include" not in src:
            return None, None
        is_cpp = lang in {"cpp", "c++"}
        compiler = shutil.which("g++" if is_cpp else "gcc")
        if not compiler:
            return None, None
        ext = ".cpp" if is_cpp else ".c"
        std_flag = "-std=c++17" if is_cpp else "-std=c17"
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / f"snippet{ext}"
            p.write_text(src, encoding="utf-8")
            try:
                proc = subprocess.run(
                    [compiler, "-fsyntax-only", std_flag, str(p)],
                    capture_output=True,
                    text=True,
                    timeout=5.0,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return False, "Syntax check timed out (>5.0s)"
            except Exception as exc:
                return None, None
            if proc.returncode == 0:
                return True, None
            return False, (proc.stderr or proc.stdout or "Compilation error").strip()[:400]

    return None, None


def verify_code_beats(plan: CoordinatedLessonPlan) -> tuple[bool | None, int, list[str]]:
    """Verify syntax/compile validity of full runnable code_snippet beats."""
    checks_run = 0
    all_passed = True
    errors: list[str] = []

    for beat in plan.beats:
        vis: BeatVisual = beat.visual
        if vis.type != "code_snippet" or not vis.code:
            continue
        passed, err = _check_single_code_syntax(vis.code, vis.language or "cpp")
        if passed is None:
            continue
        checks_run += 1
        if not passed:
            all_passed = False
            msg = f"{beat.id}: {err or 'syntax check failed'}"
            errors.append(msg)
            logger.warning("TeachingVerifier syntax check failed (%s): %s", vis.language, msg)

    return (all_passed if checks_run > 0 else None), checks_run, errors


def _extract_arrays_from_text(text: str) -> list[tuple[int, ...]]:
    out: list[tuple[int, ...]] = []
    for match in _INT_ARRAY_RE.finditer(text or ""):
        nums = tuple(int(x.strip()) for x in match.group(1).split(","))
        if nums not in out:
            out.append(nums)
    return out


def verify_input_consistency(plan: CoordinatedLessonPlan) -> tuple[bool, list[str]]:
    """Check whether array_states, code_snippet, and trace_table beats use matching primary integer arrays."""
    warnings: list[str] = []
    primary_from_steps: tuple[int, ...] | None = None
    code_arrays: list[tuple[int, ...]] = []
    trace_arrays: list[tuple[int, ...]] = []

    for beat in plan.beats:
        vis = beat.visual
        if vis.type == "array_states" and vis.array_steps and primary_from_steps is None:
            first_groups = vis.array_steps[0].groups
            flat = [x for grp in first_groups for x in grp if isinstance(x, int)]
            if len(flat) >= 3:
                primary_from_steps = tuple(flat)
        elif vis.type == "code_snippet" and vis.code:
            code_arrays.extend(_extract_arrays_from_text(vis.code))
        elif vis.type == "trace_table" and vis.rows:
            joined = " ".join(" ".join(row) for row in vis.rows)
            trace_arrays.extend(_extract_arrays_from_text(joined))

    baseline = primary_from_steps or (code_arrays[0] if code_arrays else None)
    if baseline is None:
        return True, warnings

    consistent = True
    for arr in code_arrays:
        if arr != baseline and sorted(arr) != sorted(baseline):
            consistent = False
            warnings.append(
                f"Input mismatch: visual uses {list(baseline)} while code initializes {list(arr)}."
            )
    for arr in trace_arrays:
        if arr != baseline and sorted(arr) != sorted(baseline):
            consistent = False
            warnings.append(
                f"Trace mismatch: visual uses {list(baseline)} while trace table shows {list(arr)}."
            )

    if not consistent:
        logger.warning("TeachingVerifier input consistency warning: %s", "; ".join(warnings))
    return consistent, warnings


def verify_array_states(plan: CoordinatedLessonPlan) -> tuple[bool, list[str]]:
    """Verify multiset conservation across consecutive same-length array_states steps."""
    conserved = True
    warnings: list[str] = []
    for beat in plan.beats:
        vis = beat.visual
        if vis.type != "array_states" or not vis.array_steps:
            continue
        flat0 = [x for grp in vis.array_steps[0].groups for x in grp]
        if not flat0:
            continue
        base_counter = Counter(flat0)
        base_len = len(flat0)
        for step in vis.array_steps[1:]:
            flat_k = [x for grp in step.groups for x in grp]
            if len(flat_k) == base_len and Counter(flat_k) != base_counter:
                conserved = False
                msg = f"Array multiset mismatch in {beat.id} step '{step.label}'."
                warnings.append(msg)
                logger.warning("TeachingVerifier array conservation warning: %s", msg)
    return conserved, warnings


def verify_and_sanitize_lesson_plan(
    plan: CoordinatedLessonPlan,
    *,
    ordered_subtopics: list[str] | None = None,
) -> LessonVerificationSummary:
    """Run all deterministic verification checks and sanitize beat speech & check-in replies."""
    for beat in plan.beats:
        beat.speech = sanitize_tts_text(beat.speech)

    if plan.check_in is not None:
        cleaned_replies = [
            r
            for r in plan.check_in.suggested_replies
            if r and not _HARDCODED_LINE4_RE.search(r)
        ]
        if not cleaned_replies:
            next_sub = plan.subtopics_remaining[0] if plan.subtopics_remaining else None
            cleaned_replies = [f"Trace another example for {plan.active_subtopic}"[:75]]
            if next_sub:
                cleaned_replies.append(f"Move on to {next_sub}"[:75])
            cleaned_replies.append("Jump into a practice problem")
        plan.check_in.suggested_replies = cleaned_replies[:3]

    if ordered_subtopics and not plan.subtopics_remaining and plan.active_subtopic in ordered_subtopics:
        idx = ordered_subtopics.index(plan.active_subtopic)
        plan.subtopics_remaining = ordered_subtopics[idx + 1 :]

    code_verified, checks_run, code_errors = verify_code_beats(plan)
    input_consistent, input_warnings = verify_input_consistency(plan)
    array_conserved, array_warnings = verify_array_states(plan)

    return LessonVerificationSummary(
        code_verified=code_verified,
        code_checks_run=checks_run,
        input_consistent=input_consistent,
        array_conserved=array_conserved,
        warnings=[*input_warnings, *array_warnings],
        code_errors=code_errors,
    )
