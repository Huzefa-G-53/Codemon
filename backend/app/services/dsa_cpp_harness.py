"""C++17 & Python LeetCode-style sandbox driver, serializer, and verdict classifier."""

from __future__ import annotations

import ast
from dataclasses import dataclass
import json
import re
from typing import Any

from app.services.dsa_bank import DsaProblem
from app.services.domain_types import ExecutionResult, TestCaseSpec
from app.services.sandbox_runner import execute_code

_UNORDERED_TOL_FLOAT = 1e-5


@dataclass(frozen=True)
class DsaCaseOutcome:
    case_index: int
    input_str: str
    stdout: str
    actual_output: str
    expected_output: str
    passed: bool
    runtime_ms: int
    error: str | None = None


@dataclass(frozen=True)
class DsaRunResult:
    all_passed: bool
    cases: list[DsaCaseOutcome]
    compile_error: str | None = None


@dataclass(frozen=True)
class DsaSubmitResult:
    verdict: str  # Accepted | Wrong Answer | Time Limit Exceeded | Runtime Error | Compile Error
    passed: bool
    runtime_ms: int
    tests_passed: int
    tests_total: int
    error_tag: str | None
    failing_detail: str | None
    stdout: str


def _normalize_py_literal_text(raw: str) -> str:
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


def parse_input_values(input_str: str, param_names: list[str]) -> dict[str, Any]:
    text = (input_str or "").strip()
    if not text:
        return {}
    norm = _normalize_py_literal_text(text)
    call_node = ast.parse(f"__f({norm})", mode="eval").body
    if not isinstance(call_node, ast.Call):
        raise ValueError(f"Invalid testcase input format: {input_str!r}")
    parsed: dict[str, Any] = {}
    for kw in call_node.keywords:
        if kw.arg is None:
            raise ValueError(f"Invalid keyword input: {input_str!r}")
        parsed[kw.arg] = ast.literal_eval(kw.value)
    if not parsed and len(call_node.args) == len(param_names):
        for name, arg_node in zip(param_names, call_node.args):
            parsed[name] = ast.literal_eval(arg_node)
    if set(parsed.keys()) != set(param_names):
        raise ValueError(
            f"Input keys {sorted(parsed.keys())} do not match expected {sorted(param_names)}"
        )
    return parsed


def parse_expected_value(output_str: str, canonical_ret: str) -> Any:
    raw = (output_str or "").strip()
    norm = _normalize_py_literal_text(raw)
    try:
        return ast.literal_eval(norm)
    except Exception:
        if canonical_ret == "str":
            return raw
        raise


def _encode_value_lines(val: Any, canonical_type: str, lines: list[str]) -> None:
    if canonical_type == "int":
        lines.append(str(int(val)))
    elif canonical_type == "float":
        lines.append(repr(float(val)))
    elif canonical_type == "bool":
        lines.append("1" if bool(val) else "0")
    elif canonical_type == "str":
        s = str(val)
        lines.append(f"{len(s)}\n{s}")
    elif canonical_type == "list_int":
        arr = list(val)
        lines.append(str(len(arr)))
        lines.append(" ".join(str(int(x)) for x in arr))
    elif canonical_type == "list_float":
        arr = list(val)
        lines.append(str(len(arr)))
        lines.append(" ".join(repr(float(x)) for x in arr))
    elif canonical_type == "list_bool":
        arr = list(val)
        lines.append(str(len(arr)))
        lines.append(" ".join("1" if bool(x) else "0" for x in arr))
    elif canonical_type == "list_str":
        arr = list(val)
        lines.append(str(len(arr)))
        for item in arr:
            s = str(item)
            lines.append(f"{len(s)}\n{s}")
    elif canonical_type == "list_list_int":
        arr = list(val)
        lines.append(str(len(arr)))
        for row in arr:
            r_list = list(row)
            lines.append(str(len(r_list)))
            lines.append(" ".join(str(int(x)) for x in r_list))
    elif canonical_type == "list_list_str":
        arr = list(val)
        lines.append(str(len(arr)))
        for row in arr:
            r_list = list(row)
            lines.append(str(len(r_list)))
            for item in r_list:
                s = str(item)
                lines.append(f"{len(s)}\n{s}")
    elif canonical_type == "list_node":
        arr = [] if val is None else list(val)
        lines.append(str(len(arr)))
        lines.append(" ".join(str(int(x)) for x in arr))
    elif canonical_type == "list_list_node":
        arr = list(val)
        lines.append(str(len(arr)))
        for sub in arr:
            s_arr = [] if sub is None else list(sub)
            lines.append(str(len(s_arr)))
            lines.append(" ".join(str(int(x)) for x in s_arr))
    elif canonical_type == "tree_node":
        arr = [] if val is None else list(val)
        lines.append(str(len(arr)))
        lines.append(" ".join("null" if x is None else str(int(x)) for x in arr))
    else:
        raise ValueError(f"Unsupported canonical type: {canonical_type}")


