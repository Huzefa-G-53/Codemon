import time

import pytest

from app.core.config import settings
from app.main import app, lifespan
from app.schemas.workspace import PublicExecutionResponse
from app.services.bkt_engine import compute_bkt_step
from app.services.domain_types import TestCaseSpec
from app.services.error_classifier import classify_error, detect_sanitizer_fault
from app.services.sandbox_runner import (
    MAX_OUTPUT_BYTES,
    _aggregate_run_results,
    _build_docker_run_cmd,
    _execute_local_async,
)


@pytest.mark.asyncio
async def test_bounded_output_caps_infinite_stdout_loop_promptly() -> None:
    """Infinite stdout loop is capped at MAX_OUTPUT_BYTES and terminated without hanging."""
    t0 = time.monotonic()
    res = await _execute_local_async(
        language="python",
        source_code='while True:\n    print("x" * 1000)\n',
        test_cases=[TestCaseSpec(stdin="", expected_stdout="ok\n")],
        time_limit_ms=3000,
    )
    elapsed = time.monotonic() - t0

    assert res.passed is False
    assert res.output_truncated is True
    assert len(res.stdout.encode("utf-8")) <= MAX_OUTPUT_BYTES
    assert elapsed < 4.5


@pytest.mark.asyncio
async def test_timeout_enforcement_kills_hanging_process_promptly() -> None:
    """Sleeping process hits wall timeout and returns timed_out=True."""
    t0 = time.monotonic()
    res = await _execute_local_async(
        language="python",
        source_code="import time\ntime.sleep(10)\n",
        test_cases=[TestCaseSpec(stdin="", expected_stdout="")],
        time_limit_ms=500,
    )
    elapsed = time.monotonic() - t0

    assert res.passed is False
    assert res.timed_out is True
    assert res.exit_code == 124
    assert elapsed < 4.5


@pytest.mark.asyncio
async def test_zero_leak_hidden_test_isolation_via_stdin() -> None:
    """Workspace contains only user source; hidden test inputs are fed strictly over stdin."""
    code = (
        "import os, sys\n"
        "files = sorted(os.listdir('.'))\n"
        "assert files == ['main.py'], f'unexpected files: {files}'\n"
        "val = int(sys.stdin.read().strip())\n"
        "print(val * 3)\n"
    )
    cases = [
        TestCaseSpec(stdin="4\n", expected_stdout="12\n", is_hidden=False),
        TestCaseSpec(stdin="9\n", expected_stdout="27\n", is_hidden=True),
    ]
    res = await _execute_local_async(
        language="python",
        source_code=code,
        test_cases=cases,
        time_limit_ms=2000,
    )
    assert res.passed is True
    assert len(res.test_results) == 2

    public = PublicExecutionResponse.from_execution_result(res)
    assert public.test_results[0].is_hidden is False
    assert public.test_results[0].actual_stdout == "12\n"
    assert public.test_results[1].is_hidden is True
    assert public.test_results[1].actual_stdout is None
    assert public.test_results[1].expected_stdout is None
    assert public.test_results[1].stderr is None


