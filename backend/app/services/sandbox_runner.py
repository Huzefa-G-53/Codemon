import asyncio
import json
from pathlib import Path
import subprocess
import tempfile
from uuid import uuid4

from app.core.config import settings
from app.services.domain_types import (
    ExecutionResult,
    Language,
    SandboxInfraError,
    TestCaseResult,
    TestCaseSpec,
)

_SANDBOX_SEMAPHORE = asyncio.Semaphore(settings.SANDBOX_MAX_CONCURRENT)


def normalize_output(text: str) -> str:
    """Normalize CRLF, strip trailing spaces per line, and strip outer blank lines."""
    normalized_lines = [
        line.rstrip() for line in text.replace("\r\n", "\n").split("\n")
    ]
    return "\n".join(normalized_lines).strip("\n")


def _aggregate_run_results(
    test_cases: list[TestCaseSpec],
    raw_runs: list[dict[str, object]],
) -> ExecutionResult:
    """Build TestCaseResult list and aggregate top-level ExecutionResult from per-case runs."""
    test_results: list[TestCaseResult] = []
    first_failure_meta: dict[str, object] | None = None
    total_runtime_ms = 0

    for idx, tc in enumerate(test_cases):
        run = raw_runs[idx]
        actual_stdout = str(run.get("stdout", ""))
        stderr = str(run.get("stderr", ""))
        exit_code = int(run.get("exit_code", 1))
        timed_out = bool(run.get("timed_out", False))
        runtime_ms = int(run.get("runtime_ms", 0))
        total_runtime_ms += runtime_ms

        tc_passed = (
            not timed_out
            and exit_code == 0
            and normalize_output(actual_stdout) == normalize_output(tc.expected_stdout)
        )

        result = TestCaseResult(
            index=idx,
            passed=tc_passed,
            is_hidden=tc.is_hidden,
            actual_stdout=actual_stdout,
            expected_stdout=tc.expected_stdout,
            stderr=stderr,
            runtime_ms=runtime_ms,
        )
        test_results.append(result)

        if not tc_passed and first_failure_meta is None:
            first_failure_meta = {
                "exit_code": exit_code,
                "stdout": actual_stdout,
                "stderr": stderr,
                "timed_out": timed_out,
            }

    all_passed = len(test_results) > 0 and all(r.passed for r in test_results)
    if all_passed:
        return ExecutionResult(
            phase="run",
            exit_code=0,
            stdout=test_results[0].actual_stdout if test_results else "",
            stderr="",
            timed_out=False,
            runtime_ms=total_runtime_ms,
            passed=True,
            test_results=test_results,
        )

    failure = first_failure_meta or {
        "exit_code": 1,
        "stdout": "",
        "stderr": "",
        "timed_out": False,
    }
    return ExecutionResult(
        phase="run",
        exit_code=int(failure["exit_code"]),
        stdout=str(failure["stdout"]),
        stderr=str(failure["stderr"]),
        timed_out=bool(failure["timed_out"]),
        runtime_ms=total_runtime_ms,
        passed=False,
        test_results=test_results,
    )


def _execute_mock(
    source_code: str,
    test_cases: list[TestCaseSpec],
    time_limit_ms: int,
) -> ExecutionResult:
    """Deterministic offline sandbox simulator for unit tests."""
    if "__MOCK_INFRA_ERROR__" in source_code:
        raise SandboxInfraError("Mock Docker daemon unavailable")

    if "__MOCK_COMPILE_ERROR__" in source_code:
        return ExecutionResult(
            phase="compile",
            exit_code=1,
            stdout="",
            stderr="main.c:3:5: error: expected ';' before 'return'",
            timed_out=False,
            runtime_ms=15,
            passed=False,
            test_results=[],
        )

    if "__MOCK_TIMEOUT__" in source_code:
        return ExecutionResult(
            phase="run",
            exit_code=124,
            stdout="",
            stderr="",
            timed_out=True,
            runtime_ms=time_limit_ms,
            passed=False,
            test_results=[],
        )

    if "__MOCK_SEGFAULT__" in source_code:
        return ExecutionResult(
            phase="run",
            exit_code=139,
            stdout="",
            stderr="Segmentation fault (core dumped)",
            timed_out=False,
            runtime_ms=12,
            passed=False,
            test_results=[],
        )

    is_pass = "__MOCK_PASS__" in source_code
    raw_runs = [
        {
            "exit_code": 0,
            "stdout": tc.expected_stdout if is_pass else "wrong_output\n",
            "stderr": "",
            "timed_out": False,
            "runtime_ms": 5,
        }
        for tc in test_cases
    ]
    return _aggregate_run_results(test_cases, raw_runs)