def _build_cpp_stdin(
    sig: dict[str, Any],
    cases: list[dict[str, str]],
    *,
    include_expected: bool,
) -> str:
    params = sig["params"]
    param_names = [p["name"] for p in params]
    ret_type = sig["return_canonical"]
    lines: list[str] = [str(len(cases))]
    for case in cases:
        parsed_in = parse_input_values(case["input"], param_names)
        for p in params:
            _encode_value_lines(parsed_in[p["name"]], p["canonical_type"], lines)
        if include_expected:
            exp_val = parse_expected_value(case["output"], ret_type)
            _encode_value_lines(exp_val, ret_type, lines)
    return "\n".join(lines) + "\n"


_CPP_COMMON_HELPERS = r"""
#include <algorithm>
#include <chrono>
#include <climits>
#include <cmath>
#include <deque>
#include <functional>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <numeric>
#include <queue>
#include <set>
#include <sstream>
#include <stack>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>
using namespace std;

inline string _read_next_line_raw() {
    string s;
    getline(cin, s);
    if (!s.empty() && s.back() == '\r') s.pop_back();
    return s;
}
inline int _rd_int() { return stoi(_read_next_line_raw()); }
inline double _rd_float() { return stod(_read_next_line_raw()); }
inline bool _rd_bool() { return _read_next_line_raw() == "1"; }
inline string _rd_str() {
    int n = stoi(_read_next_line_raw());
    string out(n, '\0');
    if (n > 0) cin.read(&out[0], n);
    string dummy;
    getline(cin, dummy);
    return out;
}
inline vector<int> _rd_list_int() {
    int n = stoi(_read_next_line_raw());
    string line = _read_next_line_raw();
    vector<int> v; v.reserve(n);
    if (n > 0) {
        istringstream iss(line);
        int x;
        for (int i = 0; i < n && (iss >> x); ++i) v.push_back(x);
    }
    return v;
}
inline vector<double> _rd_list_float() {
    int n = stoi(_read_next_line_raw());
    string line = _read_next_line_raw();
    vector<double> v; v.reserve(n);
    if (n > 0) {
        istringstream iss(line);
        double x;
        for (int i = 0; i < n && (iss >> x); ++i) v.push_back(x);
    }
    return v;
}
inline vector<bool> _rd_list_bool() {
    int n = stoi(_read_next_line_raw());
    string line = _read_next_line_raw();
    vector<bool> v; v.reserve(n);
    if (n > 0) {
        istringstream iss(line);
        int x;
        for (int i = 0; i < n && (iss >> x); ++i) v.push_back(x != 0);
    }
    return v;
}
inline vector<string> _rd_list_str() {
    int n = stoi(_read_next_line_raw());
    vector<string> v; v.reserve(n);
    for (int i = 0; i < n; ++i) v.push_back(_rd_str());
    return v;
}
inline vector<vector<int>> _rd_list_list_int() {
    int n = stoi(_read_next_line_raw());
    vector<vector<int>> v; v.reserve(n);
    for (int i = 0; i < n; ++i) v.push_back(_rd_list_int());
    return v;
}
inline vector<vector<string>> _rd_list_list_str() {
    int n = stoi(_read_next_line_raw());
    vector<vector<string>> v; v.reserve(n);
    for (int i = 0; i < n; ++i) v.push_back(_rd_list_str());
    return v;
}
"""

_CPP_STRUCT_HELPERS = r"""
struct ListNode {
    int val;
    ListNode *next;
    ListNode() : val(0), next(nullptr) {}
    ListNode(int x) : val(x), next(nullptr) {}
    ListNode(int x, ListNode *next) : val(x), next(next) {}
};
struct TreeNode {
    int val;
    TreeNode *left;
    TreeNode *right;
    TreeNode() : val(0), left(nullptr), right(nullptr) {}
    TreeNode(int x) : val(x), left(nullptr), right(nullptr) {}
    TreeNode(int x, TreeNode *left, TreeNode *right) : val(x), left(left), right(right) {}
};
"""

