# Bug Hunt Pool Report — `singly-linked-lists`

- **Generator:** `llm-variants+mutation-v2`
- **Total mutation candidates evaluated:** 118
- **Exported verified challenges:** 10
- **Distinct sub-concepts covered:** 5 / 9
- **Distinct problems covered:** 5

## Counts per Sub-Concept

| Sub-Concept | Bug Class | Count | Share |
| --- | --- | ---: | ---: |
| `comparison_operator` | `wrong_operator` | 2 | 20.0% |
| `duplicate_handling` | `duplicate_handling` | 2 | 20.0% |
| `empty_container_guard` | `empty_container_guard` | 2 | 20.0% |
| `loop_condition` | `boundary_condition` | 2 | 20.0% |
| `use_after_free` | `use_after_free` | 2 | 20.0% |

## Counts per Problem

| Problem ID | Count |
| --- | ---: |
| `ll_dedup_sorted` | 3 |
| `ll_delete_val` | 2 |
| `ll_filter_negative` | 2 |
| `ll_middle_node` | 2 |
| `ll_reverse` | 1 |

## Counts per Solution Style & Language

| Style | Count |
| --- | ---: |
| `helper_function` | 10 |

| Language | Count |
| --- | ---: |
| `c` | 6 |
| `python` | 4 |

## Candidate Drop Reasons

| Reason | Count |
| --- | ---: |
| `failed_visible` | 67 |
| `survived_all_hidden` | 33 |
| `filtered_for_balance_or_cap` | 8 |

## Example Diffs (3 Diverse Challenges)

### `ll-ll-dedup-sorted-py-helper-function-empty-container-guard-01` (`ll_dedup_sorted` / `python` / `helper_function` / `empty_container_guard`)

- **Bug lines:** [13]
- **Bug class:** `empty_container_guard` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['0']`

```diff
--- reference
+++ ai_code
@@ -10,9 +10,6 @@
 def main() -> None:
     tokens = list(map(int, sys.stdin.read().split()))
     n = tokens[0]
-    if n <= 0:
-        print("EMPTY")
-        return
     head = None
     tail = None
     for x in tokens[1 : 1 + n]:
```

### `ll-ll-delete-val-c-helper-function-comparison-operator-02` (`ll_delete_val` / `c` / `helper_function` / `comparison_operator`)

- **Bug lines:** [29]
- **Bug class:** `wrong_operator` | **Error tag:** `logic_mismatch`
- **Breaking inputs:** `['0 5', '1 5\n5']`

```diff
--- reference
+++ ai_code
@@ -26,7 +26,7 @@
     }
     Node dummy = {0, head};
     Node *prev = &dummy;
-    for (Node *cur = head; cur != NULL; ) {
+    for (Node *cur = head; cur == NULL; ) {
         Node *nxt = cur->next;
         if (cur->val == target) {
             prev->next = nxt;
```

### `ll-ll-filter-negative-c-helper-function-use-after-free-03` (`ll_filter_negative` / `c` / `helper_function` / `use_after_free`)

- **Bug lines:** [29, 31, 36]
- **Bug class:** `use_after_free` | **Error tag:** `memory_corruption`
- **Breaking inputs:** `['1\n-1', '2\n5 -1']`

```diff
--- reference
+++ ai_code
@@ -26,15 +26,13 @@
     }
     Node dummy = {0, head};
     Node *prev = &dummy;
-    for (Node *cur = head; cur != NULL; ) {
-        Node *nxt = cur->next;
+    for (Node *cur = head; cur != NULL; cur = cur->next) {
         if (cur->val < 0) {
-            prev->next = nxt;
+            prev->next = cur->next;
             free(cur);
         } else {
             prev = cur;
         }
-        cur = nxt;
     }
     long long sum = 0;
     for (Node *cur = dummy.next; cur != NULL; ) {
```
