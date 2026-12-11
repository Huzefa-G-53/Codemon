import re

from app.services.domain_types import ErrorTag, Language, Phase

_SANITIZER_PATTERNS: list[tuple[ErrorTag, re.Pattern[str]]] = [
    (
        "out_of_bounds",
        re.compile(
            r"AddressSanitizer:\s*(?:heap-buffer-overflow|stack-buffer-overflow|global-buffer-overflow)"
            r"|runtime error:\s*index\s+.+?\s+out of bounds"
            r"|runtime error:\s*(?:load of|store to|member access within)\s+address\s+.+?\s+with insufficient space",
            re.IGNORECASE,
        ),
    ),
    (
        "memory_corruption",
        re.compile(
            r"AddressSanitizer:\s*(?:heap-use-after-free|stack-use-after-return|stack-use-after-scope|double-free|attempting free on address which was not malloc|new-delete-type-mismatch|alloc-dealloc-mismatch)",
            re.IGNORECASE,
        ),
    ),
    (
        "null_deref",
        re.compile(
            r"AddressSanitizer:\s*SEGV"
            r"|runtime error:\s*(?:load of null pointer|store to null pointer|member access within null pointer)",
            re.IGNORECASE,
        ),
    ),
    (
        "integer_overflow",
        re.compile(
            r"runtime error:\s*(?:signed integer overflow|shift exponent)",
            re.IGNORECASE,
        ),
    ),
    (
        "zero_division",
        re.compile(r"runtime error:\s*division by zero", re.IGNORECASE),
    ),
]

_ASAN_PID_PREFIX_RE = re.compile(r"^==\d+==\s*(?:ERROR:\s*)?")
_ASAN_HEX_TAIL_RE = re.compile(
    r"\s+on (?:unknown )?address\s+0x[0-9a-fA-F]+.*$"
)
_HOST_PATH_PREFIX_RE = re.compile(
    r"(?:[A-Za-z]:)?(?:[/\\][^/\\\s:]+)+[/\\]([^/\\\s:]+\.(?:cpp|java|[chpy]+))"
)
_JAVA_COMPILE_ERR_RE = re.compile(r"Main\.java:\d+:\s*error:", re.IGNORECASE)
_CPP_COMPILE_ERR_RE = re.compile(r"main\.cpp:\d+(?::\d+)?:\s*error:", re.IGNORECASE)

_JAVA_RUNTIME_PATTERNS: list[tuple[ErrorTag, tuple[str, ...]]] = [
    ("null_deref", ("java.lang.NullPointerException",)),
    (
        "out_of_bounds",
        (
            "java.lang.ArrayIndexOutOfBoundsException",
            "java.lang.StringIndexOutOfBoundsException",
            "java.lang.IndexOutOfBoundsException",
        ),
    ),
    ("infinite_loop", ("java.lang.StackOverflowError",)),
    ("zero_division", ("java.lang.ArithmeticException: / by zero",)),
    ("memory_corruption", ("java.lang.OutOfMemoryError",)),
]


def detect_sanitizer_fault(stderr: str) -> tuple[ErrorTag | None, str | None]:
    """Parse ASan/UBSan stderr signatures into (ErrorTag, concise single-line summary)."""
    if not stderr:
        return None, None

    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    for tag, pattern in _SANITIZER_PATTERNS:
        for line in lines:
            if pattern.search(line):
                cleaned = _ASAN_PID_PREFIX_RE.sub("", line)
                cleaned = _ASAN_HEX_TAIL_RE.sub("", cleaned)
                cleaned = _HOST_PATH_PREFIX_RE.sub(r"\1", cleaned)
                cleaned = re.sub(r"\s+", " ", cleaned).strip()
                return tag, cleaned[:220]
    return None, None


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
            "with insufficient space for an object of type",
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

    sanitizer_tag, _ = detect_sanitizer_fault(stderr)
    if sanitizer_tag is not None:
        return sanitizer_tag

    if language == "java" and stderr:
        for tag, patterns in _JAVA_RUNTIME_PATTERNS:
            if any(p in stderr for p in patterns):
                return tag
        if _JAVA_COMPILE_ERR_RE.search(stderr):
            return "syntax_error"

    if language == "cpp" and phase == "compile" and _CPP_COMPILE_ERR_RE.search(stderr):
        return "syntax_error"

    for candidate in _extract_diagnostic_candidates(language, stderr):
        for tag, patterns in _ERROR_PATTERNS:
            if any(pattern in candidate for pattern in patterns):
                return tag

    if phase == "compile":
        return "syntax_error"

    return "logic_mismatch"
