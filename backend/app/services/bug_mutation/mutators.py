# Vendored from codemon-bug-classifier / Codemon bugclf
# Source commits: codemon-bug-classifier ee44e44, Codemon-experiments 80c905e, Codemon 12c137d

"""Sub-concept mutation operators for Bug Hunt challenge generation (Python & C)."""

from __future__ import annotations

from dataclasses import dataclass
import difflib
import re
from typing import Callable

SUBCONCEPT_METADATA: dict[str, dict[str, str]] = {
    "base_case_condition": {
        "bug_class": "boundary_condition",
        "label": "Base Case Condition",
        "default_error_tag": "logic_mismatch",
    },
    "base_case_value": {
        "bug_class": "boundary_condition",
        "label": "Base Case Return Value",
        "default_error_tag": "logic_mismatch",
    },
    "missing_base_case": {
        "bug_class": "missing_base_case",
        "label": "Missing Base Case",
        "default_error_tag": "recursion_overflow",
    },
    "recursive_step": {
        "bug_class": "missing_base_case",
        "label": "Recursive Step Progress",
        "default_error_tag": "recursion_overflow",
    },
    "missing_return": {
        "bug_class": "wrong_operator",
        "label": "Missing Return on Recursive Call",
        "default_error_tag": "logic_mismatch",
    },
    "combine_operator": {
        "bug_class": "wrong_operator",
        "label": "Recursive Combine Operator",
        "default_error_tag": "logic_mismatch",
    },
    "comparison_operator": {
        "bug_class": "wrong_operator",
        "label": "Comparison Operator",
        "default_error_tag": "logic_mismatch",
    },
    "off_by_one": {
        "bug_class": "off_by_one",
        "label": "Off-by-One Bound or Slice",
        "default_error_tag": "logic_mismatch",
    },
    "missing_guard": {
        "bug_class": "empty_container_guard",
        "label": "Missing Edge/Empty Guard",
        "default_error_tag": "out_of_bounds",
    },
}

ALL_SUBCONCEPTS: tuple[str, ...] = tuple(SUBCONCEPT_METADATA.keys())


@dataclass(frozen=True)
class MutationCandidate:
    subconcept: str
    subconcept_label: str
    bug_class: str
    ai_code: str
    bug_lines: list[int]
    description: str


def compute_bug_lines(reference_code: str, ai_code: str) -> list[int]:
    """Compute 1-indexed line numbers in ai_code where it differs from reference_code."""
    ref_lines = reference_code.splitlines()
    ai_lines = ai_code.splitlines()
    if not ai_lines:
        return [1]
    matcher = difflib.SequenceMatcher(None, ref_lines, ai_lines)
    changed: list[int] = []
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag == "delete":
            # Deletion point in ai_code: point to the line at j1 (clamped)
            line_no = min(max(1, j1 + 1), len(ai_lines))
            changed.append(line_no)
        else:
            for j in range(j1, j2):
                changed.append(min(max(1, j + 1), len(ai_lines)))
    unique = sorted(set(changed))
    if not unique:
        return [1]
    return unique[:3]


def _make_candidate(
    subconcept: str,
    reference_code: str,
    mutated_lines: list[str],
    description: str,
) -> MutationCandidate | None:
    ai_code = "\n".join(mutated_lines) + ("\n" if reference_code.endswith("\n") else "")
    if ai_code == reference_code:
        return None
    if not ai_code.strip():
        return None
    bug_lines = compute_bug_lines(reference_code, ai_code)
    total = len(ai_code.splitlines())
    if not bug_lines or len(bug_lines) > 3 or any(not (1 <= ln <= total) for ln in bug_lines):
        return None
    meta = SUBCONCEPT_METADATA[subconcept]
    return MutationCandidate(
        subconcept=subconcept,
        subconcept_label=meta["label"],
        bug_class=meta["bug_class"],
        ai_code=ai_code,
        bug_lines=bug_lines,
        description=description,
    )