_CPP_NODE_IO_HELPERS = r"""
inline ListNode* _rd_list_node() {
    vector<int> vals = _rd_list_int();
    if (vals.empty()) return nullptr;
    ListNode dummy(0);
    ListNode* cur = &dummy;
    for (int v : vals) {
        cur->next = new ListNode(v);
        cur = cur->next;
    }
    return dummy.next;
}
inline vector<ListNode*> _rd_list_list_node() {
    int n = stoi(_read_next_line_raw());
    vector<ListNode*> v; v.reserve(n);
    for (int i = 0; i < n; ++i) v.push_back(_rd_list_node());
    return v;
}
inline TreeNode* _rd_tree_node() {
    int n = stoi(_read_next_line_raw());
    string line = _read_next_line_raw();
    if (n <= 0) return nullptr;
    istringstream iss(line);
    vector<string> toks; toks.reserve(n);
    string tok;
    while (iss >> tok) toks.push_back(tok);
    if (toks.empty() || toks[0] == "null") return nullptr;
    TreeNode* root = new TreeNode(stoi(toks[0]));
    queue<TreeNode*> q;
    q.push(root);
    size_t idx = 1;
    while (!q.empty() && idx < toks.size()) {
        TreeNode* node = q.front(); q.pop();
        if (idx < toks.size() && toks[idx] != "null") {
            node->left = new TreeNode(stoi(toks[idx]));
            q.push(node->left);
        }
        idx++;
        if (idx < toks.size() && toks[idx] != "null") {
            node->right = new TreeNode(stoi(toks[idx]));
            q.push(node->right);
        }
        idx++;
    }
    return root;
}
inline string _json_str(const string& s) {
    string o = "\"";
    for (unsigned char c : s) {
        if (c == '"') o += "\\\"";
        else if (c == '\\') o += "\\\\";
        else if (c == '\n') o += "\\n";
        else if (c == '\r') o += "\\r";
        else if (c == '\t') o += "\\t";
        else o.push_back((char)c);
    }
    o.push_back('"');
    return o;
}
inline string _ser_int(int v) { return to_string(v); }
inline string _ser_float(double v) {
    ostringstream oss; oss << setprecision(10) << v; return oss.str();
}
inline string _ser_bool(bool v) { return v ? "true" : "false"; }
inline string _ser_str(const string& v) { return _json_str(v); }
inline string _ser_list_int(const vector<int>& v) {
    string o = "[";
    for (size_t i = 0; i < v.size(); ++i) { if (i) o += ", "; o += to_string(v[i]); }
    return o + "]";
}
inline string _ser_list_float(const vector<double>& v) {
    string o = "[";
    for (size_t i = 0; i < v.size(); ++i) { if (i) o += ", "; o += _ser_float(v[i]); }
    return o + "]";
}
inline string _ser_list_bool(const vector<bool>& v) {
    string o = "[";
    for (size_t i = 0; i < v.size(); ++i) { if (i) o += ", "; o += (v[i] ? "true" : "false"); }
    return o + "]";
}
inline string _ser_list_str(const vector<string>& v) {
    string o = "[";
    for (size_t i = 0; i < v.size(); ++i) { if (i) o += ", "; o += _json_str(v[i]); }
    return o + "]";
}
inline string _ser_list_list_int(const vector<vector<int>>& v) {
    string o = "[";
    for (size_t i = 0; i < v.size(); ++i) { if (i) o += ", "; o += _ser_list_int(v[i]); }
    return o + "]";
}
inline string _ser_list_list_str(const vector<vector<string>>& v) {
    string o = "[";
    for (size_t i = 0; i < v.size(); ++i) { if (i) o += ", "; o += _ser_list_str(v[i]); }
    return o + "]";
}
inline vector<int> _list_to_vec(ListNode* head) {
    vector<int> out;
    int guard = 0;
    while (head && guard++ < 100000) { out.push_back(head->val); head = head->next; }
    return out;
}
inline string _ser_list_node(ListNode* head) {
    if (!head) return "[]";
    return _ser_list_int(_list_to_vec(head));
}
inline string _ser_tree_node(TreeNode* root) {
    if (!root) return "[]";
    vector<string> vals;
    queue<TreeNode*> q;
    q.push(root);
    int guard = 0;
    while (!q.empty() && guard++ < 50000) {
        TreeNode* cur = q.front(); q.pop();
        if (cur) {
            vals.push_back(to_string(cur->val));
            q.push(cur->left);
            q.push(cur->right);
        } else {
            vals.push_back("null");
        }
    }
    while (!vals.empty() && vals.back() == "null") vals.pop_back();
    string o = "[";
    for (size_t i = 0; i < vals.size(); ++i) { if (i) o += ", "; o += vals[i]; }
    return o + "]";
}
inline bool _eq_val(int a, int b, bool) { return a == b; }
inline bool _eq_val(double a, double b, bool) { return fabs(a - b) <= 1e-5 * max(1.0, fabs(b)); }
inline bool _eq_val(bool a, bool b, bool) { return a == b; }
inline bool _eq_val(const string& a, const string& b, bool) { return a == b; }
inline bool _eq_val(vector<int> a, vector<int> b, bool unord) {
    if (unord) { sort(a.begin(), a.end()); sort(b.begin(), b.end()); }
    return a == b;
}
inline bool _eq_val(const vector<double>& a, const vector<double>& b, bool) {
    if (a.size() != b.size()) return false;
    for (size_t i = 0; i < a.size(); ++i) if (!_eq_val(a[i], b[i], false)) return false;
    return true;
}
inline bool _eq_val(const vector<bool>& a, const vector<bool>& b, bool) { return a == b; }
inline bool _eq_val(vector<string> a, vector<string> b, bool unord) {
    if (unord) { sort(a.begin(), a.end()); sort(b.begin(), b.end()); }
    return a == b;
}
inline bool _eq_val(vector<vector<int>> a, vector<vector<int>> b, bool unord) {
    if (unord) {
        for (auto& r : a) sort(r.begin(), r.end());
        for (auto& r : b) sort(r.begin(), r.end());
        sort(a.begin(), a.end()); sort(b.begin(), b.end());
    }
    return a == b;
}
inline bool _eq_val(vector<vector<string>> a, vector<vector<string>> b, bool unord) {
    if (unord) {
        for (auto& r : a) sort(r.begin(), r.end());
        for (auto& r : b) sort(r.begin(), r.end());
        sort(a.begin(), a.end()); sort(b.begin(), b.end());
    }
    return a == b;
}
inline bool _eq_list_node(ListNode* a, ListNode* b) {
    return _list_to_vec(a) == _list_to_vec(b);
}
inline bool _eq_tree_node(TreeNode* a, TreeNode* b) {
    if (!a && !b) return true;
    if (!a || !b || a->val != b->val) return false;
    return _eq_tree_node(a->left, b->left) && _eq_tree_node(a->right, b->right);
}
"""


