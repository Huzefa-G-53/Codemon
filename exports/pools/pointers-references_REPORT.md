# Bug Hunt Pool Report — `pointers-references`

- **Generator:** `llm-variants+mutation-v2`
- **Total mutation candidates evaluated:** 168
- **Exported verified challenges:** 10
- **Distinct sub-concepts covered:** 6 / 9
- **Distinct problems covered:** 6

## Counts per Sub-Concept

| Sub-Concept | Bug Class | Count | Share |
| --- | --- | ---: | ---: |
| `comparison_operator` | `wrong_operator` | 2 | 20.0% |
| `empty_container_guard` | `empty_container_guard` | 2 | 20.0% |
| `loop_condition` | `boundary_condition` | 2 | 20.0% |
| `off_by_one` | `off_by_one` | 2 | 20.0% |
| `aliasing_mutation` | `aliasing_mutation` | 1 | 10.0% |
| `use_after_free` | `use_after_free` | 1 | 10.0% |

## Counts per Problem

| Problem ID | Count |
| --- | ---: |
| `ptr_abs_val` | 1 |
| `ptr_dedup_sorted_len` | 1 |
| `ptr_remove_value` | 1 |
| `ptr_reverse_array` | 1 |
| `ptr_swap_min_max` | 2 |
| `ptr_two_sum_sorted` | 4 |

## Counts per Solution Style & Language

| Style | Count |
| --- | ---: |
| `helper_function` | 2 |
| `index_based` | 4 |
| `slicing_or_pointer` | 4 |

| Language | Count |
| --- | ---: |
| `c` | 5 |
| `python` | 5 |

## Candidate Drop Reasons

| Reason | Count |
| --- | ---: |
| `failed_visible` | 104 |
| `survived_all_hidden` | 35 |
| `duplicate_ai_code` | 10 |
| `filtered_for_balance_or_cap` | 9 |

## Example Diffs (3 Diverse Challenges)

### `ptr-ptr-abs-val-c-helper-function-use-after-free-01` (`ptr_abs_val` / `c` / `helper_function` / `use_after_free`)

- **Bug lines:** [6, 7]
- **Bug class:** `use_after_free` | **Error tag:** `memory_corruption`
- **Breaking inputs:** `['-1', '-5']`

```diff
--- reference
+++ ai_code
@@ -3,8 +3,8 @@
 int main(void) {
     int x = 0;
     if (scanf("%d", &x) != 1) return 0;
-    int mag = x < 0 ? -x : x;
-    int *ptr = &mag;
+    int *ptr = &x;
+    if (x < 0) { int mag = -x; ptr = &mag; }
     printf("%d\n", *ptr);
     return 0;
 }
```

### `ptr-ptr-dedup-sorted-len-py-index-based-empty-container-guard-02` (`ptr_dedup_sorted_len` / `python` / `index_based` / `empty_container_guard`)

- **Bug lines:** [5]
- **Bug class:** `empty_container_guard` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['0']`

```diff
--- reference
+++ ai_code
@@ -2,8 +2,6 @@
 
 
 def unique_count(arr: list[int]) -> int:
-    if not arr:
-        return 0
     write = 1
     for read in range(1, len(arr)):
         if arr[read] != arr[write - 1]:
```

### `ptr-ptr-remove-value-c-slicing-or-pointer-comparison-operator-03` (`ptr_remove_value` / `c` / `slicing_or_pointer` / `comparison_operator`)

- **Bug lines:** [8]
- **Bug class:** `wrong_operator` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['2 0\n0 1', '4 -1\n-1 0 -1 2']`

```diff
--- reference
+++ ai_code
@@ -5,7 +5,7 @@
     int *write = arr;
     const int *end = arr + n;
     for (const int *read = arr; read < end; read++) {
-        if (*read != target) {
+        if (*read < target) {
             *write++ = *read;
         }
     }
```
