import asyncio
import py_compile
import subprocess
import tempfile
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import settings
from app.core.database import async_session_factory
from app.models.cognitive import LearnerBktState
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.models.user import User
from app.services.bkt_engine import default_error_counts
from app.services.domain_types import Language, TestCaseSpec
from app.services.sandbox_runner import execute_code

SEED_CONCEPTS = [
    {
        "slug": "variables-control-flow",
        "title": "Variables, Types & Control Flow",
        "description": "Conditionals, loops, variable scoping, and primitive type boundaries.",
        "difficulty_tier": 1,
        "mastery_threshold": 0.80,
        "bkt_p_l0": 0.25,
        "bkt_p_t": 0.08,
        "bkt_p_g": 0.15,
        "bkt_p_s": 0.10,
        "youtube_playlist_id": None,
        "youtube_video_id": None,
        "video_title": None,
        "concept_type": "foundational_logic",
        "overview_md": (
            "Variables bind names to typed storage locations, while control flow "
            "(conditionals and loops) directs which statements execute and how state "
            "evolves step by step. Mastering explicit initialization, loop invariants, "
            "and boundary conditions prevents off-by-one bugs and uninitialized reads "
            "before tackling functions or memory manipulation."
        ),
    },
    {
        "slug": "functions-call-stack",
        "title": "Functions & Call Stack Frames",
        "description": "Function invocation, pass-by-value vs pass-by-reference, and stack frame lifetimes.",
        "difficulty_tier": 1,
        "mastery_threshold": 0.80,
        "bkt_p_l0": 0.25,
        "bkt_p_t": 0.08,
        "bkt_p_g": 0.15,
        "bkt_p_s": 0.10,
        "youtube_playlist_id": None,
        "youtube_video_id": None,
        "video_title": None,
        "concept_type": "foundational_logic",
        "overview_md": (
            "Every function call pushes an isolated stack frame holding its parameters "
            "and local variables, which is popped when the function returns. Understanding "
            "pass-by-value copying versus sharing references clarifies why local "
            "reassignments stay scoped and prepares you for recursion and pointer parameters."
        ),
    },
    {
        "slug": "arrays-memory-layout",
        "title": "Arrays & Contiguous Memory Layout",
        "description": "Zero-indexed addressing, boundary validation, and linear traversal patterns.",
        "difficulty_tier": 2,
        "mastery_threshold": 0.80,
        "bkt_p_l0": 0.25,
        "bkt_p_t": 0.08,
        "bkt_p_g": 0.15,
        "bkt_p_s": 0.10,
        "youtube_playlist_id": None,
        "youtube_video_id": None,
        "video_title": None,
        "concept_type": "memory_and_pointers",
        "overview_md": (
            "Arrays store elements contiguously in memory so index `i` maps directly to "
            "`base_address + i * element_size` in O(1) time. Valid indices always span "
            "`0` through `N - 1`; guarding empty inputs (`N = 0`) and loop bounds prevents "
            "out-of-bounds reads and buffer overflows."
        ),
    },
    {
        "slug": "pointers-references",
        "title": "Pointers, Addresses & Dereferencing",
        "description": "Memory addresses, pointer arithmetic, null safety, and aliasing.",
        "difficulty_tier": 2,
        "mastery_threshold": 0.80,
        "bkt_p_l0": 0.25,
        "bkt_p_t": 0.08,
        "bkt_p_g": 0.15,
        "bkt_p_s": 0.10,
        "youtube_playlist_id": None,
        "youtube_video_id": None,
        "video_title": None,
        "concept_type": "memory_and_pointers",
        "overview_md": (
            "A pointer holds a memory address rather than a raw value: `&x` yields `x`'s "
            "address, and `*p` dereferences the value stored at `p`. Pointers enable in-place "
            "mutation across functions and dynamic structures, provided you always guard "
            "against `NULL` and invalid pointer arithmetic."
        ),
    },
    {
        "slug": "recursion-base-cases",
        "title": "Recursion & Base Case Termination",
        "description": "Self-referential problem decomposition, base-case guards, and stack overflow prevention.",
        "difficulty_tier": 3,
        "mastery_threshold": 0.80,
        "bkt_p_l0": 0.25,
        "bkt_p_t": 0.08,
        "bkt_p_g": 0.15,
        "bkt_p_s": 0.10,
        "youtube_playlist_id": None,
        "youtube_video_id": None,
        "video_title": None,
        "concept_type": "recursive_abstraction",
        "overview_md": (
            "Recursion solves a problem by reducing it to smaller self-similar subproblems "
            "until reaching a trivial base case. Every recursive call allocates a new stack "
            "frame; without a reachable base case and strictly shrinking state, the call "
            "stack overflows."
        ),
    },
    {
        "slug": "singly-linked-lists",
        "title": "Singly Linked Lists & Node Manipulation",
        "description": "Dynamic node linking, head/tail pointer updates, and safe traversal without losing references.",
        "difficulty_tier": 3,
        "mastery_threshold": 0.80,
        "bkt_p_l0": 0.25,
        "bkt_p_t": 0.08,
        "bkt_p_g": 0.15,
        "bkt_p_s": 0.10,
        "youtube_playlist_id": None,
        "youtube_video_id": None,
        "video_title": None,
        "concept_type": "pointer_data_structures",
        "overview_md": (
            "A singly linked list chains heap-allocated nodes where each node stores a value "
            "and a `next` pointer. Unlike arrays, nodes need not be contiguous, making pointer "
            "rewiring O(1) once positioned—provided you save `cur->next` before mutating links "
            "and check for `NULL` before dereferencing."
        ),
    },
]

