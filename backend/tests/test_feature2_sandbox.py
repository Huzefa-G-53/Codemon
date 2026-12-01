import subprocess

import pytest

from app.core.config import settings
from app.services.domain_types import SandboxInfraError, TestCaseSpec
from app.services.sandbox_runner import (
    _aggregate_run_results,
    execute_code,
    normalize_output,
)


def docker_image_exists() -> bool:
    try:
        res = subprocess.run(
            ["docker", "image", "inspect", settings.SANDBOX_DOCKER_IMAGE],
            capture_output=True,
            check=False,
        )
        return res.returncode == 0
    except FileNotFoundError:
        return False


def test_normalize_output_strips_trailing_spaces_and_crlf() -> None:
    raw = "\r\n  hello   \r\nworld \t \r\n\r\n"
    assert normalize_output(raw) == "  hello\nworld"


@pytest.mark.asyncio
async def test_mock_mode_behaviors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    cases = [TestCaseSpec(stdin="5\n", expected_stdout="10\n")]

    res_pass = await execute_code("python", "# __MOCK_PASS__", cases)
    assert res_pass.phase == "run"
    assert res_pass.passed is True
    assert res_pass.exit_code == 0
    assert len(res_pass.test_results) == 1
    assert res_pass.test_results[0].passed is True

    res_wrong = await execute_code("python", "print(99)", cases)
    assert res_wrong.phase == "run"
    assert res_wrong.passed is False
    assert res_wrong.test_results[0].actual_stdout == "wrong_output\n"

    res_compile = await execute_code("c", "// __MOCK_COMPILE_ERROR__", cases)
    assert res_compile.phase == "compile"
    assert res_compile.passed is False
    assert res_compile.exit_code == 1
    assert "expected ';'" in res_compile.stderr

    res_timeout = await execute_code(
        "c", "// __MOCK_TIMEOUT__", cases, time_limit_ms=1500
    )
    assert res_timeout.phase == "run"
    assert res_timeout.timed_out is True
    assert res_timeout.exit_code == 124
    assert res_timeout.runtime_ms == 1500

    res_segfault = await execute_code("c", "// __MOCK_SEGFAULT__", cases)
    assert res_segfault.phase == "run"
    assert res_segfault.exit_code == 139
    assert "Segmentation fault" in res_segfault.stderr

    with pytest.raises(SandboxInfraError):
        await execute_code("python", "# __MOCK_INFRA_ERROR__", cases)


def test_first_failing_test_aggregation() -> None:
    cases = [
        TestCaseSpec(stdin="1\n", expected_stdout="2\n", is_hidden=False),
        TestCaseSpec(stdin="2\n", expected_stdout="4\n", is_hidden=True),
    ]
    raw_runs = [
        {
            "exit_code": 0,
            "stdout": "2\r\n",
            "stderr": "",
            "timed_out": False,
            "runtime_ms": 4,
        },
        {
            "exit_code": 139,
            "stdout": "",
            "stderr": "SIGSEGV on case 1",
            "timed_out": False,
            "runtime_ms": 9,
        },
    ]

    agg = _aggregate_run_results(cases, raw_runs)
    assert agg.passed is False
    assert agg.test_results[0].passed is True
    assert agg.test_results[1].passed is False
    assert agg.test_results[1].is_hidden is True
    assert agg.exit_code == 139
    assert agg.stderr == "SIGSEGV on case 1"
    assert agg.timed_out is False


@pytest.mark.skipif(
    not docker_image_exists(),
    reason="codemon-sandbox image not built",
)
@pytest.mark.asyncio
async def test_real_docker_c_and_python_execution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "docker")

    c_code = """#include <stdio.h>
int main(void) {
    int x = 0;
    int *p = &x;
    if (scanf("%d", p) != 1) return 1;
    printf("%d\\n", (*p) * 2);
    return 0;
}
"""
    c_cases = [
        TestCaseSpec(stdin="7\n", expected_stdout="14\n"),
        TestCaseSpec(stdin="-3\n", expected_stdout="-6\n", is_hidden=True),
    ]
    c_res = await execute_code("c", c_code, c_cases, time_limit_ms=2000)
    assert c_res.phase == "run"
    assert c_res.passed is True
    assert c_res.exit_code == 0
    assert len(c_res.test_results) == 2

    py_code = """import sys
n = int(sys.stdin.read().strip())
print(n + 10)
"""
    py_cases = [TestCaseSpec(stdin="5\n", expected_stdout="15\n")]
    py_res = await execute_code("python", py_code, py_cases, time_limit_ms=2000)
    assert py_res.phase == "run"
    assert py_res.passed is True
    assert py_res.exit_code == 0