def _find_function_line_ranges(lines: list[str], language: str) -> list[tuple[str, int, int]]:
    """Return (func_name, start_idx, end_idx_excl) excluding main()."""
    ranges: list[tuple[str, int, int]] = []
    if language == "python":
        fn_starts: list[tuple[str, int]] = []
        for idx, line in enumerate(lines):
            m = re.match(r"^def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", line)
            if m:
                fn_starts.append((m.group(1), idx))
        for k, (name, start) in enumerate(fn_starts):
            end = fn_starts[k + 1][1] if k + 1 < len(fn_starts) else len(lines)
            if name != "main":
                ranges.append((name, start, end))
        return ranges

    # C functions (top-level non-main function definitions)
    fn_starts = []
    for idx, line in enumerate(lines):
        if line and not line[0].isspace() and not line.startswith("#"):
            m = re.match(r"^(?:[A-Za-z_][A-Za-z0-9_*\s]+?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*\{", line)
            if m:
                fn_starts.append((m.group(1), idx))
    for k, (name, start) in enumerate(fn_starts):
        end = fn_starts[k + 1][1] if k + 1 < len(fn_starts) else len(lines)
        if name != "main":
            ranges.append((name, start, end))
    return ranges


def _is_recursive_line(line: str, func_name: str) -> bool:
    return bool(re.search(rf"\b{re.escape(func_name)}\s*\(", line))


def _line_contains_return_block(lines: list[str], if_idx: int, end_idx: int, language: str) -> tuple[int, int] | None:
    """If lines[if_idx] is a short `if (...) return ...;` block, return (start, end_excl) of the block."""
    line = lines[if_idx]
    if language == "python":
        m = re.match(r"^(\s*)if\b.+:\s*$", line)
        if not m:
            return None
        indent = len(m.group(1))
        j = if_idx + 1
        has_return = False
        while j < end_idx:
            nxt = lines[j]
            if not nxt.strip():
                j += 1
                continue
            nxt_indent = len(nxt) - len(nxt.lstrip(" "))
            if nxt_indent <= indent:
                break
            if re.match(r"^\s*return\b", nxt):
                has_return = True
            elif re.match(r"^\s*(?:if|elif|else|for|while)\b", nxt):
                return None
            j += 1
        if has_return and (j - if_idx) <= 4:
            return (if_idx, j)
        return None

    # C single-line or braced return block
    if re.match(r"^\s*if\s*\(.+\)\s*return\b.*;\s*$", line):
        return (if_idx, if_idx + 1)
    if re.match(r"^\s*if\s*\(.+\)\s*\{\s*$", line):
        j = if_idx + 1
        has_return = False
        while j < end_idx and j <= if_idx + 5:
            s = lines[j].strip()
            if s == "}":
                return (if_idx, j + 1) if has_return else None
            if s.startswith("return") or s.startswith("*out_"):
                has_return = True
            j += 1
    return None


def _is_base_case_if(lines: list[str], idx: int, func_name: str, end_idx: int, language: str) -> bool:
    block = _line_contains_return_block(lines, idx, end_idx, language)
    if block is None:
        return False
    body_text = "\n".join(lines[block[0] : block[1]])
    return not _is_recursive_line(body_text, func_name)


# ---------------------------------------------------------------------------
# Sub-concept mutator operators
# ---------------------------------------------------------------------------