SEED_PREREQUISITE_EDGES: list[tuple[str, str]] = [
    ("variables-control-flow", "functions-call-stack"),
    ("variables-control-flow", "arrays-memory-layout"),
    ("functions-call-stack", "recursion-base-cases"),
    ("arrays-memory-layout", "pointers-references"),
    ("pointers-references", "singly-linked-lists"),
]

SEED_QUESTIONS: list[dict[str, object]] = [
    {
        "id": "variables-control-flow-q1",
        "concept_slug": "variables-control-flow",
        "title": "Even Sum Accumulator",
        "difficulty": 1,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Given an integer `N` followed by `N` integers, compute and print the sum of all even integers.\n\n"
            "## Input Format\n"
            "Line 1: integer `N` (`N >= 0`). If `N = 0`, no array elements follow.\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print a single integer: the sum of the even numbers (`0` when `N = 0` or no even numbers exist)."
        ),
        "starter_code_json": {
            "python": (
                "import sys\n\n"
                "def solve() -> None:\n"
                "    data = sys.stdin.read().split()\n"
                "    if not data:\n"
                "        return\n"
                "    n = int(data[0])\n"
                "    # TODO: sum even integers\n"
                "    print(0)\n\n"
                "if __name__ == '__main__':\n"
                "    solve()\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1) return 0;\n"
                "    // TODO: read n integers and sum even values\n"
                "    printf(\"0\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "import sys\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "if not data or data[0] == 0:\n"
                "    print(0)\n"
                "else:\n"
                "    n = data[0]\n"
                "    print(sum(x for x in data[1:1 + n] if x % 2 == 0))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"0\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int total = 0;\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        int v = 0;\n"
                "        if (scanf(\"%d\", &v) == 1 && v % 2 == 0) {\n"
                "            total += v;\n"
                "        }\n"
                "    }\n"
                "    printf(\"%d\\n\", total);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "5\n1 2 3 4 5\n", "expected_stdout": "6\n", "is_hidden": False},
            {"stdin": "0\n", "expected_stdout": "0\n", "is_hidden": False},
            {"stdin": "4\n-2 3 -4 7\n", "expected_stdout": "-6\n", "is_hidden": True},
        ],
    },
    {
        "id": "variables-control-flow-q2",
        "concept_slug": "variables-control-flow",
        "title": "Collatz Step Counter",
        "difficulty": 2,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Given a positive integer `n`, repeatedly apply `n = n / 2` if `n` is even, or `n = 3 * n + 1` if `n` is odd, until `n == 1`. Count the steps.\n\n"
            "## Input Format\n"
            "A single positive integer `n` (`n >= 1`).\n\n"
            "## Output Format\n"
            "Print a single integer: the number of steps to reach `1` (`0` if `n == 1`)."
        ),
        "starter_code_json": {
            "python": (
                "n = int(input().strip())\n"
                "# TODO: count steps to reach 1\n"
                "print(0)\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    long long n = 1;\n"
                "    if (scanf(\"%lld\", &n) != 1) return 0;\n"
                "    // TODO: count steps to reach 1\n"
                "    printf(\"0\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "n = int(input().strip())\n"
                "steps = 0\n"
                "while n != 1:\n"
                "    n = n // 2 if n % 2 == 0 else 3 * n + 1\n"
                "    steps += 1\n"
                "print(steps)\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    long long n = 1;\n"
                "    if (scanf(\"%lld\", &n) != 1) return 0;\n"
                "    int steps = 0;\n"
                "    while (n != 1) {\n"
                "        n = (n % 2 == 0) ? (n / 2) : (3 * n + 1);\n"
                "        steps++;\n"
                "    }\n"
                "    printf(\"%d\\n\", steps);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "1\n", "expected_stdout": "0\n", "is_hidden": False},
            {"stdin": "6\n", "expected_stdout": "8\n", "is_hidden": False},
            {"stdin": "19\n", "expected_stdout": "20\n", "is_hidden": True},
        ],
    },
    {
        "id": "functions-call-stack-q1",
        "concept_slug": "functions-call-stack",
        "title": "Clamp Value Helper",
        "difficulty": 1,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Write a function `clamp(val, lo, hi)` that returns `lo` if `val < lo`, `hi` if `val > hi`, and `val` otherwise.\n\n"
            "## Input Format\n"
            "Three space-separated integers: `val lo hi` (`lo <= hi`).\n\n"
            "## Output Format\n"
            "Print the clamped integer."
        ),
        "starter_code_json": {
            "python": (
                "def clamp(val: int, lo: int, hi: int) -> int:\n"
                "    # TODO: clamp val between lo and hi\n"
                "    return val\n\n"
                "v, lo, hi = map(int, input().split())\n"
                "print(clamp(v, lo, hi))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int clamp(int val, int lo, int hi) {\n"
                "    // TODO: clamp val between lo and hi\n"
                "    return val;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int v, lo, hi;\n"
                "    if (scanf(\"%d %d %d\", &v, &lo, &hi) != 3) return 0;\n"
                "    printf(\"%d\\n\", clamp(v, lo, hi));\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "def clamp(val: int, lo: int, hi: int) -> int:\n"
                "    if val < lo:\n"
                "        return lo\n"
                "    if val > hi:\n"
                "        return hi\n"
                "    return val\n\n"
                "v, lo, hi = map(int, input().split())\n"
                "print(clamp(v, lo, hi))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int clamp(int val, int lo, int hi) {\n"
                "    if (val < lo) return lo;\n"
                "    if (val > hi) return hi;\n"
                "    return val;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int v, lo, hi;\n"
                "    if (scanf(\"%d %d %d\", &v, &lo, &hi) != 3) return 0;\n"
                "    printf(\"%d\\n\", clamp(v, lo, hi));\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "15 0 10\n", "expected_stdout": "10\n", "is_hidden": False},
            {"stdin": "-5 0 10\n", "expected_stdout": "0\n", "is_hidden": False},
            {"stdin": "7 0 10\n", "expected_stdout": "7\n", "is_hidden": True},
        ],
    },
    {
        "id": "functions-call-stack-q2",
        "concept_slug": "functions-call-stack",
        "title": "GCD via Euclidean Function",
        "difficulty": 2,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Implement `gcd(a, b)` using the Euclidean algorithm and print the greatest common divisor of `a` and `b`.\n\n"
            "## Input Format\n"
            "Two space-separated non-negative integers `a` and `b` (not both zero).\n\n"
            "## Output Format\n"
            "Print a single integer: `gcd(a, b)`."
        ),
        "starter_code_json": {
            "python": (
                "def gcd(a: int, b: int) -> int:\n"
                "    # TODO: Euclidean GCD\n"
                "    return 1\n\n"
                "a, b = map(int, input().split())\n"
                "print(gcd(a, b))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int gcd(int a, int b) {\n"
                "    // TODO: Euclidean GCD\n"
                "    return 1;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int a, b;\n"
                "    if (scanf(\"%d %d\", &a, &b) != 2) return 0;\n"
                "    printf(\"%d\\n\", gcd(a, b));\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "def gcd(a: int, b: int) -> int:\n"
                "    while b != 0:\n"
                "        a, b = b, a % b\n"
                "    return a\n\n"
                "a, b = map(int, input().split())\n"
                "print(gcd(a, b))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int gcd(int a, int b) {\n"
                "    while (b != 0) {\n"
                "        int t = a % b;\n"
                "        a = b;\n"
                "        b = t;\n"
                "    }\n"
                "    return a;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int a, b;\n"
                "    if (scanf(\"%d %d\", &a, &b) != 2) return 0;\n"
                "    printf(\"%d\\n\", gcd(a, b));\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "48 18\n", "expected_stdout": "6\n", "is_hidden": False},
            {"stdin": "17 13\n", "expected_stdout": "1\n", "is_hidden": False},
            {"stdin": "0 25\n", "expected_stdout": "25\n", "is_hidden": True},
        ],
    },
    {
        "id": "arrays-memory-layout-q1",
        "concept_slug": "arrays-memory-layout",
        "title": "Reverse Array In-Place",
        "difficulty": 1,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Given `N` integers in an array, reverse the array in-place and print its elements.\n\n"
            "## Input Format\n"
            "Line 1: integer `N` (`0 <= N <= 1000`). If `N = 0`, no elements follow.\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print the reversed elements separated by single spaces (print an empty line if `N = 0`)."
        ),
        "starter_code_json": {
            "python": (
                "import sys\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "n = data[0] if data else 0\n"
                "arr = data[1:1 + n]\n"
                "# TODO: reverse arr in-place\n"
                "print(' '.join(map(str, arr)))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int arr[1000];\n"
                "    for (int i = 0; i < n; i++) scanf(\"%d\", &arr[i]);\n"
                "    // TODO: reverse arr in-place\n"
                "    for (int i = 0; i < n; i++) printf(\"%s%d\", i ? \" \" : \"\", arr[i]);\n"
                "    printf(\"\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "import sys\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "n = data[0] if data else 0\n"
                "arr = data[1:1 + n]\n"
                "l, r = 0, len(arr) - 1\n"
                "while l < r:\n"
                "    arr[l], arr[r] = arr[r], arr[l]\n"
                "    l += 1\n"
                "    r -= 1\n"
                "print(' '.join(map(str, arr)))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int arr[1000];\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        if (scanf(\"%d\", &arr[i]) != 1) arr[i] = 0;\n"
                "    }\n"
                "    for (int l = 0, r = n - 1; l < r; l++, r--) {\n"
                "        int tmp = arr[l];\n"
                "        arr[l] = arr[r];\n"
                "        arr[r] = tmp;\n"
                "    }\n"
                "    for (int i = 0; i < n; i++) printf(\"%s%d\", i ? \" \" : \"\", arr[i]);\n"
                "    printf(\"\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "4\n10 20 30 40\n", "expected_stdout": "40 30 20 10\n", "is_hidden": False},
            {"stdin": "0\n", "expected_stdout": "\n", "is_hidden": False},
            {"stdin": "5\n1 2 3 2 1\n", "expected_stdout": "1 2 3 2 1\n", "is_hidden": True},
        ],
    },
    {
        "id": "arrays-memory-layout-q2",
        "concept_slug": "arrays-memory-layout",
        "title": "Running Prefix Sums",
        "difficulty": 2,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Given an array of `N` integers, compute the running prefix sums where `prefix[i] = sum(arr[0..i])`.\n\n"
            "## Input Format\n"
            "Line 1: integer `N` (`0 <= N <= 1000`). If `N = 0`, no elements follow.\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print the `N` prefix sums separated by single spaces (print an empty line if `N = 0`)."
        ),
        "starter_code_json": {
            "python": (
                "import sys\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "n = data[0] if data else 0\n"
                "arr = data[1:1 + n]\n"
                "# TODO: compute prefix sums\n"
                "print(' '.join(map(str, arr)))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    // TODO: compute and print running prefix sums\n"
                "    printf(\"\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "import sys\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "n = data[0] if data else 0\n"
                "arr = data[1:1 + n]\n"
                "running = 0\n"
                "out = []\n"
                "for x in arr:\n"
                "    running += x\n"
                "    out.append(str(running))\n"
                "print(' '.join(out))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int running = 0;\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        int v = 0;\n"
                "        if (scanf(\"%d\", &v) != 1) v = 0;\n"
                "        running += v;\n"
                "        printf(\"%s%d\", i ? \" \" : \"\", running);\n"
                "    }\n"
                "    printf(\"\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "4\n1 2 3 4\n", "expected_stdout": "1 3 6 10\n", "is_hidden": False},
            {"stdin": "0\n", "expected_stdout": "\n", "is_hidden": False},
            {"stdin": "3\n5 -2 7\n", "expected_stdout": "5 3 10\n", "is_hidden": True},
        ],
    },
    {
        "id": "pointers-references-q1",
        "concept_slug": "pointers-references",
        "title": "Swap Two Integers via Pointers",
        "difficulty": 1,
        "supported_languages": ["c"],
        "prompt_markdown": (
            "## Problem\n"
            "Complete `void swap_ints(int *a, int *b)` so that it swaps the values at the two memory addresses (guarding against `NULL`).\n\n"
            "## Input Format\n"
            "Two space-separated integers `x` and `y`.\n\n"
            "## Output Format\n"
            "Print the swapped values `x y`."
        ),
        "starter_code_json": {
            "c": (
                "#include <stdio.h>\n\n"
                "void swap_ints(int *a, int *b) {\n"
                "    // TODO: swap *a and *b safely\n"
                "}\n\n"
                "int main(void) {\n"
                "    int x = 0, y = 0;\n"
                "    if (scanf(\"%d %d\", &x, &y) != 2) return 0;\n"
                "    swap_ints(&x, &y);\n"
                "    printf(\"%d %d\\n\", x, y);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "c": (
                "#include <stdio.h>\n\n"
                "void swap_ints(int *a, int *b) {\n"
                "    if (!a || !b) return;\n"
                "    int tmp = *a;\n"
                "    *a = *b;\n"
                "    *b = tmp;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int x = 0, y = 0;\n"
                "    if (scanf(\"%d %d\", &x, &y) != 2) return 0;\n"
                "    swap_ints(&x, &y);\n"
                "    printf(\"%d %d\\n\", x, y);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "3 9\n", "expected_stdout": "9 3\n", "is_hidden": False},
            {"stdin": "-4 12\n", "expected_stdout": "12 -4\n", "is_hidden": False},
            {"stdin": "0 0\n", "expected_stdout": "0 0\n", "is_hidden": True},
        ],
    },
    {
        "id": "pointers-references-q2",
        "concept_slug": "pointers-references",
        "title": "Pointer Traversal Min-Max",
        "difficulty": 2,
        "supported_languages": ["c"],
        "prompt_markdown": (
            "## Problem\n"
            "Write `void min_max(const int *arr, int n, int *out_min, int *out_max)` using pointer traversal.\n\n"
            "## Input Format\n"
            "Line 1: integer `N` (`0 <= N <= 1000`). If `N = 0`, no elements follow.\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print `min max` when `N > 0`, or `EMPTY` when `N = 0`."
        ),
        "starter_code_json": {
            "c": (
                "#include <stdio.h>\n\n"
                "void min_max(const int *arr, int n, int *out_min, int *out_max) {\n"
                "    // TODO: compute min and max via pointer traversal\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int arr[1000];\n"
                "    for (int i = 0; i < n; i++) scanf(\"%d\", &arr[i]);\n"
                "    int mn = 0, mx = 0;\n"
                "    min_max(arr, n, &mn, &mx);\n"
                "    printf(\"%d %d\\n\", mn, mx);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "c": (
                "#include <stdio.h>\n\n"
                "void min_max(const int *arr, int n, int *out_min, int *out_max) {\n"
                "    if (!arr || n <= 0 || !out_min || !out_max) return;\n"
                "    int mn = *arr;\n"
                "    int mx = *arr;\n"
                "    for (const int *p = arr + 1; p < arr + n; p++) {\n"
                "        if (*p < mn) mn = *p;\n"
                "        if (*p > mx) mx = *p;\n"
                "    }\n"
                "    *out_min = mn;\n"
                "    *out_max = mx;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int arr[1000];\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        if (scanf(\"%d\", &arr[i]) != 1) arr[i] = 0;\n"
                "    }\n"
                "    int mn = 0, mx = 0;\n"
                "    min_max(arr, n, &mn, &mx);\n"
                "    printf(\"%d %d\\n\", mn, mx);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "5\n4 -1 9 2 0\n", "expected_stdout": "-1 9\n", "is_hidden": False},
            {"stdin": "0\n", "expected_stdout": "EMPTY\n", "is_hidden": False},
            {"stdin": "1\n42\n", "expected_stdout": "42 42\n", "is_hidden": True},
        ],
    },
    {
        "id": "recursion-base-cases-q1",
        "concept_slug": "recursion-base-cases",
        "title": "Recursive Factorial",
        "difficulty": 1,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Compute `n!` recursively using a clear base case (`0! = 1`).\n\n"
            "## Input Format\n"
            "A single integer `n` (`0 <= n <= 12`).\n\n"
            "## Output Format\n"
            "Print `n!` as an integer."
        ),
        "starter_code_json": {
            "python": (
                "def factorial(n: int) -> int:\n"
                "    # TODO: base case and recursive step\n"
                "    return 1\n\n"
                "print(factorial(int(input().strip())))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "long long factorial(int n) {\n"
                "    // TODO: base case and recursive step\n"
                "    return 1;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1) return 0;\n"
                "    printf(\"%lld\\n\", factorial(n));\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "def factorial(n: int) -> int:\n"
                "    if n <= 1:\n"
                "        return 1\n"
                "    return n * factorial(n - 1)\n\n"
                "print(factorial(int(input().strip())))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "long long factorial(int n) {\n"
                "    if (n <= 1) return 1;\n"
                "    return (long long)n * factorial(n - 1);\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1) return 0;\n"
                "    printf(\"%lld\\n\", factorial(n));\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "0\n", "expected_stdout": "1\n", "is_hidden": False},
            {"stdin": "5\n", "expected_stdout": "120\n", "is_hidden": False},
            {"stdin": "10\n", "expected_stdout": "3628800\n", "is_hidden": True},
        ],
    },
    {
        "id": "recursion-base-cases-q2",
        "concept_slug": "recursion-base-cases",
        "title": "Recursive Digit Sum",
        "difficulty": 2,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Write a recursive function `digit_sum(n)` that returns the sum of the base-10 digits of `n`.\n\n"
            "## Input Format\n"
            "A single non-negative integer `n` (`n >= 0`).\n\n"
            "## Output Format\n"
            "Print the sum of digits of `n`."
        ),
        "starter_code_json": {
            "python": (
                "def digit_sum(n: int) -> int:\n"
                "    # TODO: recursive digit sum\n"
                "    return 0\n\n"
                "print(digit_sum(int(input().strip())))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int digit_sum(long long n) {\n"
                "    // TODO: recursive digit sum\n"
                "    return 0;\n"
                "}\n\n"
                "int main(void) {\n"
                "    long long n = 0;\n"
                "    if (scanf(\"%lld\", &n) != 1) return 0;\n"
                "    printf(\"%d\\n\", digit_sum(n));\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "def digit_sum(n: int) -> int:\n"
                "    if n < 10:\n"
                "        return n\n"
                "    return (n % 10) + digit_sum(n // 10)\n\n"
                "print(digit_sum(int(input().strip())))\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int digit_sum(long long n) {\n"
                "    if (n < 10) return (int)n;\n"
                "    return (int)(n % 10) + digit_sum(n / 10);\n"
                "}\n\n"
                "int main(void) {\n"
                "    long long n = 0;\n"
                "    if (scanf(\"%lld\", &n) != 1) return 0;\n"
                "    printf(\"%d\\n\", digit_sum(n));\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "0\n", "expected_stdout": "0\n", "is_hidden": False},
            {"stdin": "12345\n", "expected_stdout": "15\n", "is_hidden": False},
            {"stdin": "9081\n", "expected_stdout": "18\n", "is_hidden": True},
        ],
    },
    {
        "id": "singly-linked-lists-q1",
        "concept_slug": "singly-linked-lists",
        "title": "Build & Sum Singly Linked List",
        "difficulty": 2,
        "supported_languages": ["c"],
        "prompt_markdown": (
            "## Problem\n"
            "Build a singly linked list from `N` integers, traverse it to sum all node values, and free the allocated nodes.\n\n"
            "## Input Format\n"
            "Line 1: integer `N` (`N >= 0`). If `N = 0`, no elements follow.\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print the integer sum (`0` when `N = 0`)."
        ),
        "starter_code_json": {
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "typedef struct Node {\n"
                "    int val;\n"
                "    struct Node *next;\n"
                "} Node;\n\n"
                "int sum_list(const Node *head) {\n"
                "    // TODO: traverse linked list and sum values\n"
                "    return 0;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"0\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    Node *head = NULL, *tail = NULL;\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        int v = 0;\n"
                "        if (scanf(\"%d\", &v) != 1) v = 0;\n"
                "        Node *node = (Node *)malloc(sizeof(Node));\n"
                "        node->val = v;\n"
                "        node->next = NULL;\n"
                "        if (!head) head = tail = node;\n"
                "        else { tail->next = node; tail = node; }\n"
                "    }\n"
                "    printf(\"%d\\n\", sum_list(head));\n"
                "    while (head) { Node *nxt = head->next; free(head); head = nxt; }\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "typedef struct Node {\n"
                "    int val;\n"
                "    struct Node *next;\n"
                "} Node;\n\n"
                "int sum_list(const Node *head) {\n"
                "    int total = 0;\n"
                "    for (const Node *cur = head; cur != NULL; cur = cur->next) {\n"
                "        total += cur->val;\n"
                "    }\n"
                "    return total;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"0\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    Node *head = NULL, *tail = NULL;\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        int v = 0;\n"
                "        if (scanf(\"%d\", &v) != 1) v = 0;\n"
                "        Node *node = (Node *)malloc(sizeof(Node));\n"
                "        node->val = v;\n"
                "        node->next = NULL;\n"
                "        if (!head) head = tail = node;\n"
                "        else { tail->next = node; tail = node; }\n"
                "    }\n"
                "    printf(\"%d\\n\", sum_list(head));\n"
                "    while (head) { Node *nxt = head->next; free(head); head = nxt; }\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "3\n10 20 30\n", "expected_stdout": "60\n", "is_hidden": False},
            {"stdin": "0\n", "expected_stdout": "0\n", "is_hidden": False},
            {"stdin": "4\n-5 5 -10 20\n", "expected_stdout": "10\n", "is_hidden": True},
        ],
    },
    {
        "id": "singly-linked-lists-q2",
        "concept_slug": "singly-linked-lists",
        "title": "Reverse a Singly Linked List",
        "difficulty": 3,
        "supported_languages": ["c"],
        "prompt_markdown": (
            "## Problem\n"
            "Implement `Node *reverse_list(Node *head)` by reversing `next` pointers in-place without losing references.\n\n"
            "## Input Format\n"
            "Line 1: integer `N` (`N >= 0`). If `N = 0`, no elements follow.\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print the reversed list values separated by single spaces, or `EMPTY` when `N = 0`."
        ),
        "starter_code_json": {
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "typedef struct Node {\n"
                "    int val;\n"
                "    struct Node *next;\n"
                "} Node;\n\n"
                "Node *reverse_list(Node *head) {\n"
                "    // TODO: reverse list in-place\n"
                "    return head;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    Node *head = NULL, *tail = NULL;\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        int v = 0;\n"
                "        if (scanf(\"%d\", &v) != 1) v = 0;\n"
                "        Node *node = (Node *)malloc(sizeof(Node));\n"
                "        node->val = v;\n"
                "        node->next = NULL;\n"
                "        if (!head) head = tail = node;\n"
                "        else { tail->next = node; tail = node; }\n"
                "    }\n"
                "    head = reverse_list(head);\n"
                "    for (Node *cur = head; cur != NULL; cur = cur->next) {\n"
                "        printf(\"%s%d\", cur == head ? \"\" : \" \", cur->val);\n"
                "    }\n"
                "    printf(\"\\n\");\n"
                "    while (head) { Node *nxt = head->next; free(head); head = nxt; }\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "typedef struct Node {\n"
                "    int val;\n"
                "    struct Node *next;\n"
                "} Node;\n\n"
                "Node *reverse_list(Node *head) {\n"
                "    Node *prev = NULL;\n"
                "    Node *cur = head;\n"
                "    while (cur != NULL) {\n"
                "        Node *nxt = cur->next;\n"
                "        cur->next = prev;\n"
                "        prev = cur;\n"
                "        cur = nxt;\n"
                "    }\n"
                "    return prev;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    Node *head = NULL, *tail = NULL;\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        int v = 0;\n"
                "        if (scanf(\"%d\", &v) != 1) v = 0;\n"
                "        Node *node = (Node *)malloc(sizeof(Node));\n"
                "        node->val = v;\n"
                "        node->next = NULL;\n"
                "        if (!head) head = tail = node;\n"
                "        else { tail->next = node; tail = node; }\n"
                "    }\n"
                "    head = reverse_list(head);\n"
                "    for (Node *cur = head; cur != NULL; cur = cur->next) {\n"
                "        printf(\"%s%d\", cur == head ? \"\" : \" \", cur->val);\n"
                "    }\n"
                "    printf(\"\\n\");\n"
                "    while (head) { Node *nxt = head->next; free(head); head = nxt; }\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "4\n1 2 3 4\n", "expected_stdout": "4 3 2 1\n", "is_hidden": False},
            {"stdin": "0\n", "expected_stdout": "EMPTY\n", "is_hidden": False},
            {"stdin": "1\n99\n", "expected_stdout": "99\n", "is_hidden": True},
        ],
    },
]


def _docker_image_available() -> bool:
    try:
        res = subprocess.run(
            ["docker", "image", "inspect", settings.SANDBOX_DOCKER_IMAGE],
            capture_output=True,
            check=False,
        )
        return res.returncode == 0
    except FileNotFoundError:
        return False


def _validate_syntax_offline(language: Language, source_code: str) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        if language == "python":
            target = tmp / "main.py"
            target.write_text(source_code, encoding="utf-8")
            py_compile.compile(str(target), doraise=True)
        elif language == "c":
            target = tmp / "main.c"
            target.write_text(source_code, encoding="utf-8")
            res = subprocess.run(
                ["gcc", "-fsyntax-only", "-std=c17", str(target)],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                raise RuntimeError(f"C syntax check failed: {res.stderr}")


async def verify_seed_content() -> None:
    """Verify all seeded questions have matching keys, sections, and passing reference solutions."""
    use_docker = _docker_image_available() and settings.SANDBOX_MODE == "docker"

    for q in SEED_QUESTIONS:
        q_id = str(q["id"])
        langs = list(q["supported_languages"])  # type: ignore[arg-type]
        starter = dict(q["starter_code_json"])  # type: ignore[arg-type]
        solutions = dict(q["reference_solution_json"])  # type: ignore[arg-type]
        prompt = str(q["prompt_markdown"])
        raw_cases = list(q["test_cases_json"])  # type: ignore[arg-type]

        assert set(starter.keys()) == set(langs), f"{q_id}: starter keys mismatch"
        assert set(solutions.keys()) == set(langs), f"{q_id}: solution keys mismatch"
        assert "## Problem" in prompt, f"{q_id}: missing ## Problem"
        assert "## Input Format" in prompt, f"{q_id}: missing ## Input Format"
        assert "## Output Format" in prompt, f"{q_id}: missing ## Output Format"
        assert len(raw_cases) == 3, f"{q_id}: expected 3 test cases"
        assert sum(1 for c in raw_cases if c.get("is_hidden")) == 1, (
            f"{q_id}: expected 1 hidden test case"
        )

        test_specs = [
            TestCaseSpec(
                stdin=str(c["stdin"]),
                expected_stdout=str(c["expected_stdout"]),
                is_hidden=bool(c.get("is_hidden", False)),
            )
            for c in raw_cases
        ]

        for lang in langs:
            code = str(solutions[lang])
            if use_docker:
                exec_res = await execute_code(
                    language=lang,  # type: ignore[arg-type]
                    source_code=code,
                    test_cases=test_specs,
                    time_limit_ms=2000,
                    memory_limit_mb=128,
                )
                assert exec_res.passed, (
                    f"{q_id} ({lang}) failed reference execution: {exec_res.stderr}"
                )
            else:
                _validate_syntax_offline(lang, code)  # type: ignore[arg-type]


async def run_seed() -> None:
    """Idempotently upsert demo user, 6 core concepts, 12 verified questions, and BKT states."""
    async with async_session_factory() as session:
        async with session.begin():
            user_stmt = (
                pg_insert(User)
                .values(
                    username="huzefa",
                    email="huzefa@codemon.dev",
                    elo_rating=1000,
                    streak_days=1,
                )
                .on_conflict_do_update(
                    index_elements=[User.username],
                    set_={"email": "huzefa@codemon.dev"},
                )
            )
            await session.execute(user_stmt)

            demo_user = (
                await session.execute(select(User).where(User.username == "huzefa"))
            ).scalar_one()

            for concept_data in SEED_CONCEPTS:
                concept_stmt = (
                    pg_insert(ConceptNode)
                    .values(**concept_data)
                    .on_conflict_do_update(
                        index_elements=[ConceptNode.slug],
                        set_={
                            "title": concept_data["title"],
                            "description": concept_data["description"],
                            "difficulty_tier": concept_data["difficulty_tier"],
                            "mastery_threshold": concept_data["mastery_threshold"],
                            "bkt_p_l0": concept_data["bkt_p_l0"],
                            "bkt_p_t": concept_data["bkt_p_t"],
                            "bkt_p_g": concept_data["bkt_p_g"],
                            "bkt_p_s": concept_data["bkt_p_s"],
                            "youtube_playlist_id": concept_data["youtube_playlist_id"],
                            "youtube_video_id": concept_data["youtube_video_id"],
                            "video_title": concept_data["video_title"],
                            "concept_type": concept_data["concept_type"],
                            "overview_md": concept_data["overview_md"],
                        },
                    )
                )
                await session.execute(concept_stmt)

            concepts = (await session.execute(select(ConceptNode))).scalars().all()
            concept_by_slug = {c.slug: c for c in concepts}

            for parent_slug, child_slug in SEED_PREREQUISITE_EDGES:
                parent_node = concept_by_slug[parent_slug]
                child_node = concept_by_slug[child_slug]
                edge_stmt = (
                    pg_insert(PrerequisiteEdge)
                    .values(
                        parent_node_id=parent_node.id,
                        child_node_id=child_node.id,
                    )
                    .on_conflict_do_nothing(constraint="uq_prerequisite_edge")
                )
                await session.execute(edge_stmt)

            for q in SEED_QUESTIONS:
                concept = concept_by_slug[str(q["concept_slug"])]
                question_stmt = (
                    pg_insert(Question)
                    .values(
                        id=q["id"],
                        concept_node_id=concept.id,
                        title=q["title"],
                        difficulty=q["difficulty"],
                        supported_languages=q["supported_languages"],
                        prompt_markdown=q["prompt_markdown"],
                        starter_code_json=q["starter_code_json"],
                        reference_solution_json=q["reference_solution_json"],
                        test_cases_json=q["test_cases_json"],
                        time_limit_ms=2000,
                        memory_limit_mb=128,
                    )
                    .on_conflict_do_update(
                        index_elements=[Question.id],
                        set_={
                            "concept_node_id": concept.id,
                            "title": q["title"],
                            "difficulty": q["difficulty"],
                            "supported_languages": q["supported_languages"],
                            "prompt_markdown": q["prompt_markdown"],
                            "starter_code_json": q["starter_code_json"],
                            "reference_solution_json": q["reference_solution_json"],
                            "test_cases_json": q["test_cases_json"],
                            "time_limit_ms": 2000,
                            "memory_limit_mb": 128,
                        },
                    )
                )
                await session.execute(question_stmt)

            for concept in concepts:
                bkt_stmt = (
                    pg_insert(LearnerBktState)
                    .values(
                        user_id=demo_user.id,
                        concept_node_id=concept.id,
                        p_mastery=concept.bkt_p_l0,
                        error_taxonomy_counts=default_error_counts(),
                    )
                    .on_conflict_do_nothing(constraint="uq_user_concept_bkt")
                )
                await session.execute(bkt_stmt)


if __name__ == "__main__":
    asyncio.run(run_seed())
    asyncio.run(verify_seed_content())
    print("Seed and content verification completed successfully.")
