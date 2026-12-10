import shutil
from types import SimpleNamespace
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
import pytest

from app.api.deps import get_current_user
from app.api.v1 import workspace as workspace_api
from app.core.config import settings
from app.core.database import get_db
from app.core.redis import get_redis
from app.main import app
from app.services.sandbox_runner import trace_code
from app.services.trace_checkpoint import _MEMORY_CKPT_STORE, _MEMORY_CONSUMED_IDS

needs_gpp = pytest.mark.skipif(shutil.which("g++") is None, reason="g++ not on PATH")
needs_java = pytest.mark.skipif(
    shutil.which("javac") is None or shutil.which("java") is None,
    reason="javac/java not on PATH",
)


class _OfflineRedis:
    def pipeline(self, transaction: bool = True):
        raise ConnectionError("offline")

    async def getdel(self, key: str):
        raise ConnectionError("offline")


def _var(step, name):
    for fr in reversed(step.frames):
        for v in fr.variables:
            if v.name == name:
                return v
    return None


@pytest.fixture(autouse=True)
def _local_trace_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")


@needs_gpp
@pytest.mark.asyncio
async def test_cpp20_trace_new_delete_refs_stl_and_struct_links() -> None:
    """C++20 tracer tracks new/delete, int& references, std::vector<int>, std::string, and Node* heap links."""
    code = """#include <iostream>
#include <string>
#include <vector>

struct Node {
    int val;
    Node* next;
};

int main() {
    int x = 10;
    int& ref = x;
    ref = 42;
    std::string msg = "hello";
    std::vector<int> nums = {1, 2, 3};
    nums.push_back(4);
    Node* a = new Node{10, nullptr};
    Node* b = new Node{20, nullptr};
    a->next = b;
    std::cout << msg << " " << x << "\\n";
    delete b;
    delete a;
    return 0;
}
"""
    res = await trace_code("cpp", code, max_steps=40)
    assert res.status == "ok", res.error_message
    assert res.leaked_bytes == 0
    assert res.heap_error is None
    assert len(res.steps) >= 8

    # After `ref = 42;` (line 13): x is 42, ref points_to &x
    step_ref = next(s for s in res.steps if s.line == 13)
    x_var = _var(step_ref, "x")
    ref_var = _var(step_ref, "ref")
    assert x_var is not None and ref_var is not None
    assert x_var.value == "42"
    assert ref_var.value == "42"
    assert ref_var.points_to == x_var.address

    # After `nums.push_back(4);` (line 16): std::string and std::vector<int> previews
    step_stl = next(s for s in res.steps if s.line == 16)
    msg_var = _var(step_stl, "msg")
    nums_var = _var(step_stl, "nums")
    assert msg_var is not None and msg_var.value == '"hello"'
    assert nums_var is not None and nums_var.value == "[1, 2, 3, 4]"

    # After `a->next = b;` (line 19): stack->heap->heap pointer links + struct fields
    step_linked = next(s for s in res.steps if s.line == 19)
    a_var = _var(step_linked, "a")
    b_var = _var(step_linked, "b")
    assert a_var is not None and b_var is not None
    assert a_var.points_to is not None and a_var.points_to.startswith("0x")
    assert b_var.points_to is not None and b_var.points_to.startswith("0x")

    block_by_addr = {blk.address: blk for blk in step_linked.heap_blocks}
    assert a_var.points_to in block_by_addr
    assert b_var.points_to in block_by_addr
    blk_a = block_by_addr[a_var.points_to]
    assert blk_a.type_label == "Node"
    fields_a = {f.name: f for f in blk_a.fields}
    assert fields_a["val"].value == "10"
    assert fields_a["next"].points_to == b_var.points_to

    # Stdout captured on line 20
    step_out = next(s for s in res.steps if s.line == 20)
    assert "hello 42" in step_out.stdout


@needs_gpp
@pytest.mark.asyncio
async def test_cpp20_trace_heap_leak_detection() -> None:
    """Unfreed C++ `new` allocation reports leaked_bytes > 0."""
    code = """struct Item { int v; };
int main() {
    Item* it = new Item{7};
    it->v = 9;
    return 0;
}
"""
    res = await trace_code("cpp", code, max_steps=20)
    assert res.status == "ok", res.error_message
    assert res.leaked_bytes >= 4
    assert res.steps[-1].heap_blocks
    assert any(blk.leaked for blk in res.steps[-1].heap_blocks)


