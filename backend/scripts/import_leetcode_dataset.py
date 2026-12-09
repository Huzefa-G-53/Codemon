"""Idempotent importer building the 250-problem C++17/Python Arena DSA bank from newfacade/LeetCodeDataset."""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from datasets import load_dataset  # noqa: E402
from app.services.dsa_concept_mapper import map_problem_tags_to_concepts  # noqa: E402

DB_PATH = BACKEND_ROOT / "content" / "arena" / "dsa_bank.sqlite"

TYPE_MAP: dict[str, tuple[str, str, bool]] = {
    # py_type -> (canonical_type, cpp_type, pass_by_ref)
    "int": ("int", "int", False),
    "float": ("float", "double", False),
    "bool": ("bool", "bool", False),
    "str": ("str", "string", False),
    "List[int]": ("list_int", "vector<int>", True),
    "List[float]": ("list_float", "vector<double>", True),
    "List[bool]": ("list_bool", "vector<bool>", True),
    "List[str]": ("list_str", "vector<string>", True),
    "List[List[int]]": ("list_list_int", "vector<vector<int>>", True),
    "List[List[str]]": ("list_list_str", "vector<vector<string>>", True),
    "Optional[ListNode]": ("list_node", "ListNode*", False),
    "ListNode": ("list_node", "ListNode*", False),
    "'ListNode'": ("list_node", "ListNode*", False),
    "Optional[TreeNode]": ("tree_node", "TreeNode*", False),
    "TreeNode": ("tree_node", "TreeNode*", False),
    "'TreeNode'": ("tree_node", "TreeNode*", False),
    "List[Optional[ListNode]]": ("list_list_node", "vector<ListNode*>", True),
    "List[ListNode]": ("list_list_node", "vector<ListNode*>", True),
}

UNORDERED_SLUGS: frozenset[str] = frozenset(
    {
        "two-sum",
        "3sum",
        "4sum",
        "group-anagrams",
        "subsets",
        "subsets-ii",
        "permutations",
        "permutations-ii",
        "combination-sum",
        "combination-sum-ii",
        "combinations",
        "letter-combinations-of-a-phone-number",
        "top-k-frequent-elements",
        "find-all-anagrams-in-a-string",
    }
)

LISTNODE_COMMENT = (
    "/**\n"
    " * Definition for singly-linked list.\n"
    " * struct ListNode {\n"
    " *     int val;\n"
    " *     ListNode *next;\n"
    " *     ListNode() : val(0), next(nullptr) {}\n"
    " *     ListNode(int x) : val(x), next(nullptr) {}\n"
    " *     ListNode(int x, ListNode *next) : val(x), next(next) {}\n"
    " * };\n"
    " */\n"
)

TREENODE_COMMENT = (
    "/**\n"
    " * Definition for a binary tree node.\n"
    " * struct TreeNode {\n"
    " *     int val;\n"
    " *     TreeNode *left;\n"
    " *     TreeNode *right;\n"
    " *     TreeNode() : val(0), left(nullptr), right(nullptr) {}\n"
    " *     TreeNode(int x) : val(x), left(nullptr), right(nullptr) {}\n"
    " *     TreeNode(int x, TreeNode *left, TreeNode *right) : val(x), left(left), right(right) {}\n"
    " * };\n"
    " */\n"
)


