"""Deterministic LeetCode tag & C++17/Python AST/code analyzer mapped onto real Concept Cards."""

from __future__ import annotations

import ast
import re
from typing import Iterable, Sequence

from app.services.pack_loader import load_all_tracks

CORE_CONCEPT_SLUGS: frozenset[str] = frozenset(
    c.slug for pack in load_all_tracks() for c in pack.concepts
)

TAG_TO_CONCEPT_SLUGS: dict[str, tuple[str, ...]] = {
    "array": ("arrays-memory-layout",),
    "matrix": ("arrays-memory-layout",),
    "prefix sum": ("arrays-memory-layout",),
    "string": ("arrays-memory-layout",),
    "hash table": ("hash-maps-and-sets",),
    "counting": ("hash-maps-and-sets",),
    "binary search": ("binary-search",),
    "two pointers": ("two-pointers-sliding-window",),
    "sliding window": ("two-pointers-sliding-window",),
    "stack": ("stacks",),
    "monotonic stack": ("stacks",),
    "queue": ("queues-and-deques",),
    "monotonic queue": ("queues-and-deques",),
    "linked list": ("singly-linked-lists", "pointers-references"),
    "doubly-linked list": ("singly-linked-lists", "pointers-references"),
    "tree": ("binary-trees",),
    "binary tree": ("binary-trees",),
    "binary search tree": ("binary-search-trees",),
    "graph": ("graphs-bfs-dfs",),
    "topological sort": ("graphs-bfs-dfs", "shortest-paths"),
    "breadth-first search": ("graphs-bfs-dfs",),
    "depth-first search": ("graphs-bfs-dfs",),
    "shortest path": ("shortest-paths",),
    "dynamic programming": ("dynamic-programming",),
    "memoization": ("dynamic-programming", "recursion-base-cases"),
    "recursion": ("recursion-base-cases",),
    "sorting": ("sorting-algorithms",),
    "merge sort": ("sorting-algorithms",),
    "quickselect": ("sorting-algorithms",),
    "divide and conquer": ("sorting-algorithms", "recursion-base-cases"),
    "heap (priority queue)": ("heaps-and-priority-queues",),
    "greedy": ("greedy-algorithms",),
    "backtracking": ("backtracking", "recursion-base-cases"),
    "trie": ("tries-and-prefix-trees",),
    "union find": ("disjoint-set-union",),
    "bit manipulation": ("variables-control-flow",),
    "math": ("variables-control-flow",),
    "number theory": ("variables-control-flow",),
    "simulation": ("variables-control-flow",),
}

_CPP_COMMENT_STR_RE = re.compile(
    r"//[^\n]*|/\*[\s\S]*?\*/|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'",
)

_CPP_VAR_DECL_RE = re.compile(
    r"\b(?:int|long|double|float|bool|char|size_t|auto|const)\b"
)
_CPP_LOOP_RE = re.compile(r"\b(?:for|while|do)\b")
_CPP_COND_RE = re.compile(r"\b(?:if|else|switch)\b|\?")
_CPP_POINTER_RE = re.compile(r"\b(?:ListNode|TreeNode)\s*\*|->|(?<![<>&])&\s*[A-Za-z_]")
_CPP_ARRAY_STL_RE = re.compile(r"\b(?:std::)?(?:vector|array|string)\b|\[[^\]]+\]")
_CPP_HASH_STL_RE = re.compile(
    r"\b(?:std::)?(?:unordered_map|unordered_set|map|set)\b"
)
_CPP_STACK_RE = re.compile(r"\b(?:std::)?stack\b")
_CPP_QUEUE_RE = re.compile(r"\b(?:std::)?(?:queue|deque)\b")
_CPP_HEAP_RE = re.compile(r"\b(?:std::)?priority_queue\b")
_CPP_SORT_RE = re.compile(r"\b(?:std::)?(?:stable_)?sort\s*\(")
_CPP_BSEARCH_RE = re.compile(
    r"\b(?:std::)?(?:lower_bound|upper_bound|binary_search)\s*\("
)
_CPP_FUNC_DEF_RE = re.compile(
    r"\b[A-Za-z_][A-Za-z0-9_<>*&\s]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;{}]*\)\s*\{"
)


def map_problem_tags_to_concepts(
    tags: Sequence[str],
    *,
    title: str = "",
    description: str = "",
    valid_slugs: Iterable[str] | None = None,
) -> list[str]:
    """Map LeetCode topic tags & keywords onto existing CodeMon Concept Card slugs."""
    allowed = frozenset(valid_slugs) if valid_slugs is not None else CORE_CONCEPT_SLUGS
    mapped: list[str] = []
    seen: set[str] = set()

    def _add(slug: str) -> None:
        if slug in allowed and slug not in seen:
            seen.add(slug)
            mapped.append(slug)

    for raw_tag in tags or []:
        norm = str(raw_tag).strip().lower()
        for target in TAG_TO_CONCEPT_SLUGS.get(norm, ()):
            _add(target)

    if not mapped:
        text = f"{title} {description}".lower()
        if "binary search" in text:
            _add("binary-search")
        if "linked list" in text or "listnode" in text:
            _add("singly-linked-lists")
        if "tree" in text or "treenode" in text:
            _add("binary-trees")
        if "array" in text or "subarray" in text or "string" in text:
            _add("arrays-memory-layout")
        if not mapped:
            _add("variables-control-flow")

    return mapped


def _strip_cpp_comments_and_strings(code: str) -> str:
    return _CPP_COMMENT_STR_RE.sub(" ", code or "")


