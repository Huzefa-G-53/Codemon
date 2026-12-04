from dataclasses import dataclass
from typing import Literal

from app.services.domain_types import (
    MASTERY_THRESHOLD,
    ConceptType,
    Language,
    TestCaseSpec,
)

CardRarity = Literal["BRONZE", "SILVER", "GOLD", "FOIL"]


@dataclass(frozen=True)
class CardStats:
    ovr: int
    rarity: CardRarity
    logic: int
    memory: int
    syntax: int
    debug: int
    tracing: int
    power: int


@dataclass(frozen=True)
class BossSpec:
    slug: str
    name: str
    tier: int
    boss_elo: int
    max_hp: int
    attack_power: int
    specialty: ConceptType
    description: str


@dataclass(frozen=True)
class CodePatchChallenge:
    challenge_id: str
    concept_slug: str
    title: str
    prompt: str
    language: Language
    buggy_code: str
    sample_input: str
    expected_output: str
    test_cases: tuple[TestCaseSpec, ...]
    explanation: str
    time_limit_seconds: int = 45


@dataclass(frozen=True)
class TurnCombatResult:
    is_correct: bool
    timed_out: bool
    is_crit: bool
    speed_bonus: int
    damage_to_boss: int
    damage_to_player: int
    modifiers_triggered: tuple[str, ...] = ()


SPECIALTY_TARGET_SLUGS: dict[ConceptType, frozenset[str]] = {
    "foundational_logic": frozenset(
        {"variables-control-flow", "functions-call-stack"}
    ),
    "memory_and_pointers": frozenset(
        {"arrays-memory-layout", "pointers-references"}
    ),
    "recursive_abstraction": frozenset({"recursion-base-cases"}),
    "pointer_data_structures": frozenset({"singly-linked-lists"}),
}


BOSS_CATALOG: tuple[BossSpec, ...] = (
    BossSpec(
        slug="null-pointer-sentinel",
        name="Null-Pointer Sentinel",
        tier=1,
        boss_elo=1150,
        max_hp=100,
        attack_power=18,
        specialty="memory_and_pointers",
        description="Guards the memory boundary. Punishes uninitialized pointers and off-by-one reads.",
    ),
    BossSpec(
        slug="stack-overflow-hydra",
        name="Stack Overflow Hydra",
        tier=2,
        boss_elo=1250,
        max_hp=135,
        attack_power=24,
        specialty="recursive_abstraction",
        description="Spawns endless call frames whenever a base case is missing or malformed.",
    ),
    BossSpec(
        slug="segfault-lich",
        name="Segfault Lich of Undefined Behavior",
        tier=3,
        boss_elo=1380,
        max_hp=170,
        attack_power=30,
        specialty="pointer_data_structures",
        description="Corrupts orphaned heap nodes and dangling head pointers in C17.",
    ),
)

BOSS_BY_SLUG: dict[str, BossSpec] = {boss.slug: boss for boss in BOSS_CATALOG}


