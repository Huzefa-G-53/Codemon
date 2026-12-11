"""Hand-written multi-style reference solutions used when the LLM gateway is unavailable."""

from __future__ import annotations

STYLES: tuple[str, ...] = (
    "helper_function",
    "index_based",
    "slicing_or_pointer",
    "accumulator_param",
)

FALLBACK_SOLUTIONS: dict[str, dict[str, dict[str, str]]] = {
    "factorial": {
        "python": {
            "helper_function": """import sys


def factorial(n: int) -> int:
    if n <= 1:
        return 1
    return n * factorial(n - 1)


def main() -> None:
    n = int(sys.stdin.read().strip())
    print(factorial(n))


if __name__ == "__main__":
    main()
""",
            "index_based": """import sys


def prod_range(lo: int, hi: int) -> int:
    if lo > hi:
        return 1
    if lo == hi:
        return lo
    return lo * prod_range(lo + 1, hi)


def main() -> None:
    n = int(sys.stdin.read().strip())
    print(prod_range(1, n))


if __name__ == "__main__":
    main()
""",
            "slicing_or_pointer": """import sys


def factorial_split(lo: int, hi: int) -> int:
    if lo > hi:
        return 1
    if lo == hi:
        return lo
    mid = (lo + hi) // 2
    return factorial_split(lo, mid) * factorial_split(mid + 1, hi)


def main() -> None:
    n = int(sys.stdin.read().strip())
    print(factorial_split(1, n))


if __name__ == "__main__":
    main()
""",
            "accumulator_param": """import sys


def factorial_acc(n: int, acc: int) -> int:
    if n <= 0:
        return acc
    return factorial_acc(n - 1, acc * n)


def main() -> None:
    n = int(sys.stdin.read().strip())
    print(factorial_acc(n, 1))


if __name__ == "__main__":
    main()
""",
        },
        "c": {
            "helper_function": """#include <stdio.h>

long long factorial(int n) {
    if (n <= 1) {
        return 1;
    }
    return (long long)n * factorial(n - 1);
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    printf("%lld\\n", factorial(n));
    return 0;
}
""",
            "index_based": """#include <stdio.h>

long long prod_range(int lo, int hi) {
    if (lo > hi) {
        return 1;
    }
    if (lo == hi) {
        return lo;
    }
    return (long long)lo * prod_range(lo + 1, hi);
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    printf("%lld\\n", prod_range(1, n));
    return 0;
}
""",
            "slicing_or_pointer": """#include <stdio.h>

long long factorial_split(int lo, int hi) {
    if (lo > hi) {
        return 1;
    }
    if (lo == hi) {
        return lo;
    }
    int mid = (lo + hi) / 2;
    return factorial_split(lo, mid) * factorial_split(mid + 1, hi);
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    printf("%lld\\n", factorial_split(1, n));
    return 0;
}
""",
            "accumulator_param": """#include <stdio.h>

long long factorial_acc(int n, long long acc) {
    if (n <= 0) {
        return acc;
    }
    return factorial_acc(n - 1, acc * n);
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    printf("%lld\\n", factorial_acc(n, 1));
    return 0;
}
""",
        },
    },
    "power": {
        "python": {
            "helper_function": """import sys


def power(base: int, exp: int) -> int:
    if exp == 0:
        return 1
    if exp == 1:
        return base
    return base * power(base, exp - 1)


def main() -> None:
    base, exp = map(int, sys.stdin.read().split())
    print(power(base, exp))


if __name__ == "__main__":
    main()
""",
            "index_based": """import sys


def power_step(base: int, step: int, exp: int) -> int:
    if step >= exp:
        return 1
    return base * power_step(base, step + 1, exp)


def main() -> None:
    base, exp = map(int, sys.stdin.read().split())
    print(power_step(base, 0, exp))


if __name__ == "__main__":
    main()
""",
            "slicing_or_pointer": """import sys


def fast_power(base: int, exp: int) -> int:
    if exp == 0:
        return 1
    if exp == 1:
        return base
    half = fast_power(base, exp // 2)
    if exp % 2 == 0:
        return half * half
    return base * half * half


def main() -> None:
    base, exp = map(int, sys.stdin.read().split())
    print(fast_power(base, exp))


if __name__ == "__main__":
    main()
""",
            "accumulator_param": """import sys


def power_acc(base: int, exp: int, acc: int) -> int:
    if exp == 0:
        return acc
    return power_acc(base, exp - 1, acc * base)


def main() -> None:
    base, exp = map(int, sys.stdin.read().split())
    print(power_acc(base, exp, 1))


if __name__ == "__main__":
    main()
""",
        },
        "c": {
            "helper_function": """#include <stdio.h>

long long power(long long base, int exp) {
    if (exp == 0) {
        return 1;
    }
    if (exp == 1) {
        return base;
    }
    return base * power(base, exp - 1);
}

int main(void) {
    long long base = 0;
    int exp = 0;
    if (scanf("%lld %d", &base, &exp) != 2) return 0;
    printf("%lld\\n", power(base, exp));
    return 0;
}
""",
            "index_based": """#include <stdio.h>

long long power_step(long long base, int step, int exp) {
    if (step >= exp) {
        return 1;
    }
    return base * power_step(base, step + 1, exp);
}

int main(void) {
    long long base = 0;
    int exp = 0;
    if (scanf("%lld %d", &base, &exp) != 2) return 0;
    printf("%lld\\n", power_step(base, 0, exp));
    return 0;
}
""",
            "slicing_or_pointer": """#include <stdio.h>

long long fast_power(long long base, int exp) {
    if (exp == 0) {
        return 1;
    }
    if (exp == 1) {
        return base;
    }
    long long half = fast_power(base, exp / 2);
    if (exp % 2 == 0) {
        return half * half;
    }
    return base * half * half;
}

int main(void) {
    long long base = 0;
    int exp = 0;
    if (scanf("%lld %d", &base, &exp) != 2) return 0;
    printf("%lld\\n", fast_power(base, exp));
    return 0;
}
""",
            "accumulator_param": """#include <stdio.h>

long long power_acc(long long base, int exp, long long acc) {
    if (exp == 0) {
        return acc;
    }
    return power_acc(base, exp - 1, acc * base);
}

int main(void) {
    long long base = 0;
    int exp = 0;
    if (scanf("%lld %d", &base, &exp) != 2) return 0;
    printf("%lld\\n", power_acc(base, exp, 1));
    return 0;
}
""",
        },
    },
    "sum_of_digits": {
        "python": {
            "helper_function": """import sys


def digit_sum(n: int) -> int:
    if n < 10:
        return n
    return (n % 10) + digit_sum(n // 10)


def main() -> None:
    n = int(sys.stdin.read().strip())
    print(digit_sum(n))


if __name__ == "__main__":
    main()
""",
            "index_based": """import sys


def digit_sum_idx(digits: str, idx: int) -> int:
    if idx >= len(digits):
        return 0
    return int(digits[idx]) + digit_sum_idx(digits, idx + 1)


def main() -> None:
    s = sys.stdin.read().strip()
    print(digit_sum_idx(s, 0))


if __name__ == "__main__":
    main()
""",
            "slicing_or_pointer": """import sys


def digit_sum_slice(digits: str) -> int:
    if not digits:
        return 0
    return int(digits[0]) + digit_sum_slice(digits[1:])


def main() -> None:
    s = sys.stdin.read().strip()
    print(digit_sum_slice(s))


if __name__ == "__main__":
    main()
""",
            "accumulator_param": """import sys


def digit_sum_acc(n: int, acc: int) -> int:
    if n == 0:
        return acc
    return digit_sum_acc(n // 10, acc + (n % 10))


def main() -> None:
    n = int(sys.stdin.read().strip())
    print(digit_sum_acc(n, 0))


if __name__ == "__main__":
    main()
""",
        },
        "c": {
            "helper_function": """#include <stdio.h>

int digit_sum(long long n) {
    if (n < 10) {
        return (int)n;
    }
    return (int)(n % 10) + digit_sum(n / 10);
}

int main(void) {
    long long n = 0;
    if (scanf("%lld", &n) != 1) return 0;
    printf("%d\\n", digit_sum(n));
    return 0;
}
""",
            "index_based": """#include <stdio.h>

int digit_sum_idx(const char *s, int idx) {
    if (s[idx] == '\\0') {
        return 0;
    }
    return (s[idx] - '0') + digit_sum_idx(s, idx + 1);
}

int main(void) {
    char s[32];
    if (scanf("%31s", s) != 1) return 0;
    printf("%d\\n", digit_sum_idx(s, 0));
    return 0;
}
""",
            "slicing_or_pointer": """#include <stdio.h>

int digit_sum_ptr(const char *p) {
    if (*p == '\\0') {
        return 0;
    }
    return (*p - '0') + digit_sum_ptr(p + 1);
}

int main(void) {
    char s[32];
    if (scanf("%31s", s) != 1) return 0;
    printf("%d\\n", digit_sum_ptr(s));
    return 0;
}
""",
            "accumulator_param": """#include <stdio.h>

int digit_sum_acc(long long n, int acc) {
    if (n == 0) {
        return acc;
    }
    return digit_sum_acc(n / 10, acc + (int)(n % 10));
}

int main(void) {
    long long n = 0;
    if (scanf("%lld", &n) != 1) return 0;
    printf("%d\\n", digit_sum_acc(n, 0));
    return 0;
}
""",
        },
    },
    "reverse_string": {
        "python": {
            "helper_function": """import sys


def reverse_str(s: str) -> str:
    if len(s) <= 1:
        return s
    return reverse_str(s[1:]) + s[0]


def main() -> None:
    s = sys.stdin.read().strip()
    print(reverse_str(s))


if __name__ == "__main__":
    main()
""",
            "index_based": """import sys


def reverse_idx(s: str, idx: int) -> str:
    if idx < 0:
        return ""
    return s[idx] + reverse_idx(s, idx - 1)


def main() -> None:
    s = sys.stdin.read().strip()
    print(reverse_idx(s, len(s) - 1))


if __name__ == "__main__":
    main()
""",
            "slicing_or_pointer": """import sys


def reverse_ends(s: str) -> str:
    if len(s) <= 1:
        return s
    return s[-1] + reverse_ends(s[1:-1]) + s[0]


def main() -> None:
    s = sys.stdin.read().strip()
    print(reverse_ends(s))


if __name__ == "__main__":
    main()
""",
            "accumulator_param": """import sys


def reverse_acc(s: str, idx: int, acc: str) -> str:
    if idx >= len(s):
        return acc
    return reverse_acc(s, idx + 1, s[idx] + acc)


def main() -> None:
    s = sys.stdin.read().strip()
    print(reverse_acc(s, 0, ""))


if __name__ == "__main__":
    main()
""",
        },
        "c": {
            "helper_function": """#include <stdio.h>
#include <string.h>

void reverse_swap(char *s, int l, int r) {
    if (l >= r) {
        return;
    }
    char tmp = s[l];
    s[l] = s[r];
    s[r] = tmp;
    reverse_swap(s, l + 1, r - 1);
}

int main(void) {
    char s[256];
    if (scanf("%255s", s) != 1) return 0;
    reverse_swap(s, 0, (int)strlen(s) - 1);
    printf("%s\\n", s);
    return 0;
}
""",
            "index_based": """#include <stdio.h>
#include <string.h>

void print_rev_idx(const char *s, int idx) {
    if (idx < 0) {
        return;
    }
    putchar(s[idx]);
    print_rev_idx(s, idx - 1);
}

int main(void) {
    char s[256];
    if (scanf("%255s", s) != 1) return 0;
    print_rev_idx(s, (int)strlen(s) - 1);
    putchar('\\n');
    return 0;
}
""",
            "slicing_or_pointer": """#include <stdio.h>

void print_rev_ptr(const char *p) {
    if (*p == '\\0') {
        return;
    }
    print_rev_ptr(p + 1);
    putchar(*p);
}

int main(void) {
    char s[256];
    if (scanf("%255s", s) != 1) return 0;
    print_rev_ptr(s);
    putchar('\\n');
    return 0;
}
""",
            "accumulator_param": """#include <stdio.h>
#include <string.h>

void build_rev_acc(const char *s, int idx, char *out, int out_idx) {
    if (idx < 0) {
        out[out_idx] = '\\0';
        return;
    }
    out[out_idx] = s[idx];
    build_rev_acc(s, idx - 1, out, out_idx + 1);
}

int main(void) {
    char s[256];
    char out[256];
    if (scanf("%255s", s) != 1) return 0;
    build_rev_acc(s, (int)strlen(s) - 1, out, 0);
    printf("%s\\n", out);
    return 0;
}
""",
        },
    },
    "palindrome": {
        "python": {
            "helper_function": """import sys


def check_pal(s: str, l: int, r: int) -> bool:
    if l >= r:
        return True
    if s[l] != s[r]:
        return False
    return check_pal(s, l + 1, r - 1)


def main() -> None:
    s = sys.stdin.read().strip()
    print("YES" if check_pal(s, 0, len(s) - 1) else "NO")


if __name__ == "__main__":
    main()
""",
            "index_based": """import sys


def is_pal_idx(s: str, i: int) -> bool:
    j = len(s) - 1 - i
    if i >= j:
        return True
    return s[i] == s[j] and is_pal_idx(s, i + 1)


def main() -> None:
    s = sys.stdin.read().strip()
    print("YES" if is_pal_idx(s, 0) else "NO")


if __name__ == "__main__":
    main()
""",
            "slicing_or_pointer": """import sys


def is_pal_slice(s: str) -> bool:
    if len(s) <= 1:
        return True
    if s[0] != s[-1]:
        return False
    return is_pal_slice(s[1:-1])


def main() -> None:
    s = sys.stdin.read().strip()
    print("YES" if is_pal_slice(s) else "NO")


if __name__ == "__main__":
    main()
""",
            "accumulator_param": """import sys


def is_pal_acc(s: str, l: int, r: int, ok: bool) -> bool:
    if not ok:
        return False
    if l >= r:
        return ok
    return is_pal_acc(s, l + 1, r - 1, ok and s[l] == s[r])


def main() -> None:
    s = sys.stdin.read().strip()
    print("YES" if is_pal_acc(s, 0, len(s) - 1, True) else "NO")


if __name__ == "__main__":
    main()
""",
        },
        "c": {
            "helper_function": """#include <stdio.h>
#include <string.h>

int check_pal(const char *s, int l, int r) {
    if (l >= r) {
        return 1;
    }
    if (s[l] != s[r]) {
        return 0;
    }
    return check_pal(s, l + 1, r - 1);
}

int main(void) {
    char s[256];
    if (scanf("%255s", s) != 1) return 0;
    printf("%s\\n", check_pal(s, 0, (int)strlen(s) - 1) ? "YES" : "NO");
    return 0;
}
""",
            "index_based": """#include <stdio.h>
#include <string.h>

int is_pal_idx(const char *s, int i, int n) {
    int j = n - 1 - i;
    if (i >= j) {
        return 1;
    }
    return s[i] == s[j] && is_pal_idx(s, i + 1, n);
}

int main(void) {
    char s[256];
    if (scanf("%255s", s) != 1) return 0;
    printf("%s\\n", is_pal_idx(s, 0, (int)strlen(s)) ? "YES" : "NO");
    return 0;
}
""",
            "slicing_or_pointer": """#include <stdio.h>
#include <string.h>

int is_pal_ptr(const char *left, const char *right) {
    if (left >= right) {
        return 1;
    }
    if (*left != *right) {
        return 0;
    }
    return is_pal_ptr(left + 1, right - 1);
}

int main(void) {
    char s[256];
    if (scanf("%255s", s) != 1) return 0;
    int len = (int)strlen(s);
    printf("%s\\n", is_pal_ptr(s, s + len - 1) ? "YES" : "NO");
    return 0;
}
""",
            "accumulator_param": """#include <stdio.h>
#include <string.h>

int is_pal_acc(const char *s, int l, int r, int ok) {
    if (!ok) {
        return 0;
    }
    if (l >= r) {
        return ok;
    }
    return is_pal_acc(s, l + 1, r - 1, ok && s[l] == s[r]);
}

int main(void) {
    char s[256];
    if (scanf("%255s", s) != 1) return 0;
    printf("%s\\n", is_pal_acc(s, 0, (int)strlen(s) - 1, 1) ? "YES" : "NO");
    return 0;
}
""",
        },
    },
    "count_occurrences": {
        "python": {
            "helper_function": """import sys


def count_x(arr: list[int], n: int, x: int) -> int:
    if n <= 0:
        return 0
    if n == 1:
        return 1 if arr[0] == x else 0
    hit = 1 if arr[n - 1] == x else 0
    return hit + count_x(arr, n - 1, x)


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(count_x(arr, n, x))


if __name__ == "__main__":
    main()
""",
            "index_based": """import sys


def count_from(arr: list[int], idx: int, x: int) -> int:
    if idx >= len(arr):
        return 0
    hit = 1 if arr[idx] == x else 0
    return hit + count_from(arr, idx + 1, x)


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(count_from(arr, 0, x))


if __name__ == "__main__":
    main()
""",
            "slicing_or_pointer": """import sys


def count_slice(arr: list[int], x: int) -> int:
    if not arr:
        return 0
    if len(arr) == 1:
        return 1 if arr[0] == x else 0
    hit = 1 if arr[0] == x else 0
    return hit + count_slice(arr[1:], x)


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(count_slice(arr, x))


if __name__ == "__main__":
    main()
""",
            "accumulator_param": """import sys


def count_acc(arr: list[int], idx: int, x: int, acc: int) -> int:
    if idx >= len(arr):
        return acc
    next_acc = acc + 1 if arr[idx] == x else acc
    return count_acc(arr, idx + 1, x, next_acc)


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(count_acc(arr, 0, x, 0))


if __name__ == "__main__":
    main()
""",
        },
        "c": {
            "helper_function": """#include <stdio.h>

int count_x(const int *arr, int n, int x) {
    if (n <= 0) {
        return 0;
    }
    if (n == 1) {
        return (arr[0] == x) ? 1 : 0;
    }
    int hit = (arr[n - 1] == x) ? 1 : 0;
    return hit + count_x(arr, n - 1, x);
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", count_x(arr, n, x));
    return 0;
}
""",
            "index_based": """#include <stdio.h>

int count_from(const int *arr, int idx, int n, int x) {
    if (idx >= n) {
        return 0;
    }
    int hit = (arr[idx] == x) ? 1 : 0;
    return hit + count_from(arr, idx + 1, n, x);
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", count_from(arr, 0, n, x));
    return 0;
}
""",
            "slicing_or_pointer": """#include <stdio.h>

int count_ptr(const int *p, int n, int x) {
    if (n <= 0) {
        return 0;
    }
    if (n == 1) {
        return (*p == x) ? 1 : 0;
    }
    int hit = (*p == x) ? 1 : 0;
    return hit + count_ptr(p + 1, n - 1, x);
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", count_ptr(arr, n, x));
    return 0;
}
""",
            "accumulator_param": """#include <stdio.h>

int count_acc(const int *arr, int idx, int n, int x, int acc) {
    if (idx >= n) {
        return acc;
    }
    int next_acc = (arr[idx] == x) ? acc + 1 : acc;
    return count_acc(arr, idx + 1, n, x, next_acc);
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", count_acc(arr, 0, n, x, 0));
    return 0;
}
""",
        },
    },
    "array_sum": {
        "python": {
            "helper_function": """import sys


def sum_prefix(arr: list[int], n: int) -> int:
    if n <= 0:
        return 0
    return sum_prefix(arr, n - 1) + arr[n - 1]


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(sum_prefix(arr, n))


if __name__ == "__main__":
    main()
""",
            "index_based": """import sys


def sum_range(arr: list[int], l: int, r: int) -> int:
    if l > r:
        return 0
    if l == r:
        return arr[l]
    mid = (l + r) // 2
    return sum_range(arr, l, mid) + sum_range(arr, mid + 1, r)


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(sum_range(arr, 0, n - 1))


if __name__ == "__main__":
    main()
""",
            "slicing_or_pointer": """import sys


def sum_slice(arr: list[int]) -> int:
    if not arr:
        return 0
    return arr[0] + sum_slice(arr[1:])


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(sum_slice(arr))


if __name__ == "__main__":
    main()
""",
            "accumulator_param": """import sys


def sum_acc(arr: list[int], idx: int, acc: int) -> int:
    if idx >= len(arr):
        return acc
    return sum_acc(arr, idx + 1, acc + arr[idx])


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(sum_acc(arr, 0, 0))


if __name__ == "__main__":
    main()
""",
        },
        "c": {
            "helper_function": """#include <stdio.h>

long long sum_prefix(const int *arr, int n) {
    if (n <= 0) {
        return 0;
    }
    return sum_prefix(arr, n - 1) + arr[n - 1];
}

int main(void) {
    int n = 0;
    int arr[64];
    if (scanf("%d", &n) != 1) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%lld\\n", sum_prefix(arr, n));
    return 0;
}
""",
            "index_based": """#include <stdio.h>

long long sum_range(const int *arr, int l, int r) {
    if (l > r) {
        return 0;
    }
    if (l == r) {
        return arr[l];
    }
    int mid = (l + r) / 2;
    return sum_range(arr, l, mid) + sum_range(arr, mid + 1, r);
}

int main(void) {
    int n = 0;
    int arr[64];
    if (scanf("%d", &n) != 1) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%lld\\n", sum_range(arr, 0, n - 1));
    return 0;
}
""",
            "slicing_or_pointer": """#include <stdio.h>

long long sum_ptr(const int *p, int n) {
    if (n <= 0) {
        return 0;
    }
    return *p + sum_ptr(p + 1, n - 1);
}

int main(void) {
    int n = 0;
    int arr[64];
    if (scanf("%d", &n) != 1) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%lld\\n", sum_ptr(arr, n));
    return 0;
}
""",
            "accumulator_param": """#include <stdio.h>

long long sum_acc(const int *arr, int idx, int n, long long acc) {
    if (idx >= n) {
        return acc;
    }
    return sum_acc(arr, idx + 1, n, acc + arr[idx]);
}

int main(void) {
    int n = 0;
    int arr[64];
    if (scanf("%d", &n) != 1) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%lld\\n", sum_acc(arr, 0, n, 0));
    return 0;
}
""",
        },
    },
    "binary_search": {
        "python": {
            "helper_function": """import sys


def bsearch(arr: list[int], target: int, l: int, r: int) -> int:
    if l > r:
        return -1
    mid = (l + r) // 2
    if arr[mid] == target:
        return mid
    if target < arr[mid]:
        return bsearch(arr, target, l, mid - 1)
    return bsearch(arr, target, mid + 1, r)


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(bsearch(arr, x, 0, n - 1))


if __name__ == "__main__":
    main()
""",
            "index_based": """import sys


def bsearch_idx(arr: list[int], target: int, lo: int, hi: int) -> int:
    if lo > hi:
        return -1
    mid = lo + (hi - lo) // 2
    if arr[mid] < target:
        return bsearch_idx(arr, target, mid + 1, hi)
    if arr[mid] > target:
        return bsearch_idx(arr, target, lo, mid - 1)
    return mid


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(bsearch_idx(arr, x, 0, n - 1))


if __name__ == "__main__":
    main()
""",
            "slicing_or_pointer": """import sys


def bsearch_slice(arr: list[int], target: int, offset: int) -> int:
    if not arr:
        return -1
    mid = len(arr) // 2
    if arr[mid] == target:
        return offset + mid
    if target < arr[mid]:
        return bsearch_slice(arr[:mid], target, offset)
    return bsearch_slice(arr[mid + 1 :], target, offset + mid + 1)


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(bsearch_slice(arr, x, 0))


if __name__ == "__main__":
    main()
""",
            "accumulator_param": """import sys


def bsearch_acc(arr: list[int], target: int, l: int, r: int, found: int) -> int:
    if found != -1:
        return found
    if l > r:
        return -1
    mid = (l + r) // 2
    if arr[mid] == target:
        return bsearch_acc(arr, target, l, r, mid)
    if target < arr[mid]:
        return bsearch_acc(arr, target, l, mid - 1, -1)
    return bsearch_acc(arr, target, mid + 1, r, -1)


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(bsearch_acc(arr, x, 0, n - 1, -1))


if __name__ == "__main__":
    main()
""",
        },
        "c": {
            "helper_function": """#include <stdio.h>

int bsearch_rec(const int *arr, int target, int l, int r) {
    if (l > r) {
        return -1;
    }
    int mid = (l + r) / 2;
    if (arr[mid] == target) {
        return mid;
    }
    if (target < arr[mid]) {
        return bsearch_rec(arr, target, l, mid - 1);
    }
    return bsearch_rec(arr, target, mid + 1, r);
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", bsearch_rec(arr, x, 0, n - 1));
    return 0;
}
""",
            "index_based": """#include <stdio.h>

int bsearch_idx(const int *arr, int target, int lo, int hi) {
    if (lo > hi) {
        return -1;
    }
    int mid = lo + (hi - lo) / 2;
    if (arr[mid] < target) {
        return bsearch_idx(arr, target, mid + 1, hi);
    }
    if (arr[mid] > target) {
        return bsearch_idx(arr, target, lo, mid - 1);
    }
    return mid;
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", bsearch_idx(arr, x, 0, n - 1));
    return 0;
}
""",
            "slicing_or_pointer": """#include <stdio.h>

int bsearch_ptr(const int *p, int n, int target, int offset) {
    if (n <= 0) {
        return -1;
    }
    int mid = n / 2;
    if (p[mid] == target) {
        return offset + mid;
    }
    if (target < p[mid]) {
        return bsearch_ptr(p, mid, target, offset);
    }
    return bsearch_ptr(p + mid + 1, n - mid - 1, target, offset + mid + 1);
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", bsearch_ptr(arr, n, x, 0));
    return 0;
}
""",
            "accumulator_param": """#include <stdio.h>

int bsearch_acc(const int *arr, int target, int l, int r, int found) {
    if (found != -1) {
        return found;
    }
    if (l > r) {
        return -1;
    }
    int mid = (l + r) / 2;
    if (arr[mid] == target) {
        return bsearch_acc(arr, target, l, r, mid);
    }
    if (target < arr[mid]) {
        return bsearch_acc(arr, target, l, mid - 1, -1);
    }
    return bsearch_acc(arr, target, mid + 1, r, -1);
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", bsearch_acc(arr, x, 0, n - 1, -1));
    return 0;
}
""",
        },
    },
    "fibonacci": {
        "python": {
            "helper_function": """import sys


def fib(n: int) -> int:
    if n <= 1:
        return n
    return fib(n - 1) + fib(n - 2)


def main() -> None:
    n = int(sys.stdin.read().strip())
    print(fib(n))


if __name__ == "__main__":
    main()
""",
            "index_based": """import sys


def fib_memo(n: int, memo: dict[int, int]) -> int:
    if n <= 1:
        return n
    if n in memo:
        return memo[n]
    memo[n] = fib_memo(n - 1, memo) + fib_memo(n - 2, memo)
    return memo[n]


def main() -> None:
    n = int(sys.stdin.read().strip())
    print(fib_memo(n, {}))


if __name__ == "__main__":
    main()
""",
            "slicing_or_pointer": """import sys


def fib_pair(n: int) -> tuple[int, int]:
    if n == 0:
        return 0, 1
    a, b = fib_pair(n // 2)
    c = a * (2 * b - a)
    d = a * a + b * b
    if n % 2 == 0:
        return c, d
    return d, c + d


def main() -> None:
    n = int(sys.stdin.read().strip())
    print(fib_pair(n)[0])


if __name__ == "__main__":
    main()
""",
            "accumulator_param": """import sys


def fib_acc(n: int, a: int, b: int) -> int:
    if n == 0:
        return a
    if n == 1:
        return b
    return fib_acc(n - 1, b, a + b)


def main() -> None:
    n = int(sys.stdin.read().strip())
    print(fib_acc(n, 0, 1))


if __name__ == "__main__":
    main()
""",
        },
        "c": {
            "helper_function": """#include <stdio.h>

long long fib(int n) {
    if (n <= 1) {
        return n;
    }
    return fib(n - 1) + fib(n - 2);
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    printf("%lld\\n", fib(n));
    return 0;
}
""",
            "index_based": """#include <stdio.h>

long long fib_memo(int n, long long *memo) {
    if (n <= 1) {
        return n;
    }
    if (memo[n] != -1) {
        return memo[n];
    }
    memo[n] = fib_memo(n - 1, memo) + fib_memo(n - 2, memo);
    return memo[n];
}

int main(void) {
    int n = 0;
    long long memo[32];
    for (int i = 0; i < 32; i++) memo[i] = -1;
    if (scanf("%d", &n) != 1) return 0;
    printf("%lld\\n", fib_memo(n, memo));
    return 0;
}
""",
            "slicing_or_pointer": """#include <stdio.h>

void fib_pair(int n, long long *out_a, long long *out_b) {
    if (n == 0) {
        *out_a = 0;
        *out_b = 1;
        return;
    }
    long long a = 0, b = 0;
    fib_pair(n / 2, &a, &b);
    long long c = a * (2 * b - a);
    long long d = a * a + b * b;
    if (n % 2 == 0) {
        *out_a = c;
        *out_b = d;
    } else {
        *out_a = d;
        *out_b = c + d;
    }
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    long long a = 0, b = 0;
    fib_pair(n, &a, &b);
    printf("%lld\\n", a);
    return 0;
}
""",
            "accumulator_param": """#include <stdio.h>

long long fib_acc(int n, long long a, long long b) {
    if (n == 0) {
        return a;
    }
    if (n == 1) {
        return b;
    }
    return fib_acc(n - 1, b, a + b);
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    printf("%lld\\n", fib_acc(n, 0, 1));
    return 0;
}
""",
        },
    },
    "gcd": {
        "python": {
            "helper_function": """import sys


def gcd(a: int, b: int) -> int:
    if b == 0:
        return a
    return gcd(b, a % b)


def main() -> None:
    a, b = map(int, sys.stdin.read().split())
    print(gcd(a, b))


if __name__ == "__main__":
    main()
""",
            "index_based": """import sys


def gcd_sub(a: int, b: int) -> int:
    if a == 0:
        return b
    if b == 0:
        return a
    if a == b:
        return a
    if a > b:
        return gcd_sub(a % b, b)
    return gcd_sub(a, b % a)


def main() -> None:
    a, b = map(int, sys.stdin.read().split())
    print(gcd_sub(a, b))


if __name__ == "__main__":
    main()
""",
            "slicing_or_pointer": """import sys


def gcd_stein(a: int, b: int) -> int:
    if a == 0:
        return b
    if b == 0:
        return a
    if a % 2 == 0 and b % 2 == 0:
        return 2 * gcd_stein(a // 2, b // 2)
    if a % 2 == 0:
        return gcd_stein(a // 2, b)
    if b % 2 == 0:
        return gcd_stein(a, b // 2)
    if a >= b:
        return gcd_stein((a - b) // 2, b)
    return gcd_stein(a, (b - a) // 2)


def main() -> None:
    a, b = map(int, sys.stdin.read().split())
    print(gcd_stein(a, b))


if __name__ == "__main__":
    main()
""",
            "accumulator_param": """import sys


def gcd_acc(a: int, b: int, mult: int) -> int:
    if a == 0:
        return b * mult
    if b == 0:
        return a * mult
    if a % 2 == 0 and b % 2 == 0:
        return gcd_acc(a // 2, b // 2, mult * 2)
    return gcd_acc(b, a % b, mult)


def main() -> None:
    a, b = map(int, sys.stdin.read().split())
    print(gcd_acc(a, b, 1))


if __name__ == "__main__":
    main()
""",
        },
        "c": {
            "helper_function": """#include <stdio.h>

int gcd(int a, int b) {
    if (b == 0) {
        return a;
    }
    return gcd(b, a % b);
}

int main(void) {
    int a = 0, b = 0;
    if (scanf("%d %d", &a, &b) != 2) return 0;
    printf("%d\\n", gcd(a, b));
    return 0;
}
""",
            "index_based": """#include <stdio.h>

int gcd_branch(int a, int b) {
    if (a == 0) {
        return b;
    }
    if (b == 0) {
        return a;
    }
    if (a == b) {
        return a;
    }
    if (a > b) {
        return gcd_branch(a % b, b);
    }
    return gcd_branch(a, b % a);
}

int main(void) {
    int a = 0, b = 0;
    if (scanf("%d %d", &a, &b) != 2) return 0;
    printf("%d\\n", gcd_branch(a, b));
    return 0;
}
""",
            "slicing_or_pointer": """#include <stdio.h>

int gcd_stein(int a, int b) {
    if (a == 0) {
        return b;
    }
    if (b == 0) {
        return a;
    }
    if (a % 2 == 0 && b % 2 == 0) {
        return 2 * gcd_stein(a / 2, b / 2);
    }
    if (a % 2 == 0) {
        return gcd_stein(a / 2, b);
    }
    if (b % 2 == 0) {
        return gcd_stein(a, b / 2);
    }
    if (a >= b) {
        return gcd_stein((a - b) / 2, b);
    }
    return gcd_stein(a, (b - a) / 2);
}

int main(void) {
    int a = 0, b = 0;
    if (scanf("%d %d", &a, &b) != 2) return 0;
    printf("%d\\n", gcd_stein(a, b));
    return 0;
}
""",
            "accumulator_param": """#include <stdio.h>

int gcd_acc(int a, int b, int mult) {
    if (a == 0) {
        return b * mult;
    }
    if (b == 0) {
        return a * mult;
    }
    if (a % 2 == 0 && b % 2 == 0) {
        return gcd_acc(a / 2, b / 2, mult * 2);
    }
    return gcd_acc(b, a % b, mult);
}

int main(void) {
    int a = 0, b = 0;
    if (scanf("%d %d", &a, &b) != 2) return 0;
    printf("%d\\n", gcd_acc(a, b, 1));
    return 0;
}
""",
        },
    },
}