def _normalize_py_literal_text(raw: str) -> str:
    # Convert JSON null/true/false outside strings safely for ast.literal_eval
    out: list[str] = []
    i = 0
    n = len(raw)
    in_str: str | None = None
    while i < n:
        ch = raw[i]
        if in_str is not None:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(raw[i + 1])
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if raw.startswith("null", i) and (i == 0 or not raw[i - 1].isalnum()) and (i + 4 == n or not raw[i + 4].isalnum()):
            out.append("None")
            i += 4
            continue
        if raw.startswith("true", i) and (i == 0 or not raw[i - 1].isalnum()) and (i + 4 == n or not raw[i + 4].isalnum()):
            out.append("True")
            i += 4
            continue
        if raw.startswith("false", i) and (i == 0 or not raw[i - 1].isalnum()) and (i + 5 == n or not raw[i + 5].isalnum()):
            out.append("False")
            i += 5
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def parse_input_assignments(input_str: str, expected_names: list[str]) -> dict[str, Any] | None:
    """Parse LeetCode input strings like 'nums = [3,3], target = 6' into typed Python values."""
    text = (input_str or "").strip()
    if not text:
        return {} if not expected_names else None
    norm = _normalize_py_literal_text(text)
    try:
        call_node = ast.parse(f"__f({norm})", mode="eval").body
        if not isinstance(call_node, ast.Call):
            return None
        parsed: dict[str, Any] = {}
        for kw in call_node.keywords:
            if kw.arg is None:
                return None
            parsed[kw.arg] = ast.literal_eval(kw.value)
        if not parsed and len(call_node.args) == len(expected_names):
            for name, arg_node in zip(expected_names, call_node.args):
                parsed[name] = ast.literal_eval(arg_node)
        if set(parsed.keys()) != set(expected_names):
            return None
        return parsed
    except Exception:
        return None


def parse_output_literal(output_str: str, canonical_ret: str) -> tuple[bool, Any]:
    raw = (output_str or "").strip()
    if not raw:
        return False, None
    norm = _normalize_py_literal_text(raw)
    try:
        val = ast.literal_eval(norm)
    except Exception:
        if canonical_ret == "str":
            return True, raw
        return False, None
    if val is None and canonical_ret not in ("list_node", "tree_node"):
        return False, None
    return True, val


def _fits_type(val: Any, canonical_type: str) -> bool:
    def _is_int32(x: Any) -> bool:
        return isinstance(x, int) and not isinstance(x, bool) and -(2**31) <= x <= (2**31 - 1)

    if canonical_type == "int":
        return _is_int32(val)
    if canonical_type == "float":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if canonical_type == "bool":
        return isinstance(val, bool)
    if canonical_type == "str":
        return isinstance(val, str)
    if canonical_type == "list_int":
        return isinstance(val, list) and all(_is_int32(x) for x in val)
    if canonical_type == "list_float":
        return isinstance(val, list) and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in val)
    if canonical_type == "list_bool":
        return isinstance(val, list) and all(isinstance(x, bool) for x in val)
    if canonical_type == "list_str":
        return isinstance(val, list) and all(isinstance(x, str) for x in val)
    if canonical_type == "list_list_int":
        return isinstance(val, list) and all(isinstance(row, list) and all(_is_int32(x) for x in row) for row in val)
    if canonical_type == "list_list_str":
        return isinstance(val, list) and all(isinstance(row, list) and all(isinstance(x, str) for x in row) for row in val)
    if canonical_type == "list_node":
        return val is None or (isinstance(val, list) and all(_is_int32(x) for x in val))
    if canonical_type == "list_list_node":
        return isinstance(val, list) and all(
            sub is None or (isinstance(sub, list) and all(_is_int32(x) for x in sub))
            for sub in val
        )
    if canonical_type == "tree_node":
        return val is None or (isinstance(val, list) and all(x is None or _is_int32(x) for x in val))
    return False


def _cpp_default_return(canonical_ret: str) -> str:
    defaults = {
        "int": "0",
        "float": "0.0",
        "bool": "false",
        "str": '""',
        "list_node": "nullptr",
        "tree_node": "nullptr",
    }
    return defaults.get(canonical_ret, "{}")