def _build_cpp_driver(problem: DsaProblem, user_code: str, *, mode: str) -> str:
    sig = problem.signature_meta
    params = sig["params"]
    ret_canon = sig["return_canonical"]
    ret_cpp = sig["return_cpp"]
    method = sig["method_name"]
    unordered = "true" if sig.get("unordered_output") else "false"

    arg_reads = "\n        ".join(
        f"{p['cpp_type']} arg_{idx} = _rd_{p['canonical_type']}();"
        for idx, p in enumerate(params)
    )
    arg_pass = ", ".join(f"arg_{idx}" for idx in range(len(params)))

    if mode == "submit":
        exp_read = f"{ret_cpp} _exp = _rd_{ret_canon}();"
        if ret_canon == "list_node":
            eq_expr = "_eq_list_node(_ret, _exp)"
        elif ret_canon == "tree_node":
            eq_expr = "_eq_tree_node(_ret, _exp)"
        else:
            eq_expr = f"_eq_val(_ret, _exp, {unordered})"
        loop_body = f"""
        {arg_reads}
        {exp_read}
        ostringstream _uout;
        streambuf* _orig = cout.rdbuf(_uout.rdbuf());
        auto _t0 = chrono::steady_clock::now();
        {ret_cpp} _ret = _sol.{method}({arg_pass});
        auto _t1 = chrono::steady_clock::now();
        cout.rdbuf(_orig);
        long long _us = chrono::duration_cast<chrono::microseconds>(_t1 - _t0).count();
        _total_us += _us;
        if ({eq_expr}) {{
            _passed += 1;
        }} else {{
            string _out_s = _uout.str();
            if (_out_s.size() > 1500) _out_s.resize(1500);
            string _act_s = _ser_{ret_canon}(_ret);
            if (_act_s.size() > 512) _act_s.resize(512);
            string _exp_s = _ser_{ret_canon}(_exp);
            if (_exp_s.size() > 512) _exp_s.resize(512);
            cout << "__CM_FAIL__:" << _ci << ":" << _us << "\\n";
            cout << "__CM_STDOUT__:" << _json_str(_out_s) << "\\n";
            cout << "__CM_ACT__:" << _act_s << "\\n";
            cout << "__CM_EXP__:" << _exp_s << "\\n";
            break;
        }}
        """
    else:
        loop_body = f"""
        {arg_reads}
        ostringstream _uout;
        streambuf* _orig = cout.rdbuf(_uout.rdbuf());
        auto _t0 = chrono::steady_clock::now();
        {ret_cpp} _ret = _sol.{method}({arg_pass});
        auto _t1 = chrono::steady_clock::now();
        cout.rdbuf(_orig);
        long long _us = chrono::duration_cast<chrono::microseconds>(_t1 - _t0).count();
        string _out_s = _uout.str();
        if (_out_s.size() > 2000) _out_s.resize(2000);
        string _act_s = _ser_{ret_canon}(_ret);
        cout << "__CM_CASE__:" << _ci << ":" << _us << ":" << _json_str(_out_s) << "\\n";
        cout << "__CM_RET__:" << _act_s << "\\n";
        """

    has_user_listnode = bool(re.search(r"^\s*struct\s+ListNode\b", user_code, re.M))
    has_user_treenode = bool(re.search(r"^\s*struct\s+TreeNode\b", user_code, re.M))
    struct_defs = _CPP_STRUCT_HELPERS
    if has_user_listnode:
        struct_defs = struct_defs.replace("struct ListNode {", "#if 0\nstruct ListNode {").replace(
            "ListNode(int x, ListNode *next) : val(x), next(next) {}\n};",
            "ListNode(int x, ListNode *next) : val(x), next(next) {}\n};\n#endif",
        )
    if has_user_treenode:
        struct_defs = struct_defs.replace("struct TreeNode {", "#if 0\nstruct TreeNode {").replace(
            "TreeNode(int x, TreeNode *left, TreeNode *right) : val(x), left(left), right(right) {}\n};",
            "TreeNode(int x, TreeNode *left, TreeNode *right) : val(x), left(left), right(right) {}\n};\n#endif",
        )

    return (
        f"{_CPP_COMMON_HELPERS}\n"
        f"{struct_defs}\n"
        f"{_CPP_NODE_IO_HELPERS}\n"
        f"{user_code}\n\n"
        "int main() {\n"
        "    ios::sync_with_stdio(false);\n"
        "    cin.tie(nullptr);\n"
        "    int _n = _rd_int();\n"
        "    Solution _sol;\n"
        "    int _passed = 0;\n"
        "    long long _total_us = 0;\n"
        "    for (int _ci = 0; _ci < _n; ++_ci) {\n"
        f"        {loop_body}\n"
        "    }\n"
        '    cout << "__CM_SUM__:" << _passed << ":" << _n << ":" << _total_us << "\\n";\n'
        "    return 0;\n"
        "}\n"
    )


