"""Deterministic AST-based solution-leak guardrail for Socratic Coach responses."""

from __future__ import annotations

import ast
from dataclasses import dataclass
import keyword
import re

import tree_sitter_c as tsc
import tree_sitter_cpp as tscpp
import tree_sitter_java as tsjava
from tree_sitter import Language as TsLanguage, Node, Parser

_C_LANGUAGE = TsLanguage(tsc.language())
_C_PARSER = Parser(_C_LANGUAGE)
_CPP_LANGUAGE = TsLanguage(tscpp.language())
_CPP_PARSER = Parser(_CPP_LANGUAGE)
_JAVA_LANGUAGE = TsLanguage(tsjava.language())
_JAVA_PARSER = Parser(_JAVA_LANGUAGE)

_FENCE_RE = re.compile(r"```([A-Za-z0-9_+-]*)[ \t]*\r?\n(.*?)```", re.DOTALL)
_C_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_C_LINE_COMMENT_RE = re.compile(r"//[^\n]*")
_PY_LINE_COMMENT_RE = re.compile(r"#[^\n]*")
_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+|->|==|!=|<=|>=|&&|\|\||[^\s]")

_C_KEYWORDS = frozenset(
    {
        "auto", "break", "case", "char", "const", "continue", "default", "do",
        "double", "else", "enum", "extern", "float", "for", "goto", "if",
        "inline", "int", "long", "register", "restrict", "return", "short",
        "signed", "sizeof", "static", "struct", "switch", "typedef", "union",
        "unsigned", "void", "volatile", "while", "NULL", "size_t",
    }
)
_CPP_KEYWORDS = _C_KEYWORDS | frozenset(
    {
        "bool", "catch", "class", "constexpr", "delete", "false", "namespace",
        "new", "nullptr", "operator", "private", "protected", "public", "std",
        "template", "this", "throw", "true", "try", "typename", "using",
        "vector", "string", "cin", "cout", "endl", "map", "set", "pair",
    }
)
_JAVA_KEYWORDS = frozenset(
    {
        "abstract", "boolean", "break", "byte", "case", "catch", "char", "class",
        "continue", "default", "do", "double", "else", "enum", "extends", "false",
        "final", "finally", "float", "for", "if", "implements", "import", "int",
        "interface", "long", "new", "null", "package", "private", "protected",
        "public", "return", "short", "static", "super", "switch", "this", "throw",
        "throws", "true", "try", "void", "while", "String", "Integer", "Long",
        "List", "ArrayList", "Map", "HashMap", "Set", "HashSet", "Scanner",
        "System", "Math", "Arrays", "Collections",
    }
)
_PY_KEYWORDS = frozenset(keyword.kwlist) | frozenset(
    {"print", "len", "range", "int", "str", "list", "dict", "set", "input"}
)
_C_STRUCTURAL_NODES = frozenset(
    {
        "if_statement",
        "for_statement",
        "for_range_loop",
        "enhanced_for_statement",
        "while_statement",
        "do_statement",
        "switch_statement",
        "return_statement",
        "pointer_expression",
        "subscript_expression",
        "array_access",
        "assignment_expression",
        "update_expression",
        "binary_expression",
        "call_expression",
        "method_invocation",
        "field_expression",
        "field_access",
        "template_type",
        "generic_type",
    }
)


@dataclass(frozen=True)
class GuardVerdict:
    leaked: bool
    max_similarity: float
    sanitized_text: str


def extract_code_blocks(markdown_text: str) -> list[str]:
    """Extract all fenced code block bodies from markdown text."""
    return [m.group(2) for m in _FENCE_RE.finditer(markdown_text)]


def _strip_comments(code: str, language: str) -> str:
    if language == "python":
        return _PY_LINE_COMMENT_RE.sub("", code)
    no_block = _C_BLOCK_COMMENT_RE.sub("", code)
    return _C_LINE_COMMENT_RE.sub("", no_block)


