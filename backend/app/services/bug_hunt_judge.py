"""Pure Bug Hunt validation, sandbox probe judging, and scoring service."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Literal

from app.services.counterexample_finder import (
    ComparisonMode,
    _candidate_sort_key,
    outputs_match,
)
from app.services.domain_types import BugClass, ErrorTag, Language, TestCaseSpec
from app.services.error_classifier import classify_error, detect_sanitizer_fault
from app.services.sandbox_runner import _scrub_trace_error, execute_code

PROBE_BUDGET: int = 6

BugHuntVerdictType = Literal[
    "BROKEN_OUTPUT",
    "BROKEN_CRASH",
    "BROKEN_TIMEOUT",
    "SURVIVED",
    "INVALID_INPUT",
]

_INT_TOKEN_RE = re.compile(r"^[+-]?\d+$")
_SOURCE_LINE_RE = re.compile(r"(?:main\.(?:c|cpp|py)|Main\.java):(\d+)")
_ASAN_FAULT_TYPE_RE = re.compile(
    r"(?:AddressSanitizer:\s*([a-zA-Z0-9_-]+)|runtime error:\s*([^;\n]+))"
)


@dataclass(frozen=True)
class InputConstraints:
    min_value: int | None = None
    max_value: int | None = None
    min_length: int | None = None
    max_length: int | None = None
    min_rows: int | None = None
    max_rows: int | None = None
    min_cols: int | None = None
    max_cols: int | None = None
    allowed_charset: str | None = None
    sorted: bool = False
    distinct: bool = False
    extra_header_ints: int = 0
    extra_min_value: int | None = None
    extra_max_value: int | None = None


@dataclass(frozen=True)
class InputSpec:
    input_kind: Literal["int_list", "int_pair", "single_int", "string", "matrix_2d"]
    max_stdin_chars: int = 512
    constraints: InputConstraints = field(default_factory=InputConstraints)


@dataclass(frozen=True)
class BugHuntChallengeData:
    challenge_id: str
    language: Language
    ai_code: str
    reference_solution: str
    bug_lines: list[int]
    bug_class: BugClass
    error_tag: ErrorTag
    input_spec: InputSpec
    comparison_mode: ComparisonMode = "exact"
    known_breaking_inputs: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class InputValidation:
    valid: bool
    normalized_stdin: str
    reason: str | None = None


@dataclass(frozen=True)
class ProbeVerdict:
    verdict: BugHuntVerdictType
    expected_stdout: str
    actual_stdout: str
    stderr_excerpt: str
    error_tag: ErrorTag | None
    sanitizer_summary: str | None = None
    reason: str | None = None
    runtime_ms: int = 0
    normalized_stdin: str = ""


@dataclass(frozen=True)
class BugHuntScore:
    break_points: int
    locate_points: int
    class_points: int
    minimal_bonus: int
    raw_total: int
    hint_multiplier: float
    final_score: int
    located_correct: bool
    class_correct: bool


def _parse_strict_int(token: str) -> int | None:
    if not _INT_TOKEN_RE.match(token):
        return None
    if len(token.lstrip("+-")) > 24:
        return None
    try:
        return int(token)
    except ValueError:
        return None


def _check_int_range(
    val: int,
    *,
    min_val: int | None,
    max_val: int | None,
    label: str,
) -> str | None:
    if min_val is not None and val < min_val:
        return f"{label} ({val}) must be >= {min_val}."
    if max_val is not None and val > max_val:
        return f"{label} ({val}) must be <= {max_val}."
    return None


def validate_probe_input(stdin: str, spec: InputSpec | Any) -> InputValidation:
    """Deterministically parse and validate probe stdin against InputSpec without consuming a probe."""
    if not isinstance(stdin, str):
        return InputValidation(False, "", "Input must be a text string.")
    if "\x00" in stdin:
        return InputValidation(False, "", "Input cannot contain null bytes.")

    max_chars = int(getattr(spec, "max_stdin_chars", 512) or 512)
    if len(stdin) > max_chars:
        return InputValidation(
            False,
            "",
            f"Input exceeds maximum length of {max_chars} characters.",
        )

    input_kind = getattr(spec, "input_kind", "single_int")
    c = getattr(spec, "constraints", None) or InputConstraints()
    min_val = getattr(c, "min_value", None)
    max_val = getattr(c, "max_value", None)
    min_len = getattr(c, "min_length", None)
    max_len = getattr(c, "max_length", None)
    min_rows = getattr(c, "min_rows", None)
    max_rows = getattr(c, "max_rows", None)
    min_cols = getattr(c, "min_cols", None)
    max_cols = getattr(c, "max_cols", None)
    allowed_charset = getattr(c, "allowed_charset", None)
    require_sorted = bool(getattr(c, "sorted", False))
    require_distinct = bool(getattr(c, "distinct", False))
    extra_header_ints = int(getattr(c, "extra_header_ints", 0) or 0)
    extra_min_val = getattr(c, "extra_min_value", None)
    extra_max_val = getattr(c, "extra_max_value", None)

    cleaned = stdin.replace("\r\n", "\n")

    if input_kind == "string":
        text = cleaned[:-1] if cleaned.endswith("\n") else cleaned
        if "\n" in text:
            return InputValidation(False, "", "Expected a single-line string input.")
        if min_len is not None and len(text) < min_len:
            return InputValidation(
                False, "", f"String length ({len(text)}) must be >= {min_len}."
            )
        if max_len is not None and len(text) > max_len:
            return InputValidation(
                False, "", f"String length ({len(text)}) must be <= {max_len}."
            )
        if allowed_charset is not None:
            allowed_set = set(allowed_charset)
            bad = [ch for ch in text if ch not in allowed_set]
            if bad:
                return InputValidation(
                    False,
                    "",
                    f"Invalid character {bad[0]!r}; allowed characters: {allowed_charset!r}.",
                )
        return InputValidation(True, text + "\n")

    tokens = cleaned.strip().split()

    if input_kind == "single_int":
        if len(tokens) != 1:
            return InputValidation(
                False, "", f"Expected exactly 1 integer, got {len(tokens)} token(s)."
            )
        val = _parse_strict_int(tokens[0])
        if val is None:
            return InputValidation(False, "", f"Expected an integer, got {tokens[0]!r}.")
        err = _check_int_range(val, min_val=min_val, max_val=max_val, label="Value")
        if err:
            return InputValidation(False, "", err)
        return InputValidation(True, f"{val}\n")

    if input_kind == "int_pair":
        if len(tokens) != 2:
            return InputValidation(
                False, "", f"Expected exactly 2 integers, got {len(tokens)} token(s)."
            )
        vals: list[int] = []
        for idx, tok in enumerate(tokens):
            parsed = _parse_strict_int(tok)
            if parsed is None:
                return InputValidation(
                    False, "", f"Token #{idx + 1} ({tok!r}) is not a valid integer."
                )
            err = _check_int_range(
                parsed, min_val=min_val, max_val=max_val, label=f"Value #{idx + 1}"
            )
            if err:
                return InputValidation(False, "", err)
            vals.append(parsed)
        return InputValidation(True, f"{vals[0]} {vals[1]}\n")

    if input_kind == "int_list":
        if len(tokens) < 1 + extra_header_ints:
            return InputValidation(
                False,
                "",
                f"Expected length N{' plus header value(s)' if extra_header_ints else ''} followed by N integers.",
            )
        n_val = _parse_strict_int(tokens[0])
        if n_val is None or n_val < 0:
            return InputValidation(
                False, "", f"List length N ({tokens[0]!r}) must be a non-negative integer."
            )
        if min_len is not None and n_val < min_len:
            return InputValidation(
                False, "", f"List length N ({n_val}) must be >= {min_len}."
            )
        if max_len is not None and n_val > max_len:
            return InputValidation(
                False, "", f"List length N ({n_val}) must be <= {max_len}."
            )

        extras: list[int] = []
        for idx in range(extra_header_ints):
            tok = tokens[1 + idx]
            ev = _parse_strict_int(tok)
            if ev is None:
                return InputValidation(
                    False, "", f"Header integer ({tok!r}) is not a valid integer."
                )
            err = _check_int_range(
                ev,
                min_val=extra_min_val if extra_min_val is not None else min_val,
                max_val=extra_max_val if extra_max_val is not None else max_val,
                label="Header value",
            )
            if err:
                return InputValidation(False, "", err)
            extras.append(ev)

        elem_tokens = tokens[1 + extra_header_ints :]
        if len(elem_tokens) != n_val:
            return InputValidation(
                False,
                "",
                f"Expected {n_val} integer(s) after header, got {len(elem_tokens)}.",
            )
        elems: list[int] = []
        for idx, tok in enumerate(elem_tokens):
            parsed = _parse_strict_int(tok)
            if parsed is None:
                return InputValidation(
                    False, "", f"Element #{idx + 1} ({tok!r}) is not a valid integer."
                )
            err = _check_int_range(
                parsed, min_val=min_val, max_val=max_val, label=f"Element #{idx + 1}"
            )
            if err:
                return InputValidation(False, "", err)
            elems.append(parsed)

        if require_sorted and elems != sorted(elems):
            return InputValidation(
                False, "", "Array elements must be sorted in non-decreasing order."
            )
        if require_distinct and len(set(elems)) != len(elems):
            return InputValidation(False, "", "Array elements must be distinct.")

        header_str = " ".join([str(n_val), *(str(e) for e in extras)])
        body_str = " ".join(str(x) for x in elems)
        norm = f"{header_str}\n{body_str}\n" if body_str else f"{header_str}\n"
        return InputValidation(True, norm)

    if input_kind == "matrix_2d":
        if len(tokens) < 2:
            return InputValidation(
                False, "", "Expected row and column dimensions R C followed by R*C integers."
            )
        r_val = _parse_strict_int(tokens[0])
        c_val = _parse_strict_int(tokens[1])
        if r_val is None or c_val is None or r_val < 1 or c_val < 1:
            return InputValidation(
                False, "", "Matrix dimensions R and C must be positive integers."
            )
        if min_rows is not None and r_val < min_rows:
            return InputValidation(False, "", f"Rows ({r_val}) must be >= {min_rows}.")
        if max_rows is not None and r_val > max_rows:
            return InputValidation(False, "", f"Rows ({r_val}) must be <= {max_rows}.")
        if min_cols is not None and c_val < min_cols:
            return InputValidation(False, "", f"Columns ({c_val}) must be >= {min_cols}.")
        if max_cols is not None and c_val > max_cols:
            return InputValidation(False, "", f"Columns ({c_val}) must be <= {max_cols}.")

        elem_tokens = tokens[2:]
        expected_count = r_val * c_val
        if len(elem_tokens) != expected_count:
            return InputValidation(
                False,
                "",
                f"Expected {expected_count} matrix element(s) for {r_val}x{c_val}, got {len(elem_tokens)}.",
            )
        elems = []
        for idx, tok in enumerate(elem_tokens):
            parsed = _parse_strict_int(tok)
            if parsed is None:
                return InputValidation(
                    False, "", f"Matrix element #{idx + 1} ({tok!r}) is not a valid integer."
                )
            err = _check_int_range(
                parsed, min_val=min_val, max_val=max_val, label=f"Element #{idx + 1}"
            )
            if err:
                return InputValidation(False, "", err)
            elems.append(parsed)
        rows_out = [
            " ".join(str(elems[r * c_val + col]) for col in range(c_val))
            for r in range(r_val)
        ]
        return InputValidation(True, f"{r_val} {c_val}\n" + "\n".join(rows_out) + "\n")

    return InputValidation(False, "", f"Unsupported input_kind: {input_kind}")


def _format_sanitizer_summary(stderr: str, raw_summary: str | None) -> str | None:
    if not stderr and not raw_summary:
        return None
    scrubbed = _scrub_trace_error(stderr) or ""
    line_match = _SOURCE_LINE_RE.search(scrubbed)
    line_no = line_match.group(1) if line_match else None

    fault_match = _ASAN_FAULT_TYPE_RE.search(scrubbed)
    if fault_match:
        fault_name = (fault_match.group(1) or fault_match.group(2) or "").strip()
        if line_no and fault_name:
            return f"{fault_name} on line {line_no}"
        if fault_name:
            return fault_name
    if raw_summary:
        if line_no and f"line {line_no}" not in raw_summary:
            return f"{raw_summary} (line {line_no})"
        return raw_summary
    return None


def _scrub_stderr_excerpt(stderr: str, max_chars: int = 900) -> str:
    cleaned = _scrub_trace_error(stderr) or ""
    if not cleaned:
        return ""
    lines = cleaned.splitlines()[:18]
    excerpt = "\n".join(lines).strip()
    if len(excerpt) > max_chars:
        excerpt = excerpt[: max_chars - 3].rstrip() + "..."
    return excerpt


async def judge_probe(challenge: Any, stdin: str) -> ProbeVerdict:
    """Validate learner stdin, run reference & AI code with sanitizers, and return a ProbeVerdict."""
    validation = validate_probe_input(stdin, challenge.input_spec)
    if not validation.valid:
        return ProbeVerdict(
            verdict="INVALID_INPUT",
            expected_stdout="",
            actual_stdout="",
            stderr_excerpt="",
            error_tag=None,
            reason=validation.reason or "Invalid input.",
            runtime_ms=0,
            normalized_stdin="",
        )

    tc = TestCaseSpec(stdin=validation.normalized_stdin, expected_stdout="", is_hidden=False)
    lang: Language = challenge.language

    ref_res = await execute_code(
        language=lang,
        source_code=challenge.reference_solution,
        test_cases=[tc],
        time_limit_ms=2000,
        memory_limit_mb=128,
        sanitize=True,
    )
    ref_tc = ref_res.test_results[0] if ref_res.test_results else None
    ref_stdout = ref_tc.actual_stdout if ref_tc is not None else ref_res.stdout
    ref_ok = (
        ref_res.phase == "run"
        and ref_res.exit_code == 0
        and not ref_res.timed_out
        and not ref_res.sanitizer_triggered
        and not ref_res.output_truncated
    )
    if not ref_ok:
        return ProbeVerdict(
            verdict="INVALID_INPUT",
            expected_stdout="",
            actual_stdout="",
            stderr_excerpt="",
            error_tag=None,
            reason="Input fell outside the reference solution's contract (reference crashed or timed out).",
            runtime_ms=ref_res.runtime_ms,
            normalized_stdin=validation.normalized_stdin,
        )

    ai_res = await execute_code(
        language=lang,
        source_code=challenge.ai_code,
        test_cases=[tc],
        time_limit_ms=2000,
        memory_limit_mb=128,
        sanitize=True,
    )
    ai_tc = ai_res.test_results[0] if ai_res.test_results else None
    ai_stdout = ai_tc.actual_stdout if ai_tc is not None else ai_res.stdout
    ai_stderr = ai_tc.stderr if ai_tc is not None else ai_res.stderr
    runtime_ms = ai_tc.runtime_ms if ai_tc is not None else ai_res.runtime_ms

    if ai_res.timed_out:
        err_tag = classify_error(
            language=lang,
            phase=ai_res.phase,
            exit_code=ai_res.exit_code,
            stderr=ai_stderr,
            passed=False,
            timed_out=True,
        )
        return ProbeVerdict(
            verdict="BROKEN_TIMEOUT",
            expected_stdout=ref_stdout[:4096],
            actual_stdout=ai_stdout[:4096],
            stderr_excerpt=_scrub_stderr_excerpt(ai_stderr) or "Execution timed out.",
            error_tag=err_tag,
            sanitizer_summary=None,
            runtime_ms=runtime_ms,
            normalized_stdin=validation.normalized_stdin,
        )

    san_tag, raw_san_summary = detect_sanitizer_fault(ai_stderr)
    has_crash = (
        ai_res.phase != "run"
        or ai_res.exit_code != 0
        or ai_res.sanitizer_triggered
        or san_tag is not None
        or ai_res.output_truncated
    )
    if has_crash:
        err_tag = classify_error(
            language=lang,
            phase=ai_res.phase,
            exit_code=ai_res.exit_code,
            stderr=ai_stderr,
            passed=False,
            timed_out=False,
        )
        return ProbeVerdict(
            verdict="BROKEN_CRASH",
            expected_stdout=ref_stdout[:4096],
            actual_stdout=ai_stdout[:4096],
            stderr_excerpt=_scrub_stderr_excerpt(ai_stderr),
            error_tag=err_tag,
            sanitizer_summary=_format_sanitizer_summary(ai_stderr, raw_san_summary),
            runtime_ms=runtime_ms,
            normalized_stdin=validation.normalized_stdin,
        )

    cmp_mode: ComparisonMode = getattr(challenge, "comparison_mode", "exact")
    if not outputs_match(ref_stdout, ai_stdout, cmp_mode):
        return ProbeVerdict(
            verdict="BROKEN_OUTPUT",
            expected_stdout=ref_stdout[:4096],
            actual_stdout=ai_stdout[:4096],
            stderr_excerpt="",
            error_tag="logic_mismatch",
            sanitizer_summary=None,
            runtime_ms=runtime_ms,
            normalized_stdin=validation.normalized_stdin,
        )

    return ProbeVerdict(
        verdict="SURVIVED",
        expected_stdout=ref_stdout[:4096],
        actual_stdout=ai_stdout[:4096],
        stderr_excerpt="",
        error_tag=None,
        sanitizer_summary=None,
        runtime_ms=runtime_ms,
        normalized_stdin=validation.normalized_stdin,
    )


def compute_minimal_input_bonus(
    breaking_stdin: str | None,
    known_breaking_inputs: list[str],
) -> int:
    """Award 0..10 points based on size relative to known_breaking_inputs via _candidate_sort_key."""
    if not breaking_stdin or not known_breaking_inputs:
        return 0
    user_key = _candidate_sort_key(breaking_stdin)
    best_key = min(_candidate_sort_key(inp) for inp in known_breaking_inputs)
    if user_key[:2] <= best_key[:2]:
        return 10
    if user_key[0] == best_key[0]:
        return 9
    excess = max(0, user_key[0] - best_key[0])
    scale = max(8, best_key[0])
    bonus = round(10.0 * max(0.0, 1.0 - (excess / (2.0 * float(scale)))))
    return max(0, min(10, int(bonus)))


def score_bug_hunt_attempt(
    *,
    broke: bool,
    survived_probes: int,
    located_line: int | None,
    bug_lines: list[int],
    bug_class_guess: str | None,
    expected_bug_class: str,
    breaking_stdin: str | None,
    known_breaking_inputs: list[str],
    hints_used: int = 0,
) -> BugHuntScore:
    """Compute solo Bug Hunt score breakdown purely without DB or time penalties."""
    if not broke:
        return BugHuntScore(
            break_points=0,
            locate_points=0,
            class_points=0,
            minimal_bonus=0,
            raw_total=0,
            hint_multiplier=1.0,
            final_score=0,
            located_correct=False,
            class_correct=False,
        )

    extra_survived = max(0, int(survived_probes) - 1)
    break_points = max(20, 60 - 8 * extra_survived)

    located_correct = located_line is not None and int(located_line) in bug_lines
    locate_points = 25 if located_correct else 0

    class_correct = bug_class_guess is not None and bug_class_guess == expected_bug_class
    class_points = 15 if class_correct else 0

    minimal_bonus = compute_minimal_input_bonus(breaking_stdin, known_breaking_inputs)
    raw_total = break_points + locate_points + class_points + minimal_bonus

    hint_multiplier = round(0.75 ** max(0, int(hints_used)), 6)
    final_score = int(round(raw_total * hint_multiplier))

    return BugHuntScore(
        break_points=break_points,
        locate_points=locate_points,
        class_points=class_points,
        minimal_bonus=minimal_bonus,
        raw_total=raw_total,
        hint_multiplier=hint_multiplier,
        final_score=final_score,
        located_correct=located_correct,
        class_correct=class_correct,
    )