def _canonical_py_val(val: Any, canonical_type: str) -> Any:
    if canonical_type == "list_node":
        return [] if val is None else val
    if canonical_type == "tree_node":
        return [] if val is None else val
    return val


def _py_values_equal(actual: Any, expected: Any, canonical_ret: str, unordered: bool) -> bool:
    if canonical_ret == "float":
        try:
            return abs(float(actual) - float(expected)) <= _UNORDERED_TOL_FLOAT * max(1.0, abs(float(expected)))
        except Exception:
            return False
    if canonical_ret == "list_float":
        if not isinstance(actual, list) or not isinstance(expected, list) or len(actual) != len(expected):
            return False
        return all(_py_values_equal(a, b, "float", False) for a, b in zip(actual, expected))
    if canonical_ret in ("list_node", "tree_node"):
        return (actual or []) == (expected or [])
    if unordered:
        if canonical_ret in ("list_int", "list_str") and isinstance(actual, list) and isinstance(expected, list):
            return sorted(actual) == sorted(expected)
        if canonical_ret in ("list_list_int", "list_list_str") and isinstance(actual, list) and isinstance(expected, list):
            return sorted(sorted(r) for r in actual) == sorted(sorted(r) for r in expected)
    return actual == expected


def _build_python_driver(problem: DsaProblem, user_code: str, *, mode: str) -> str:
    sig = problem.signature_meta
    params = sig["params"]
    ret_canon = sig["return_canonical"]
    method = sig["method_name"]
    unordered = bool(sig.get("unordered_output"))

    return f"""import contextlib
import io
import json
import sys
import time
{problem.prompt_preamble}

sys.setrecursionlimit(20000)

{user_code}

def _from_canon(val, ctype):
    if ctype == "list_node":
        return list_node(val or [])
    if ctype == "list_list_node":
        return [list_node(x or []) for x in (val or [])]
    if ctype == "tree_node":
        return tree_node(val or [])
    return val

def _to_canon(val, ctype):
    if ctype == "list_node":
        out = []
        guard = 0
        while val is not None and guard < 100000:
            out.append(val.val)
            val = val.next
            guard += 1
        return out
    if ctype == "tree_node":
        if val is None:
            return []
        from collections import deque
        out = []
        q = deque([val])
        guard = 0
        while q and guard < 50000:
            cur = q.popleft()
            guard += 1
            if cur is not None:
                out.append(cur.val)
                q.append(cur.left)
                q.append(cur.right)
            else:
                out.append(None)
        while out and out[-1] is None:
            out.pop()
        return out
    return val

def _py_eq(a, b, ctype, unord):
    if ctype == "float":
        try:
            return abs(float(a) - float(b)) <= 1e-5 * max(1.0, abs(float(b)))
        except Exception:
            return False
    if ctype == "list_float":
        return isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and all(_py_eq(x, y, "float", False) for x, y in zip(a, b))
    if unord:
        if ctype in ("list_int", "list_str") and isinstance(a, list) and isinstance(b, list):
            return sorted(a) == sorted(b)
        if ctype in ("list_list_int", "list_list_str") and isinstance(a, list) and isinstance(b, list):
            return sorted(sorted(r) for r in a) == sorted(sorted(r) for r in b)
    return a == b

_payload = json.loads(sys.stdin.read())
_sol = Solution()
_fn = getattr(_sol, {json.dumps(method)})
_passed = 0
_total_us = 0
_param_types = {json.dumps([p["canonical_type"] for p in params])}
_ret_canon = {repr(ret_canon)}
_unordered = {repr(bool(unordered))}
_mode = {repr(mode)}

for _ci, _case in enumerate(_payload):
    _args = [_from_canon(v, t) for v, t in zip(_case["args"], _param_types)]
    _buf = io.StringIO()
    _t0 = time.perf_counter()
    with contextlib.redirect_stdout(_buf):
        _ret_raw = _fn(*_args)
    _us = int((time.perf_counter() - _t0) * 1_000_000)
    _total_us += _us
    _ret_c = _to_canon(_ret_raw, _ret_canon)
    if _mode == "run":
        print(f"__CM_CASE__:{{_ci}}:{{_us}}:{{json.dumps(_buf.getvalue()[:2000])}}")
        print(f"__CM_RET__:{{json.dumps(_ret_c)}}")
    else:
        _exp_c = _case["expected"]
        if _py_eq(_ret_c, _exp_c, _ret_canon, _unordered):
            _passed += 1
        else:
            print(f"__CM_FAIL__:{{_ci}}:{{_us}}")
            print(f"__CM_STDOUT__:{{json.dumps(_buf.getvalue()[:1500])}}")
            print(f"__CM_ACT__:{{json.dumps(_ret_c)[:512]}}")
            print(f"__CM_EXP__:{{json.dumps(_exp_c)[:512]}}")
            break
print(f"__CM_SUM__:{{_passed}}:{{len(_payload)}}:{{_total_us}}")
"""


