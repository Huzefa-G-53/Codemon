"""Hand-written multi-style reference solutions for binary-search, arrays, stacks, linked lists, and pointers."""

from __future__ import annotations

TOPIC_FALLBACK_SOLUTIONS: dict[str, dict[str, dict[str, dict[str, str]]]] = {
    "binary-search": {
        "bs_exact": {
            "python": {
                "helper_function": """import sys


def bsearch(arr: list[int], x: int) -> int:
    lo, hi = 0, len(arr) - 1
    while lo <= hi:
        mid = lo + (hi - lo) // 2
        if arr[mid] == x:
            return mid
        if arr[mid] < x:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(bsearch(arr, x))


if __name__ == "__main__":
    main()
""",
                "index_based": """import sys


def find_index(arr: list[int], n: int, x: int) -> int:
    if n <= 0:
        return -1
    lo, hi = 0, n - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if arr[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    return lo if arr[lo] == x else -1


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(find_index(arr, n, x))


if __name__ == "__main__":
    main()
""",
            },
            "c": {
                "helper_function": """#include <stdio.h>

int bsearch_iter(const int *arr, int n, int x) {
    int lo = 0;
    int hi = n - 1;
    while (lo <= hi) {
        int mid = lo + (hi - lo) / 2;
        if (arr[mid] == x) {
            return mid;
        }
        if (arr[mid] < x) {
            lo = mid + 1;
        } else {
            hi = mid - 1;
        }
    }
    return -1;
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", bsearch_iter(arr, n, x));
    return 0;
}
""",
                "index_based": """#include <stdio.h>

int find_idx(const int *arr, int n, int x) {
    if (n <= 0) {
        return -1;
    }
    int lo = 0;
    int hi = n - 1;
    while (lo < hi) {
        int mid = lo + (hi - lo) / 2;
        if (arr[mid] < x) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    return (arr[lo] == x) ? lo : -1;
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", find_idx(arr, n, x));
    return 0;
}
""",
            },
        },
        "bs_lower_bound": {
            "python": {
                "helper_function": """import sys


def lower_bound(arr: list[int], x: int) -> int:
    lo, hi = 0, len(arr)
    while lo < hi:
        mid = lo + (hi - lo) // 2
        if arr[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(lower_bound(arr, x))


if __name__ == "__main__":
    main()
""",
                "accumulator_param": """import sys


def lower_bound_ans(arr: list[int], x: int) -> int:
    lo, hi = 0, len(arr) - 1
    ans = len(arr)
    while lo <= hi:
        mid = (lo + hi) // 2
        if arr[mid] >= x:
            ans = mid
            hi = mid - 1
        else:
            lo = mid + 1
    return ans


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(lower_bound_ans(arr, x))


if __name__ == "__main__":
    main()
""",
            },
            "c": {
                "helper_function": """#include <stdio.h>

int lower_bound(const int *arr, int n, int x) {
    int lo = 0;
    int hi = n;
    while (lo < hi) {
        int mid = lo + (hi - lo) / 2;
        if (arr[mid] < x) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    return lo;
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", lower_bound(arr, n, x));
    return 0;
}
""",
                "accumulator_param": """#include <stdio.h>

int lower_bound_ans(const int *arr, int n, int x) {
    int lo = 0;
    int hi = n - 1;
    int ans = n;
    while (lo <= hi) {
        int mid = lo + (hi - lo) / 2;
        if (arr[mid] >= x) {
            ans = mid;
            hi = mid - 1;
        } else {
            lo = mid + 1;
        }
    }
    return ans;
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", lower_bound_ans(arr, n, x));
    return 0;
}
""",
            },
        },
        "bs_upper_bound": {
            "python": {
                "helper_function": """import sys


def upper_bound(arr: list[int], x: int) -> int:
    lo, hi = 0, len(arr)
    while lo < hi:
        mid = lo + (hi - lo) // 2
        if arr[mid] <= x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(upper_bound(arr, x))


if __name__ == "__main__":
    main()
""",
                "accumulator_param": """import sys


def upper_bound_ans(arr: list[int], x: int) -> int:
    lo, hi = 0, len(arr) - 1
    ans = len(arr)
    while lo <= hi:
        mid = (lo + hi) // 2
        if arr[mid] > x:
            ans = mid
            hi = mid - 1
        else:
            lo = mid + 1
    return ans


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(upper_bound_ans(arr, x))


if __name__ == "__main__":
    main()
""",
            },
            "c": {
                "helper_function": """#include <stdio.h>

int upper_bound(const int *arr, int n, int x) {
    int lo = 0;
    int hi = n;
    while (lo < hi) {
        int mid = lo + (hi - lo) / 2;
        if (arr[mid] <= x) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    return lo;
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", upper_bound(arr, n, x));
    return 0;
}
""",
                "accumulator_param": """#include <stdio.h>

int upper_bound_ans(const int *arr, int n, int x) {
    int lo = 0;
    int hi = n - 1;
    int ans = n;
    while (lo <= hi) {
        int mid = lo + (hi - lo) / 2;
        if (arr[mid] > x) {
            ans = mid;
            hi = mid - 1;
        } else {
            lo = mid + 1;
        }
    }
    return ans;
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", upper_bound_ans(arr, n, x));
    return 0;
}
""",
            },
        },
        "bs_last_le": {
            "python": {
                "helper_function": """import sys


def last_le(arr: list[int], x: int) -> int:
    if not arr or arr[0] > x:
        return -1
    lo, hi = 0, len(arr) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if arr[mid] <= x:
            lo = mid
        else:
            hi = mid - 1
    return lo


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(last_le(arr, x))


if __name__ == "__main__":
    main()
""",
                "accumulator_param": """import sys


def last_le_ans(arr: list[int], x: int) -> int:
    lo, hi = 0, len(arr) - 1
    ans = -1
    while lo <= hi:
        mid = lo + (hi - lo) // 2
        if arr[mid] <= x:
            ans = mid
            lo = mid + 1
        else:
            hi = mid - 1
    return ans


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, x = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(last_le_ans(arr, x))


if __name__ == "__main__":
    main()
""",
            },
            "c": {
                "helper_function": """#include <stdio.h>

int last_le(const int *arr, int n, int x) {
    if (n <= 0 || arr[0] > x) {
        return -1;
    }
    int lo = 0;
    int hi = n - 1;
    while (lo < hi) {
        int mid = lo + (hi - lo + 1) / 2;
        if (arr[mid] <= x) {
            lo = mid;
        } else {
            hi = mid - 1;
        }
    }
    return lo;
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", last_le(arr, n, x));
    return 0;
}
""",
                "accumulator_param": """#include <stdio.h>

int last_le_ans(const int *arr, int n, int x) {
    int lo = 0;
    int hi = n - 1;
    int ans = -1;
    while (lo <= hi) {
        int mid = lo + (hi - lo) / 2;
        if (arr[mid] <= x) {
            ans = mid;
            lo = mid + 1;
        } else {
            hi = mid - 1;
        }
    }
    return ans;
}

int main(void) {
    int n = 0, x = 0;
    int arr[64];
    if (scanf("%d %d", &n, &x) != 2) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", last_le_ans(arr, n, x));
    return 0;
}
""",
            },
        },
        "bs_bounded_range": {
            "c": {
                "helper_function": """#include <stdio.h>

int search_range(int target, int limit) {
    int lo = 0;
    int hi = limit;
    while (lo <= hi) {
        int mid = lo + (hi - lo) / 2;
        if (mid == target) {
            return mid;
        }
        if (mid < target) {
            lo = mid + 1;
        } else {
            hi = mid - 1;
        }
    }
    return -1;
}

int main(void) {
    int target = 0, limit = 0;
    if (scanf("%d %d", &target, &limit) != 2) return 0;
    printf("%d\\n", search_range(target, limit));
    return 0;
}
""",
                "index_based": """#include <stdio.h>

int search_upper_bound(int target, int limit) {
    int lo = 0;
    int hi = limit;
    while (lo < hi) {
        int mid = lo + (hi - lo) / 2;
        if (mid < target) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    return (lo == target) ? lo : -1;
}

int main(void) {
    int target = 0, limit = 0;
    if (scanf("%d %d", &target, &limit) != 2) return 0;
    printf("%d\\n", search_upper_bound(target, limit));
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


def search_range(target: int, limit: int) -> int:
    lo, hi = 0, limit
    while lo <= hi:
        mid = lo + (hi - lo) // 2
        if mid == target:
            return mid
        if mid < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1


def main() -> None:
    target, limit = map(int, sys.stdin.read().split())
    print(search_range(target, limit))


if __name__ == "__main__":
    main()
""",
            },
        },
        "bs_integer_sqrt": {
            "c": {
                "helper_function": """#include <stdio.h>

int int_sqrt(int n) {
    if (n <= 1) {
        return n;
    }
    int lo = 1;
    int hi = n;
    int ans = 1;
    while (lo <= hi) {
        int mid = lo + (hi - lo) / 2;
        if (mid <= n / mid) {
            ans = mid;
            lo = mid + 1;
        } else {
            hi = mid - 1;
        }
    }
    return ans;
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    printf("%d\\n", int_sqrt(n));
    return 0;
}
""",
                "index_based": """#include <stdio.h>

int int_sqrt_hi(int n) {
    if (n <= 1) {
        return n;
    }
    int lo = 1;
    int hi = n;
    while (lo < hi) {
        int mid = lo + (hi - lo + 1) / 2;
        if (mid <= n / mid) {
            lo = mid;
        } else {
            hi = mid - 1;
        }
    }
    return lo;
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    printf("%d\\n", int_sqrt_hi(n));
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


def int_sqrt(n: int) -> int:
    if n <= 1:
        return n
    lo, hi = 1, n
    ans = 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if mid * mid <= n:
            ans = mid
            lo = mid + 1
        else:
            hi = mid - 1
    return ans


def main() -> None:
    n = int(sys.stdin.read().strip())
    print(int_sqrt(n))


if __name__ == "__main__":
    main()
""",
            },
        },
    },
    "arrays-memory-layout": {
        "arr_zero_runs": {
            "c": {
                "helper_function": """#include <stdio.h>
#include <stdlib.h>

int count_zero_runs(const int *a, int n) {
    int runs = 0;
    for (int i = 0; i < n; i++) {
        if (a[i] == 0) {
            runs++;
            while (i + 1 < n && a[i + 1] == 0) {
                i++;
            }
        }
    }
    return runs;
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    int *a = (int *)malloc((size_t)n * sizeof(int));
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &a[i]) != 1) return 0;
    }
    printf("%d\\n", count_zero_runs(a, n));
    free(a);
    return 0;
}
""",
                "index_based": """#include <stdio.h>

int count_runs_state(const int *a, int n) {
    int runs = 0;
    int in_zero = 0;
    for (int i = 0; i < n; i++) {
        if (a[i] == 0) {
            if (!in_zero) {
                runs++;
                in_zero = 1;
            }
        } else {
            in_zero = 0;
        }
    }
    return runs;
}

int main(void) {
    int n = 0;
    int a[64];
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &a[i]) != 1) return 0;
    }
    printf("%d\\n", count_runs_state(a, n));
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


def count_zero_runs(arr: list[int]) -> int:
    runs = 0
    i = 0
    n = len(arr)
    while i < n:
        if arr[i] == 0:
            runs += 1
            while i + 1 < n and arr[i + 1] == 0:
                i += 1
        i += 1
    return runs


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(count_zero_runs(arr))


if __name__ == "__main__":
    main()
""",
            },
        },
        "arr_sum_64": {
            "c": {
                "helper_function": """#include <stdio.h>
#include <stdlib.h>

long long array_sum64(const int *a, int n) {
    long long sum = 0;
    for (int i = 0; i < n; i++) {
        sum += a[i];
    }
    return sum;
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    int *a = (int *)malloc((size_t)n * sizeof(int));
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &a[i]) != 1) return 0;
    }
    printf("%lld\\n", array_sum64(a, n));
    free(a);
    return 0;
}
""",
                "slicing_or_pointer": """#include <stdio.h>

long long sum_ptr64(const int *p, int n) {
    long long total = 0;
    for (const int *end = p + n; p < end; p++) {
        total += *p;
    }
    return total;
}

int main(void) {
    int n = 0;
    int a[64];
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &a[i]) != 1) return 0;
    }
    printf("%lld\\n", sum_ptr64(a, n));
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


def array_sum(arr: list[int]) -> int:
    total = 0
    for x in arr:
        total += x
    return total


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(array_sum(arr))


if __name__ == "__main__":
    main()
""",
            },
        },
        "arr_max_adj_diff": {
            "c": {
                "helper_function": """#include <stdio.h>

long long max_adj_diff(const int *a, int n) {
    if (n <= 1) {
        return 0;
    }
    long long best = 0;
    for (int i = 0; i + 1 < n; i++) {
        long long d = (long long)a[i + 1] - (long long)a[i];
        if (d < 0) d = -d;
        if (d > best) best = d;
    }
    return best;
}

int main(void) {
    int n = 0;
    int a[64];
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &a[i]) != 1) return 0;
    }
    printf("%lld\\n", max_adj_diff(a, n));
    return 0;
}
""",
                "slicing_or_pointer": """#include <stdio.h>

long long max_diff_ptr(const int *p, int n) {
    if (n <= 1) {
        return 0;
    }
    long long best = 0;
    for (const int *end = p + n - 1; p < end; p++) {
        long long d = (long long)*(p + 1) - (long long)*p;
        if (d < 0) d = -d;
        if (d > best) best = d;
    }
    return best;
}

int main(void) {
    int n = 0;
    int a[64];
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &a[i]) != 1) return 0;
    }
    printf("%lld\\n", max_diff_ptr(a, n));
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


def max_adj_diff(arr: list[int]) -> int:
    if len(arr) <= 1:
        return 0
    best = 0
    for i in range(len(arr) - 1):
        diff = abs(arr[i + 1] - arr[i])
        if diff > best:
            best = diff
    return best


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(max_adj_diff(arr))


if __name__ == "__main__":
    main()
""",
            },
        },
        "arr_rotate_right": {
            "c": {
                "helper_function": """#include <stdio.h>

void rotate_right(int *a, int n) {
    if (n <= 1) {
        return;
    }
    int last = a[n - 1];
    for (int i = n - 1; i > 0; i--) {
        a[i] = a[i - 1];
    }
    a[0] = last;
}

int main(void) {
    int n = 0;
    int a[64];
    if (scanf("%d", &n) != 1) return 0;
    if (n <= 0) {
        printf("EMPTY\\n");
        return 0;
    }
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &a[i]) != 1) return 0;
    }
    rotate_right(a, n);
    for (int i = 0; i < n; i++) {
        printf("%s%d", i ? " " : "", a[i]);
    }
    printf("\\n");
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


def rotate_right(arr: list[int]) -> list[int]:
    if len(arr) <= 1:
        return arr
    last = arr[-1]
    for i in range(len(arr) - 1, 0, -1):
        arr[i] = arr[i - 1]
    arr[0] = last
    return arr


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    if n <= 0:
        print("EMPTY")
        return
    arr = tokens[1 : 1 + n]
    res = rotate_right(arr)
    print(" ".join(str(x) for x in res))


if __name__ == "__main__":
    main()
""",
            },
        },
        "arr_second_largest": {
            "c": {
                "helper_function": """#include <stdio.h>

int second_largest(const int *a, int n) {
    int first = -1;
    int second = -1;
    for (int i = 0; i < n; i++) {
        int v = a[i];
        if (v > first) {
            second = first;
            first = v;
        } else if (v < first && v > second) {
            second = v;
        }
    }
    return second;
}

int main(void) {
    int n = 0;
    int a[64];
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &a[i]) != 1) return 0;
    }
    printf("%d\\n", second_largest(a, n));
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


def second_largest(arr: list[int]) -> int:
    first = -1
    second = -1
    for v in arr:
        if v > first:
            second = first
            first = v
        elif v < first and v > second:
            second = v
    return second


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(second_largest(arr))


if __name__ == "__main__":
    main()
""",
            },
        },
        "arr_prefix_eq": {
            "c": {
                "helper_function": """#include <stdio.h>

int count_equilibrium(const int *a, int n) {
    long long total = 0;
    for (int i = 0; i < n; i++) {
        total += a[i];
    }
    long long left = 0;
    int count = 0;
    for (int i = 0; i < n; i++) {
        long long right = total - left - a[i];
        if (left == right) {
            count++;
        }
        left += a[i];
    }
    return count;
}

int main(void) {
    int n = 0;
    int a[64];
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &a[i]) != 1) return 0;
    }
    printf("%d\\n", count_equilibrium(a, n));
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


def count_equilibrium(arr: list[int]) -> int:
    total = sum(arr)
    left = 0
    count = 0
    for x in arr:
        right = total - left - x
        if left == right:
            count += 1
        left += x
    return count


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(count_equilibrium(arr))


if __name__ == "__main__":
    main()
""",
                "index_based": """import sys


def eq_count_idx(arr: list[int]) -> int:
    n = len(arr)
    pref = [0] * (n + 1)
    for i in range(n):
        pref[i + 1] = pref[i] + arr[i]
    total = pref[n]
    cnt = 0
    for i in range(n):
        if pref[i] == total - pref[i + 1]:
            cnt += 1
    return cnt


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(eq_count_idx(arr))


if __name__ == "__main__":
    main()
""",
            },
        },
    },
    "stacks": {
        "stk_bracket_balance": {
            "python": {
                "helper_function": """import sys


def is_valid_brackets(s: str) -> bool:
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    for ch in s:
        if ch in "([{":
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack[-1] != pairs[ch]:
                return False
            stack.pop()
    return not stack


def main() -> None:
    s = sys.stdin.read().strip()
    print("VALID" if is_valid_brackets(s) else "INVALID")


if __name__ == "__main__":
    main()
""",
                "index_based": """import sys


def valid_brackets_idx(s: str) -> bool:
    stack: list[str] = []
    match = {")": "(", "]": "[", "}": "{"}
    for i in range(len(s)):
        c = s[i]
        if c == "(" or c == "[" or c == "{":
            stack.append(c)
        else:
            if not stack or stack[-1] != match[c]:
                return False
            stack.pop()
    return len(stack) == 0


def main() -> None:
    s = sys.stdin.read().strip()
    print("VALID" if valid_brackets_idx(s) else "INVALID")


if __name__ == "__main__":
    main()
""",
            },
            "c": {
                "helper_function": """#include <stdio.h>
#include <string.h>

int is_valid(const char *s) {
    char st[256];
    int top = 0;
    for (int i = 0; s[i] != '\\0'; i++) {
        char ch = s[i];
        if (ch == '(' || ch == '[' || ch == '{') {
            st[top++] = ch;
        } else {
            if (top == 0) {
                return 0;
            }
            char want = (ch == ')') ? '(' : (ch == ']') ? '[' : '{';
            if (st[top - 1] != want) {
                return 0;
            }
            top--;
        }
    }
    return top == 0;
}

int main(void) {
    char s[256];
    if (scanf("%255s", s) != 1) return 0;
    printf("%s\\n", is_valid(s) ? "VALID" : "INVALID");
    return 0;
}
""",
            },
        },
        "stk_prev_smaller": {
            "c": {
                "helper_function": """#include <stdio.h>
#include <stdlib.h>

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    int *a = (int *)malloc((size_t)n * sizeof(int));
    int *st = (int *)malloc((size_t)(n + 1) * sizeof(int));
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &a[i]) != 1) return 0;
    }
    int top = 0;
    st[top++] = -1;
    for (int i = 0; i < n; i++) {
        while (top > 1 && a[st[top - 1]] >= a[i]) {
            top--;
        }
        printf("%s%d", i ? " " : "", st[top - 1]);
        st[top++] = i;
    }
    printf("\\n");
    free(st);
    free(a);
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


def prev_smaller(arr: list[int]) -> list[int]:
    stack: list[int] = []
    out: list[int] = []
    for i, val in enumerate(arr):
        while stack and arr[stack[-1]] >= val:
            stack.pop()
        out.append(stack[-1] if stack else -1)
        stack.append(i)
    return out


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(" ".join(str(x) for x in prev_smaller(arr)))


if __name__ == "__main__":
    main()
""",
            },
        },
        "stk_next_greater": {
            "c": {
                "helper_function": """#include <stdio.h>
#include <stdlib.h>

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    int *a = (int *)malloc((size_t)n * sizeof(int));
    int *ans = (int *)malloc((size_t)n * sizeof(int));
    int *st = (int *)malloc((size_t)n * sizeof(int));
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &a[i]) != 1) return 0;
        ans[i] = -1;
    }
    int top = 0;
    for (int i = 0; i < n; i++) {
        while (top > 0 && a[st[top - 1]] < a[i]) {
            ans[st[top - 1]] = a[i];
            top--;
        }
        st[top++] = i;
    }
    for (int i = 0; i < n; i++) {
        printf("%s%d", i ? " " : "", ans[i]);
    }
    printf("\\n");
    free(st);
    free(ans);
    free(a);
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


def next_greater(arr: list[int]) -> list[int]:
    ans = [-1] * len(arr)
    stack: list[int] = []
    for i, val in enumerate(arr):
        while stack and arr[stack[-1]] < val:
            ans[stack.pop()] = val
        stack.append(i)
    return ans


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(" ".join(str(x) for x in next_greater(arr)))


if __name__ == "__main__":
    main()
""",
                "index_based": """import sys


def next_greater_rev(arr: list[int]) -> list[int]:
    n = len(arr)
    ans = [-1] * n
    stack: list[int] = []
    for i in range(n - 1, -1, -1):
        while stack and stack[-1] <= arr[i]:
            stack.pop()
        ans[i] = stack[-1] if stack else -1
        stack.append(arr[i])
    return ans


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(" ".join(str(x) for x in next_greater_rev(arr)))


if __name__ == "__main__":
    main()
""",
            },
        },
        "stk_remove_dups": {
            "python": {
                "helper_function": """import sys


def remove_duplicates(s: str) -> str:
    stack: list[str] = []
    for ch in s:
        if stack and stack[-1] == ch:
            stack.pop()
        else:
            stack.append(ch)
    return "".join(stack) if stack else "EMPTY"


def main() -> None:
    s = sys.stdin.read().strip()
    print(remove_duplicates(s))


if __name__ == "__main__":
    main()
""",
                "index_based": """import sys


def remove_dups_idx(s: str) -> str:
    st: list[str] = []
    for i in range(len(s)):
        if st and st[-1] == s[i]:
            st.pop()
        else:
            st.append(s[i])
    return "".join(st) if st else "EMPTY"


def main() -> None:
    s = sys.stdin.read().strip()
    print(remove_dups_idx(s))


if __name__ == "__main__":
    main()
""",
            },
            "c": {
                "helper_function": """#include <stdio.h>

int main(void) {
    char s[256];
    char st[256];
    if (scanf("%255s", s) != 1) return 0;
    int top = 0;
    for (int i = 0; s[i] != '\\0'; i++) {
        if (top > 0 && st[top - 1] == s[i]) {
            top--;
        } else {
            st[top++] = s[i];
        }
    }
    if (top == 0) {
        printf("EMPTY\\n");
    } else {
        st[top] = '\\0';
        printf("%s\\n", st);
    }
    return 0;
}
""",
            },
        },
        "stk_min_add_parens": {
            "python": {
                "helper_function": """import sys


def min_add(s: str) -> int:
    stack: list[str] = []
    unmatched_close = 0
    for ch in s:
        if ch == "(":
            stack.append(ch)
        else:
            if not stack:
                unmatched_close += 1
            else:
                stack.pop()
    return unmatched_close + len(stack)


def main() -> None:
    s = sys.stdin.read().strip()
    print(min_add(s))


if __name__ == "__main__":
    main()
""",
                "accumulator_param": """import sys


def min_add_bal(s: str) -> int:
    bal = 0
    ans = 0
    for ch in s:
        if ch == "(":
            bal += 1
        else:
            if bal == 0:
                ans += 1
            else:
                bal -= 1
    return ans + bal


def main() -> None:
    s = sys.stdin.read().strip()
    print(min_add_bal(s))


if __name__ == "__main__":
    main()
""",
            },
            "c": {
                "helper_function": """#include <stdio.h>

int min_add(const char *s) {
    int open_cnt = 0;
    int close_needed = 0;
    for (int i = 0; s[i] != '\\0'; i++) {
        if (s[i] == '(') {
            open_cnt++;
        } else {
            if (open_cnt == 0) {
                close_needed++;
            } else {
                open_cnt--;
            }
        }
    }
    return open_cnt + close_needed;
}

int main(void) {
    char s[256];
    if (scanf("%255s", s) != 1) return 0;
    printf("%d\\n", min_add(s));
    return 0;
}
""",
            },
        },
        "stk_backspace_len": {
            "python": {
                "helper_function": """import sys


def final_length(s: str) -> int:
    stack: list[str] = []
    for ch in s:
        if ch == "#":
            if stack:
                stack.pop()
        else:
            stack.append(ch)
    return len(stack)


def main() -> None:
    s = sys.stdin.read().strip()
    print(final_length(s))


if __name__ == "__main__":
    main()
""",
                "index_based": """import sys


def backspace_idx(s: str) -> int:
    stack: list[str] = []
    for i in range(len(s)):
        if s[i] == "#":
            if stack:
                stack.pop()
        else:
            stack.append(s[i])
    return len(stack)


def main() -> None:
    s = sys.stdin.read().strip()
    print(backspace_idx(s))


if __name__ == "__main__":
    main()
""",
            },
            "c": {
                "helper_function": """#include <stdio.h>

int final_length(const char *s) {
    char st[256];
    int top = 0;
    for (int i = 0; s[i] != '\\0'; i++) {
        if (s[i] == '#') {
            if (top > 0) {
                top--;
            }
        } else {
            st[top++] = s[i];
        }
    }
    return top;
}

int main(void) {
    char s[256];
    if (scanf("%255s", s) != 1) return 0;
    printf("%d\\n", final_length(s));
    return 0;
}
""",
            },
        },
    },
    "singly-linked-lists": {
        "ll_filter_negative": {
            "c": {
                "helper_function": """#include <stdio.h>
#include <stdlib.h>

typedef struct Node {
    int val;
    struct Node *next;
} Node;

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    Node *head = NULL;
    Node *tail = NULL;
    for (int i = 0; i < n; i++) {
        int x = 0;
        if (scanf("%d", &x) != 1) return 0;
        Node *node = (Node *)malloc(sizeof(Node));
        node->val = x;
        node->next = NULL;
        if (!head) {
            head = tail = node;
        } else {
            tail->next = node;
            tail = node;
        }
    }
    Node dummy = {0, head};
    Node *prev = &dummy;
    for (Node *cur = head; cur != NULL; ) {
        Node *nxt = cur->next;
        if (cur->val < 0) {
            prev->next = nxt;
            free(cur);
        } else {
            prev = cur;
        }
        cur = nxt;
    }
    long long sum = 0;
    for (Node *cur = dummy.next; cur != NULL; ) {
        sum += cur->val;
        Node *nxt = cur->next;
        free(cur);
        cur = nxt;
    }
    printf("%lld\\n", sum);
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


class Node:
    def __init__(self, val: int, nxt: "Node | None" = None) -> None:
        self.val = val
        self.next = nxt


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    head = None
    tail = None
    for x in tokens[1 : 1 + n]:
        node = Node(x)
        if head is None:
            head = tail = node
        else:
            assert tail is not None
            tail.next = node
            tail = node

    dummy = Node(0, head)
    prev = dummy
    cur = head
    while cur is not None:
        nxt = cur.next
        if cur.val < 0:
            prev.next = nxt
        else:
            prev = cur
        cur = nxt

    total = 0
    cur = dummy.next
    while cur is not None:
        total += cur.val
        cur = cur.next
    print(total)


if __name__ == "__main__":
    main()
""",
            },
        },
        "ll_dedup_sorted": {
            "c": {
                "helper_function": """#include <stdio.h>
#include <stdlib.h>

typedef struct Node {
    int val;
    struct Node *next;
} Node;

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    if (n <= 0) {
        printf("EMPTY\\n");
        return 0;
    }
    Node *head = NULL;
    Node *tail = NULL;
    for (int i = 0; i < n; i++) {
        int x = 0;
        if (scanf("%d", &x) != 1) return 0;
        Node *node = (Node *)malloc(sizeof(Node));
        node->val = x;
        node->next = NULL;
        if (!head) {
            head = tail = node;
        } else {
            tail->next = node;
            tail = node;
        }
    }
    Node *cur = head;
    while (cur && cur->next) {
        if (cur->val == cur->next->val) {
            Node *dup = cur->next;
            cur->next = dup->next;
            free(dup);
        } else {
            cur = cur->next;
        }
    }
    for (Node *p = head; p != NULL; ) {
        printf("%d%s", p->val, p->next ? " " : "");
        Node *nxt = p->next;
        free(p);
        p = nxt;
    }
    printf("\\n");
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


class Node:
    def __init__(self, val: int, nxt: "Node | None" = None) -> None:
        self.val = val
        self.next = nxt


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    if n <= 0:
        print("EMPTY")
        return
    head = None
    tail = None
    for x in tokens[1 : 1 + n]:
        node = Node(x)
        if head is None:
            head = tail = node
        else:
            assert tail is not None
            tail.next = node
            tail = node

    cur = head
    while cur is not None and cur.next is not None:
        if cur.val == cur.next.val:
            cur.next = cur.next.next
        else:
            cur = cur.next

    out: list[str] = []
    cur = head
    while cur is not None:
        out.append(str(cur.val))
        cur = cur.next
    print(" ".join(out))


if __name__ == "__main__":
    main()
""",
            },
        },
        "ll_reverse": {
            "c": {
                "helper_function": """#include <stdio.h>
#include <stdlib.h>

typedef struct Node {
    int val;
    struct Node *next;
} Node;

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    if (n <= 0) {
        printf("EMPTY\\n");
        return 0;
    }
    Node *head = NULL;
    Node *tail = NULL;
    for (int i = 0; i < n; i++) {
        int x = 0;
        if (scanf("%d", &x) != 1) return 0;
        Node *node = (Node *)malloc(sizeof(Node));
        node->val = x;
        node->next = NULL;
        if (!head) {
            head = tail = node;
        } else {
            tail->next = node;
            tail = node;
        }
    }
    Node *prev = NULL;
    Node *cur = head;
    while (cur != NULL) {
        Node *nxt = cur->next;
        cur->next = prev;
        prev = cur;
        cur = nxt;
    }
    for (Node *p = prev; p != NULL; ) {
        printf("%d%s", p->val, p->next ? " " : "");
        Node *nxt = p->next;
        free(p);
        p = nxt;
    }
    printf("\\n");
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


class Node:
    def __init__(self, val: int, nxt: "Node | None" = None) -> None:
        self.val = val
        self.next = nxt


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    if n <= 0:
        print("EMPTY")
        return
    head = None
    tail = None
    for x in tokens[1 : 1 + n]:
        node = Node(x)
        if head is None:
            head = tail = node
        else:
            assert tail is not None
            tail.next = node
            tail = node

    prev = None
    cur = head
    while cur is not None:
        nxt = cur.next
        cur.next = prev
        prev = cur
        cur = nxt

    out: list[str] = []
    p = prev
    while p is not None:
        out.append(str(p.val))
        p = p.next
    print(" ".join(out))


if __name__ == "__main__":
    main()
""",
            },
        },
        "ll_middle_node": {
            "c": {
                "helper_function": """#include <stdio.h>
#include <stdlib.h>

typedef struct Node {
    int val;
    struct Node *next;
} Node;

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    Node *head = NULL;
    Node *tail = NULL;
    for (int i = 0; i < n; i++) {
        int x = 0;
        if (scanf("%d", &x) != 1) return 0;
        Node *node = (Node *)malloc(sizeof(Node));
        node->val = x;
        node->next = NULL;
        if (!head) {
            head = tail = node;
        } else {
            tail->next = node;
            tail = node;
        }
    }
    Node *slow = head;
    Node *fast = head;
    while (fast != NULL && fast->next != NULL) {
        slow = slow->next;
        fast = fast->next->next;
    }
    printf("%d\\n", slow->val);
    for (Node *p = head; p != NULL; ) {
        Node *nxt = p->next;
        free(p);
        p = nxt;
    }
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


class Node:
    def __init__(self, val: int, nxt: "Node | None" = None) -> None:
        self.val = val
        self.next = nxt


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    head = None
    tail = None
    for x in tokens[1 : 1 + n]:
        node = Node(x)
        if head is None:
            head = tail = node
        else:
            assert tail is not None
            tail.next = node
            tail = node

    slow = head
    fast = head
    while fast is not None and fast.next is not None:
        assert slow is not None
        slow = slow.next
        fast = fast.next.next
    assert slow is not None
    print(slow.val)


if __name__ == "__main__":
    main()
""",
                "index_based": """import sys


class Node:
    def __init__(self, val: int, nxt: "Node | None" = None) -> None:
        self.val = val
        self.next = nxt


def middle_value(head: Node | None, n: int) -> int:
    cur = head
    for _ in range(n // 2):
        assert cur is not None
        cur = cur.next
    assert cur is not None
    return cur.val


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    head = None
    tail = None
    for x in tokens[1 : 1 + n]:
        node = Node(x)
        if head is None:
            head = tail = node
        else:
            assert tail is not None
            tail.next = node
            tail = node
    print(middle_value(head, n))


if __name__ == "__main__":
    main()
""",
            },
        },
        "ll_delete_val": {
            "c": {
                "helper_function": """#include <stdio.h>
#include <stdlib.h>

typedef struct Node {
    int val;
    struct Node *next;
} Node;

int main(void) {
    int n = 0, target = 0;
    if (scanf("%d %d", &n, &target) != 2) return 0;
    Node *head = NULL;
    Node *tail = NULL;
    for (int i = 0; i < n; i++) {
        int x = 0;
        if (scanf("%d", &x) != 1) return 0;
        Node *node = (Node *)malloc(sizeof(Node));
        node->val = x;
        node->next = NULL;
        if (!head) {
            head = tail = node;
        } else {
            tail->next = node;
            tail = node;
        }
    }
    Node dummy = {0, head};
    Node *prev = &dummy;
    for (Node *cur = head; cur != NULL; ) {
        Node *nxt = cur->next;
        if (cur->val == target) {
            prev->next = nxt;
            free(cur);
        } else {
            prev = cur;
        }
        cur = nxt;
    }
    if (dummy.next == NULL) {
        printf("EMPTY\\n");
        return 0;
    }
    for (Node *p = dummy.next; p != NULL; ) {
        printf("%d%s", p->val, p->next ? " " : "");
        Node *nxt = p->next;
        free(p);
        p = nxt;
    }
    printf("\\n");
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


class Node:
    def __init__(self, val: int, nxt: "Node | None" = None) -> None:
        self.val = val
        self.next = nxt


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, target = tokens[0], tokens[1]
    head = None
    tail = None
    for x in tokens[2 : 2 + n]:
        node = Node(x)
        if head is None:
            head = tail = node
        else:
            assert tail is not None
            tail.next = node
            tail = node

    dummy = Node(0, head)
    prev = dummy
    cur = head
    while cur is not None:
        nxt = cur.next
        if cur.val == target:
            prev.next = nxt
        else:
            prev = cur
        cur = nxt

    out: list[str] = []
    p = dummy.next
    while p is not None:
        out.append(str(p.val))
        p = p.next
    print(" ".join(out) if out else "EMPTY")


if __name__ == "__main__":
    main()
""",
            },
        },
        "ll_pairwise_sum_adjacent": {
            "c": {
                "helper_function": """#include <stdio.h>
#include <stdlib.h>

typedef struct Node {
    int val;
    struct Node *next;
} Node;

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    Node *head = NULL;
    Node *tail = NULL;
    for (int i = 0; i < n; i++) {
        int x = 0;
        if (scanf("%d", &x) != 1) return 0;
        Node *node = (Node *)malloc(sizeof(Node));
        node->val = x;
        node->next = NULL;
        if (!head) {
            head = tail = node;
        } else {
            tail->next = node;
            tail = node;
        }
    }
    long long total = 0;
    for (Node *cur = head; cur != NULL && cur->next != NULL; cur = cur->next) {
        total += (long long)cur->val * (long long)cur->next->val;
    }
    printf("%lld\\n", total);
    for (Node *p = head; p != NULL; ) {
        Node *nxt = p->next;
        free(p);
        p = nxt;
    }
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


class Node:
    def __init__(self, val: int, nxt: "Node | None" = None) -> None:
        self.val = val
        self.next = nxt


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    head = None
    tail = None
    for x in tokens[1 : 1 + n]:
        node = Node(x)
        if head is None:
            head = tail = node
        else:
            assert tail is not None
            tail.next = node
            tail = node

    total = 0
    cur = head
    while cur is not None and cur.next is not None:
        total += cur.val * cur.next.val
        cur = cur.next
    print(total)


if __name__ == "__main__":
    main()
""",
            },
        },
    },
    "pointers-references": {
        "ptr_abs_val": {
            "c": {
                "helper_function": """#include <stdio.h>

int main(void) {
    int x = 0;
    if (scanf("%d", &x) != 1) return 0;
    int mag = x < 0 ? -x : x;
    int *ptr = &mag;
    printf("%d\\n", *ptr);
    return 0;
}
""",
                "slicing_or_pointer": """#include <stdio.h>

void abs_via_ptr(int *p) {
    if (*p < 0) {
        *p = -(*p);
    }
}

int main(void) {
    int x = 0;
    if (scanf("%d", &x) != 1) return 0;
    abs_via_ptr(&x);
    printf("%d\\n", x);
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


def abs_box(box: list[int]) -> None:
    if box[0] < 0:
        box[0] = -box[0]


def main() -> None:
    x = int(sys.stdin.read().strip())
    box = [x]
    abs_box(box)
    print(box[0])


if __name__ == "__main__":
    main()
""",
            },
        },
        "ptr_swap_min_max": {
            "c": {
                "slicing_or_pointer": """#include <stdio.h>
#include <stdlib.h>

void swap_vals(int *a, int *b) {
    if (a == b) {
        return;
    }
    int tmp = *a;
    *a = *b;
    *b = tmp;
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1 || n <= 0) return 0;
    int *arr = (int *)malloc((size_t)n * sizeof(int));
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    int min_idx = 0;
    int max_idx = 0;
    for (int i = 1; i < n; i++) {
        if (arr[i] < arr[min_idx]) min_idx = i;
        if (arr[i] > arr[max_idx]) max_idx = i;
    }
    swap_vals(&arr[min_idx], &arr[max_idx]);
    for (int i = 0; i < n; i++) {
        printf("%s%d", i ? " " : "", arr[i]);
    }
    printf("\\n");
    free(arr);
    return 0;
}
""",
            },
            "python": {
                "helper_function": """import sys


def swap_min_max(arr: list[int]) -> list[int]:
    if not arr:
        return arr
    min_idx = 0
    max_idx = 0
    for i in range(1, len(arr)):
        if arr[i] < arr[min_idx]:
            min_idx = i
        if arr[i] > arr[max_idx]:
            max_idx = i
    arr[min_idx], arr[max_idx] = arr[max_idx], arr[min_idx]
    return arr


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    res = swap_min_max(arr)
    print(" ".join(str(x) for x in res))


if __name__ == "__main__":
    main()
""",
            },
        },
        "ptr_two_sum_sorted": {
            "c": {
                "slicing_or_pointer": """#include <stdio.h>
#include <stdlib.h>

int has_two_sum(const int *arr, int n, int target) {
    if (n <= 1) {
        return 0;
    }
    const int *l = arr;
    const int *r = arr + n - 1;
    while (l < r) {
        int sum = *l + *r;
        if (sum == target) {
            return 1;
        }
        if (sum < target) {
            l++;
        } else {
            r--;
        }
    }
    return 0;
}

int main(void) {
    int n = 0, target = 0;
    if (scanf("%d %d", &n, &target) != 2) return 0;
    int *arr = n > 0 ? (int *)malloc((size_t)n * sizeof(int)) : NULL;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%s\\n", has_two_sum(arr, n, target) ? "YES" : "NO");
    free(arr);
    return 0;
}
""",
            },
            "python": {
                "index_based": """import sys


def has_two_sum(arr: list[int], target: int) -> bool:
    l = 0
    r = len(arr) - 1
    while l < r:
        total = arr[l] + arr[r]
        if total == target:
            return True
        if total < target:
            l += 1
        else:
            r -= 1
    return False


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, target = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print("YES" if has_two_sum(arr, target) else "NO")


if __name__ == "__main__":
    main()
""",
            },
        },
        "ptr_remove_value": {
            "c": {
                "slicing_or_pointer": """#include <stdio.h>
#include <stdlib.h>

int remove_val(int *arr, int n, int target) {
    int *write = arr;
    const int *end = arr + n;
    for (const int *read = arr; read < end; read++) {
        if (*read != target) {
            *write++ = *read;
        }
    }
    return (int)(write - arr);
}

int main(void) {
    int n = 0, target = 0;
    if (scanf("%d %d", &n, &target) != 2) return 0;
    int *arr = n > 0 ? (int *)malloc((size_t)n * sizeof(int)) : NULL;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", remove_val(arr, n, target));
    free(arr);
    return 0;
}
""",
                "index_based": """#include <stdio.h>
#include <stdlib.h>

int remove_val_idx(int *arr, int n, int target) {
    if (n <= 0) {
        return 0;
    }
    int write = 0;
    for (int read = 0; read < n; read++) {
        if (arr[read] != target) {
            arr[write] = arr[read];
            write++;
        }
    }
    return write;
}

int main(void) {
    int n = 0, target = 0;
    if (scanf("%d %d", &n, &target) != 2) return 0;
    int *arr = n > 0 ? (int *)malloc((size_t)n * sizeof(int)) : NULL;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", remove_val_idx(arr, n, target));
    free(arr);
    return 0;
}
""",
            },
            "python": {
                "index_based": """import sys


def remove_val(arr: list[int], target: int) -> int:
    write = 0
    for read in range(len(arr)):
        if arr[read] != target:
            arr[write] = arr[read]
            write += 1
    return write


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n, target = tokens[0], tokens[1]
    arr = tokens[2 : 2 + n]
    print(remove_val(arr, target))


if __name__ == "__main__":
    main()
""",
            },
        },
        "ptr_reverse_array": {
            "c": {
                "slicing_or_pointer": """#include <stdio.h>
#include <stdlib.h>

void reverse_ptr(int *arr, int n) {
    if (n <= 1) {
        return;
    }
    int *l = arr;
    int *r = arr + n - 1;
    while (l < r) {
        int tmp = *l;
        *l = *r;
        *r = tmp;
        l++;
        r--;
    }
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    if (n <= 0) {
        printf("EMPTY\\n");
        return 0;
    }
    int *arr = (int *)malloc((size_t)n * sizeof(int));
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    reverse_ptr(arr, n);
    for (int i = 0; i < n; i++) {
        printf("%s%d", i ? " " : "", arr[i]);
    }
    printf("\\n");
    free(arr);
    return 0;
}
""",
            },
            "python": {
                "index_based": """import sys


def reverse_in_place(arr: list[int]) -> list[int]:
    l = 0
    r = len(arr) - 1
    while l < r:
        arr[l], arr[r] = arr[r], arr[l]
        l += 1
        r -= 1
    return arr


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    if n <= 0:
        print("EMPTY")
        return
    arr = tokens[1 : 1 + n]
    res = reverse_in_place(arr)
    print(" ".join(str(x) for x in res))


if __name__ == "__main__":
    main()
""",
            },
        },
        "ptr_dedup_sorted_len": {
            "c": {
                "slicing_or_pointer": """#include <stdio.h>
#include <stdlib.h>

int unique_count(int *arr, int n) {
    if (n <= 0) {
        return 0;
    }
    int *write = arr + 1;
    const int *end = arr + n;
    for (const int *read = arr + 1; read < end; read++) {
        if (*read != *(write - 1)) {
            *write++ = *read;
        }
    }
    return (int)(write - arr);
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    int *arr = n > 0 ? (int *)malloc((size_t)n * sizeof(int)) : NULL;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", unique_count(arr, n));
    free(arr);
    return 0;
}
""",
                "index_based": """#include <stdio.h>
#include <stdlib.h>

int unique_count_idx(int *arr, int n) {
    if (n <= 0) {
        return 0;
    }
    int write = 1;
    for (int read = 1; read < n; read++) {
        if (arr[read] != arr[write - 1]) {
            arr[write] = arr[read];
            write++;
        }
    }
    return write;
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) return 0;
    int *arr = n > 0 ? (int *)malloc((size_t)n * sizeof(int)) : NULL;
    for (int i = 0; i < n; i++) {
        if (scanf("%d", &arr[i]) != 1) return 0;
    }
    printf("%d\\n", unique_count_idx(arr, n));
    free(arr);
    return 0;
}
""",
            },
            "python": {
                "index_based": """import sys


def unique_count(arr: list[int]) -> int:
    if not arr:
        return 0
    write = 1
    for read in range(1, len(arr)):
        if arr[read] != arr[write - 1]:
            arr[write] = arr[read]
            write += 1
    return write


def main() -> None:
    tokens = list(map(int, sys.stdin.read().split()))
    n = tokens[0]
    arr = tokens[1 : 1 + n]
    print(unique_count(arr))


if __name__ == "__main__":
    main()
""",
            },
        },
    },
}
