import asyncio
import py_compile
import subprocess
import tempfile
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import settings
from app.core.database import async_session_factory
from app.models.cognitive import BattleMatch, LearnerBktState, LearnerDoubt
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
    # --- Progressive Q3 & Q4 Questions Across All 6 Concepts ---
    {
        "id": "variables-control-flow-q3",
        "concept_slug": "variables-control-flow",
        "title": "Adjacent Sign-Flip Counter",
        "difficulty": 2,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Given `N` non-zero integers, count how many times adjacent elements `a[i-1]` and `a[i]` have opposite signs.\n\n"
            "## Input Format\n"
            "Line 1: integer `N` (`N >= 0`).\n"
            "Line 2 (when `N > 0`): `N` non-zero space-separated integers.\n\n"
            "## Output Format\n"
            "Print a single integer: the number of sign flips (`0` when `N <= 1`)."
        ),
        "starter_code_json": {
            "python": (
                "import sys\n\n"
                "def solve() -> None:\n"
                "    data = list(map(int, sys.stdin.read().split()))\n"
                "    # TODO: count adjacent sign flips\n"
                "    print(0)\n\n"
                "if __name__ == '__main__':\n"
                "    solve()\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 1) {\n"
                "        printf(\"0\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    // TODO: count adjacent sign flips\n"
                "    printf(\"0\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "import sys\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "if not data or data[0] <= 1:\n"
                "    print(0)\n"
                "else:\n"
                "    n = data[0]\n"
                "    arr = data[1:1 + n]\n"
                "    flips = sum(1 for i in range(1, len(arr)) if (arr[i - 1] > 0) != (arr[i] > 0))\n"
                "    print(flips)\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 1) {\n"
                "        printf(\"0\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int prev = 0;\n"
                "    scanf(\"%d\", &prev);\n"
                "    int flips = 0;\n"
                "    for (int i = 1; i < n; i++) {\n"
                "        int cur = 0;\n"
                "        if (scanf(\"%d\", &cur) == 1) {\n"
                "            if ((prev > 0) != (cur > 0)) flips++;\n"
                "            prev = cur;\n"
                "        }\n"
                "    }\n"
                "    printf(\"%d\\n\", flips);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "5\n1 -2 -3 4 -5\n", "expected_stdout": "3\n", "is_hidden": False},
            {"stdin": "1\n-7\n", "expected_stdout": "0\n", "is_hidden": False},
            {"stdin": "6\n-1 2 -3 4 -5 6\n", "expected_stdout": "5\n", "is_hidden": True},
        ],
    },
    {
        "id": "variables-control-flow-q4",
        "concept_slug": "variables-control-flow",
        "title": "Stepwise Clamped Balance",
        "difficulty": 3,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Start with `bal` clamped into `[lo, hi]`. Apply `N` signed deltas one by one, clamping `bal` back into `[lo, hi]` immediately after EACH step.\n\n"
            "## Input Format\n"
            "Line 1: four integers `bal lo hi N` (`lo <= hi`, `N >= 0`).\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print the final clamped integer balance."
        ),
        "starter_code_json": {
            "python": (
                "import sys\n\n"
                "def solve() -> None:\n"
                "    data = list(map(int, sys.stdin.read().split()))\n"
                "    # TODO: clamp step-by-step\n"
                "    print(0)\n\n"
                "if __name__ == '__main__':\n"
                "    solve()\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    long long bal = 0, lo = 0, hi = 0;\n"
                "    int n = 0;\n"
                "    if (scanf(\"%lld %lld %lld %d\", &bal, &lo, &hi, &n) != 4) return 0;\n"
                "    // TODO: clamp step-by-step\n"
                "    printf(\"0\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "import sys\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "if len(data) >= 4:\n"
                "    bal, lo, hi, n = data[0], data[1], data[2], data[3]\n"
                "    bal = max(lo, min(hi, bal))\n"
                "    for d in data[4:4 + n]:\n"
                "        bal = max(lo, min(hi, bal + d))\n"
                "    print(bal)\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "static long long clamp_ll(long long v, long long lo, long long hi) {\n"
                "    if (v < lo) return lo;\n"
                "    if (v > hi) return hi;\n"
                "    return v;\n"
                "}\n\n"
                "int main(void) {\n"
                "    long long bal = 0, lo = 0, hi = 0;\n"
                "    int n = 0;\n"
                "    if (scanf(\"%lld %lld %lld %d\", &bal, &lo, &hi, &n) != 4) return 0;\n"
                "    bal = clamp_ll(bal, lo, hi);\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        long long d = 0;\n"
                "        if (scanf(\"%lld\", &d) == 1) bal = clamp_ll(bal + d, lo, hi);\n"
                "    }\n"
                "    printf(\"%lld\\n\", bal);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "50 0 100 3\n70 -40 -90\n", "expected_stdout": "0\n", "is_hidden": False},
            {"stdin": "10 0 20 2\n15 -5\n", "expected_stdout": "15\n", "is_hidden": False},
            {"stdin": "-5 0 10 0\n", "expected_stdout": "0\n", "is_hidden": True},
        ],
    },
    {
        "id": "functions-call-stack-q3",
        "concept_slug": "functions-call-stack",
        "title": "Pairwise GCD Accumulator",
        "difficulty": 2,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Write a helper `gcd_pair(a, b)` and compute the sum of GCDs across `N` positive integer pairs.\n\n"
            "## Input Format\n"
            "Line 1: integer `N` (`N >= 0`).\n"
            "Next `N` lines: two positive integers `a b`.\n\n"
            "## Output Format\n"
            "Print the sum of `gcd_pair(a, b)` over all `N` pairs (`0` if `N = 0`)."
        ),
        "starter_code_json": {
            "python": (
                "import sys\n\n"
                "def gcd_pair(a: int, b: int) -> int:\n"
                "    # TODO: return greatest common divisor\n"
                "    return 1\n\n"
                "def main() -> None:\n"
                "    data = list(map(int, sys.stdin.read().split()))\n"
                "    print(0)\n\n"
                "if __name__ == '__main__':\n"
                "    main()\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "long long gcd_pair(long long a, long long b) {\n"
                "    // TODO: return greatest common divisor\n"
                "    return 1;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1) return 0;\n"
                "    printf(\"0\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "import sys\n\n"
                "def gcd_pair(a: int, b: int) -> int:\n"
                "    while b:\n"
                "        a, b = b, a % b\n"
                "    return a\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "if not data or data[0] <= 0:\n"
                "    print(0)\n"
                "else:\n"
                "    n = data[0]\n"
                "    total = 0\n"
                "    for i in range(n):\n"
                "        total += gcd_pair(data[1 + 2 * i], data[2 + 2 * i])\n"
                "    print(total)\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "long long gcd_pair(long long a, long long b) {\n"
                "    while (b != 0) {\n"
                "        long long t = a % b;\n"
                "        a = b;\n"
                "        b = t;\n"
                "    }\n"
                "    return a;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"0\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    long long total = 0;\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        long long a = 1, b = 1;\n"
                "        if (scanf(\"%lld %lld\", &a, &b) == 2) total += gcd_pair(a, b);\n"
                "    }\n"
                "    printf(\"%lld\\n\", total);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "2\n12 18\n7 13\n", "expected_stdout": "7\n", "is_hidden": False},
            {"stdin": "0\n", "expected_stdout": "0\n", "is_hidden": False},
            {"stdin": "3\n24 36\n15 25\n9 27\n", "expected_stdout": "26\n", "is_hidden": True},
        ],
    },
    {
        "id": "functions-call-stack-q4",
        "concept_slug": "functions-call-stack",
        "title": "Non-Commutative Call Order Delta",
        "difficulty": 3,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Define `affine(x, a, b) = a * x + b`. Given `x a1 b1 a2 b2`, compute `affine(affine(x, a1, b1), a2, b2) - affine(affine(x, a2, b2), a1, b1)`.\n\n"
            "## Input Format\n"
            "Five space-separated integers: `x a1 b1 a2 b2`.\n\n"
            "## Output Format\n"
            "Print the single integer difference."
        ),
        "starter_code_json": {
            "python": (
                "def affine(x: int, a: int, b: int) -> int:\n"
                "    # TODO: return a * x + b\n"
                "    return 0\n\n"
                "vals = list(map(int, input().split()))\n"
                "print(0)\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "long long affine(long long x, long long a, long long b) {\n"
                "    // TODO: return a * x + b\n"
                "    return 0;\n"
                "}\n\n"
                "int main(void) {\n"
                "    long long x, a1, b1, a2, b2;\n"
                "    if (scanf(\"%lld %lld %lld %lld %lld\", &x, &a1, &b1, &a2, &b2) != 5) return 0;\n"
                "    printf(\"0\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "def affine(x: int, a: int, b: int) -> int:\n"
                "    return a * x + b\n\n"
                "x, a1, b1, a2, b2 = map(int, input().split())\n"
                "left = affine(affine(x, a1, b1), a2, b2)\n"
                "right = affine(affine(x, a2, b2), a1, b1)\n"
                "print(left - right)\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "long long affine(long long x, long long a, long long b) {\n"
                "    return a * x + b;\n"
                "}\n\n"
                "int main(void) {\n"
                "    long long x, a1, b1, a2, b2;\n"
                "    if (scanf(\"%lld %lld %lld %lld %lld\", &x, &a1, &b1, &a2, &b2) != 5) return 0;\n"
                "    long long left = affine(affine(x, a1, b1), a2, b2);\n"
                "    long long right = affine(affine(x, a2, b2), a1, b1);\n"
                "    printf(\"%lld\\n\", left - right);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "3 2 1 3 4\n", "expected_stdout": "-2\n", "is_hidden": False},
            {"stdin": "10 1 5 1 -5\n", "expected_stdout": "0\n", "is_hidden": False},
            {"stdin": "0 4 3 2 -1\n", "expected_stdout": "6\n", "is_hidden": True},
        ],
    },
    {
        "id": "arrays-memory-layout-q3",
        "concept_slug": "arrays-memory-layout",
        "title": "Strict Prefix-Maximum Counter",
        "difficulty": 2,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Given `N` integers, count how many elements are strictly greater than every element before them (index `0` always counts when `N >= 1`).\n\n"
            "## Input Format\n"
            "Line 1: integer `N` (`N >= 0`).\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print the count (`0` when `N = 0`)."
        ),
        "starter_code_json": {
            "python": (
                "import sys\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "# TODO: count strict prefix maxima\n"
                "print(0)\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"0\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    // TODO: count strict prefix maxima\n"
                "    printf(\"0\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "import sys\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "if not data or data[0] <= 0:\n"
                "    print(0)\n"
                "else:\n"
                "    n = data[0]\n"
                "    arr = data[1:1 + n]\n"
                "    best = arr[0]\n"
                "    cnt = 1\n"
                "    for v in arr[1:]:\n"
                "        if v > best:\n"
                "            best = v\n"
                "            cnt += 1\n"
                "    print(cnt)\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"0\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int best = 0;\n"
                "    scanf(\"%d\", &best);\n"
                "    int cnt = 1;\n"
                "    for (int i = 1; i < n; i++) {\n"
                "        int v = 0;\n"
                "        if (scanf(\"%d\", &v) == 1 && v > best) {\n"
                "            best = v;\n"
                "            cnt++;\n"
                "        }\n"
                "    }\n"
                "    printf(\"%d\\n\", cnt);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "5\n3 1 4 4 6\n", "expected_stdout": "3\n", "is_hidden": False},
            {"stdin": "0\n", "expected_stdout": "0\n", "is_hidden": False},
            {"stdin": "4\n-10 -5 -5 0\n", "expected_stdout": "3\n", "is_hidden": True},
        ],
    },
    {
        "id": "arrays-memory-layout-q4",
        "concept_slug": "arrays-memory-layout",
        "title": "Circular Right-Rotate by K",
        "difficulty": 3,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Given `N` and `K` (`K >= 0`) followed by `N` integers, right-rotate the array by `K` positions.\n\n"
            "## Input Format\n"
            "Line 1: two integers `N K` (`N >= 0`, `K >= 0`).\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print the rotated elements separated by spaces, or `EMPTY` when `N = 0`."
        ),
        "starter_code_json": {
            "python": (
                "import sys\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "# TODO: right-rotate by K\n"
                "print('EMPTY')\n"
            ),
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    long long k = 0;\n"
                "    if (scanf(\"%d %lld\", &n, &k) != 2 || n <= 0) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    // TODO: right-rotate by k % n\n"
                "    printf(\"EMPTY\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "import sys\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "if len(data) < 2 or data[0] <= 0:\n"
                "    print('EMPTY')\n"
                "else:\n"
                "    n, k = data[0], data[1]\n"
                "    arr = data[2:2 + n]\n"
                "    k %= n\n"
                "    rot = arr[-k:] + arr[:-k] if k else arr\n"
                "    print(' '.join(map(str, rot)))\n"
            ),
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    long long k = 0;\n"
                "    if (scanf(\"%d %lld\", &n, &k) != 2 || n <= 0) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int *arr = (int *)malloc((size_t)n * sizeof(int));\n"
                "    for (int i = 0; i < n; i++) scanf(\"%d\", &arr[i]);\n"
                "    int shift = (int)(k % n);\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        int src = (i - shift + n) % n;\n"
                "        printf(\"%s%d\", i == 0 ? \"\" : \" \", arr[src]);\n"
                "    }\n"
                "    printf(\"\\n\");\n"
                "    free(arr);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "5 2\n1 2 3 4 5\n", "expected_stdout": "4 5 1 2 3\n", "is_hidden": False},
            {"stdin": "0 7\n", "expected_stdout": "EMPTY\n", "is_hidden": False},
            {"stdin": "4 6\n10 20 30 40\n", "expected_stdout": "30 40 10 20\n", "is_hidden": True},
        ],
    },
    {
        "id": "pointers-references-q3",
        "concept_slug": "pointers-references",
        "title": "Min-Max via Out-Pointers",
        "difficulty": 2,
        "supported_languages": ["c"],
        "prompt_markdown": (
            "## Problem\n"
            "Implement `void min_max(const int *arr, int n, int *out_min, int *out_max)` using pointer dereferencing without bracket indexing.\n\n"
            "## Input Format\n"
            "Line 1: integer `N` (`N >= 0`).\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print `<min> <max>`, or `EMPTY` when `N = 0`."
        ),
        "starter_code_json": {
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "void min_max(const int *arr, int n, int *out_min, int *out_max) {\n"
                "    // TODO: populate *out_min and *out_max via pointer arithmetic\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int *arr = (int *)malloc((size_t)n * sizeof(int));\n"
                "    for (int i = 0; i < n; i++) scanf(\"%d\", arr + i);\n"
                "    int lo = 0, hi = 0;\n"
                "    min_max(arr, n, &lo, &hi);\n"
                "    printf(\"%d %d\\n\", lo, hi);\n"
                "    free(arr);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "void min_max(const int *arr, int n, int *out_min, int *out_max) {\n"
                "    *out_min = *arr;\n"
                "    *out_max = *arr;\n"
                "    for (const int *p = arr + 1; p < arr + n; p++) {\n"
                "        if (*p < *out_min) *out_min = *p;\n"
                "        if (*p > *out_max) *out_max = *p;\n"
                "    }\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int *arr = (int *)malloc((size_t)n * sizeof(int));\n"
                "    for (int i = 0; i < n; i++) scanf(\"%d\", arr + i);\n"
                "    int lo = 0, hi = 0;\n"
                "    min_max(arr, n, &lo, &hi);\n"
                "    printf(\"%d %d\\n\", lo, hi);\n"
                "    free(arr);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "5\n9 -3 4 12 0\n", "expected_stdout": "-3 12\n", "is_hidden": False},
            {"stdin": "0\n", "expected_stdout": "EMPTY\n", "is_hidden": False},
            {"stdin": "1\n42\n", "expected_stdout": "42 42\n", "is_hidden": True},
        ],
    },
    {
        "id": "pointers-references-q4",
        "concept_slug": "pointers-references",
        "title": "Two-Pointer Zero Compaction",
        "difficulty": 3,
        "supported_languages": ["c"],
        "prompt_markdown": (
            "## Problem\n"
            "Implement `void compact_zeroes(int *arr, int n)` in-place using read/write pointers so all non-zero values keep their relative order at the front and zeroes move to the end.\n\n"
            "## Input Format\n"
            "Line 1: integer `N` (`N >= 0`).\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print the compacted array separated by spaces, or `EMPTY` when `N = 0`."
        ),
        "starter_code_json": {
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "void compact_zeroes(int *arr, int n) {\n"
                "    // TODO: compact non-zero elements in-place via pointers\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int *arr = (int *)malloc((size_t)n * sizeof(int));\n"
                "    for (int i = 0; i < n; i++) scanf(\"%d\", arr + i);\n"
                "    compact_zeroes(arr, n);\n"
                "    for (int i = 0; i < n; i++) printf(\"%s%d\", i == 0 ? \"\" : \" \", *(arr + i));\n"
                "    printf(\"\\n\");\n"
                "    free(arr);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "void compact_zeroes(int *arr, int n) {\n"
                "    int *write = arr;\n"
                "    for (int *read = arr; read < arr + n; read++) {\n"
                "        if (*read != 0) {\n"
                "            *write = *read;\n"
                "            write++;\n"
                "        }\n"
                "    }\n"
                "    while (write < arr + n) {\n"
                "        *write = 0;\n"
                "        write++;\n"
                "    }\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0;\n"
                "    if (scanf(\"%d\", &n) != 1 || n <= 0) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int *arr = (int *)malloc((size_t)n * sizeof(int));\n"
                "    for (int i = 0; i < n; i++) scanf(\"%d\", arr + i);\n"
                "    compact_zeroes(arr, n);\n"
                "    for (int i = 0; i < n; i++) printf(\"%s%d\", i == 0 ? \"\" : \" \", *(arr + i));\n"
                "    printf(\"\\n\");\n"
                "    free(arr);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "6\n0 3 0 1 0 5\n", "expected_stdout": "3 1 5 0 0 0\n", "is_hidden": False},
            {"stdin": "0\n", "expected_stdout": "EMPTY\n", "is_hidden": False},
            {"stdin": "4\n0 0 0 -7\n", "expected_stdout": "-7 0 0 0\n", "is_hidden": True},
        ],
    },
    {
        "id": "recursion-base-cases-q3",
        "concept_slug": "recursion-base-cases",
        "title": "Recursive Digital Root & Depth",
        "difficulty": 2,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Given `n >= 0`, recursively sum its base-10 digits until `n < 10`. Track how many recursive reductions occur (`0` when `n < 10`).\n\n"
            "## Input Format\n"
            "A single non-negative integer `n`.\n\n"
            "## Output Format\n"
            "Print `<digital_root> <reduction_depth>`."
        ),
        "starter_code_json": {
            "python": (
                "def digital_root(n: int) -> tuple[int, int]:\n"
                "    # TODO: return (root, depth)\n"
                "    return n, 0\n\n"
                "n = int(input().strip())\n"
                "r, d = digital_root(n)\n"
                "print(f'{r} {d}')\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "long long sum_digits(long long n) {\n"
                "    if (n < 10) return n;\n"
                "    return (n % 10) + sum_digits(n / 10);\n"
                "}\n\n"
                "long long digital_root(long long n, int *depth) {\n"
                "    // TODO: base case n < 10, else increment *depth and recurse\n"
                "    return n;\n"
                "}\n\n"
                "int main(void) {\n"
                "    long long n = 0;\n"
                "    if (scanf(\"%lld\", &n) != 1) return 0;\n"
                "    int depth = 0;\n"
                "    long long r = digital_root(n, &depth);\n"
                "    printf(\"%lld %d\\n\", r, depth);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "def sum_digits(n: int) -> int:\n"
                "    if n < 10:\n"
                "        return n\n"
                "    return (n % 10) + sum_digits(n // 10)\n\n"
                "def digital_root(n: int) -> tuple[int, int]:\n"
                "    if n < 10:\n"
                "        return n, 0\n"
                "    r, d = digital_root(sum_digits(n))\n"
                "    return r, d + 1\n\n"
                "n = int(input().strip())\n"
                "r, d = digital_root(n)\n"
                "print(f'{r} {d}')\n"
            ),
            "c": (
                "#include <stdio.h>\n\n"
                "long long sum_digits(long long n) {\n"
                "    if (n < 10) return n;\n"
                "    return (n % 10) + sum_digits(n / 10);\n"
                "}\n\n"
                "long long digital_root(long long n, int *depth) {\n"
                "    if (n < 10) return n;\n"
                "    (*depth)++;\n"
                "    return digital_root(sum_digits(n), depth);\n"
                "}\n\n"
                "int main(void) {\n"
                "    long long n = 0;\n"
                "    if (scanf(\"%lld\", &n) != 1) return 0;\n"
                "    int depth = 0;\n"
                "    long long r = digital_root(n, &depth);\n"
                "    printf(\"%lld %d\\n\", r, depth);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "9875\n", "expected_stdout": "2 2\n", "is_hidden": False},
            {"stdin": "7\n", "expected_stdout": "7 0\n", "is_hidden": False},
            {"stdin": "99999999999\n", "expected_stdout": "9 2\n", "is_hidden": True},
        ],
    },
    {
        "id": "recursion-base-cases-q4",
        "concept_slug": "recursion-base-cases",
        "title": "Recursive Binary Search & Probe Count",
        "difficulty": 3,
        "supported_languages": ["python", "c"],
        "prompt_markdown": (
            "## Problem\n"
            "Recursively binary-search a sorted array `arr[0..N-1]` for `target` using `mid = lo + (hi - lo) // 2`. Count how many `mid` elements are compared before returning.\n\n"
            "## Input Format\n"
            "Line 1: two integers `N target` (`N >= 0`).\n"
            "Line 2 (when `N > 0`): `N` sorted space-separated integers.\n\n"
            "## Output Format\n"
            "Print `<index_or_-1> <probes>`."
        ),
        "starter_code_json": {
            "python": (
                "import sys\n\n"
                "def bsearch(arr: list[int], lo: int, hi: int, target: int) -> tuple[int, int]:\n"
                "    # TODO: recursive binary search returning (idx, probes)\n"
                "    return -1, 0\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "print('-1 0')\n"
            ),
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "int bsearch_rec(const int *arr, int lo, int hi, int target, int *probes) {\n"
                "    // TODO: recursive binary search\n"
                "    return -1;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0, target = 0;\n"
                "    if (scanf(\"%d %d\", &n, &target) != 2 || n <= 0) {\n"
                "        printf(\"-1 0\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    printf(\"-1 0\\n\");\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "reference_solution_json": {
            "python": (
                "import sys\n\n"
                "def bsearch(arr: list[int], lo: int, hi: int, target: int) -> tuple[int, int]:\n"
                "    if lo > hi:\n"
                "        return -1, 0\n"
                "    mid = lo + (hi - lo) // 2\n"
                "    if arr[mid] == target:\n"
                "        return mid, 1\n"
                "    if target < arr[mid]:\n"
                "        idx, p = bsearch(arr, lo, mid - 1, target)\n"
                "    else:\n"
                "        idx, p = bsearch(arr, mid + 1, hi, target)\n"
                "    return idx, p + 1\n\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "if len(data) < 2 or data[0] <= 0:\n"
                "    print('-1 0')\n"
                "else:\n"
                "    n, target = data[0], data[1]\n"
                "    arr = data[2:2 + n]\n"
                "    idx, probes = bsearch(arr, 0, n - 1, target)\n"
                "    print(f'{idx} {probes}')\n"
            ),
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "int bsearch_rec(const int *arr, int lo, int hi, int target, int *probes) {\n"
                "    if (lo > hi) return -1;\n"
                "    int mid = lo + (hi - lo) / 2;\n"
                "    (*probes)++;\n"
                "    if (arr[mid] == target) return mid;\n"
                "    if (target < arr[mid]) return bsearch_rec(arr, lo, mid - 1, target, probes);\n"
                "    return bsearch_rec(arr, mid + 1, hi, target, probes);\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0, target = 0;\n"
                "    if (scanf(\"%d %d\", &n, &target) != 2 || n <= 0) {\n"
                "        printf(\"-1 0\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    int *arr = (int *)malloc((size_t)n * sizeof(int));\n"
                "    for (int i = 0; i < n; i++) scanf(\"%d\", &arr[i]);\n"
                "    int probes = 0;\n"
                "    int idx = bsearch_rec(arr, 0, n - 1, target, &probes);\n"
                "    printf(\"%d %d\\n\", idx, probes);\n"
                "    free(arr);\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "5 7\n1 3 5 7 9\n", "expected_stdout": "3 2\n", "is_hidden": False},
            {"stdin": "0 4\n", "expected_stdout": "-1 0\n", "is_hidden": False},
            {"stdin": "6 2\n1 3 5 7 9 11\n", "expected_stdout": "-1 3\n", "is_hidden": True},
        ],
    },
    {
        "id": "singly-linked-lists-q3",
        "concept_slug": "singly-linked-lists",
        "title": "Remove All Matching Nodes",
        "difficulty": 2,
        "supported_languages": ["c"],
        "prompt_markdown": (
            "## Problem\n"
            "Implement `Node *remove_all(Node *head, int target)` to unlink and `free` every node with `val == target`, including consecutive head matches.\n\n"
            "## Input Format\n"
            "Line 1: two integers `N target` (`N >= 0`).\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print remaining node values separated by spaces, or `EMPTY` if no nodes remain."
        ),
        "starter_code_json": {
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "typedef struct Node {\n"
                "    int val;\n"
                "    struct Node *next;\n"
                "} Node;\n\n"
                "Node *remove_all(Node *head, int target) {\n"
                "    // TODO: unlink and free all matching nodes safely\n"
                "    return head;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0, target = 0;\n"
                "    if (scanf(\"%d %d\", &n, &target) != 2 || n <= 0) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    Node *head = NULL, *tail = NULL;\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        int v = 0;\n"
                "        scanf(\"%d\", &v);\n"
                "        Node *node = (Node *)malloc(sizeof(Node));\n"
                "        node->val = v;\n"
                "        node->next = NULL;\n"
                "        if (!head) head = tail = node;\n"
                "        else { tail->next = node; tail = node; }\n"
                "    }\n"
                "    head = remove_all(head, target);\n"
                "    if (!head) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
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
                "Node *remove_all(Node *head, int target) {\n"
                "    Node dummy = {0, head};\n"
                "    Node *prev = &dummy;\n"
                "    while (prev->next != NULL) {\n"
                "        if (prev->next->val == target) {\n"
                "            Node *dead = prev->next;\n"
                "            prev->next = dead->next;\n"
                "            free(dead);\n"
                "        } else {\n"
                "            prev = prev->next;\n"
                "        }\n"
                "    }\n"
                "    return dummy.next;\n"
                "}\n\n"
                "int main(void) {\n"
                "    int n = 0, target = 0;\n"
                "    if (scanf(\"%d %d\", &n, &target) != 2 || n <= 0) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
                "    Node *head = NULL, *tail = NULL;\n"
                "    for (int i = 0; i < n; i++) {\n"
                "        int v = 0;\n"
                "        scanf(\"%d\", &v);\n"
                "        Node *node = (Node *)malloc(sizeof(Node));\n"
                "        node->val = v;\n"
                "        node->next = NULL;\n"
                "        if (!head) head = tail = node;\n"
                "        else { tail->next = node; tail = node; }\n"
                "    }\n"
                "    head = remove_all(head, target);\n"
                "    if (!head) {\n"
                "        printf(\"EMPTY\\n\");\n"
                "        return 0;\n"
                "    }\n"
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
            {"stdin": "5 7\n7 7 1 7 2\n", "expected_stdout": "1 2\n", "is_hidden": False},
            {"stdin": "3 5\n5 5 5\n", "expected_stdout": "EMPTY\n", "is_hidden": False},
            {"stdin": "4 9\n1 2 3 9\n", "expected_stdout": "1 2 3\n", "is_hidden": True},
        ],
    },
    {
        "id": "singly-linked-lists-q4",
        "concept_slug": "singly-linked-lists",
        "title": "Fast-Slow Middle Node",
        "difficulty": 3,
        "supported_languages": ["c"],
        "prompt_markdown": (
            "## Problem\n"
            "Implement `const Node *find_middle(const Node *head)` using fast/slow pointers, returning the second middle node when `N` is even.\n\n"
            "## Input Format\n"
            "Line 1: integer `N` (`N >= 0`).\n"
            "Line 2 (when `N > 0`): `N` space-separated integers.\n\n"
            "## Output Format\n"
            "Print the middle node's integer value, or `EMPTY` when `N = 0`."
        ),
        "starter_code_json": {
            "c": (
                "#include <stdio.h>\n"
                "#include <stdlib.h>\n\n"
                "typedef struct Node {\n"
                "    int val;\n"
                "    struct Node *next;\n"
                "} Node;\n\n"
                "const Node *find_middle(const Node *head) {\n"
                "    // TODO: advance fast by 2 and slow by 1\n"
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
                "        scanf(\"%d\", &v);\n"
                "        Node *node = (Node *)malloc(sizeof(Node));\n"
                "        node->val = v;\n"
                "        node->next = NULL;\n"
                "        if (!head) head = tail = node;\n"
                "        else { tail->next = node; tail = node; }\n"
                "    }\n"
                "    const Node *mid = find_middle(head);\n"
                "    if (!mid) printf(\"EMPTY\\n\");\n"
                "    else printf(\"%d\\n\", mid->val);\n"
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
                "const Node *find_middle(const Node *head) {\n"
                "    const Node *slow = head;\n"
                "    const Node *fast = head;\n"
                "    while (fast != NULL && fast->next != NULL) {\n"
                "        slow = slow->next;\n"
                "        fast = fast->next->next;\n"
                "    }\n"
                "    return slow;\n"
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
                "        scanf(\"%d\", &v);\n"
                "        Node *node = (Node *)malloc(sizeof(Node));\n"
                "        node->val = v;\n"
                "        node->next = NULL;\n"
                "        if (!head) head = tail = node;\n"
                "        else { tail->next = node; tail = node; }\n"
                "    }\n"
                "    const Node *mid = find_middle(head);\n"
                "    if (!mid) printf(\"EMPTY\\n\");\n"
                "    else printf(\"%d\\n\", mid->val);\n"
                "    while (head) { Node *nxt = head->next; free(head); head = nxt; }\n"
                "    return 0;\n"
                "}\n"
            ),
        },
        "test_cases_json": [
            {"stdin": "5\n10 20 30 40 50\n", "expected_stdout": "30\n", "is_hidden": False},
            {"stdin": "4\n10 20 30 40\n", "expected_stdout": "30\n", "is_hidden": False},
            {"stdin": "0\n", "expected_stdout": "EMPTY\n", "is_hidden": True},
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

            await session.execute(
                update(LearnerDoubt)
                .where(LearnerDoubt.status == "RESOLVED")
                .values(status="resolved")
            )

            user_count = (
                await session.execute(select(func.count(User.id)))
            ).scalar_one()
            if user_count < 4:
                rival_profiles = [
                    {
                        "username": "aarav_c",
                        "email": "aarav_c@codemon.dev",
                        "elo_rating": 1265,
                        "streak_days": 14,
                        "mastered_slugs": [
                            "variables-control-flow",
                            "functions-call-stack",
                            "arrays-memory-layout",
                            "pointers-references",
                        ],
                        "wins": 7,
                        "losses": 2,
                    },
                    {
                        "username": "meera_py",
                        "email": "meera_py@codemon.dev",
                        "elo_rating": 1215,
                        "streak_days": 9,
                        "mastered_slugs": [
                            "variables-control-flow",
                            "functions-call-stack",
                            "recursion-base-cases",
                        ],
                        "wins": 5,
                        "losses": 2,
                    },
                    {
                        "username": "rohan_ds",
                        "email": "rohan_ds@codemon.dev",
                        "elo_rating": 1170,
                        "streak_days": 5,
                        "mastered_slugs": [
                            "variables-control-flow",
                            "arrays-memory-layout",
                        ],
                        "wins": 3,
                        "losses": 1,
                    },
                ]
                for rival in rival_profiles:
                    rival_stmt = (
                        pg_insert(User)
                        .values(
                            username=rival["username"],
                            email=rival["email"],
                            elo_rating=rival["elo_rating"],
                            streak_days=rival["streak_days"],
                        )
                        .on_conflict_do_nothing(index_elements=[User.username])
                    )
                    await session.execute(rival_stmt)

                    rival_user = (
                        await session.execute(
                            select(User).where(User.username == rival["username"])
                        )
                    ).scalar_one()

                    mastered_set = set(rival["mastered_slugs"])  # type: ignore[arg-type]
                    for concept in concepts:
                        is_mastered = concept.slug in mastered_set
                        rival_bkt_stmt = (
                            pg_insert(LearnerBktState)
                            .values(
                                user_id=rival_user.id,
                                concept_node_id=concept.id,
                                p_mastery=0.91 if is_mastered else 0.42,
                                valid_attempts_count=5 if is_mastered else 1,
                                error_taxonomy_counts=default_error_counts(),
                            )
                            .on_conflict_do_nothing(constraint="uq_user_concept_bkt")
                        )
                        await session.execute(rival_bkt_stmt)

                    existing_matches = (
                        await session.execute(
                            select(func.count(BattleMatch.id)).where(
                                BattleMatch.user_id == rival_user.id
                            )
                        )
                    ).scalar_one()
                    if existing_matches == 0:
                        total_wins = int(rival["wins"])  # type: ignore[arg-type]
                        total_losses = int(rival["losses"])  # type: ignore[arg-type]
                        for idx in range(total_wins + total_losses):
                            outcome = "WIN" if idx < total_wins else "LOSS"
                            session.add(
                                BattleMatch(
                                    user_id=rival_user.id,
                                    boss_slug="null-sentinel",
                                    boss_name="Null Sentinel",
                                    boss_elo=1100,
                                    outcome=outcome,
                                    turns_taken=4,
                                    elo_before=int(rival["elo_rating"]) - 12,  # type: ignore[arg-type]
                                    elo_after=int(rival["elo_rating"]),  # type: ignore[arg-type]
                                    elo_delta=12 if outcome == "WIN" else -10,
                                )
                            )


if __name__ == "__main__":
    asyncio.run(run_seed())
    asyncio.run(verify_seed_content())
    print("Seed and content verification completed successfully.")