def _build_python_stdin(sig: dict[str, Any], cases: list[dict[str, str]], *, include_expected: bool) -> str:
    params = sig["params"]
    param_names = [p["name"] for p in params]
    ret_canon = sig["return_canonical"]
    payload = []
    for case in cases:
        parsed_in = parse_input_values(case["input"], param_names)
        row: dict[str, Any] = {
            "args": [_canonical_py_val(parsed_in[p["name"]], p["canonical_type"]) for p in params]
        }
        if include_expected:
            row["expected"] = _canonical_py_val(
                parse_expected_value(case["output"], ret_canon), ret_canon
            )
        payload.append(row)
    return json.dumps(payload)


def _format_display_val(val: Any, canonical_type: str) -> str:
    if canonical_type == "bool":
        return "true" if val else "false"
    if canonical_type in ("list_node", "tree_node") and val is None:
        return "[]"
    return json.dumps(val)


def _classify_runtime_error(stderr: str, timed_out: bool, compile_phase: bool) -> str:
    if compile_phase:
        return "compile_error"
    if timed_out:
        return "tle"
    low = (stderr or "").lower()
    if "recursionerror" in low or "maximum recursion depth" in low or "stack overflow" in low:
        return "recursion_limit"
    if "nullptr" in low or "null pointer" in low or "nullpointer" in low or "nonetype" in low:
        return "null_deref"
    if "out_of_range" in low or "indexerror" in low or "out of bounds" in low or "heap-buffer-overflow" in low:
        return "out_of_bounds"
    if "segmentation fault" in low or "sigsegv" in low or "access violation" in low or "139" in low:
        return "segfault"
    return "runtime_error"


async def evaluate_custom_cases_expected(
    problem: DsaProblem, custom_inputs: list[str]
) -> list[dict[str, str]]:
    """Compute reference expected outputs for user-supplied custom inputs without leaking code."""
    cases = [{"input": inp} for inp in custom_inputs]
    driver = _build_python_driver(problem, problem.reference_solution, mode="run")
    stdin_payload = _build_python_stdin(problem.signature_meta, cases, include_expected=False)
    exec_res = await execute_code(
        language="python",
        source_code=driver,
        test_cases=[TestCaseSpec(stdin=stdin_payload, expected_stdout="")],
        time_limit_ms=3000,
        memory_limit_mb=192,
        sanitize=False,
    )
    if exec_res.exit_code != 0 or exec_res.timed_out:
        raise ValueError(exec_res.stderr or "Failed to evaluate custom testcase against reference")
    stdout_text = exec_res.test_results[0].actual_stdout if exec_res.test_results else exec_res.stdout
    ret_canon = problem.signature_meta["return_canonical"]
    rets: list[str] = []
    for line in stdout_text.splitlines():
        if line.startswith("__CM_RET__:"):
            raw = line[len("__CM_RET__:") :]
            parsed = json.loads(raw)
            rets.append(_format_display_val(parsed, ret_canon))
    if len(rets) != len(cases):
        raise ValueError("Custom testcase did not produce expected count of outputs")
    return [{"input": inp, "output": out} for inp, out in zip(custom_inputs, rets)]