@needs_java
@pytest.mark.asyncio
async def test_java_trace_frames_array_mutation_and_node_heap_graph() -> None:
    """Java tracer captures method frames, int[] mutation, Node heap references, and clean stdout."""
    code = """class Node {
    int val;
    Node next;
    Node(int v) {
        this.val = v;
    }
}

public class Main {
    static int bump(int n) {
        int res = n + 5;
        return res;
    }

    public static void main(String[] args) {
        int[] arr = {10, 20, 30};
        arr[0] = bump(arr[0]);
        Node a = new Node(10);
        Node b = new Node(20);
        a.next = b;
        System.out.println("sum=" + (a.val + b.val));
    }
}
"""
    res = await trace_code("java", code, max_steps=40)
    assert res.status == "ok", res.error_message
    assert len(res.steps) >= 6

    # Helper method frame `bump` appears on the call stack with `main` beneath it
    bump_steps = [s for s in res.steps if s.function == "bump"]
    assert bump_steps, "Expected trace steps inside helper method bump"
    assert [fr.function for fr in bump_steps[-1].frames] == ["main", "bump"]
    res_var = _var(bump_steps[-1], "res")
    assert res_var is not None and res_var.value == "15"

    # After `a.next = b;` (line 20): arr is mutated to [15, 20, 30] and a -> b heap graph is linked
    step_linked = next(s for s in res.steps if s.line == 20)
    arr_var = _var(step_linked, "arr")
    a_var = _var(step_linked, "a")
    b_var = _var(step_linked, "b")
    assert arr_var is not None and arr_var.value == "[15, 20, 30]"
    assert a_var is not None and b_var is not None
    assert a_var.points_to is not None and a_var.points_to.startswith("0x")
    assert b_var.points_to is not None and b_var.points_to.startswith("0x")

    block_by_addr = {blk.address: blk for blk in step_linked.heap_blocks}
    assert a_var.points_to in block_by_addr
    assert b_var.points_to in block_by_addr
    blk_a = block_by_addr[a_var.points_to]
    assert blk_a.type_label == "Node"
    fields_a = {f.name: f for f in blk_a.fields}
    assert fields_a["val"].value == "10"
    assert fields_a["next"].points_to == b_var.points_to

    # Stdout captured cleanly without trace JSON pollution
    final_step = res.steps[-1]
    assert "sum=30" in final_step.stdout
    assert '"event"' not in final_step.stdout


@needs_gpp
@needs_java
@pytest.mark.asyncio
async def test_workspace_trace_endpoint_cpp_and_java_emit_checkpoints() -> None:
    """POST /api/v1/workspace/trace supports cpp and java and generates predict-before-step checkpoints."""
    class _NullScalarResult:
        def scalar_one_or_none(self):
            return None

        def first(self):
            return None

    class _DummyDb:
        async def execute(self, *args, **kwargs):
            return _NullScalarResult()

        def add(self, *args, **kwargs):
            pass

        async def commit(self):
            pass

        async def rollback(self):
            pass

    async def override_get_db():
        yield _DummyDb()

    async def override_get_redis():
        yield _OfflineRedis()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid4(), username="trace_tester", is_guest=False
    )
    workspace_api._memory_rate_buckets.clear()
    _MEMORY_CKPT_STORE.clear()
    _MEMORY_CONSUMED_IDS.clear()

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            cpp_resp = await client.post(
                "/api/v1/workspace/trace",
                json={
                    "concept_slug": "pointers-references",
                    "language": "cpp",
                    "code": "int main() {\n    int x = 10;\n    x = 25;\n    x = 50;\n    return 0;\n}\n",
                },
            )
            assert cpp_resp.status_code == 200, cpp_resp.text
            cpp_data = cpp_resp.json()
            assert cpp_data["status"] == "ok", cpp_data
            assert len(cpp_data["steps"]) >= 3
            assert len(cpp_data["checkpoints"]) >= 1

            java_resp = await client.post(
                "/api/v1/workspace/trace",
                json={
                    "concept_slug": "pointers-references",
                    "language": "java",
                    "code": (
                        "public class Main {\n"
                        "    public static void main(String[] args) {\n"
                        "        int x = 10;\n"
                        "        x = 25;\n"
                        "        x = 50;\n"
                        "    }\n"
                        "}\n"
                    ),
                },
            )
            assert java_resp.status_code == 200, java_resp.text
            java_data = java_resp.json()
            assert java_data["status"] == "ok", java_data
            assert len(java_data["steps"]) >= 3
            assert len(java_data["checkpoints"]) >= 1
    finally:
        app.dependency_overrides.clear()
        workspace_api._memory_rate_buckets.clear()


needs_gcc = pytest.mark.skipif(shutil.which("gcc") is None, reason="gcc not on PATH")