def _build_run_suite_script(
    language: Language,
    num_cases: int,
    time_limit_ms: int,
    max_output_chars: int,
) -> str:
    """Generate the in-container shell/python test runner script."""
    time_limit_sec = max(0.5, time_limit_ms / 1000.0)
    return f"""#!/bin/sh
cp /src/main.* /workspace/
cd /workspace || exit 1

python3 - <<'CODEMON_EOF'
import json
import subprocess
import time

LANGUAGE = {language!r}
NUM_CASES = {num_cases}
TIME_LIMIT_SEC = {time_limit_sec!r}
MAX_CHARS = {max_output_chars}

def read_capped(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(MAX_CHARS)
    except OSError:
        return ""

if LANGUAGE == "c":
    t0 = time.monotonic_ns()
    with open("compile_err.txt", "wb") as err_f:
        comp = subprocess.run(
            ["timeout", "10s", "gcc", "-O1", "-std=c17", "-Wall", "main.c", "-o", "main"],
            stdout=subprocess.DEVNULL,
            stderr=err_f,
        )
    compile_ms = int((time.monotonic_ns() - t0) / 1_000_000)
    if comp.returncode != 0:
        print(json.dumps({{
            "phase": "compile",
            "exit_code": comp.returncode,
            "stderr": read_capped("compile_err.txt"),
            "runtime_ms": compile_ms,
            "runs": [],
        }}))
        raise SystemExit(0)

runs = []
for idx in range(NUM_CASES):
    cmd = (
        ["timeout", f"{{TIME_LIMIT_SEC}}s", "./main"]
        if LANGUAGE == "c"
        else ["timeout", f"{{TIME_LIMIT_SEC}}s", "python3", "-I", "main.py"]
    )
    out_path = f"out_{{idx}}.txt"
    err_path = f"err_{{idx}}.txt"
    in_path = f"/src/input_{{idx}}.txt"
    t0 = time.monotonic_ns()
    with open(in_path, "rb") as in_f, open(out_path, "wb") as out_f, open(err_path, "wb") as err_f:
        proc = subprocess.run(cmd, stdin=in_f, stdout=out_f, stderr=err_f)
    elapsed_ms = int((time.monotonic_ns() - t0) / 1_000_000)

    stderr_text = read_capped(err_path)
    timed_out = proc.returncode == 124
    if proc.returncode == 137:
        stderr_text = (stderr_text + "\\nMemory Limit Exceeded (OOM)").strip()

    runs.append({{
        "exit_code": proc.returncode,
        "stdout": read_capped(out_path),
        "stderr": stderr_text,
        "timed_out": timed_out,
        "runtime_ms": elapsed_ms,
    }})

print(json.dumps({{
    "phase": "run",
    "runs": runs,
}}))
CODEMON_EOF
"""