CODE_PATCH_CHALLENGES: tuple[CodePatchChallenge, ...] = (
    # 1. variables-control-flow (3)
    CodePatchChallenge(
        challenge_id="vcf-1",
        concept_slug="variables-control-flow",
        title="Fix Off-By-One Range Sum",
        prompt="Patch the loop so it sums integers from 1 through N inclusive.",
        language="python",
        buggy_code=(
            "n = int(input().strip())\n"
            "total = 0\n"
            "for i in range(1, n):\n"
            "    total += i\n"
            "print(total)\n"
        ),
        sample_input="5\n",
        expected_output="15\n",
        test_cases=(
            TestCaseSpec(stdin="5\n", expected_stdout="15\n", is_hidden=False),
            TestCaseSpec(stdin="1\n", expected_stdout="1\n", is_hidden=True),
            TestCaseSpec(stdin="10\n", expected_stdout="55\n", is_hidden=True),
        ),
        explanation="range(1, n) stops at n - 1; use range(1, n + 1) to include n.",
    ),
    CodePatchChallenge(
        challenge_id="vcf-2",
        concept_slug="variables-control-flow",
        title="Fix Even Number Counter",
        prompt="Patch the condition so it counts even integers from 1 to N inclusive.",
        language="c",
        buggy_code=(
            "#include <stdio.h>\n"
            "int main(void) {\n"
            "    int n = 0, count = 0;\n"
            '    if (scanf("%d", &n) != 1) return 1;\n'
            "    for (int i = 1; i <= n; i++) {\n"
            "        if (i % 2 == 1) count++;\n"
            "    }\n"
            '    printf("%d\\n", count);\n'
            "    return 0;\n"
            "}\n"
        ),
        sample_input="6\n",
        expected_output="3\n",
        test_cases=(
            TestCaseSpec(stdin="6\n", expected_stdout="3\n", is_hidden=False),
            TestCaseSpec(stdin="1\n", expected_stdout="0\n", is_hidden=True),
            TestCaseSpec(stdin="9\n", expected_stdout="4\n", is_hidden=True),
        ),
        explanation="Even numbers satisfy i % 2 == 0, not i % 2 == 1.",
    ),
    CodePatchChallenge(
        challenge_id="vcf-3",
        concept_slug="variables-control-flow",
        title="Fix Stalled While Loop",
        prompt="Patch the loop so it sums 1..N while skipping multiples of 3 without hanging.",
        language="python",
        buggy_code=(
            "n = int(input().strip())\n"
            "i = 1\n"
            "total = 0\n"
            "while i <= n:\n"
            "    if i % 3 == 0:\n"
            "        continue\n"
            "    total += i\n"
            "    i += 1\n"
            "print(total)\n"
        ),
        sample_input="5\n",
        expected_output="12\n",
        test_cases=(
            TestCaseSpec(stdin="5\n", expected_stdout="12\n", is_hidden=False),
            TestCaseSpec(stdin="6\n", expected_stdout="12\n", is_hidden=True),
            TestCaseSpec(stdin="2\n", expected_stdout="3\n", is_hidden=True),
        ),
        explanation="Increment i before `continue` so multiples of 3 do not cause an infinite loop.",
    ),
    # 2. functions-call-stack (3)
    CodePatchChallenge(
        challenge_id="fcs-1",
        concept_slug="functions-call-stack",
        title="Fix Pass-By-Value Mutation",
        prompt="Patch `triple` and its call site so `x` in `main` is tripled in place.",
        language="c",
        buggy_code=(
            "#include <stdio.h>\n"
            "void triple(int v) {\n"
            "    v = v * 3;\n"
            "}\n"
            "int main(void) {\n"
            "    int x = 0;\n"
            '    if (scanf("%d", &x) != 1) return 1;\n'
            "    triple(x);\n"
            '    printf("%d\\n", x);\n'
            "    return 0;\n"
            "}\n"
        ),
        sample_input="7\n",
        expected_output="21\n",
        test_cases=(
            TestCaseSpec(stdin="7\n", expected_stdout="21\n", is_hidden=False),
            TestCaseSpec(stdin="-4\n", expected_stdout="-12\n", is_hidden=True),
        ),
        explanation="C passes primitives by value; pass `int *v` and `&x` to mutate caller memory.",
    ),
    CodePatchChallenge(
        challenge_id="fcs-2",
        concept_slug="functions-call-stack",
        title="Fix Shared Mutable Default",
        prompt="Patch `make_pair` so consecutive calls do not share the same default list.",
        language="python",
        buggy_code=(
            "def make_pair(val, bucket=[]):\n"
            "    bucket.append(val)\n"
            "    return bucket\n"
            "\n"
            "a, b = map(int, input().split())\n"
            "first = make_pair(a)\n"
            "second = make_pair(b)\n"
            "print(len(first), len(second))\n"
        ),
        sample_input="10 20\n",
        expected_output="1 1\n",
        test_cases=(
            TestCaseSpec(stdin="10 20\n", expected_stdout="1 1\n", is_hidden=False),
            TestCaseSpec(stdin="0 99\n", expected_stdout="1 1\n", is_hidden=True),
        ),
        explanation="Use `bucket=None` and initialize `bucket = []` inside the function body.",
    ),
    CodePatchChallenge(
        challenge_id="fcs-3",
        concept_slug="functions-call-stack",
        title="Fix Inverted Max Helper",
        prompt="Patch `max_two` so it returns the larger of two integers.",
        language="c",
        buggy_code=(
            "#include <stdio.h>\n"
            "int max_two(int a, int b) {\n"
            "    if (a < b) return a;\n"
            "    return b;\n"
            "}\n"
            "int main(void) {\n"
            "    int a = 0, b = 0;\n"
            '    if (scanf("%d %d", &a, &b) != 2) return 1;\n'
            '    printf("%d\\n", max_two(a, b));\n'
            "    return 0;\n"
            "}\n"
        ),
        sample_input="4 9\n",
        expected_output="9\n",
        test_cases=(
            TestCaseSpec(stdin="4 9\n", expected_stdout="9\n", is_hidden=False),
            TestCaseSpec(stdin="-2 -8\n", expected_stdout="-2\n", is_hidden=True),
        ),
        explanation="Return `a` when `a > b` (not `a < b`), otherwise return `b`.",
    ),
    # 3. arrays-memory-layout (3)
    CodePatchChallenge(
        challenge_id="aml-1",
        concept_slug="arrays-memory-layout",
        title="Fix Array Out-Of-Bounds Loop",
        prompt="Patch the loop bound so it sums the N input integers without reading past the array.",
        language="c",
        buggy_code=(
            "#include <stdio.h>\n"
            "int main(void) {\n"
            "    int n = 0, arr[16] = {0};\n"
            '    if (scanf("%d", &n) != 1) return 1;\n'
            "    for (int i = 0; i < n; i++) scanf(\"%d\", &arr[i]);\n"
            "    int sum = 0;\n"
            "    arr[n] = 999;\n"
            "    for (int i = 0; i <= n; i++) {\n"
            "        sum += arr[i];\n"
            "    }\n"
            '    printf("%d\\n", sum);\n'
            "    return 0;\n"
            "}\n"
        ),
        sample_input="3\n10 20 30\n",
        expected_output="60\n",
        test_cases=(
            TestCaseSpec(stdin="3\n10 20 30\n", expected_stdout="60\n", is_hidden=False),
            TestCaseSpec(stdin="4\n1 2 3 4\n", expected_stdout="10\n", is_hidden=True),
        ),
        explanation="Valid 0-based indices are 0..n-1; change `i <= n` to `i < n`.",
    ),
    CodePatchChallenge(
        challenge_id="aml-2",
        concept_slug="arrays-memory-layout",
        title="Fix Half-Open Slice Bounds",
        prompt="Patch the slice so it prints the last 3 elements of the list.",
        language="python",
        buggy_code=(
            "nums = list(map(int, input().split()))\n"
            "tail = nums[-3:-1]\n"
            "print(*tail)\n"
        ),
        sample_input="10 20 30 40 50\n",
        expected_output="30 40 50\n",
        test_cases=(
            TestCaseSpec(stdin="10 20 30 40 50\n", expected_stdout="30 40 50\n", is_hidden=False),
            TestCaseSpec(stdin="1 2 3\n", expected_stdout="1 2 3\n", is_hidden=True),
        ),
        explanation="Python slices exclude the stop index; use `nums[-3:]` to include the last element.",
    ),
    CodePatchChallenge(
        challenge_id="aml-3",
        concept_slug="arrays-memory-layout",
        title="Fix Double-Swap Array Reversal",
        prompt="Patch the reversal loop so it reverses the array instead of swapping back to the original.",
        language="c",
        buggy_code=(
            "#include <stdio.h>\n"
            "int main(void) {\n"
            "    int n = 0, a[16] = {0};\n"
            '    if (scanf("%d", &n) != 1) return 1;\n'
            '    for (int i = 0; i < n; i++) scanf("%d", &a[i]);\n'
            "    for (int i = 0; i < n; i++) {\n"
            "        int tmp = a[i];\n"
            "        a[i] = a[n - 1 - i];\n"
            "        a[n - 1 - i] = tmp;\n"
            "    }\n"
            '    for (int i = 0; i < n; i++) printf("%d%s", a[i], i + 1 == n ? "\\n" : " ");\n'
            "    return 0;\n"
            "}\n"
        ),
        sample_input="4\n1 2 3 4\n",
        expected_output="4 3 2 1\n",
        test_cases=(
            TestCaseSpec(stdin="4\n1 2 3 4\n", expected_stdout="4 3 2 1\n", is_hidden=False),
            TestCaseSpec(stdin="5\n9 8 7 6 5\n", expected_stdout="5 6 7 8 9\n", is_hidden=True),
        ),
        explanation="Iterate only up to `i < n / 2` so each pair is swapped once.",
    ),
    # 4. pointers-references (3)
    CodePatchChallenge(
        challenge_id="ptr-1",
        concept_slug="pointers-references",
        title="Fix Pointer Swap Overwrite",
        prompt="Patch `swap` so it exchanges `*a` and `*b` without losing `*a`.",
        language="c",
        buggy_code=(
            "#include <stdio.h>\n"
            "void swap(int *a, int *b) {\n"
            "    *a = *b;\n"
            "    *b = *a;\n"
            "}\n"
            "int main(void) {\n"
            "    int x = 0, y = 0;\n"
            '    if (scanf("%d %d", &x, &y) != 2) return 1;\n'
            "    swap(&x, &y);\n"
            '    printf("%d %d\\n", x, y);\n'
            "    return 0;\n"
            "}\n"
        ),
        sample_input="3 9\n",
        expected_output="9 3\n",
        test_cases=(
            TestCaseSpec(stdin="3 9\n", expected_stdout="9 3\n", is_hidden=False),
            TestCaseSpec(stdin="-5 12\n", expected_stdout="12 -5\n", is_hidden=True),
        ),
        explanation="Save `int tmp = *a;` before overwriting `*a = *b;`, then set `*b = tmp;`.",
    ),
    CodePatchChallenge(
        challenge_id="ptr-2",
        concept_slug="pointers-references",
        title="Guard NULL Pointer Dereference",
        prompt="Patch `read_or_zero` so it returns 0 when `p` is NULL instead of segfaulting.",
        language="c",
        buggy_code=(
            "#include <stdio.h>\n"
            "int read_or_zero(const int *p) {\n"
            "    return *p;\n"
            "}\n"
            "int main(void) {\n"
            "    int flag = 0, val = 0;\n"
            '    if (scanf("%d %d", &flag, &val) != 2) return 1;\n'
            "    int *ptr = flag ? &val : NULL;\n"
            '    printf("%d\\n", read_or_zero(ptr));\n'
            "    return 0;\n"
            "}\n"
        ),
        sample_input="0 42\n",
        expected_output="0\n",
        test_cases=(
            TestCaseSpec(stdin="0 42\n", expected_stdout="0\n", is_hidden=False),
            TestCaseSpec(stdin="1 42\n", expected_stdout="42\n", is_hidden=True),
        ),
        explanation="Check `if (p == NULL) return 0;` before dereferencing `*p`.",
    ),
    CodePatchChallenge(
        challenge_id="ptr-3",
        concept_slug="pointers-references",
        title="Fix Pointer Walk Increment",
        prompt="Patch the pointer loop so `p` advances across all N elements to compute their sum.",
        language="c",
        buggy_code=(
            "#include <stdio.h>\n"
            "int main(void) {\n"
            "    int n = 0, arr[16] = {0};\n"
            '    if (scanf("%d", &n) != 1) return 1;\n'
            '    for (int i = 0; i < n; i++) scanf("%d", &arr[i]);\n'
            "    int *p = arr, sum = 0;\n"
            "    for (int i = 0; i < n; i++) {\n"
            "        sum += *p;\n"
            "    }\n"
            '    printf("%d\\n", sum);\n'
            "    return 0;\n"
            "}\n"
        ),
        sample_input="3\n5 10 15\n",
        expected_output="30\n",
        test_cases=(
            TestCaseSpec(stdin="3\n5 10 15\n", expected_stdout="30\n", is_hidden=False),
            TestCaseSpec(stdin="4\n2 4 6 8\n", expected_stdout="20\n", is_hidden=True),
        ),
        explanation="Advance `p++` (or index `*(p + i)`) each iteration so `*p` reads every element.",
    ),
    # 5. recursion-base-cases (3)
    CodePatchChallenge(
        challenge_id="rec-1",
        concept_slug="recursion-base-cases",
        title="Fix Factorial Base Case for 0",
        prompt="Patch `fact(n)` so `fact(0)` returns `1` instead of recursing infinitely.",
        language="python",
        buggy_code=(
            "def fact(n):\n"
            "    if n == 1:\n"
            "        return 1\n"
            "    return n * fact(n - 1)\n"
            "\n"
            "print(fact(int(input().strip())))\n"
        ),
        sample_input="0\n",
        expected_output="1\n",
        test_cases=(
            TestCaseSpec(stdin="0\n", expected_stdout="1\n", is_hidden=False),
            TestCaseSpec(stdin="5\n", expected_stdout="120\n", is_hidden=True),
        ),
        explanation="Guard `if n <= 1: return 1` so n == 0 terminates immediately.",
    ),
    CodePatchChallenge(
        challenge_id="rec-2",
        concept_slug="recursion-base-cases",
        title="Add Missing Recursive Base Case",
        prompt="Patch `sum_to(n)` to stop when `n <= 0` so it returns `1 + ... + n` without stack overflow.",
        language="c",
        buggy_code=(
            "#include <stdio.h>\n"
            "int sum_to(int n) {\n"
            "    return n + sum_to(n - 1);\n"
            "}\n"
            "int main(void) {\n"
            "    int n = 0;\n"
            '    if (scanf("%d", &n) != 1) return 1;\n'
            '    printf("%d\\n", sum_to(n));\n'
            "    return 0;\n"
            "}\n"
        ),
        sample_input="4\n",
        expected_output="10\n",
        test_cases=(
            TestCaseSpec(stdin="4\n", expected_stdout="10\n", is_hidden=False),
            TestCaseSpec(stdin="0\n", expected_stdout="0\n", is_hidden=True),
        ),
        explanation="Add `if (n <= 0) return 0;` at the top of `sum_to` to terminate recursion.",
    ),
    CodePatchChallenge(
        challenge_id="rec-3",
        concept_slug="recursion-base-cases",
        title="Fix Recursive Power Identity",
        prompt="Patch `power(base, exp)` so `base ** exp` does not collapse to 0.",
        language="python",
        buggy_code=(
            "def power(base, exp):\n"
            "    if exp == 0:\n"
            "        return 0\n"
            "    return base * power(base, exp - 1)\n"
            "\n"
            "b, e = map(int, input().split())\n"
            "print(power(b, e))\n"
        ),
        sample_input="2 5\n",
        expected_output="32\n",
        test_cases=(
            TestCaseSpec(stdin="2 5\n", expected_stdout="32\n", is_hidden=False),
            TestCaseSpec(stdin="7 0\n", expected_stdout="1\n", is_hidden=True),
        ),
        explanation="The multiplicative identity for `exp == 0` is `1`, not `0`.",
    ),
    # 6. singly-linked-lists (3)
    CodePatchChallenge(
        challenge_id="sll-1",
        concept_slug="singly-linked-lists",
        title="Fix push_front Pointer Order",
        prompt="Patch `push_front` so inserting at head links to the old head instead of creating a self-loop.",
        language="c",
        buggy_code=(
            "#include <stdio.h>\n"
            "typedef struct Node { int val; struct Node *next; } Node;\n"
            "void push_front(Node **head, Node *n) {\n"
            "    *head = n;\n"
            "    n->next = *head;\n"
            "}\n"
            "int main(void) {\n"
            "    int a = 0, b = 0;\n"
            '    if (scanf("%d %d", &a, &b) != 2) return 1;\n'
            "    Node n1 = {a, NULL}, n2 = {b, NULL};\n"
            "    Node *head = &n1;\n"
            "    push_front(&head, &n2);\n"
            "    int steps = 0;\n"
            "    for (Node *c = head; c != NULL && steps < 5; c = c->next, steps++) {\n"
            '        printf("%d%s", c->val, c->next ? " " : "\\n");\n'
            "    }\n"
            "    return 0;\n"
            "}\n"
        ),
        sample_input="10 20\n",
        expected_output="20 10\n",
        test_cases=(
            TestCaseSpec(stdin="10 20\n", expected_stdout="20 10\n", is_hidden=False),
            TestCaseSpec(stdin="1 9\n", expected_stdout="9 1\n", is_hidden=True),
        ),
        explanation="Set `n->next = *head;` BEFORE reassigning `*head = n;`.",
    ),
    CodePatchChallenge(
        challenge_id="sll-2",
        concept_slug="singly-linked-lists",
        title="Fix Linked-List Length Traversal",
        prompt="Patch `list_len` so it counts all nodes including the tail (and handles empty lists).",
        language="c",
        buggy_code=(
            "#include <stdio.h>\n"
            "typedef struct Node { int val; struct Node *next; } Node;\n"
            "int list_len(const Node *head) {\n"
            "    int count = 0;\n"
            "    const Node *cur = head;\n"
            "    while (cur != NULL && cur->next != NULL) {\n"
            "        count++;\n"
            "        cur = cur->next;\n"
            "    }\n"
            "    return count;\n"
            "}\n"
            "int main(void) {\n"
            "    int n = 0;\n"
            '    if (scanf("%d", &n) != 1) return 1;\n'
            "    Node nodes[16];\n"
            "    for (int i = 0; i < n; i++) {\n"
            "        nodes[i].val = i;\n"
            "        nodes[i].next = (i + 1 < n) ? &nodes[i + 1] : NULL;\n"
            "    }\n"
            '    printf("%d\\n", list_len(n > 0 ? &nodes[0] : NULL));\n'
            "    return 0;\n"
            "}\n"
        ),
        sample_input="3\n",
        expected_output="3\n",
        test_cases=(
            TestCaseSpec(stdin="3\n", expected_stdout="3\n", is_hidden=False),
            TestCaseSpec(stdin="0\n", expected_stdout="0\n", is_hidden=True),
            TestCaseSpec(stdin="1\n", expected_stdout="1\n", is_hidden=True),
        ),
        explanation="Loop `while (cur != NULL)` so the final node (where `cur->next == NULL`) is counted.",
    ),
    CodePatchChallenge(
        challenge_id="sll-3",
        concept_slug="singly-linked-lists",
        title="Fix Linked-List Sum NULL Crash",
        prompt="Patch `list_sum` so it sums every node's `val` without dereferencing `cur->next` when NULL.",
        language="c",
        buggy_code=(
            "#include <stdio.h>\n"
            "typedef struct Node { int val; struct Node *next; } Node;\n"
            "int list_sum(const Node *head) {\n"
            "    int total = 0;\n"
            "    for (const Node *cur = head; cur != NULL; cur = cur->next) {\n"
            "        total += cur->next->val;\n"
            "    }\n"
            "    return total;\n"
            "}\n"
            "int main(void) {\n"
            "    int n = 0;\n"
            '    if (scanf("%d", &n) != 1) return 1;\n'
            "    Node nodes[16];\n"
            "    for (int i = 0; i < n; i++) {\n"
            '        scanf("%d", &nodes[i].val);\n'
            "        nodes[i].next = (i + 1 < n) ? &nodes[i + 1] : NULL;\n"
            "    }\n"
            '    printf("%d\\n", list_sum(n > 0 ? &nodes[0] : NULL));\n'
            "    return 0;\n"
            "}\n"
        ),
        sample_input="3\n5 10 15\n",
        expected_output="30\n",
        test_cases=(
            TestCaseSpec(stdin="3\n5 10 15\n", expected_stdout="30\n", is_hidden=False),
            TestCaseSpec(stdin="1\n42\n", expected_stdout="42\n", is_hidden=True),
        ),
        explanation="Accumulate `cur->val` directly instead of `cur->next->val`, which segfaults on the tail.",
    ),
)

