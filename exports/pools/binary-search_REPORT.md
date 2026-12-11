# Bug Hunt Pool Report — `binary-search`

- **Generator:** `llm-variants+mutation-v2`
- **Total mutation candidates evaluated:** 299
- **Exported verified challenges:** 35
- **Distinct sub-concepts covered:** 8 / 9
- **Distinct problems covered:** 6

## Counts per Sub-Concept

| Sub-Concept | Bug Class | Count | Share |
| --- | --- | ---: | ---: |
| `comparison_operator` | `wrong_operator` | 7 | 20.0% |
| `off_by_one` | `off_by_one` | 7 | 20.0% |
| `loop_condition` | `boundary_condition` | 6 | 17.1% |
| `init_value` | `boundary_condition` | 5 | 14.3% |
| `base_case_value` | `boundary_condition` | 4 | 11.4% |
| `integer_overflow` | `integer_overflow` | 3 | 8.6% |
| `midpoint_rounding` | `boundary_condition` | 2 | 5.7% |
| `missing_guard` | `empty_container_guard` | 1 | 2.9% |

## Counts per Problem

| Problem ID | Count |
| --- | ---: |
| `bs_bounded_range` | 4 |
| `bs_exact` | 7 |
| `bs_integer_sqrt` | 5 |
| `bs_last_le` | 6 |
| `bs_lower_bound` | 6 |
| `bs_upper_bound` | 7 |

## Counts per Solution Style & Language

| Style | Count |
| --- | ---: |
| `accumulator_param` | 13 |
| `helper_function` | 13 |
| `index_based` | 9 |

| Language | Count |
| --- | ---: |
| `c` | 20 |
| `python` | 15 |

## Candidate Drop Reasons

| Reason | Count |
| --- | ---: |
| `failed_visible` | 141 |
| `survived_all_hidden` | 55 |
| `filtered_for_balance_or_cap` | 38 |
| `duplicate_ai_code` | 28 |
| `pure_timeout` | 2 |

## Example Diffs (3 Diverse Challenges)

### `bs-bs-bounded-range-c-helper-function-comparison-operator-01` (`bs_bounded_range` / `c` / `helper_function` / `comparison_operator`)

- **Bug lines:** [11]
- **Bug class:** `wrong_operator` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['1 1', '1500000000 2000000000']`

```diff
--- reference
+++ ai_code
@@ -8,7 +8,7 @@
         if (mid == target) {
             return mid;
         }
-        if (mid < target) {
+        if (mid > target) {
             lo = mid + 1;
         } else {
             hi = mid - 1;
```

### `bs-bs-exact-py-index-based-missing-guard-02` (`bs_exact` / `python` / `index_based` / `missing_guard`)

- **Bug lines:** [5]
- **Bug class:** `empty_container_guard` | **Error tag:** `out_of_bounds`
- **Breaking inputs:** `['0 5']`

```diff
--- reference
+++ ai_code
@@ -2,8 +2,6 @@
 
 
 def find_index(arr: list[int], n: int, x: int) -> int:
-    if n <= 0:
-        return -1
     lo, hi = 0, n - 1
     while lo < hi:
         mid = (lo + hi) // 2
```

### `bs-bs-integer-sqrt-py-helper-function-loop-condition-03` (`bs_integer_sqrt` / `python` / `helper_function` / `loop_condition`)

- **Bug lines:** [9]
- **Bug class:** `boundary_condition` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['2000000000']`

```diff
--- reference
+++ ai_code
@@ -6,7 +6,7 @@
         return n
     lo, hi = 1, n
     ans = 1
-    while lo <= hi:
+    while lo < hi:
         mid = (lo + hi) // 2
         if mid * mid <= n:
             ans = mid
```