def extract_signature(starter_code: str, entry_point: str) -> dict[str, Any] | None:
    try:
        mod = ast.parse((starter_code or "") + "\n        pass\n")
    except SyntaxError:
        return None
    classes = [n for n in mod.body if isinstance(n, ast.ClassDef)]
    if len(classes) != 1 or classes[0].name != "Solution":
        return None
    methods = [n for n in classes[0].body if isinstance(n, ast.FunctionDef)]
    if len(methods) != 1:
        return None
    fn = methods[0]
    if entry_point != f"Solution().{fn.name}":
        return None
    if not fn.returns:
        return None
    ret_py = ast.unparse(fn.returns)
    if ret_py not in TYPE_MAP:
        return None
    ret_canon, ret_cpp, _ = TYPE_MAP[ret_py]

    params: list[dict[str, Any]] = []
    for arg in fn.args.args[1:]:
        if not arg.annotation:
            return None
        py_ann = ast.unparse(arg.annotation)
        if py_ann not in TYPE_MAP:
            return None
        c_type, cpp_type, by_ref = TYPE_MAP[py_ann]
        params.append(
            {
                "name": arg.arg,
                "py_type": py_ann,
                "canonical_type": c_type,
                "cpp_type": cpp_type,
                "by_ref": by_ref,
            }
        )
    return {
        "method_name": fn.name,
        "return_py_type": ret_py,
        "return_canonical": ret_canon,
        "return_cpp": ret_cpp,
        "params": params,
    }


def build_cpp_starter(sig: dict[str, Any]) -> str:
    used_types = {p["canonical_type"] for p in sig["params"]} | {sig["return_canonical"]}
    prefix = ""
    if "list_node" in used_types or "list_list_node" in used_types:
        prefix += LISTNODE_COMMENT
    if "tree_node" in used_types:
        prefix += TREENODE_COMMENT
    arg_list = ", ".join(
        f"{p['cpp_type']}{'&' if p['by_ref'] else ''} {p['name']}" for p in sig["params"]
    )
    ret_default = _cpp_default_return(sig["return_canonical"])
    return (
        f"{prefix}"
        "class Solution {\n"
        "public:\n"
        f"    {sig['return_cpp']} {sig['method_name']}({arg_list}) {{\n"
        f"        return {ret_default};\n"
        "    }\n"
        "};\n"
    )


def format_title(slug: str) -> str:
    acronyms = {"ii": "II", "iii": "III", "iv": "IV", "bst": "BST", "lru": "LRU", "dfs": "DFS", "bfs": "BFS"}
    words = []
    for part in slug.split("-"):
        low = part.lower()
        words.append(acronyms.get(low, part.capitalize()))
    return " ".join(words)


