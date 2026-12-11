# Bug Hunt Pool Report — `arrays-memory-layout`

- **Generator:** `llm-variants+mutation-v2`
- **Total mutation candidates evaluated:** 254
- **Exported verified challenges:** 20
- **Distinct sub-concepts covered:** 7 / 9
- **Distinct problems covered:** 6

## Counts per Sub-Concept

| Sub-Concept | Bug Class | Count | Share |
| --- | --- | ---: | ---: |
| `combine_operator` | `wrong_operator` | 4 | 20.0% |
| `integer_overflow` | `integer_overflow` | 4 | 20.0% |
| `loop_condition` | `boundary_condition` | 4 | 20.0% |
| `comparison_operator` | `wrong_operator` | 2 | 10.0% |
| `empty_container_guard` | `empty_container_guard` | 2 | 10.0% |
| `init_value` | `boundary_condition` | 2 | 10.0% |
| `out_of_bounds` | `out_of_bounds` | 2 | 10.0% |

## Counts per Problem

| Problem ID | Count |
| --- | ---: |
| `arr_max_adj_diff` | 2 |
| `arr_prefix_eq` | 1 |
| `arr_rotate_right` | 2 |
| `arr_second_largest` | 2 |
| `arr_sum_64` | 2 |
| `arr_zero_runs` | 11 |

## Counts per Solution Style & Language

| Style | Count |
| --- | ---: |
| `helper_function` | 15 |
| `index_based` | 2 |
| `slicing_or_pointer` | 3 |

| Language | Count |
| --- | ---: |
| `c` | 13 |
| `python` | 7 |

## Candidate Drop Reasons

| Reason | Count |
| --- | ---: |
| `failed_visible` | 178 |
| `survived_all_hidden` | 38 |
| `filtered_for_balance_or_cap` | 9 |
| `duplicate_ai_code` | 6 |
| `compile_error` | 3 |

## Example Diffs (3 Diverse Challenges)

### `arr-arr-max-adj-diff-c-slicing-or-pointer-integer-overflow-01` (`arr_max_adj_diff` / `c` / `slicing_or_pointer` / `integer_overflow`)

- **Bug lines:** [7]
- **Bug class:** `integer_overflow` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['2\n-2000000000 2000000000', '2\n2000000000 -2000000000']`

```diff
--- reference
+++ ai_code
@@ -4,7 +4,7 @@
     if (n <= 1) {
         return 0;
     }
-    long long best = 0;
+    int best = 0;
     for (const int *end = p + n - 1; p < end; p++) {
         long long d = (long long)*(p + 1) - (long long)*p;
         if (d < 0) d = -d;
```

### `arr-arr-prefix-eq-c-helper-function-loop-condition-02` (`arr_prefix_eq` / `c` / `helper_function` / `loop_condition`)

- **Bug lines:** [10]
- **Bug class:** `boundary_condition` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['1\n5', '2\n0 0']`

```diff
--- reference
+++ ai_code
@@ -7,7 +7,7 @@
     }
     long long left = 0;
     int count = 0;
-    for (int i = 0; i < n; i++) {
+    for (int i = 0; i + 1 < n; i++) {
         long long right = total - left - a[i];
         if (left == right) {
             count++;
```

### `arr-arr-rotate-right-py-helper-function-empty-container-guard-03` (`arr_rotate_right` / `python` / `helper_function` / `empty_container_guard`)

- **Bug lines:** [17]
- **Bug class:** `empty_container_guard` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['0']`

```diff
--- reference
+++ ai_code
@@ -14,9 +14,6 @@
 def main() -> None:
     tokens = list(map(int, sys.stdin.read().split()))
     n = tokens[0]
-    if n <= 0:
-        print("EMPTY")
-        return
     arr = tokens[1 : 1 + n]
     res = rotate_right(arr)
     print(" ".join(str(x) for x in res))
```
