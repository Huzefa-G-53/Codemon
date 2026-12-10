import shutil

from types import SimpleNamespace
import uuid

from httpx import ASGITransport, AsyncClient
import pytest

from app.api.deps import get_current_user
from app.api.v1 import workspace as workspace_api
from app.core.config import settings
from app.core.redis import get_redis
from app.main import app
from app.services.sandbox_runner import _instrument_c_trace, trace_code

needs_gcc = pytest.mark.skipif(shutil.which("gcc") is None, reason="gcc not on PATH")


def _var(step, name):
    for fr in step.frames:
        for v in fr.variables:
            if v.name == name:
                return v
    return None


@pytest.fixture(autouse=True)
def _local_trace_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")


@pytest.mark.asyncio
async def test_python_trace_lines_mutations_stdout_and_truncation() -> None:
    code = "x = 1\nx = x + 41\nprint(x)\ny = [x, 2]\n"
    res = await trace_code("python", code, max_steps=30)

    assert res.status == "ok"
    assert res.truncated is False
    assert [s.line for s in res.steps] == [1, 2, 3, 4]

    x1, x2 = _var(res.steps[0], "x"), _var(res.steps[1], "x")
    assert x1.value == "1" and x1.changed is True
    assert x2.value == "42" and x2.changed is True
    assert _var(res.steps[2], "x").changed is False
    assert x2.address and x2.address.startswith("0x")
    assert res.steps[1].stdout == "" and res.steps[2].stdout == "42\n"
    assert _var(res.steps[3], "y").value == "[42, 2]"

    loop = await trace_code("python", "i = 0\nwhile True:\n    i += 1\n", max_steps=5)
    assert loop.status == "ok"
    assert loop.truncated is True
    assert len(loop.steps) == 5


@pytest.mark.asyncio
async def test_python_trace_function_frames_and_runtime_error() -> None:
    code = "def add(a, b):\n    s = a + b\n    return s\n\nr = add(2, 3)\n"
    res = await trace_code("python", code)
    assert res.status == "ok"
    inner = next(s for s in res.steps if s.function == "add" and s.line == 2)
    assert [f.function for f in inner.frames] == ["<module>", "add"]
    assert _var(inner, "s").value == "5"

    err = await trace_code("python", "a = [1]\nprint(a[5])\n")
    assert err.status == "runtime_error"
    assert err.classified_error_tag == "out_of_bounds"
    assert "IndexError" in (err.error_message or "")
    assert [s.line for s in err.steps] == [1, 2]

    syn = await trace_code("python", "def f(:\n")
    assert syn.status == "compile_error"
    assert syn.classified_error_tag == "syntax_error"


def test_c_instrumentor_injects_frames_and_registrations() -> None:
    src = "int main(void) {\n    int x = 10;\n    int *p = &x;\n    *p = 42;\n    return 0;\n}\n"
    out = _instrument_c_trace(src, max_steps=7)
    assert "#define __CM_MAX_STEPS 7" in out
    assert '__cm_push_frame("main");' in out
    assert '__cm_reg_var("x", "int", CM_INT' in out
    assert '__cm_reg_var("p", "int*", CM_PTR_INT' in out
    assert "__cm_step(4);" in out


@needs_gcc
@pytest.mark.asyncio
async def test_c_trace_pointer_links_null_and_stdout() -> None:
    code = """#include <stdio.h>
int main(void) {
    int x = 10;
    int *p = &x;
    int *q = NULL;
    *p = 42;
    printf("%d\\n", x);
    return 0;
}
"""
    res = await trace_code("c", code)
    assert res.status == "ok", res.error_message
    by_line = {s.line: s for s in res.steps}

    x_after = _var(by_line[6], "x")
    p = _var(by_line[6], "p")
    assert x_after.value == "42" and x_after.changed is True
    assert p.points_to == x_after.address
    assert "-> 42" in p.value
    assert _var(by_line[5], "q").points_to == "NULL"
    assert by_line[7].stdout == "42\n"


@needs_gcc
@pytest.mark.asyncio
async def test_c_trace_compile_error_and_null_deref() -> None:
    bad = await trace_code("c", "int main(void) {\n    int x = 1\n    return x;\n}\n")
    assert bad.status == "compile_error"
    assert bad.classified_error_tag == "syntax_error"
    assert bad.steps == []

    crash = await trace_code(
        "c",
        "int main(void) {\n    int y = 5;\n    int *p = 0;\n    *p = y;\n    return 0;\n}\n",
    )
    assert crash.status == "runtime_error"
    assert crash.classified_error_tag == "null_deref"
    assert crash.steps and crash.steps[-1].line == 3


class _OfflineRedis:
    def pipeline(self, transaction: bool = True):
        raise ConnectionError("offline")


@pytest.mark.asyncio
async def test_trace_endpoint_contract() -> None:
    async def override_get_redis():
        yield _OfflineRedis()

    app.dependency_overrides[get_redis] = override_get_redis
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid.uuid4(), username="trace_tester", unlock_all=True
    )
    workspace_api._memory_rate_buckets.clear()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            ok = await client.post(
                "/api/v1/workspace/trace",
                json={"concept_slug": "variables-control-flow", "language": "python", "code": "n = 3\n"},
            )
            assert ok.status_code == 200
            data = ok.json()
            assert data["status"] == "ok"
            assert data["steps"][0]["frames"][0]["variables"][0]["name"] == "n"

            too_many = await client.post(
                "/api/v1/workspace/trace",
                json={"concept_slug": "x", "language": "python", "code": "n=1", "max_steps": 251},
            )
            assert too_many.status_code == 422

            infra = await client.post(
                "/api/v1/workspace/trace",
                json={"concept_slug": "x", "language": "c", "code": "// __MOCK_INFRA_ERROR__"},
            )
            assert infra.status_code == 503
    finally:
        app.dependency_overrides.clear()
        workspace_api._memory_rate_buckets.clear()