def _mutate_base_case_condition(
    lines: list[str], language: str, func_name: str, start: int, end: int, ref_code: str
) -> list[MutationCandidate]:
    out: list[MutationCandidate] = []
    replacements: list[tuple[str, str]] = [
        (" == ", " <= "),
        (" == ", " >= "),
        (" == ", " < "),
        (" == ", " > "),
        (" <= ", " == "),
        (" <= ", " < "),
        (" >= ", " == "),
        (" >= ", " > "),
        (" < ", " <= "),
        (" < ", " == "),
        (" > ", " >= "),
        (" > ", " == "),
    ]
    for idx in range(start + 1, end):
        if not _is_base_case_if(lines, idx, func_name, end, language):
            continue
        line = lines[idx]
        for old, new in replacements:
            if old in line:
                mutated = list(lines)
                mutated[idx] = line.replace(old, new, 1)
                cand = _make_candidate(
                    "base_case_condition",
                    ref_code,
                    mutated,
                    f"Changed base-case condition operator '{old.strip()}' to '{new.strip()}' on line {idx + 1}",
                )
                if cand:
                    out.append(cand)
        # Empty/zero check condition flip
        if language == "python" and re.search(r"\bif\s+not\s+([A-Za-z_][A-Za-z0-9_]*)\s*:", line):
            m = re.search(r"\bif\s+not\s+([A-Za-z_][A-Za-z0-9_]*)\s*:", line)
            var = m.group(1)
            if var not in ("ok", "found"):
                mutated = list(lines)
                mutated[idx] = re.sub(
                    r"\bif\s+not\s+" + re.escape(var) + r"\s*:",
                    f"if len({var}) == 1:",
                    line,
                )
                cand = _make_candidate(
                    "base_case_condition",
                    ref_code,
                    mutated,
                    f"Changed empty base-case check 'not {var}' to 'len({var}) == 1' on line {idx + 1}",
                )
                if cand:
                    out.append(cand)
    return out


def _mutate_base_case_value(
    lines: list[str], language: str, func_name: str, start: int, end: int, ref_code: str
) -> list[MutationCandidate]:
    out: list[MutationCandidate] = []
    for idx in range(start + 1, end):
        if not _is_base_case_if(lines, idx, func_name, end, language):
            continue
        block = _line_contains_return_block(lines, idx, end, language)
        if block is None:
            continue
        for b_idx in range(block[0] + 1, block[1]):
            line = lines[b_idx]
            pairs = [
                (r"\breturn\s+1\b", "return 0", "1", "0"),
                (r"\breturn\s+0\b", "return 1", "0", "1"),
                (r"\breturn\s+-1\b", "return 0", "-1", "0"),
                (r"\breturn\s+True\b", "return False", "True", "False"),
                (r"\breturn\s+False\b", "return True", "False", "True"),
                (r"\breturn\s+n\b", "return 0", "n", "0"),
                (r"\breturn\s+n\b", "return 1", "n", "1"),
                (r"\breturn\s+\(int\)n\b", "return 0", "(int)n", "0"),
                (r"\breturn\s+a\b", "return 0", "a", "0"),
                (r"\breturn\s+b\b", "return 0", "b", "0"),
                (r"\breturn\s+acc\b", "return 0", "acc", "0"),
                (r"\breturn\s+acc\b", "return 1", "acc", "1"),
                (r"\breturn\s+ok\b", "return False" if language == "python" else "return 0", "ok", "False/0"),
                (r"\breturn\s+lo\b", "return 1", "lo", "1"),
                (r"\breturn\s+arr\[l\]", "return 0", "arr[l]", "0"),
                (r"\breturn\s+s\b", 'return ""', "s", '""'),
            ]
            for pat, repl, old_lbl, new_lbl in pairs:
                if re.search(pat, line):
                    mutated = list(lines)
                    mutated[b_idx] = re.sub(pat, repl, line, count=1)
                    cand = _make_candidate(
                        "base_case_value",
                        ref_code,
                        mutated,
                        f"Changed base-case return value '{old_lbl}' to '{new_lbl}' on line {b_idx + 1}",
                    )
                    if cand:
                        out.append(cand)
    return out


_GUARD_RE = re.compile(
    r"(?:not\s+(?:arr|s|digits|ok)|"
    r"len\([^)]+\)\s*<=\s*1|"
    r"\*\w+\s*==\s*'\\0'|"
    r"\w+\[\w+\]\s*==\s*'\\0'|"
    r"(?:n|exp|a|b)\s*(?:==|<=)\s*0|"
    r"(?:l|lo|left)\s*>\s*(?:r|hi|right)|"
    r"idx\s*(?:>=|<)\s*(?:0|n|len\([^)]+\))|"
    r"!ok)"
)


