"""Unified sandbox execution wrapper for Bug Hunt pool generation and verification.

Uses Codemon-experiments' backend sandbox_runner when its dependencies are importable,
and falls back to an identical Docker / local subprocess runner using `codemon-sandbox:latest`
so scripts work identically under both the backend venv and system python3.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"

MAX_OUTPUT_BYTES = 65536
_COMPILE_ERR_SENTINEL = "__CODEMON_COMPILE_ERR__"
_DOCKER_IMAGE = os.environ.get("SANDBOX_DOCKER_IMAGE", "codemon-sandbox:latest")
_ASAN_ENV = {
    "ASAN_OPTIONS": "detect_leaks=0:halt_on_error=1:allocator_may_return_null=1:symbolize=0",
    "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=0",
}
_SANITIZER_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "out_of_bounds",
        re.compile(
            r"AddressSanitizer:\s*(?:heap-buffer-overflow|stack-buffer-overflow|global-buffer-overflow)"
            r"|runtime error:\s*index\s+.+?\s+out of bounds",
            re.IGNORECASE,
        ),
    ),
    (
        "memory_corruption",
        re.compile(
            r"AddressSanitizer:\s*(?:heap-use-after-free|stack-use-after-return|stack-use-after-scope|double-free|stack-overflow)",
            re.IGNORECASE,
        ),
    ),
    (
        "null_deref",
        re.compile(
            r"AddressSanitizer:\s*(?:SEGV|DEADLYSIGNAL)"
            r"|runtime error:\s*(?:load of null pointer|store to null pointer)",
            re.IGNORECASE,
        ),
    ),
    (
        "integer_overflow",
        re.compile(r"runtime error:\s*(?:signed integer overflow|shift exponent)", re.IGNORECASE),
    ),
    (
        "zero_division",
        re.compile(r"runtime error:\s*division by zero", re.IGNORECASE),
    ),
]


@dataclass(frozen=True)
class SandboxTestCase:
    stdin: str
    expected_stdout: str
    is_hidden: bool = False


@dataclass
class SandboxCaseResult:
    index: int
    passed: bool
    is_hidden: bool
    actual_stdout: str
    expected_stdout: str
    stderr: str
    exit_code: int
    timed_out: bool
    sanitizer_triggered: bool
    sanitizer_summary: str | None
    runtime_ms: int


@dataclass
class SandboxRunResult:
    phase: str  # "compile" | "run"
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool
    passed: bool
    test_results: list[SandboxCaseResult] = field(default_factory=list)
    sanitizer_triggered: bool = False
    sanitizer_summary: str | None = None
    output_truncated: bool = False
    runtime_ms: int = 0


def normalize_output(text: str) -> str:
    """Normalize CRLF, strip trailing spaces per line, and strip outer blank lines."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip("\n")


def detect_sanitizer(stderr: str) -> tuple[str | None, str | None]:
    """Detect ASan/UBSan diagnostics in stderr."""
    if not stderr:
        return None, None
    for line in stderr.splitlines():
        s = line.strip()
        if not s:
            continue
        for tag, pat in _SANITIZER_PATTERNS:
            if pat.search(s):
                return tag, s[:220]
    if "AddressSanitizer:" in stderr:
        for line in stderr.splitlines():
            if "AddressSanitizer:" in line:
                return "memory_corruption", line.strip()[:220]
    return None, None


def _docker_available() -> bool:
    if os.environ.get("SANDBOX_MODE") == "local":
        return False
    if shutil.which("docker") is None:
        return False
    return True