def test_asan_ubsan_error_classification_and_bkt_weights() -> None:
    """ASan/UBSan signatures classify into canonical fault tags with scrubbed summaries."""
    samples = [
        (
            "==42==ERROR: AddressSanitizer: stack-buffer-overflow on address 0x7ffc1234 at pc 0x55 bp 0x7f sp 0x7e\nShadow bytes around the buggy address:",
            "out_of_bounds",
            "stack-buffer-overflow",
        ),
        (
            "==99==ERROR: AddressSanitizer: heap-use-after-free on address 0x602000000010 at pc 0x4012",
            "memory_corruption",
            "heap-use-after-free",
        ),
        (
            "==17==ERROR: AddressSanitizer: SEGV on unknown address 0x000000000000 (pc 0x4011)",
            "null_deref",
            "SEGV",
        ),
        (
            "/workspace/main.c:8:14: runtime error: signed integer overflow: 2147483647 + 1 cannot be represented in type 'int'",
            "integer_overflow",
            "signed integer overflow",
        ),
        (
            "/workspace/main.c:6:12: runtime error: division by zero",
            "zero_division",
            "division by zero",
        ),
    ]

    for stderr_text, expected_tag, expected_fragment in samples:
        tag = classify_error("c", "run", 1, stderr_text, passed=False)
        san_tag, summary = detect_sanitizer_fault(stderr_text)
        assert tag == expected_tag
        assert san_tag == expected_tag
        assert summary is not None
        assert expected_fragment in summary
        assert "0x7ffc1234" not in summary
        assert "\n" not in summary

        agg = _aggregate_run_results(
            [TestCaseSpec(stdin="", expected_stdout="ok\n")],
            [
                {
                    "exit_code": 1,
                    "stdout": "ok\n",
                    "stderr": stderr_text,
                    "timed_out": False,
                    "runtime_ms": 5,
                }
            ],
        )
        assert agg.passed is False
        assert agg.sanitizer_triggered is True
        assert agg.sanitizer_summary == summary

    # Memory corruption and integer overflow must carry full 1.0x failure weight (not syntax 0.15x)
    p_syntax = compute_bkt_step(0.60, is_correct=False, error_tag="syntax_error")
    p_mem = compute_bkt_step(0.60, is_correct=False, error_tag="memory_corruption")
    p_ovf = compute_bkt_step(0.60, is_correct=False, error_tag="integer_overflow")
    assert p_mem < p_syntax
    assert p_ovf < p_syntax


def test_docker_cmd_memory_limits_and_hardening_flags() -> None:
    """Docker command enforces 64m unsanitized, 256m for ASan C17, -i, and read-only /workspace."""
    cmd_unsan = _build_docker_run_cmd(
        container_name="codemon_sbx_test1",
        host_workspace_dir="/tmp/ws",
        memory_limit_mb=64,
        sanitize=False,
        language="c",
        entrypoint_cmd=["/bin/sh", "-c", "exec /tmp/a.out"],
    )
    assert "--memory=64m" in cmd_unsan
    assert "--memory-swap=64m" in cmd_unsan
    assert "-i" in cmd_unsan
    assert "--rm" in cmd_unsan
    assert "--network=none" in cmd_unsan
    assert "--cap-drop=ALL" in cmd_unsan
    assert "--security-opt=no-new-privileges" in cmd_unsan
    assert "--pids-limit=64" in cmd_unsan
    assert "--cpus=0.5" in cmd_unsan
    assert "--read-only" in cmd_unsan
    assert "/tmp:rw,exec,nosuid,size=32m" in cmd_unsan
    assert "/tmp/ws:/workspace:ro" in cmd_unsan
    assert not any("ASAN_OPTIONS" in arg for arg in cmd_unsan)

    cmd_asan = _build_docker_run_cmd(
        container_name="codemon_sbx_test2",
        host_workspace_dir="/tmp/ws",
        memory_limit_mb=64,
        sanitize=True,
        language="c",
        entrypoint_cmd=["/bin/sh", "-c", "exec /tmp/a.out"],
    )
    assert "--memory=256m" in cmd_asan
    assert "--memory-swap=256m" in cmd_asan
    assert any("ASAN_OPTIONS=detect_leaks=0:" in arg for arg in cmd_asan)
    assert any("UBSAN_OPTIONS=halt_on_error=1:" in arg for arg in cmd_asan)


@pytest.mark.asyncio
async def test_production_startup_guard_blocks_mock_sandbox(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ENV='production' with SANDBOX_MODE='mock' raises RuntimeError at lifespan startup."""
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")

    with pytest.raises(RuntimeError, match="SANDBOX_MODE='mock' is forbidden"):
        async with lifespan(app):
            pass