def _mutate_missing_base_case(
    lines: list[str], language: str, func_name: str, start: int, end: int, ref_code: str
) -> list[MutationCandidate]:
    out: list[MutationCandidate] = []
    for idx in range(start + 1, end):
        if not _is_base_case_if(lines, idx, func_name, end, language):
            continue
        block = _line_contains_return_block(lines, idx, end, language)
        if block is None or (block[1] - block[0]) > 3:
            continue
        # Let missing_guard own empty/zero/bounds guard removals unless it is a pure base-case shift
        if not _GUARD_RE.search(lines[idx]):
            mutated = list(lines[: block[0]]) + list(lines[block[1] :])
            cand = _make_candidate(
                "missing_base_case",
                ref_code,
                mutated,
                f"Removed base-case check '{lines[idx].strip()}' near line {idx + 1}",
            )
            if cand:
                out.append(cand)

        # Also try shifting a 0-base-case to 1 (e.g. exp == 0 -> exp == 1, n <= 0 -> n == 1)
        line = lines[idx]
        if re.search(r"\b(exp|n)\s*==\s*0\b", line):
            m2 = list(lines)
            m2[idx] = re.sub(r"\b(exp|n)\s*==\s*0\b", r"\1 == 1", line, count=1)
            cand2 = _make_candidate(
                "missing_base_case",
                ref_code,
                m2,
                f"Replaced zero base case with 1 on line {idx + 1}, leaving 0 unhandled",
            )
            if cand2:
                out.append(cand2)
    return out


def _mutate_recursive_step(
    lines: list[str], language: str, func_name: str, start: int, end: int, ref_code: str
) -> list[MutationCandidate]:
    out: list[MutationCandidate] = []
    step_patterns: list[tuple[str, str, str]] = [
        (r"\bn\s*-\s*1\b", "n", "n - 1 -> n"),
        (r"\bn\s*-\s*1\b", "n - 2", "n - 1 -> n - 2"),
        (r"\bn\s*-\s*2\b", "n - 1", "n - 2 -> n - 1"),
        (r"\bexp\s*-\s*1\b", "exp", "exp - 1 -> exp"),
        (r"\bexp\s*-\s*1\b", "exp - 2", "exp - 1 -> exp - 2"),
        (r"\bl\s*\+\s*1,\s*r\s*-\s*1\b", "l + 1, r", "l + 1, r - 1 -> l + 1, r"),
        (r"\bl\s*\+\s*1,\s*r\s*-\s*1\b", "l, r - 1", "l + 1, r - 1 -> l, r - 1"),
        (r"\bleft\s*\+\s*1,\s*right\s*-\s*1\b", "left + 1, right", "left + 1, right - 1 -> left + 1, right"),
        (r"\bidx\s*\+\s*1\b", "idx", "idx + 1 -> idx"),
        (r"\bidx\s*\+\s*1\b", "idx + 2", "idx + 1 -> idx + 2"),
        (r"\bidx\s*-\s*1\b", "idx", "idx - 1 -> idx"),
        (r"\bidx\s*-\s*1\b", "idx - 2", "idx - 1 -> idx - 2"),
        (r"\bi\s*\+\s*1\b", "i", "i + 1 -> i"),
        (r"\bi\s*\+\s*1\b", "i + 2", "i + 1 -> i + 2"),
        (r"\bstep\s*\+\s*1\b", "step", "step + 1 -> step"),
        (r"\blo\s*\+\s*1\b", "lo", "lo + 1 -> lo"),
        (r"\bn\s*//\s*10\b", "n", "n // 10 -> n"),
        (r"\bn\s*/\s*10\b", "n", "n / 10 -> n"),
        (r"\bexp\s*//\s*2\b", "exp", "exp // 2 -> exp"),
        (r"\bexp\s*/\s*2\b", "exp", "exp / 2 -> exp"),
        (r"\bn\s*//\s*2\b", "n", "n // 2 -> n"),
        (r"\bn\s*/\s*2\b", "n", "n / 2 -> n"),
        (r"\bp\s*\+\s*1\b", "p", "p + 1 -> p"),
        (r"\bp\s*\+\s*1\b", "p + 2", "p + 1 -> p + 2"),
        (r"\bmid\s*-\s*1\b", "mid", "mid - 1 -> mid"),
        (r"\bmid\s*\+\s*1\b", "mid", "mid + 1 -> mid"),
        (r"\ba\s*%\s*b\b", "a - b", "a % b -> a - b"),
        (r"\bb\s*%\s*a\b", "b - a", "b % a -> b - a"),
        (r"\[1:-1\]", "[1:]", "slice [1:-1] -> [1:]"),
        (r"\[1:\]", "[2:]", "slice [1:] -> [2:]"),
        (r"\[1:\]", "[:]", "slice [1:] -> [:]"),
    ]
    for idx in range(start + 1, end):
        line = lines[idx]
        if not _is_recursive_line(line, func_name):
            continue
        for pat, repl, desc in step_patterns:
            if re.search(pat, line):
                mutated = list(lines)
                mutated[idx] = re.sub(pat, repl, line, count=1)
                cand = _make_candidate(
                    "recursive_step",
                    ref_code,
                    mutated,
                    f"Modified recursive step ({desc}) on line {idx + 1}",
                )
                if cand:
                    out.append(cand)
    return out