async def run_dsa_sample_cases(
    problem: DsaProblem,
    *,
    language: str,
    code: str,
    custom_cases: list[dict[str, str]] | None = None,
) -> DsaRunResult:
    """Execute sample (or custom) test cases in sandbox_runner without mutating telemetry/Elo."""
    if custom_cases:
        try:
            cases_to_run = await evaluate_custom_cases_expected(
                problem, [str(c["input"]) for c in custom_cases]
            )
        except Exception as exc:
            return DsaRunResult(
                all_passed=False,
                cases=[
                    DsaCaseOutcome(
                        case_index=0,
                        input_str=str(custom_cases[0].get("input", "")),
                        stdout="",
                        actual_output="",
                        expected_output="",
                        passed=False,
                        runtime_ms=0,
                        error=str(exc),
                    )
                ],
            )
    else:
        cases_to_run = list(problem.input_output[:3])

    sig = problem.signature_meta
    ret_canon = sig["return_canonical"]
    unordered = bool(sig.get("unordered_output"))
    time_limit_ms = 2000 if language == "cpp" else 4000

    try:
        if language == "cpp":
            driver = _build_cpp_driver(problem, code, mode="run")
            stdin_payload = _build_cpp_stdin(sig, cases_to_run, include_expected=False)
        else:
            driver = _build_python_driver(problem, code, mode="run")
            stdin_payload = _build_python_stdin(sig, cases_to_run, include_expected=False)
    except Exception as exc:
        return DsaRunResult(
            all_passed=False,
            cases=[
                DsaCaseOutcome(
                    case_index=idx,
                    input_str=c["input"],
                    stdout="",
                    actual_output="",
                    expected_output=c.get("output", ""),
                    passed=False,
                    runtime_ms=0,
                    error=f"Invalid testcase input: {exc}",
                )
                for idx, c in enumerate(cases_to_run)
            ],
        )

    exec_res: ExecutionResult = await execute_code(
        language="cpp" if language == "cpp" else "python",
        source_code=driver,
        test_cases=[TestCaseSpec(stdin=stdin_payload, expected_stdout="")],
        time_limit_ms=time_limit_ms,
        memory_limit_mb=256,
        sanitize=False,
    )

    if exec_res.phase == "compile":
        return DsaRunResult(
            all_passed=False,
            compile_error=exec_res.stderr or "Compilation failed",
            cases=[
                DsaCaseOutcome(
                    case_index=idx,
                    input_str=c["input"],
                    stdout="",
                    actual_output="",
                    expected_output=_format_display_val(
                        parse_expected_value(c["output"], ret_canon), ret_canon
                    ),
                    passed=False,
                    runtime_ms=0,
                    error=exec_res.stderr or "Compile Error",
                )
                for idx, c in enumerate(cases_to_run)
            ],
        )

    if exec_res.timed_out or exec_res.exit_code != 0:
        err_msg = "Time Limit Exceeded" if exec_res.timed_out else (exec_res.stderr or f"Runtime Error (exit {exec_res.exit_code})")
        return DsaRunResult(
            all_passed=False,
            cases=[
                DsaCaseOutcome(
                    case_index=idx,
                    input_str=c["input"],
                    stdout="",
                    actual_output="",
                    expected_output=_format_display_val(
                        parse_expected_value(c["output"], ret_canon), ret_canon
                    ),
                    passed=False,
                    runtime_ms=exec_res.runtime_ms,
                    error=err_msg,
                )
                for idx, c in enumerate(cases_to_run)
            ],
        )

    raw_out = exec_res.test_results[0].actual_stdout if exec_res.test_results else exec_res.stdout
    parsed_cases: dict[int, tuple[str, int, str]] = {}
    cur_idx: int | None = None
    cur_us = 0
    cur_stdout = ""
    for line in raw_out.splitlines():
        if line.startswith("__CM_CASE__:"):
            _, i_s, us_s, out_json = line.split(":", 3)
            cur_idx = int(i_s)
            cur_us = int(us_s)
            cur_stdout = str(json.loads(out_json))
        elif line.startswith("__CM_RET__:") and cur_idx is not None:
            ret_raw = line[len("__CM_RET__:") :]
            parsed_cases[cur_idx] = (cur_stdout, cur_us, ret_raw)
            cur_idx = None

    outcomes: list[DsaCaseOutcome] = []
    for idx, c in enumerate(cases_to_run):
        exp_val = parse_expected_value(c["output"], ret_canon)
        exp_disp = _format_display_val(exp_val, ret_canon)
        if idx not in parsed_cases:
            outcomes.append(
                DsaCaseOutcome(
                    case_index=idx,
                    input_str=c["input"],
                    stdout="",
                    actual_output="",
                    expected_output=exp_disp,
                    passed=False,
                    runtime_ms=0,
                    error="No output emitted for case",
                )
            )
            continue
        c_stdout, c_us, ret_json = parsed_cases[idx]
        try:
            act_val = json.loads(ret_json)
            act_disp = _format_display_val(act_val, ret_canon)
            passed = _py_values_equal(act_val, exp_val, ret_canon, unordered)
        except Exception:
            act_disp = ret_json
            passed = False
        outcomes.append(
            DsaCaseOutcome(
                case_index=idx,
                input_str=c["input"],
                stdout=c_stdout,
                actual_output=act_disp,
                expected_output=exp_disp,
                passed=passed,
                runtime_ms=max(1, round(c_us / 1000.0)),
                error=None if passed else "Wrong Answer",
            )
        )

    return DsaRunResult(
        all_passed=bool(outcomes) and all(o.passed for o in outcomes),
        cases=outcomes,
    )