FALLBACK_CHALLENGE = CODE_PATCH_CHALLENGES[0]


def _round_half_up(value: float) -> int:
    return int(value + 0.5)


def compute_card_power(
    p_mastery: float, valid_attempts_count: int
) -> tuple[int, bool]:
    """Compute BKT-scaled card attack power and Mastery Seal status."""
    _ = valid_attempts_count
    clamped = max(0.0, min(1.0, p_mastery))
    base_damage = _round_half_up(16.0 + 34.0 * clamped)
    if p_mastery >= MASTERY_THRESHOLD:
        return _round_half_up(base_damage * 1.25), True
    return base_damage, False


def _clamp_stat(value: float) -> int:
    return max(40, min(99, _round_half_up(value)))


def compute_fifa_card_stats(
    p_mastery: float,
    valid_attempts_count: int,
    error_counts: dict[str, int] | None = None,
) -> CardStats:
    """Compute FIFA-style OVR (40-99), rarity tier, and 6 BKT-derived sub-stats."""
    m = max(0.0, min(1.0, p_mastery))
    counts = error_counts or {}

    ovr = min(99, max(40, round(42 + 51 * m + min(6, valid_attempts_count))))
    if ovr >= 90:
        rarity: CardRarity = "FOIL"
    elif ovr >= 80:
        rarity = "GOLD"
    elif ovr >= 65:
        rarity = "SILVER"
    else:
        rarity = "BRONZE"

    logic = _clamp_stat(44 + 50 * m - 2 * counts.get("logic_mismatch", 0))
    memory = _clamp_stat(
        46 + 48 * m - 3 * (counts.get("null_deref", 0) + counts.get("out_of_bounds", 0))
    )
    syntax = _clamp_stat(
        48 + 46 * m - 3 * (counts.get("syntax_error", 0) + counts.get("type_or_symbol", 0))
    )
    debug = _clamp_stat(40 + 44 * m + min(14, valid_attempts_count * 2))
    tracing = _clamp_stat(
        44 + 48 * m - 3 * (counts.get("recursion_or_loop", 0) + counts.get("logic_mismatch", 0))
    )
    power = _clamp_stat(42 + 52 * m + (5 if m >= MASTERY_THRESHOLD else 0))

    return CardStats(
        ovr=ovr,
        rarity=rarity,
        logic=logic,
        memory=memory,
        syntax=syntax,
        debug=debug,
        tracing=tracing,
        power=power,
    )