def _mutate_missing_return(
    lines: list[str], language: str, func_name: str, start: int, end: int, ref_code: str
) -> list[MutationCandidate]:
    if language != "python":
        return []
    out: list[MutationCandidate] = []
    pat = re.compile(rf"^(\s*)return\s+({re.escape(func_name)}\s*\(.+)$")
    for idx in range(start + 1, end):
        m = pat.match(lines[idx])
        if m:
            mutated = list(lines)
            mutated[idx] = f"{m.group(1)}{m.group(2)}"
            cand = _make_candidate(
                "missing_return",
                ref_code,
                mutated,
                f"Dropped 'return' before recursive call to '{func_name}' on line {idx + 1}",
            )
            if cand:
                out.append(cand)
    return out


def _mutate_combine_operator(
    lines: list[str], language: str, func_name: str, start: int, end: int, ref_code: str
) -> list[MutationCandidate]:
    out: list[MutationCandidate] = []
    for idx in range(start + 1, end):
        line = lines[idx]
        stripped = line.strip()
        if stripped.startswith("if ") or stripped.startswith("if("):
            continue
        # Only target lines combining values (returns, assignments, recursive expressions)
        if not (
            stripped.startswith("return ")
            or "=" in stripped
            or _is_recursive_line(line, func_name)
        ):
            continue

        # + <-> *
        if " + " in line:
            mutated = list(lines)
            mutated[idx] = line.replace(" + ", " * ", 1)
            cand = _make_candidate(
                "combine_operator",
                ref_code,
                mutated,
                f"Changed combine operator '+' to '*' on line {idx + 1}",
            )
            if cand:
                out.append(cand)
            mutated2 = list(lines)
            mutated2[idx] = line.replace(" + ", " - ", 1)
            cand2 = _make_candidate(
                "combine_operator",
                ref_code,
                mutated2,
                f"Changed combine operator '+' to '-' on line {idx + 1}",
            )
            if cand2:
                out.append(cand2)

        if " * " in line:
            mutated = list(lines)
            mutated[idx] = line.replace(" * ", " + ", 1)
            cand = _make_candidate(
                "combine_operator",
                ref_code,
                mutated,
                f"Changed combine operator '*' to '+' on line {idx + 1}",
            )
            if cand:
                out.append(cand)

        if language == "python":
            if " and " in line:
                mutated = list(lines)
                mutated[idx] = line.replace(" and ", " or ", 1)
                cand = _make_candidate(
                    "combine_operator",
                    ref_code,
                    mutated,
                    f"Changed boolean combine operator 'and' to 'or' on line {idx + 1}",
                )
                if cand:
                    out.append(cand)
            elif " or " in line:
                mutated = list(lines)
                mutated[idx] = line.replace(" or ", " and ", 1)
                cand = _make_candidate(
                    "combine_operator",
                    ref_code,
                    mutated,
                    f"Changed boolean combine operator 'or' to 'and' on line {idx + 1}",
                )
                if cand:
                    out.append(cand)
        else:
            if " && " in line:
                mutated = list(lines)
                mutated[idx] = line.replace(" && ", " || ", 1)
                cand = _make_candidate(
                    "combine_operator",
                    ref_code,
                    mutated,
                    f"Changed boolean combine operator '&&' to '||' on line {idx + 1}",
                )
                if cand:
                    out.append(cand)
            elif " || " in line:
                mutated = list(lines)
                mutated[idx] = line.replace(" || ", " && ", 1)
                cand = _make_candidate(
                    "combine_operator",
                    ref_code,
                    mutated,
                    f"Changed boolean combine operator '||' to '&&' on line {idx + 1}",
                )
                if cand:
                    out.append(cand)
    return out