@pytest.mark.asyncio
async def test_python_trace_cyclic_node_graph_terminates_cleanly() -> None:
    """Cyclic Python object references (a -> b -> a and self-loop) emit hex points_to links without recursion errors."""
    code = """class Node:
    def __init__(self, val):
        self.val = val
        self.next = None

a = Node(1)
b = Node(2)
a.next = b
b.next = a
c = Node(3)
c.next = c
print(a.val + b.val + c.val)
"""
    res = await trace_code("python", code, max_steps=40)
    assert res.status == "ok", res.error_message
    assert len(res.steps) >= 5
    final_step = res.steps[-1]
    assert "6" in final_step.stdout
    a_var = _var(final_step, "a")
    b_var = _var(final_step, "b")
    assert a_var is not None and b_var is not None
    assert a_var.points_to and a_var.points_to.startswith("0x")
    assert b_var.points_to and b_var.points_to.startswith("0x")
    by_addr = {blk.address: blk for blk in final_step.heap_blocks}
    assert a_var.points_to in by_addr and b_var.points_to in by_addr
    assert {f.name: f.points_to for f in by_addr[a_var.points_to].fields}["next"] == b_var.points_to
    assert {f.name: f.points_to for f in by_addr[b_var.points_to].fields}["next"] == a_var.points_to


@needs_gcc
@pytest.mark.asyncio
async def test_c17_trace_cyclic_node_graph_terminates_cleanly() -> None:
    """Cyclic C17 struct pointers (a->next = b; b->next = a) emit bounded heap_blocks without infinite loops."""
    code = """#include <stdlib.h>

struct Node {
    int val;
    struct Node *next;
};

int main(void) {
    struct Node *a = (struct Node *)malloc(sizeof(struct Node));
    struct Node *b = (struct Node *)malloc(sizeof(struct Node));
    a->val = 1;
    b->val = 2;
    a->next = b;
    b->next = a;
    free(b);
    free(a);
    return 0;
}
"""
    res = await trace_code("c", code, max_steps=30)
    assert res.status == "ok", res.error_message
    assert res.leaked_bytes == 0
    step_cycle = next(s for s in res.steps if s.line == 14)
    a_var = _var(step_cycle, "a")
    b_var = _var(step_cycle, "b")
    assert a_var is not None and b_var is not None
    by_addr = {blk.address: blk for blk in step_cycle.heap_blocks}
    assert a_var.points_to in by_addr and b_var.points_to in by_addr
    assert {f.name: f.points_to for f in by_addr[a_var.points_to].fields}["next"] == b_var.points_to
    assert {f.name: f.points_to for f in by_addr[b_var.points_to].fields}["next"] == a_var.points_to


@needs_gpp
@pytest.mark.asyncio
async def test_cpp20_trace_cyclic_node_graph_terminates_cleanly() -> None:
    """Cyclic C++20 struct pointers (a->next = b; b->next = a) emit bounded heap_blocks cleanly."""
    code = """struct Node {
    int val;
    Node* next;
};

int main() {
    Node* a = new Node{1, nullptr};
    Node* b = new Node{2, nullptr};
    a->next = b;
    b->next = a;
    delete b;
    delete a;
    return 0;
}
"""
    res = await trace_code("cpp", code, max_steps=30)
    assert res.status == "ok", res.error_message
    assert res.leaked_bytes == 0
    step_cycle = next(s for s in res.steps if s.line == 10)
    a_var = _var(step_cycle, "a")
    b_var = _var(step_cycle, "b")
    assert a_var is not None and b_var is not None
    by_addr = {blk.address: blk for blk in step_cycle.heap_blocks}
    assert a_var.points_to in by_addr and b_var.points_to in by_addr
    assert {f.name: f.points_to for f in by_addr[a_var.points_to].fields}["next"] == b_var.points_to
    assert {f.name: f.points_to for f in by_addr[b_var.points_to].fields}["next"] == a_var.points_to


@needs_java
@pytest.mark.asyncio
async def test_java_trace_cyclic_node_graph_terminates_cleanly() -> None:
    """Cyclic Java Node references (a.next = b; b.next = a) terminate cleanly with hex links."""
    code = """class Node {
    int val;
    Node next;
    Node(int v) { this.val = v; }
}

public class Main {
    public static void main(String[] args) {
        Node a = new Node(1);
        Node b = new Node(2);
        a.next = b;
        b.next = a;
        System.out.println(a.val + b.val);
    }
}
"""
    res = await trace_code("java", code, max_steps=30)
    assert res.status == "ok", res.error_message
    final_step = res.steps[-1]
    assert "3" in final_step.stdout
    a_var = _var(final_step, "a")
    b_var = _var(final_step, "b")
    assert a_var is not None and b_var is not None
    by_addr = {blk.address: blk for blk in final_step.heap_blocks}
    assert a_var.points_to in by_addr and b_var.points_to in by_addr
    assert {f.name: f.points_to for f in by_addr[a_var.points_to].fields}["next"] == b_var.points_to
    assert {f.name: f.points_to for f in by_addr[b_var.points_to].fields}["next"] == a_var.points_to