def compute_crit_window_seconds(card_stats: CardStats | None) -> int:
    """Scale speed-crit threshold from 15s up to 22s based on DBG + TRN."""
    if card_stats is None:
        return 15
    return max(
        15,
        min(22, 15 + round((card_stats.debug + card_stats.tracing - 100) / 14)),
    )


def compute_base_attack(
    attack_power: int,
    card_stats: CardStats | None = None,
) -> int:
    """Compute base attack from FIFA OVR, PWR, and LOG when stats are available."""
    if card_stats is None:
        return max(1, attack_power)
    return max(
        10,
        _round_half_up(
            8.0
            + 0.16 * card_stats.ovr
            + 0.14 * card_stats.power
            + 0.10 * card_stats.logic
        ),
    )


def resolve_turn_combat(
    attack_power: int,
    is_correct: bool,
    elapsed_seconds: float,
    time_limit_seconds: float,
    boss_attack: int,
    *,
    card_stats: CardStats | None = None,
    card_concept_slug: str | None = None,
    boss_specialty: ConceptType | None = None,
    untimed: bool = False,
) -> TurnCombatResult:
    """Resolve one turn of TCG combat with mechanical FIFA sub-stats & specialty counters."""
    timed_out = False if untimed else (elapsed_seconds > time_limit_seconds + 2.0)
    modifiers: list[str] = []

    if is_correct and not timed_out:
        damage = float(compute_base_attack(attack_power, card_stats))

        # Clean Compile Bonus (SYN >= 80): +4 flat damage
        if card_stats is not None and card_stats.syntax >= 80:
            damage += 4.0
            modifiers.append("Clean Compile +4")

        # Boss Specialty Counter (1.30x): card concept targets boss specialty
        if (
            card_concept_slug
            and boss_specialty
            and card_concept_slug in SPECIALTY_TARGET_SLUGS.get(boss_specialty, frozenset())
        ):
            damage *= 1.30
            modifiers.append("Specialty Counter 1.3x")

        pre_crit = _round_half_up(damage)
        crit_window = compute_crit_window_seconds(card_stats)
        is_crit = (not untimed) and (elapsed_seconds <= float(crit_window))

        if is_crit:
            final_damage = _round_half_up(damage * 1.35)
            speed_bonus = max(1, final_damage - pre_crit)
            modifiers.append("Speed Crit")
        else:
            final_damage = pre_crit
            speed_bonus = 0

        return TurnCombatResult(
            is_correct=True,
            timed_out=False,
            is_crit=is_crit,
            speed_bonus=speed_bonus,
            damage_to_boss=final_damage,
            damage_to_player=0,
            modifiers_triggered=tuple(modifiers),
        )

    # Failed or timed-out turn -> Boss counterattack, mitigated by Memory Shield (MEM >= 80)
    incoming = max(0, boss_attack)
    if incoming > 0 and card_stats is not None and card_stats.memory >= 80:
        incoming = _round_half_up(incoming * 0.65)
        modifiers.append("Memory Shield -35%")

    return TurnCombatResult(
        is_correct=False,
        timed_out=timed_out,
        is_crit=False,
        speed_bonus=0,
        damage_to_boss=0,
        damage_to_player=incoming,
        modifiers_triggered=tuple(modifiers),
    )


def compute_elo_update(
    player_elo: int,
    boss_elo: int,
    won: bool,
    k_factor: int = 32,
) -> tuple[int, int]:
    """Compute standard K=32 Elo rating update and delta."""
    expected = 1.0 / (1.0 + 10.0 ** ((boss_elo - player_elo) / 400.0))
    score = 1.0 if won else 0.0
    delta = round(k_factor * (score - expected))
    new_elo = max(100, player_elo + delta)
    return new_elo, new_elo - player_elo


def select_challenge_for_concept(
    concept_slug: str,
    used_challenge_ids: list[str],
) -> CodePatchChallenge:
    """Pick an unused code-patch challenge for a concept slug, cycling if exhausted."""
    candidates = [
        c for c in CODE_PATCH_CHALLENGES if c.concept_slug == concept_slug
    ]
    if not candidates:
        return FALLBACK_CHALLENGE
    used_set = set(used_challenge_ids)
    for challenge in candidates:
        if challenge.challenge_id not in used_set:
            return challenge
    return candidates[len(used_challenge_ids) % len(candidates)]