def _mutate_comparison_operator(
    lines: list[str], language: str, func_name: str, start: int, end: int, ref_code: str
) -> list[MutationCandidate]:
    out: list[MutationCandidate] = []
    replacements: list[tuple[str, str]] = [
        (" == ", " != "),
        (" == ", " >= "),
        (" == ", " <= "),
        (" != ", " == "),
        (" != ", " < "),
        (" != ", " > "),
        (" < ", " <= "),
        (" <= ", " < "),
        (" > ", " >= "),
        (" >= ", " > "),
        (" < ", " > "),
        (" > ", " < "),
    ]
    for idx in range(start + 1, end):
        if _is_base_case_if(lines, idx, func_name, end, language):
            continue
        line = lines[idx]
        if not any(op in line for op in (" == ", " != ", " < ", " <= ", " > ", " >= ")):
            continue
        for old, new in replacements:
            if old in line:
                mutated = list(lines)
                mutated[idx] = line.replace(old, new, 1)
                cand = _make_candidate(
                    "comparison_operator",
                    ref_code,
                    mutated,
                    f"Changed comparison operator '{old.strip()}' to '{new.strip()}' on line {idx + 1}",
                )
                if cand:
                    out.append(cand)
    return out


def _mutate_off_by_one(
    lines: list[str], language: str, func_name: str, start: int, end: int, ref_code: str
) -> list[MutationCandidate]:
    out: list[MutationCandidate] = []
    patterns: list[tuple[str, str, str]] = [
        (r"\[1:-1\]", "[1:]", "slice [1:-1] -> [1:]"),
        (r"\[1:-1\]", "[:-1]", "slice [1:-1] -> [:-1]"),
        (r"\[1:-1\]", "[0:-1]", "slice [1:-1] -> [0:-1]"),
        (r"\[1:\]", "[2:]", "slice [1:] -> [2:]"),
        (r"\[:mid\]", "[:mid + 1]", "slice [:mid] -> [:mid + 1]"),
        (r"\[mid \+ 1\s*:\]", "[mid:]", "slice [mid + 1:] -> [mid:]"),
        (r"len\((\w+)\)\s*-\s*1", r"len(\1)", "len(x) - 1 -> len(x)"),
        (r"len\((\w+)\)\s*-\s*1", r"len(\1) - 2", "len(x) - 1 -> len(x) - 2"),
        (r"\(int\)strlen\((\w+)\)\s*-\s*1", r"(int)strlen(\1) - 2", "strlen(x) - 1 -> strlen(x) - 2"),
        (r"\(int\)strlen\((\w+)\)\s*-\s*1", r"(int)strlen(\1)", "strlen(x) - 1 -> strlen(x)"),
        (r"\bn\s*-\s*1\b", "n - 2", "n - 1 -> n - 2"),
        (r"\bn\s*-\s*1\b", "n", "n - 1 -> n"),
        (r"\bmid\s*-\s*1\b", "mid", "mid - 1 -> mid"),
        (r"\bmid\s*\+\s*1\b", "mid", "mid + 1 -> mid"),
        (r"\(l \+ r\)\s*//\s*2", "(l + r + 1) // 2", "(l + r) // 2 -> (l + r + 1) // 2"),
        (r"\(l \+ r\)\s*/\s*2", "(l + r + 1) / 2", "(l + r) / 2 -> (l + r + 1) / 2"),
        (r"\bn - mid - 1\b", "n - mid", "n - mid - 1 -> n - mid"),
        (r"arr\[n - 1\]", "arr[n - 2]", "arr[n - 1] -> arr[n - 2]"),
        (r"tokens\[2 : 2 \+ n\]", "tokens[2 : 1 + n]", "slice 2 + n -> 1 + n"),
    ]
    # Scan entire file (excluding imports/headers) so main() call-site bounds like `len(s) - 1` or `n - 1` also mutate
    for idx, line in enumerate(lines):
        if line.strip().startswith(("import ", "from ", "#include")):
            continue
        for pat, repl, desc in patterns:
            if re.search(pat, line):
                mutated = list(lines)
                mutated[idx] = re.sub(pat, repl, line, count=1)
                cand = _make_candidate(
                    "off_by_one",
                    ref_code,
                    mutated,
                    f"Introduced off-by-one bound ({desc}) on line {idx + 1}",
                )
                if cand:
                    out.append(cand)
    return out