def _ngrams(tokens: list[str], n: int = 3) -> set[tuple[str, ...]]:
    if not tokens:
        return set()
    if len(tokens) < n:
        return {tuple(tokens)}
    return {tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def _jaccard(a: set[tuple[str, ...]], b: set[tuple[str, ...]]) -> float:
    if not a or not b:
        return 0.0
    union = len(a | b)
    return (len(a & b) / union) if union > 0 else 0.0


def _python_structural_tokens(code: str) -> list[str]:
    cleaned = _strip_comments(code, "python").strip()
    if not cleaned:
        return []
    try:
        tree = ast.parse(cleaned)
        tokens: list[str] = []
        for node in ast.walk(tree):
            ntype = type(node).__name__
            if ntype in ("Load", "Store", "Del", "Module"):
                continue
            if isinstance(node, ast.Name):
                tokens.append(f"Name:{node.id}" if node.id in _PY_KEYWORDS else "Name:_v")
            elif isinstance(node, ast.arg):
                tokens.append("arg:_v")
            elif isinstance(node, ast.FunctionDef):
                tokens.append("FunctionDef:_v")
            elif isinstance(node, ast.Constant):
                tokens.append(f"Const:{type(node.value).__name__}")
            else:
                tokens.append(ntype)
        return tokens
    except SyntaxError:
        raw_tokens = _TOKEN_RE.findall(cleaned)
        return [
            tok
            if (tok in _PY_KEYWORDS or not tok[0].isalpha())
            else "_v"
            for tok in raw_tokens
        ]


def _ts_structural_tokens(code: str, language: str) -> list[str]:
    cleaned = _strip_comments(code, language).strip()
    if not cleaned:
        return []
    src = cleaned.encode("utf-8")
    if language == "cpp":
        parser = _CPP_PARSER
        keywords = _CPP_KEYWORDS
    elif language == "java":
        parser = _JAVA_PARSER
        keywords = _JAVA_KEYWORDS
    else:
        parser = _C_PARSER
        keywords = _C_KEYWORDS

    tree = parser.parse(src)
    tokens: list[str] = []

    def _walk(node: Node) -> None:
        if node.type in ("comment", "line_comment", "block_comment"):
            return
        if node.type in _C_STRUCTURAL_NODES:
            tokens.append(f"N:{node.type}")
        if node.child_count == 0:
            raw = src[node.start_byte : node.end_byte].decode("utf-8", errors="replace").strip()
            if not raw:
                return
            if node.type in ("identifier", "field_identifier", "type_identifier"):
                tokens.append(raw if raw in keywords else "_v")
            elif node.type in (
                "number_literal",
                "decimal_integer_literal",
                "decimal_floating_point_literal",
                "hex_integer_literal",
            ):
                tokens.append("_num")
            elif node.type in (
                "string_literal",
                "char_literal",
                "character_literal",
                "string_fragment",
            ):
                tokens.append("_str")
            else:
                tokens.append(raw)
            return
        for ch in node.children:
            _walk(ch)

    _walk(tree.root_node)
    return tokens


def compute_structural_similarity(
    candidate_code: str,
    reference_solution: str,
    language: str,
) -> float:
    """Compute identifier-normalized AST 3-gram Jaccard similarity between candidate and reference."""
    if not candidate_code.strip() or not reference_solution.strip():
        return 0.0

    if language == "python":
        cand_tokens = _python_structural_tokens(candidate_code)
        ref_tokens = _python_structural_tokens(reference_solution)
    else:
        cand_tokens = _ts_structural_tokens(candidate_code, language)
        ref_tokens = _ts_structural_tokens(reference_solution, language)

    return round(_jaccard(_ngrams(cand_tokens, 3), _ngrams(ref_tokens, 3)), 4)


def _has_verbatim_multiline_body(candidate_code: str, reference_solution: str, language: str) -> bool:
    cand_lines = [
        re.sub(r"\s+", " ", ln).strip()
        for ln in _strip_comments(candidate_code, language).splitlines()
        if ln.strip() and ln.strip() not in {"{", "}", "};"}
    ]
    ref_lines = [
        re.sub(r"\s+", " ", ln).strip()
        for ln in _strip_comments(reference_solution, language).splitlines()
        if ln.strip() and ln.strip() not in {"{", "}", "};"}
    ]
    if len(cand_lines) < 3 or len(ref_lines) < 3:
        return False
    ref_joined = "\n".join(ref_lines)
    for i in range(len(cand_lines) - 2):
        snippet = "\n".join(cand_lines[i : i + 3])
        if len(snippet) >= 36 and snippet in ref_joined:
            return True
    return False


def _guiding_question(error_tag: str | None, question_title: str | None) -> str:
    topic = f" for **{question_title}**" if question_title else ""
    if error_tag in ("null_deref", "memory_corruption"):
        return f"Before rewriting{topic}, what value does your pointer hold right before dereferencing or freeing it?"
    if error_tag == "out_of_bounds":
        return f"Before rewriting{topic}, what is the last valid index on your loop's final iteration?"
    if error_tag == "recursion_or_loop":
        return f"Before rewriting{topic}, which base case or loop-termination invariant stops execution?"
    return f"Before rewriting{topic}, trace the variable/pointer transition on your failing line — what value do you expect after that single step?"


def inspect_coach_response(
    response_text: str,
    reference_solution: str | None,
    language: str,
    threshold: float = 0.58,
    *,
    error_tag: str | None = None,
    question_title: str | None = None,
) -> GuardVerdict:
    """Inspect a Socratic Coach response and redact any fenced block leaking the reference solution."""
    if not response_text or not reference_solution or not reference_solution.strip():
        return GuardVerdict(leaked=False, max_similarity=0.0, sanitized_text=response_text)

    max_sim = 0.0
    leaked = False
    comment_prefix = "#" if language == "python" else "//"
    scaffolding = (
        f"```{language}\n"
        f"{comment_prefix} [CodeMon Guardrail: Solution structure redacted — trace the pointer/condition transition on your current line first]\n"
        f"```\n\n"
        f"{_guiding_question(error_tag, question_title)}"
    )

    def _replace_match(match: re.Match[str]) -> str:
        nonlocal max_sim, leaked
        block_body = match.group(2)
        sim = compute_structural_similarity(block_body, reference_solution, language)
        if sim > max_sim:
            max_sim = sim
        if sim >= threshold or _has_verbatim_multiline_body(block_body, reference_solution, language):
            leaked = True
            return scaffolding
        return match.group(0)

    sanitized = _FENCE_RE.sub(_replace_match, response_text)
    return GuardVerdict(leaked=leaked, max_similarity=round(max_sim, 4), sanitized_text=sanitized)
