# Bug Hunt Pool Report — `stacks`

- **Generator:** `llm-variants+mutation-v2`
- **Total mutation candidates evaluated:** 189
- **Exported verified challenges:** 6
- **Distinct sub-concepts covered:** 5 / 9
- **Distinct problems covered:** 4

## Counts per Sub-Concept

| Sub-Concept | Bug Class | Count | Share |
| --- | --- | ---: | ---: |
| `duplicate_handling` | `duplicate_handling` | 2 | 33.3% |
| `combine_operator` | `wrong_operator` | 1 | 16.7% |
| `comparison_operator` | `wrong_operator` | 1 | 16.7% |
| `empty_container_guard` | `empty_container_guard` | 1 | 16.7% |
| `out_of_bounds` | `out_of_bounds` | 1 | 16.7% |

## Counts per Problem

| Problem ID | Count |
| --- | ---: |
| `stk_backspace_len` | 1 |
| `stk_min_add_parens` | 1 |
| `stk_next_greater` | 2 |
| `stk_prev_smaller` | 2 |

## Counts per Solution Style & Language

| Style | Count |
| --- | ---: |
| `helper_function` | 5 |
| `index_based` | 1 |

| Language | Count |
| --- | ---: |
| `c` | 4 |
| `python` | 2 |

## Candidate Drop Reasons

| Reason | Count |
| --- | ---: |
| `failed_visible` | 126 |
| `survived_all_hidden` | 39 |
| `filtered_for_balance_or_cap` | 11 |
| `duplicate_ai_code` | 7 |

## Example Diffs (3 Diverse Challenges)

### `stk-stk-backspace-len-c-helper-function-empty-container-guard-01` (`stk_backspace_len` / `c` / `helper_function` / `empty_container_guard`)

- **Bug lines:** [8]
- **Bug class:** `empty_container_guard` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['#', '###']`

```diff
--- reference
+++ ai_code
@@ -5,9 +5,7 @@
     int top = 0;
     for (int i = 0; s[i] != '\0'; i++) {
         if (s[i] == '#') {
-            if (top > 0) {
-                top--;
-            }
+            top--;
         } else {
             st[top++] = s[i];
         }
```

### `stk-stk-min-add-parens-c-helper-function-combine-operator-02` (`stk_min_add_parens` / `c` / `helper_function` / `combine_operator`)

- **Bug lines:** [17]
- **Bug class:** `wrong_operator` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `[')', '))((']`

```diff
--- reference
+++ ai_code
@@ -14,7 +14,7 @@
             }
         }
     }
-    return open_cnt + close_needed;
+    return open_cnt - close_needed;
 }
 
 int main(void) {
```

### `stk-stk-next-greater-py-index-based-comparison-operator-03` (`stk_next_greater` / `python` / `index_based` / `comparison_operator`)

- **Bug lines:** [9]
- **Bug class:** `wrong_operator` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['4\n3 3 3 3', '5\n4 1 2 2 5']`

```diff
--- reference
+++ ai_code
@@ -6,7 +6,7 @@
     ans = [-1] * n
     stack: list[int] = []
     for i in range(n - 1, -1, -1):
-        while stack and stack[-1] <= arr[i]:
+        while stack and stack[-1] < arr[i]:
             stack.pop()
         ans[i] = stack[-1] if stack else -1
         stack.append(arr[i])
```