def _mutate_missing_guard(
    lines: list[str], language: str, func_name: str, start: int, end: int, ref_code: str
) -> list[MutationCandidate]:
    out: list[MutationCandidate] = []
    for idx in range(start + 1, end):
        line = lines[idx]
        if not _GUARD_RE.search(line):
            continue
        block = _line_contains_return_block(lines, idx, end, language)
        if block is None or (block[1] - block[0]) > 3:
            continue
        mutated = list(lines[: block[0]]) + list(lines[block[1] :])
        cand = _make_candidate(
            "missing_guard",
            ref_code,
            mutated,
            f"Removed edge/empty-input guard '{line.strip()}' near line {idx + 1}",
        )
        if cand:
            out.append(cand)
    return out


_OPERATORS: dict[str, Callable[[list[str], str, str, int, int, str], list[MutationCandidate]]] = {
    "base_case_condition": _mutate_base_case_condition,
    "base_case_value": _mutate_base_case_value,
    "missing_base_case": _mutate_missing_base_case,
    "recursive_step": _mutate_recursive_step,
    "missing_return": _mutate_missing_return,
    "combine_operator": _mutate_combine_operator,
    "comparison_operator": _mutate_comparison_operator,
    "off_by_one": _mutate_off_by_one,
    "missing_guard": _mutate_missing_guard,
}


def generate_mutations(
    reference_code: str,
    language: str,
    subconcepts: tuple[str, ...] = ALL_SUBCONCEPTS,
) -> list[MutationCandidate]:
    """Generate deduplicated single-site mutations across all applicable sub-concepts."""
    lines = reference_code.splitlines()
    func_ranges = _find_function_line_ranges(lines, language)
    if not func_ranges:
        return []

    seen_code: set[tuple[str, str]] = set()
    candidates: list[MutationCandidate] = []

    for subconcept in subconcepts:
        op_fn = _OPERATORS[subconcept]
        if subconcept == "off_by_one":
            # off_by_one scans the whole file once
            raw = op_fn(lines, language, func_ranges[0][0], 0, len(lines), reference_code)
            for cand in raw:
                key = (cand.subconcept, cand.ai_code)
                if key not in seen_code:
                    seen_code.add(key)
                    candidates.append(cand)
            continue

        for func_name, start, end in func_ranges:
            raw = op_fn(lines, language, func_name, start, end, reference_code)
            for cand in raw:
                key = (cand.subconcept, cand.ai_code)
                if key not in seen_code:
                    seen_code.add(key)
                    candidates.append(cand)

    return candidates
