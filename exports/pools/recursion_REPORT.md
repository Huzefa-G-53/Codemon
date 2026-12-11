# Bug Hunt Pool Report — `recursion`

- **Generator:** `llm-variants+mutation-v2`
- **Total mutation candidates evaluated:** 1155
- **Exported verified challenges:** 40
- **Distinct sub-concepts covered:** 8 / 9
- **Distinct problems covered:** 10

## Counts per Sub-Concept

| Sub-Concept | Bug Class | Count | Share |
| --- | --- | ---: | ---: |
| `base_case_condition` | `boundary_condition` | 8 | 20.0% |
| `base_case_value` | `boundary_condition` | 8 | 20.0% |
| `missing_guard` | `empty_container_guard` | 8 | 20.0% |
| `combine_operator` | `wrong_operator` | 6 | 15.0% |
| `comparison_operator` | `wrong_operator` | 3 | 7.5% |
| `off_by_one` | `off_by_one` | 3 | 7.5% |
| `recursive_step` | `missing_base_case` | 3 | 7.5% |
| `missing_return` | `wrong_operator` | 1 | 2.5% |

## Counts per Problem

| Problem ID | Count |
| --- | ---: |
| `array_sum` | 3 |
| `binary_search` | 9 |
| `count_occurrences` | 5 |
| `factorial` | 4 |
| `fibonacci` | 4 |
| `gcd` | 5 |
| `palindrome` | 2 |
| `power` | 4 |
| `reverse_string` | 2 |
| `sum_of_digits` | 2 |

## Counts per Solution Style & Language

| Style | Count |
| --- | ---: |
| `accumulator_param` | 10 |
| `helper_function` | 10 |
| `index_based` | 10 |
| `slicing_or_pointer` | 10 |

| Language | Count |
| --- | ---: |
| `c` | 19 |
| `python` | 21 |

## Candidate Drop Reasons

| Reason | Count |
| --- | ---: |
| `failed_visible` | 813 |
| `survived_all_hidden` | 160 |
| `filtered_for_balance_or_cap` | 81 |
| `duplicate_ai_code` | 57 |
| `compile_error` | 4 |

## Example Diffs (3 Diverse Challenges)

### `rec-array-sum-py-index-based-base-case-value-01` (`array_sum` / `python` / `index_based` / `base_case_value`)

- **Bug lines:** [6]
- **Bug class:** `boundary_condition` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['0']`

```diff
--- reference
+++ ai_code
@@ -3,7 +3,7 @@
 
 def sum_range(arr: list[int], l: int, r: int) -> int:
     if l > r:
-        return 0
+        return 1
     if l == r:
         return arr[l]
     mid = (l + r) // 2
```

### `rec-binary-search-c-helper-function-recursive-step-02` (`binary_search` / `c` / `helper_function` / `recursive_step`)

- **Bug lines:** [12]
- **Bug class:** `missing_base_case` | **Error tag:** `recursion_overflow`
- **Breaking inputs:** `['1 5\n7', '5 25\n10 20 30 40 50']`

```diff
--- reference
+++ ai_code
@@ -9,7 +9,7 @@
         return mid;
     }
     if (target < arr[mid]) {
-        return bsearch_rec(arr, target, l, mid - 1);
+        return bsearch_rec(arr, target, l, mid);
     }
     return bsearch_rec(arr, target, mid + 1, r);
 }
```

### `rec-count-occurrences-c-accumulator-param-comparison-operator-03` (`count_occurrences` / `c` / `accumulator_param` / `comparison_operator`)

- **Bug lines:** [7]
- **Bug class:** `wrong_operator` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['5 -3\n-3 0 -3 4 -3']`

```diff
--- reference
+++ ai_code
@@ -4,7 +4,7 @@
     if (idx >= n) {
         return acc;
     }
-    int next_acc = (arr[idx] == x) ? acc + 1 : acc;
+    int next_acc = (arr[idx] >= x) ? acc + 1 : acc;
     return count_acc(arr, idx + 1, n, x, next_acc);
 }
 
```
