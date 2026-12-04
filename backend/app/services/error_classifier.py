import re

from app.services.domain_types import ErrorTag, Language, Phase

_ERROR_PATTERNS: list[tuple[ErrorTag, tuple[str, ...]]] = [
    (
        "recursion_or_loop",
        (
            "RecursionError",
            "maximum recursion depth",
            "StackOverflowError",
            "TimeoutExpired",
        ),
    ),
    (
        "null_deref",
        (
            "Segmentation fault",
            "SIGSEGV",
            "NullPointerException",
            "NoneType",
            "nullptr",
            "dereferencing pointer to incomplete type",
        ),
    ),
    (
        "out_of_bounds",
        (
            "IndexError",
            "ArrayIndexOutOfBoundsException",
            "KeyError",
            "stack smashing detected",
            "heap-buffer-overflow",
            "std::out_of_range",
            "out of range",
            "array subscript",
        ),
    ),
    (
        "syntax_error",
        (
            "SyntaxError",
            "IndentationError",
            "TabError",
            "expected ';'",
            "expected ')'",
            "expected '}'",
            "';' expected",
            "illegal start of expression",
            "unterminated",
        ),
    ),
    (
        "type_or_symbol",
        (
            "TypeError",
            "NameError",
            "UnboundLocalError",
            "incompatible types",
            "cannot convert",
            "invalid conversion",
            "cannot find symbol",
            "undeclared",
            "implicit declaration of function",
        ),
    ),
]

_GCC_ECHO_LINE_RE = re.compile(r"^\s*(?:\d+\s*\||\|)")


def _extract_diagnostic_candidates(language: Language, stderr: str) -> list[str]:
    """Return ordered diagnostic regions from stderr while avoiding echoed source false positives."""
    raw_lines = [line for line in stderr.splitlines() if line.strip()]
    if not raw_lines:
        return []

    if language == "python":
        # Non-indented lines in Python tracebacks are exception headers/diagnostics
        # (e.g., `SyntaxError: ...`, `NameError: ...`), whereas echoed source lines
        # (`    print("SyntaxError")`) and caret pointers (`    ^^^`) are indented.
        diag_lines = [
            line.strip()
            for line in raw_lines
            if not line.startswith((" ", "\t"))
            and not line.startswith("Traceback (most recent call last)")
            and not line.startswith("During handling of the above exception")
        ]
        if diag_lines:
            # Inspect from the final (innermost/active) exception line upward across all frames
            return list(reversed(diag_lines))
        return [raw_lines[-1].strip()]

    window = raw_lines[:40]
    non_echo = [
        line.strip() for line in window if not _GCC_ECHO_LINE_RE.match(line)
    ]
    if non_echo:
        return ["\n".join(non_echo)]
    return ["\n".join(line.strip() for line in window)]


def classify_error(
    language: Language,
    phase: Phase,
    exit_code: int,
    stderr: str,
    passed: bool,
    timed_out: bool = False,
) -> ErrorTag | None:
    """Classify compiler or runtime failure into a canonical ErrorTag."""
    if timed_out:
        return "recursion_or_loop"

    if passed and exit_code == 0:
        return None

    for candidate in _extract_diagnostic_candidates(language, stderr):
        for tag, patterns in _ERROR_PATTERNS:
            if any(pattern in candidate for pattern in patterns):
                return tag

    if phase == "compile":
        return "syntax_error"

    return "logic_mismatch"