def build_dsa_bank(target_db: Path = DB_PATH) -> dict[str, int]:
    ds = load_dataset("newfacade/LeetCodeDataset")
    all_rows = list(ds["train"]) + list(ds["test"])
    all_rows.sort(key=lambda r: (int(r.get("question_id") or 10**9), str(r.get("task_id") or "")))

    quotas = {"easy": 100, "medium": 100, "hard": 50}
    selected: list[dict[str, Any]] = []
    counts = {"easy": 0, "medium": 0, "hard": 0}
    seen_slugs: set[str] = set()

    for row in all_rows:
        if all(counts[d] >= quotas[d] for d in quotas):
            break
        diff = str(row.get("difficulty") or "").strip().lower()
        if diff not in quotas or counts[diff] >= quotas[diff]:
            continue

        slug = str(row.get("task_id") or "").strip()
        qid = row.get("question_id")
        starter_py = str(row.get("starter_code") or "").rstrip()
        entry_point = str(row.get("entry_point") or "").strip()
        test_harness = str(row.get("test") or "").strip()
        prompt_preamble = str(row.get("prompt") or "").strip()
        ref_sol = str(row.get("completion") or "").strip()
        desc = str(row.get("problem_description") or "").strip()
        raw_io = row.get("input_output") or []
        if not slug or slug in seen_slugs or qid is None or not starter_py or not test_harness or not ref_sol or not desc:
            continue
        if "int main(" in desc.lower() or "interactive problem" in desc.lower() or "read from custom" in desc.lower():
            continue

        sig = extract_signature(starter_py, entry_point)
        if sig is None:
            continue

        param_names = [p["name"] for p in sig["params"]]
        clean_io: list[dict[str, str]] = []
        for case in raw_io:
            in_str = str(case.get("input") or "")
            out_str = str(case.get("output") or "")
            parsed_in = parse_input_assignments(in_str, param_names)
            if parsed_in is None:
                continue
            if not all(_fits_type(parsed_in[p["name"]], p["canonical_type"]) for p in sig["params"]):
                continue
            ok_out, parsed_out = parse_output_literal(out_str, sig["return_canonical"])
            if not ok_out or not _fits_type(parsed_out, sig["return_canonical"]):
                continue
            clean_io.append({"input": in_str, "output": out_str})

        if len(clean_io) < 3:
            continue

        tags = [str(t) for t in (row.get("tags") or []) if str(t).strip()]
        mapped_concepts = map_problem_tags_to_concepts(tags, title=format_title(slug), description=desc)
        sig["unordered_output"] = slug in UNORDERED_SLUGS

        # Clean python starter with explicit pass body so Monaco shows runnable stub
        py_starter_lines = starter_py.splitlines()
        if py_starter_lines and py_starter_lines[-1].strip().startswith("def "):
            py_starter = starter_py + "\n        pass\n"
        else:
            py_starter = starter_py + ("\n        pass\n" if starter_py.endswith(":") else "\n")

        selected.append(
            {
                "slug": slug,
                "question_id": int(qid),
                "title": format_title(slug),
                "difficulty": diff,
                "tags": json.dumps(tags),
                "mapped_concept_slugs": json.dumps(mapped_concepts),
                "problem_description": desc,
                "starter_code": py_starter,
                "cpp_starter_code": build_cpp_starter(sig),
                "signature_meta": json.dumps(sig),
                "prompt_preamble": prompt_preamble,
                "entry_point": entry_point,
                "test_harness": test_harness,
                "input_output": json.dumps(clean_io),
                "reference_solution": ref_sol,
                "explanation": str(row.get("response") or "").strip(),
            }
        )
        seen_slugs.add(slug)
        counts[diff] += 1

    target_db.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = target_db.with_suffix(".sqlite.tmp")
    if tmp_db.exists():
        tmp_db.unlink()

    conn = sqlite3.connect(str(tmp_db))
    try:
        conn.execute(
            """
            CREATE TABLE dsa_problems (
                slug TEXT PRIMARY KEY,
                question_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                difficulty TEXT NOT NULL,
                tags TEXT NOT NULL,
                mapped_concept_slugs TEXT NOT NULL,
                problem_description TEXT NOT NULL,
                starter_code TEXT NOT NULL,
                cpp_starter_code TEXT NOT NULL,
                signature_meta TEXT NOT NULL,
                prompt_preamble TEXT NOT NULL,
                entry_point TEXT NOT NULL,
                test_harness TEXT NOT NULL,
                input_output TEXT NOT NULL,
                reference_solution TEXT NOT NULL,
                explanation TEXT NOT NULL
            )
            """
        )
        conn.executemany(
            """
            INSERT INTO dsa_problems (
                slug, question_id, title, difficulty, tags, mapped_concept_slugs,
                problem_description, starter_code, cpp_starter_code, signature_meta,
                prompt_preamble, entry_point, test_harness, input_output,
                reference_solution, explanation
            ) VALUES (
                :slug, :question_id, :title, :difficulty, :tags, :mapped_concept_slugs,
                :problem_description, :starter_code, :cpp_starter_code, :signature_meta,
                :prompt_preamble, :entry_point, :test_harness, :input_output,
                :reference_solution, :explanation
            )
            """,
            selected,
        )
        conn.execute("CREATE INDEX idx_dsa_difficulty ON dsa_problems(difficulty)")
        conn.execute("CREATE INDEX idx_dsa_question_id ON dsa_problems(question_id)")
        conn.execute("CREATE UNIQUE INDEX idx_dsa_slug ON dsa_problems(slug)")
        conn.commit()
    finally:
        conn.close()

    if target_db.exists():
        target_db.unlink()
    tmp_db.replace(target_db)
    return {**counts, "total": len(selected)}


if __name__ == "__main__":
    summary = build_dsa_bank()
    print(json.dumps(summary, indent=2))
    assert summary == {"easy": 100, "medium": 100, "hard": 50, "total": 250}, summary