async def submit_dsa_all_cases(
    problem: DsaProblem,
    *,
    language: str,
    code: str,
) -> DsaSubmitResult:
    """Grade user C++17 or Python Solution against all test cases in sandbox_runner."""
    cases = list(problem.input_output)
    total = len(cases)
    sig = problem.signature_meta
    time_limit_ms = 2000 if language == "cpp" else 4000

    if language == "cpp":
        driver = _build_cpp_driver(problem, code, mode="submit")
        stdin_payload = _build_cpp_stdin(sig, cases, include_expected=True)
    else:
        driver = _build_python_driver(problem, code, mode="submit")
        stdin_payload = _build_python_stdin(sig, cases, include_expected=True)

    exec_res: ExecutionResult = await execute_code(
        language="cpp" if language == "cpp" else "python",
        source_code=driver,
        test_cases=[TestCaseSpec(stdin=stdin_payload, expected_stdout="")],
        time_limit_ms=time_limit_ms,
        memory_limit_mb=256,
        sanitize=False,
    )

    if exec_res.phase == "compile":
        return DsaSubmitResult(
            verdict="Compile Error",
            passed=False,
            runtime_ms=exec_res.runtime_ms,
            tests_passed=0,
            tests_total=total,
            error_tag="compile_error",
            failing_detail=(exec_res.stderr or "Compilation error")[:1200],
            stdout="",
        )

    if exec_res.timed_out:
        return DsaSubmitResult(
            verdict="Time Limit Exceeded",
            passed=False,
            runtime_ms=time_limit_ms,
            tests_passed=0,
            tests_total=total,
            error_tag="tle",
            failing_detail=f"Exceeded {time_limit_ms}ms execution limit.",
            stdout="",
        )

    if exec_res.exit_code != 0:
        err_tag = _classify_runtime_error(exec_res.stderr, False, False)
        return DsaSubmitResult(
            verdict="Runtime Error",
            passed=False,
            runtime_ms=exec_res.runtime_ms,
            tests_passed=0,
            tests_total=total,
            error_tag=err_tag,
            failing_detail=(exec_res.stderr or f"Process exited with code {exec_res.exit_code}")[:1200],
            stdout="",
        )

    raw_out = exec_res.test_results[0].actual_stdout if exec_res.test_results else exec_res.stdout
    fail_idx: int | None = None
    fail_stdout = ""
    fail_act = ""
    fail_exp = ""
    passed_count = 0
    total_us = 0

    for line in raw_out.splitlines():
        if line.startswith("__CM_FAIL__:"):
            parts = line.split(":", 2)
            fail_idx = int(parts[1])
        elif line.startswith("__CM_STDOUT__:"):
            fail_stdout = str(json.loads(line[len("__CM_STDOUT__:") :]))
        elif line.startswith("__CM_ACT__:"):
            fail_act = line[len("__CM_ACT__:") :]
        elif line.startswith("__CM_EXP__:"):
            fail_exp = line[len("__CM_EXP__:") :]
        elif line.startswith("__CM_SUM__:"):
            _, p_s, _, us_s = line.split(":", 3)
            passed_count = int(p_s)
            total_us = int(us_s)

    runtime_ms = max(1, round(total_us / 1000.0)) if total_us > 0 else max(1, exec_res.runtime_ms)
    if fail_idx is not None:
        failing_input = cases[fail_idx]["input"] if 0 <= fail_idx < total else ""
        return DsaSubmitResult(
            verdict="Wrong Answer",
            passed=False,
            runtime_ms=runtime_ms,
            tests_passed=passed_count,
            tests_total=total,
            error_tag="logic_mismatch",
            failing_detail=f"Case {fail_idx + 1} failed ({failing_input}): expected {fail_exp}, got {fail_act}",
            stdout=fail_stdout,
        )

    if passed_count == total and total > 0:
        return DsaSubmitResult(
            verdict="Accepted",
            passed=True,
            runtime_ms=runtime_ms,
            tests_passed=passed_count,
            tests_total=total,
            error_tag=None,
            failing_detail=None,
            stdout="",
        )

    return DsaSubmitResult(
        verdict="Runtime Error",
        passed=False,
        runtime_ms=runtime_ms,
        tests_passed=passed_count,
        tests_total=total,
        error_tag="runtime_error",
        failing_detail="Execution terminated without completing all test cases.",
        stdout=fail_stdout,
    )
