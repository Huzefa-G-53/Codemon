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
        ),
    ),
    (
        "syntax_error",
        (
            "SyntaxError",
            "IndentationError",
            "expected ';'",
            "expected ')'",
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
        ),
    ),
]


def _extract_relevant_stderr(language: Language, stderr: str) -> str:
    """Isolate the diagnostic region of stderr to avoid echoed source false positives."""
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    if not lines:
        return ""
    if language == "python":
        return lines[-1]
    return "\n".join(lines[:15])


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

    target_text = _extract_relevant_stderr(language, stderr)

    for tag, patterns in _ERROR_PATTERNS:
        if any(pattern in target_text for pattern in patterns):
            return tag

    if phase == "compile":
        return "syntax_error"

    return "logic_mismatch"
