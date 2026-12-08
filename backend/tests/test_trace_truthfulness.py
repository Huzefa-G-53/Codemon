"""Exact-value regression tests for trace truthfulness, crash-line capture, and step-limit expansion."""

from __future__ import annotations

import shutil

import pytest

from app.core.config import settings
from app.services.sandbox_runner import trace_code


def _find_var(step, name: str):
    for frame in reversed(step.frames):
        for var in frame.variables:
            if var.name == name:
                return var
    return None


@pytest.mark.asyncio
async def test_cpp_unsupported_stl_containers_never_emit_garbage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if shutil.which("g++") is None:
        pytest.skip("g++ not available on PATH")
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")

    code = """#include <map>
#include <vector>

int main() {
    std::vector<std::vector<int>> grid = {{1, 2}, {3, 4}};
    std::map<int, int> counts;
    counts[10] = 42;
    int ok = counts[10];
    return ok - 42;
}
"""
    res = await trace_code("cpp", code, max_steps=60)
    assert res.status == "ok", res.error_message
    assert len(res.steps) >= 3

    final_step = res.steps[-1]
    ok_var = _find_var(final_step, "ok")
    assert ok_var is not None
    assert ok_var.value == "42"
    assert ok_var.unsupported is False

    for container_name in ("grid", "counts"):
        var = _find_var(final_step, container_name)
        assert var is not None, f"Missing {container_name} in final step"
        assert var.unsupported is True
        assert var.value == "not visualized yet"
        assert var.points_to is None
        assert var.address is None


@pytest.mark.asyncio
async def test_c_2d_array_serializes_matrix_values_not_null(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if shutil.which("gcc") is None:
        pytest.skip("gcc not available on PATH")
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")

    code = """#include <stdio.h>

int main(void) {
    int g[3][3] = {0};
    g[1][1] = 5;
    return 0;
}
"""
    res = await trace_code("c", code, max_steps=60)
    assert res.status == "ok", res.error_message
    assert len(res.steps) >= 2

    final_step = res.steps[-1]
    g_var = _find_var(final_step, "g")
    assert g_var is not None
    assert g_var.unsupported is False
    assert g_var.value != "NULL"
    assert g_var.value == "[[0, 0, 0], [0, 5, 0], [0, 0, 0]]"


@pytest.mark.asyncio
async def test_c_member_malloc_propagates_struct_type_to_heap_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if shutil.which("gcc") is None:
        pytest.skip("gcc not available on PATH")
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")

    code = """#include <stdlib.h>

struct Node {
    int val;
    struct Node *next;
};

int main(void) {
    struct Node *h = malloc(sizeof(struct Node));
    h->val = 10;
    h->next = malloc(sizeof(struct Node));
    h->next->val = 20;
    h->next->next = NULL;
    free(h->next);
    free(h);
    return 0;
}
"""
    res = await trace_code("c", code, max_steps=60)
    assert res.status == "ok", res.error_message
    assert len(res.steps) >= 5

    # Inspect step right after `h->next->next = NULL;` (before free)
    pre_free_steps = [
        s for s in res.steps
        if len(s.heap_blocks) == 2 and all(not b.freed for b in s.heap_blocks)
    ]
    assert pre_free_steps, "Expected a step with 2 live heap blocks"
    # Take the last pre-free step so h->next->val = 20 is populated
    snap = pre_free_steps[-1]
    second_blk = snap.heap_blocks[1]
    assert second_blk.type_label is not None
    assert "Node" in second_blk.type_label
    field_map = {f.name: f.value for f in second_blk.fields}
    assert field_map.get("val") == "20"
    assert field_map.get("next") == "NULL"


@pytest.mark.asyncio
async def test_java_2d_array_serializes_nested_values_without_jvm_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if shutil.which("javac") is None or shutil.which("java") is None:
        pytest.skip("javac/java not available on PATH")
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")

    code = """public class Main {
    public static void main(String[] args) {
        int[][] m = new int[][] {{1, 2}, {3, 4}};
        m[1][0] = 9;
    }
}
"""
    res = await trace_code("java", code, max_steps=60)
    assert res.status == "ok", res.error_message
    assert len(res.steps) >= 2

    final_step = res.steps[-1]
    m_var = _find_var(final_step, "m")
    assert m_var is not None
    assert "@" not in m_var.value
    assert m_var.value == "[[1, 2], [9, 4]]"


@pytest.mark.asyncio
async def test_python_list_of_custom_nodes_and_opaque_generator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")

    code = """class Node:
    def __init__(self, val, nxt=None):
        self.val = val
        self.nxt = nxt

n2 = Node(20)
n1 = Node(10, n2)
nodes = [n1, n2]
gen = (x * 2 for x in range(3))
"""
    res = await trace_code("python", code, max_steps=80)
    assert res.status == "ok", res.error_message
    assert len(res.steps) >= 3

    final_step = res.steps[-1]
    nodes_var = _find_var(final_step, "nodes")
    assert nodes_var is not None
    assert "object at" not in nodes_var.value
    assert nodes_var.unsupported is False

    # Heap blocks should contain both Node instances with structured fields and points_to link
    node_blocks = [b for b in final_step.heap_blocks if b.type_label == "Node"]
    assert len(node_blocks) == 2
    vals_by_addr = {}
    linked_targets = set()
    for blk in node_blocks:
        fmap = {f.name: f for f in blk.fields}
        vals_by_addr[blk.address] = fmap["val"].value
        if fmap["nxt"].points_to and fmap["nxt"].points_to != "NULL":
            linked_targets.add(fmap["nxt"].points_to)
    assert set(vals_by_addr.values()) == {"10", "20"}
    assert len(linked_targets) == 1
    target_addr = next(iter(linked_targets))
    assert vals_by_addr[target_addr] == "20"

    # Opaque generator must be marked unsupported rather than raw repr
    gen_var = _find_var(final_step, "gen")
    assert gen_var is not None
    assert gen_var.unsupported is True
    assert gen_var.value == "not visualized yet"
    assert gen_var.points_to is None


@pytest.mark.asyncio
async def test_python_index_error_captures_exact_crash_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")

    code = """arr = [10, 20, 30]
idx = 5
bad = arr[idx]
"""
    res = await trace_code("python", code, max_steps=60)
    assert res.status == "runtime_error"
    assert res.error_message is not None
    assert "IndexError" in res.error_message
    assert res.error_line == 3
    assert len(res.steps) >= 3
    assert res.steps[-1].line == 3
    idx_var = _find_var(res.steps[-1], "idx")
    assert idx_var is not None
    assert idx_var.value == "5"


@pytest.mark.asyncio
async def test_python_bubble_sort_six_items_completes_without_truncation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")

    code = """arr = [6, 5, 4, 3, 2, 1]
n = len(arr)
for i in range(n):
    for j in range(0, n - i - 1):
        if arr[j] > arr[j + 1]:
            arr[j], arr[j + 1] = arr[j + 1], arr[j]
"""
    res = await trace_code("python", code, max_steps=150)
    assert res.status == "ok", res.error_message
    assert res.truncated is False
    assert len(res.steps) > 50
    arr_var = _find_var(res.steps[-1], "arr")
    assert arr_var is not None
    assert arr_var.value == "[1, 2, 3, 4, 5, 6]"