def _execute_docker_sync(
    language: Language,
    source_code: str,
    test_cases: list[TestCaseSpec],
    time_limit_ms: int,
    memory_limit_mb: int,
) -> ExecutionResult:
    """Run user code in a hardened ephemeral Docker container (blocking, called via to_thread)."""
    container_name = f"codemon-sbx-{uuid4().hex[:12]}"
    mem_mb = max(memory_limit_mb, 256)
    max_stdout_bytes = settings.SANDBOX_MAX_OUTPUT_CHARS * 4
    wall_timeout = 15.0 + len(test_cases) * (time_limit_ms / 1000.0 + 1.0)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        source_filename = "main.c" if language == "c" else "main.py"
        (tmp_path / source_filename).write_text(
            source_code, encoding="utf-8", newline="\n"
        )
        for idx, tc in enumerate(test_cases):
            (tmp_path / f"input_{idx}.txt").write_text(
                tc.stdin, encoding="utf-8", newline="\n"
            )
        (tmp_path / "run_suite.sh").write_text(
            _build_run_suite_script(
                language=language,
                num_cases=len(test_cases),
                time_limit_ms=time_limit_ms,
                max_output_chars=settings.SANDBOX_MAX_OUTPUT_CHARS,
            ),
            encoding="utf-8",
            newline="\n",
        )

        host_dir = tmp_path.as_posix()
        cmd = [
            "docker",
            "run",
            "--rm",
            "--pull=never",
            "--name",
            container_name,
            "--network=none",
            "--cpus=1",
            f"--memory={mem_mb}m",
            f"--memory-swap={mem_mb}m",
            "--pids-limit=64",
            "--ulimit",
            "nproc=64:64",
            "--ulimit",
            "fsize=10485760:10485760",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user",
            "1000:1000",
            "--read-only",
            "--tmpfs",
            "/workspace:rw,exec,size=32m,uid=1000,gid=1000",
            "--tmpfs",
            "/tmp:rw,exec,size=16m,uid=1000,gid=1000",
            "-v",
            f"{host_dir}:/src:ro",
            settings.SANDBOX_DOCKER_IMAGE,
            "/bin/sh",
            "/src/run_suite.sh",
        ]

        proc: subprocess.Popen[bytes] | None = None
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            raise SandboxInfraError("Docker CLI is not installed or not on PATH") from exc

        try:
            assert proc.stdout is not None
            assert proc.stderr is not None

            stdout_chunks: list[bytes] = []
            bytes_read = 0
            while bytes_read < max_stdout_bytes:
                chunk = proc.stdout.read(min(4096, max_stdout_bytes - bytes_read))
                if not chunk:
                    break
                stdout_chunks.append(chunk)
                bytes_read += len(chunk)

            stderr_bytes = proc.stderr.read(settings.SANDBOX_MAX_OUTPUT_CHARS)

            try:
                returncode = proc.wait(timeout=wall_timeout)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                raise SandboxInfraError(
                    f"Sandbox container exceeded wall timeout ({wall_timeout:.1f}s)"
                ) from exc

            if returncode in (125, 126, 127):
                err_msg = stderr_bytes.decode("utf-8", errors="replace").strip()
                raise SandboxInfraError(
                    f"Docker sandbox failed (exit {returncode}): {err_msg}"
                )

            raw_stdout = b"".join(stdout_chunks).decode("utf-8", errors="replace").strip()
            if not raw_stdout:
                err_msg = stderr_bytes.decode("utf-8", errors="replace").strip()
                raise SandboxInfraError(
                    f"Sandbox produced no output (exit {returncode}): {err_msg}"
                )

            last_line = raw_stdout.splitlines()[-1]
            try:
                report = json.loads(last_line)
            except json.JSONDecodeError as exc:
                raise SandboxInfraError(
                    f"Invalid sandbox JSON output: {last_line[:200]}"
                ) from exc

            if report.get("phase") == "compile":
                return ExecutionResult(
                    phase="compile",
                    exit_code=int(report.get("exit_code", 1)),
                    stdout="",
                    stderr=str(report.get("stderr", "")),
                    timed_out=False,
                    runtime_ms=int(report.get("runtime_ms", 0)),
                    passed=False,
                    test_results=[],
                )

            runs = report.get("runs", [])
            if len(runs) != len(test_cases):
                raise SandboxInfraError(
                    f"Sandbox returned {len(runs)} runs for {len(test_cases)} test cases"
                )
            return _aggregate_run_results(test_cases, runs)
        finally:
            subprocess.run(
                ["docker", "rm", "-f", container_name],
                capture_output=True,
                check=False,
            )


async def execute_code(
    language: Language,
    source_code: str,
    test_cases: list[TestCaseSpec],
    time_limit_ms: int = 2000,
    memory_limit_mb: int = 128,
) -> ExecutionResult:
    """Execute code against test cases in an isolated Docker sandbox (or mock mode)."""
    async with _SANDBOX_SEMAPHORE:
        if settings.SANDBOX_MODE == "mock":
            return _execute_mock(
                source_code=source_code,
                test_cases=test_cases,
                time_limit_ms=time_limit_ms,
            )
        return await asyncio.to_thread(
            _execute_docker_sync,
            language,
            source_code,
            test_cases,
            time_limit_ms,
            memory_limit_mb,
        )