def _run_subprocess_sync(
    cmd: list[str],
    *,
    stdin_bytes: bytes = b"",
    timeout_sec: float = 5.0,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    container_name: str | None = None,
) -> tuple[int, str, str, bool, bool, int]:
    t0 = time.monotonic_ns()
    try:
        proc = subprocess.run(
            cmd,
            input=stdin_bytes,
            capture_output=True,
            timeout=timeout_sec,
            cwd=str(cwd) if cwd else None,
            env=env,
        )
        elapsed_ms = int((time.monotonic_ns() - t0) / 1_000_000)
        out = proc.stdout[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace").replace("\r\n", "\n")
        err = proc.stderr[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace").replace("\r\n", "\n")
        truncated = len(proc.stdout) > MAX_OUTPUT_BYTES or len(proc.stderr) > MAX_OUTPUT_BYTES
        return proc.returncode, out, err, False, truncated, elapsed_ms
    except subprocess.TimeoutExpired as exc:
        if container_name:
            subprocess.run(
                ["docker", "kill", container_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3.0,
                check=False,
            )
        elapsed_ms = int((time.monotonic_ns() - t0) / 1_000_000)
        raw_out = exc.stdout or b""
        raw_err = exc.stderr or b""
        out = raw_out[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace").replace("\r\n", "\n")
        err = raw_err[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace").replace("\r\n", "\n")
        return 124, out, err, True, False, elapsed_ms


def _run_case_docker(
    *,
    language: str,
    host_dir: str,
    stdin_text: str,
    time_limit_ms: int,
    memory_limit_mb: int,
    sanitize: bool,
) -> tuple[int, str, str, bool, bool, int]:
    use_asan = sanitize and language in ("c", "cpp")
    mem_mb = max(256 if use_asan else 64, min(512, memory_limit_mb))
    container_name = f"codemon_bugclf_{uuid4().hex[:12]}"

    if language == "c":
        compile_cmd = (
            "gcc -O1 -g -std=c17 -fsanitize=address,undefined -fno-omit-frame-pointer "
            "/workspace/main.c -o /tmp/a.out"
            if sanitize
            else "gcc -O1 -std=c17 -Wall -Wextra /workspace/main.c -o /tmp/a.out"
        )
        shell_cmd = (
            f"{compile_cmd} 2>/tmp/c.err || "
            f"{{ echo '{_COMPILE_ERR_SENTINEL}' >&2; cat /tmp/c.err >&2; exit 200; }}; "
            f"exec /tmp/a.out"
        )
        entrypoint = ["/bin/sh", "-c", shell_cmd]
    elif language == "python":
        entrypoint = ["python3", "-I", "/workspace/main.py"]
    else:
        raise ValueError(f"Unsupported language: {language}")

    cmd = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--pull=never",
        "--name",
        container_name,
        "--network=none",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=64",
        "--cpus=0.5",
        f"--memory={mem_mb}m",
        f"--memory-swap={mem_mb}m",
        "--user",
        "1000:1000",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,exec,nosuid,size=32m",
    ]
    if use_asan:
        for k, v in _ASAN_ENV.items():
            cmd.extend(["-e", f"{k}={v}"])
    cmd.extend(["-v", f"{host_dir}:/workspace:ro", _DOCKER_IMAGE, *entrypoint])

    wall_timeout = max(0.5, time_limit_ms / 1000.0) + (8.0 if language == "c" else 4.0)
    return _run_subprocess_sync(
        cmd,
        stdin_bytes=stdin_text.encode("utf-8"),
        timeout_sec=wall_timeout,
        container_name=container_name,
    )


def run_in_sandbox_sync(
    language: str,
    source_code: str,
    test_cases: list[SandboxTestCase],
    *,
    time_limit_ms: int = 2000,
    memory_limit_mb: int = 128,
    sanitize: bool = True,
    stop_on_fail: bool = False,
) -> SandboxRunResult:
    """Execute source_code against test_cases in the Docker sandbox (or local fallback)."""
    if not test_cases:
        return SandboxRunResult(phase="run", exit_code=0, stdout="", stderr="", timed_out=False, passed=True)

    use_docker = _docker_available()
    src_name = "main.py" if language == "python" else "main.c"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        (tmp_path / src_name).write_text(source_code, encoding="utf-8", newline="\n")
        host_dir = tmp_path.as_posix()

        exe_path: Path | None = None
        run_env = os.environ.copy()
        if not use_docker and language == "c":
            compiler = shutil.which("gcc") or shutil.which("clang")
            if compiler is None:
                raise RuntimeError("No C compiler available")
            exe_path = tmp_path / "a.out"
            c_flags = ["-O1", "-g", "-std=c17"]
            if sanitize:
                c_flags.extend(["-fsanitize=address,undefined", "-fno-omit-frame-pointer"])
                run_env.update(_ASAN_ENV)
            c_rc, _, c_err, _, _, c_ms = _run_subprocess_sync(
                [compiler, *c_flags, src_name, "-o", "a.out"],
                timeout_sec=15.0,
                cwd=tmp_path,
            )
            if c_rc != 0:
                return SandboxRunResult(
                    phase="compile",
                    exit_code=c_rc,
                    stdout="",
                    stderr=c_err,
                    timed_out=False,
                    passed=False,
                    runtime_ms=c_ms,
                )

        case_results: list[SandboxCaseResult] = []
        any_san = False
        first_san_summary: str | None = None
        any_timeout = False
        any_trunc = False
        total_ms = 0
        first_fail_meta: tuple[int, str, str, bool] | None = None

        for idx, tc in enumerate(test_cases):
            if use_docker:
                rc, out, err, timed_out, truncated, ms = _run_case_docker(
                    language=language,
                    host_dir=host_dir,
                    stdin_text=tc.stdin,
                    time_limit_ms=time_limit_ms,
                    memory_limit_mb=memory_limit_mb,
                    sanitize=sanitize,
                )
                if language == "c" and err.startswith(_COMPILE_ERR_SENTINEL):
                    compile_err = err[len(_COMPILE_ERR_SENTINEL) :].lstrip("\r\n")
                    return SandboxRunResult(
                        phase="compile",
                        exit_code=1,
                        stdout="",
                        stderr=compile_err,
                        timed_out=False,
                        passed=False,
                        runtime_ms=ms,
                    )
            else:
                cmd = [sys.executable, "-I", "main.py"] if language == "python" else [str(exe_path)]
                rc, out, err, timed_out, truncated, ms = _run_subprocess_sync(
                    cmd,
                    stdin_bytes=tc.stdin.encode("utf-8"),
                    timeout_sec=max(0.5, time_limit_ms / 1000.0),
                    cwd=tmp_path,
                    env=run_env,
                )

            total_ms += ms
            san_tag, san_sum = detect_sanitizer(err)
            san_trig = san_tag is not None
            if san_trig:
                any_san = True
                if first_san_summary is None:
                    first_san_summary = san_sum
            if timed_out:
                any_timeout = True
            if truncated:
                any_trunc = True

            tc_passed = (
                not timed_out
                and not truncated
                and not san_trig
                and rc == 0
                and normalize_output(out) == normalize_output(tc.expected_stdout)
            )
            case_results.append(
                SandboxCaseResult(
                    index=idx,
                    passed=tc_passed,
                    is_hidden=tc.is_hidden,
                    actual_stdout=out,
                    expected_stdout=tc.expected_stdout,
                    stderr=err,
                    exit_code=rc,
                    timed_out=timed_out,
                    sanitizer_triggered=san_trig,
                    sanitizer_summary=san_sum,
                    runtime_ms=ms,
                )
            )
            if not tc_passed and first_fail_meta is None:
                first_fail_meta = (rc, out, err, timed_out)
                if stop_on_fail:
                    break

        all_passed = len(case_results) == len(test_cases) and all(r.passed for r in case_results)
        if all_passed:
            return SandboxRunResult(
                phase="run",
                exit_code=0,
                stdout=case_results[0].actual_stdout,
                stderr="",
                timed_out=False,
                passed=True,
                test_results=case_results,
                runtime_ms=total_ms,
            )

        rc, out, err, timed_out = first_fail_meta or (1, "", "", any_timeout)
        return SandboxRunResult(
            phase="run",
            exit_code=rc,
            stdout=out,
            stderr=err,
            timed_out=timed_out or any_timeout,
            passed=False,
            test_results=case_results,
            sanitizer_triggered=any_san,
            sanitizer_summary=first_san_summary,
            output_truncated=any_trunc,
            runtime_ms=total_ms,
        )


async def run_in_sandbox(
    language: str,
    source_code: str,
    test_cases: list[SandboxTestCase],
    *,
    time_limit_ms: int = 2000,
    memory_limit_mb: int = 128,
    sanitize: bool = True,
    stop_on_fail: bool = False,
) -> SandboxRunResult:
    """Async wrapper around run_in_sandbox_sync."""
    return await asyncio.to_thread(
        run_in_sandbox_sync,
        language,
        source_code,
        test_cases,
        time_limit_ms=time_limit_ms,
        memory_limit_mb=memory_limit_mb,
        sanitize=sanitize,
        stop_on_fail=stop_on_fail,
    )