def _detect_cpp_concepts(code: str, entry_method: str | None = None) -> list[str]:
    cleaned = _strip_cpp_comments_and_strings(code)
    found: list[str] = []
    seen: set[str] = set()

    def _add(slug: str) -> None:
        if slug not in seen:
            seen.add(slug)
            found.append(slug)

    if _CPP_VAR_DECL_RE.search(cleaned) or _CPP_LOOP_RE.search(cleaned) or _CPP_COND_RE.search(cleaned):
        _add("variables-control-flow")

    defined_funcs = _CPP_FUNC_DEF_RE.findall(cleaned)
    recursive = False
    for fn_name in defined_funcs:
        if fn_name in {"if", "for", "while", "switch", "catch"}:
            continue
        # Count calls beyond the definition header
        call_matches = re.findall(rf"\b{re.escape(fn_name)}\s*\(", cleaned)
        if len(call_matches) >= 2:
            recursive = True
            break
    if not recursive and entry_method:
        call_matches = re.findall(rf"\b{re.escape(entry_method)}\s*\(", cleaned)
        if len(call_matches) >= 2:
            recursive = True

    if recursive:
        _add("recursion-base-cases")
        _add("functions-call-stack")
    elif len([f for f in defined_funcs if f not in {"if", "for", "while", "switch"}]) >= 2:
        _add("functions-call-stack")

    if _CPP_POINTER_RE.search(cleaned):
        _add("pointers-references")
    if _CPP_ARRAY_STL_RE.search(cleaned):
        _add("arrays-memory-layout")
    if _CPP_HASH_STL_RE.search(cleaned):
        _add("hash-maps-and-sets")
    if _CPP_STACK_RE.search(cleaned):
        _add("stacks")
    if _CPP_QUEUE_RE.search(cleaned):
        _add("queues-and-deques")
    if _CPP_HEAP_RE.search(cleaned):
        _add("heaps-and-priority-queues")
    if _CPP_SORT_RE.search(cleaned):
        _add("sorting-algorithms")
    if _CPP_BSEARCH_RE.search(cleaned):
        _add("binary-search")
    if "ListNode" in cleaned:
        _add("singly-linked-lists")
    if "TreeNode" in cleaned:
        _add("binary-trees")

    return found


def _detect_python_concepts(code: str, entry_method: str | None = None) -> list[str]:
    try:
        tree = ast.parse(code or "")
    except SyntaxError:
        return []

    found: list[str] = []
    seen: set[str] = set()

    def _add(slug: str) -> None:
        if slug not in seen:
            seen.add(slug)
            found.append(slug)

    func_names: set[str] = set()
    has_recursion = False
    func_defs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    for fn in func_defs:
        func_names.add(fn.name)
        for child in ast.walk(fn):
            if isinstance(child, ast.Call):
                if isinstance(child.func, ast.Name) and child.func.id == fn.name:
                    has_recursion = True
                elif (
                    isinstance(child.func, ast.Attribute)
                    and isinstance(child.func.value, ast.Name)
                    and child.func.value.id == "self"
                    and child.func.attr == fn.name
                ):
                    has_recursion = True
                elif entry_method and isinstance(child.func, ast.Attribute) and child.func.attr == entry_method:
                    has_recursion = True

    if has_recursion:
        _add("recursion-base-cases")
        _add("functions-call-stack")
    elif len(func_defs) >= 2:
        _add("functions-call-stack")

    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.For, ast.While, ast.If, ast.IfExp)):
            _add("variables-control-flow")
        elif isinstance(node, (ast.List, ast.ListComp, ast.Subscript)):
            _add("arrays-memory-layout")
        elif isinstance(node, (ast.Dict, ast.Set, ast.DictComp, ast.SetComp)):
            _add("hash-maps-and-sets")
        elif isinstance(node, ast.Name):
            if node.id in {"defaultdict", "Counter"}:
                _add("hash-maps-and-sets")
            elif node.id == "deque":
                _add("queues-and-deques")
            elif node.id == "heapq":
                _add("heaps-and-priority-queues")
            elif node.id == "bisect":
                _add("binary-search")
            elif node.id == "ListNode":
                _add("singly-linked-lists")
            elif node.id == "TreeNode":
                _add("binary-trees")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id == "sorted":
                _add("sorting-algorithms")
            elif isinstance(node.func, ast.Attribute):
                if node.func.attr == "sort":
                    _add("sorting-algorithms")
                elif node.func.attr in {"heappush", "heappop", "heapify"}:
                    _add("heaps-and-priority-queues")
                elif node.func.attr in {"bisect_left", "bisect_right", "bisect"}:
                    _add("binary-search")
                elif node.func.attr in {"popleft", "appendleft"}:
                    _add("queues-and-deques")

    return found


def detect_code_concepts(
    code: str,
    *,
    language: str,
    primary_concepts: Sequence[str],
    entry_method: str | None = None,
    valid_slugs: Iterable[str] | None = None,
) -> list[str]:
    """Detect reinforcing CodeMon Concept Card slugs used in submitted C++17 or Python code."""
    allowed = frozenset(valid_slugs) if valid_slugs is not None else CORE_CONCEPT_SLUGS
    primary_set = set(primary_concepts)

    if language == "cpp":
        candidates = _detect_cpp_concepts(code, entry_method=entry_method)
    elif language == "python":
        candidates = _detect_python_concepts(code, entry_method=entry_method)
    else:
        candidates = []

    return [slug for slug in candidates if slug in allowed and slug not in primary_set]
