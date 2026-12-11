import asyncio
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable, Literal
from uuid import uuid4

from app.core.config import settings
from app.schemas.workspace import (
    TraceHeapBlock,
    TraceStackFrame,
    TraceStep,
    TraceStructField,
    TraceVariable,
    WorkspaceTraceResponse,
)
from app.services.domain_types import (
    ErrorTag,
    ExecutionResult,
    Language,
    SandboxInfraError,
    TestCaseResult,
    TestCaseSpec,
)
from app.services.error_classifier import classify_error, detect_sanitizer_fault

_SANDBOX_SEMAPHORE = asyncio.Semaphore(settings.SANDBOX_MAX_CONCURRENT)
_MAX_TRACE_STEP_STDOUT = 2048
MAX_OUTPUT_BYTES = 65536
_COMPILE_ERR_SENTINEL = "__CODEMON_COMPILE_ERR__"
_ASAN_ENV = {
    "ASAN_OPTIONS": "detect_leaks=0:halt_on_error=1:allocator_may_return_null=1:symbolize=0",
    "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=0",
}
_HOST_TMP_PATH_RE = re.compile(
    r"(?:[A-Za-z]:)?(?:[/\\][^/\\\s:\"]+)+[/\\](main\.(?:c|cpp|py)|Main\.java|a\.out|main\.exe)"
)
_JAVA_PUBLIC_CLASS_RE = re.compile(r"\bpublic\s+class\s+([A-Za-z_$][A-Za-z0-9_$]*)")


def _normalize_java_source(source_code: str) -> str:
    """Normalize top-level `public class <Name>` to `public class Main` so javac matches Main.java."""
    return _JAVA_PUBLIC_CLASS_RE.sub("public class Main", source_code, count=1)


def normalize_output(text: str) -> str:
    """Normalize CRLF, strip trailing spaces per line, and strip outer blank lines."""
    normalized_lines = [
        line.rstrip() for line in text.replace("\r\n", "\n").split("\n")
    ]
    return "\n".join(normalized_lines).strip("\n")


def _scrub_host_paths(text: str) -> str:
    """Scrub host temporary directory paths from sandbox stderr/output."""
    if not text:
        return ""
    return _HOST_TMP_PATH_RE.sub(r"\1", text)


def _aggregate_run_results(
    test_cases: list[TestCaseSpec],
    raw_runs: list[dict[str, object]],
) -> ExecutionResult:
    """Build TestCaseResult list and aggregate top-level ExecutionResult from per-case runs."""
    test_results: list[TestCaseResult] = []
    first_failure_meta: dict[str, object] | None = None
    total_runtime_ms = 0
    any_truncated = False
    sanitizer_triggered = False
    sanitizer_summary: str | None = None

    for idx, tc in enumerate(test_cases):
        run = raw_runs[idx]
        actual_stdout = str(run.get("stdout", ""))
        stderr = str(run.get("stderr", ""))
        exit_code = int(run.get("exit_code", 1))
        timed_out = bool(run.get("timed_out", False))
        output_truncated = bool(run.get("output_truncated", False))
        runtime_ms = int(run.get("runtime_ms", 0))
        total_runtime_ms += runtime_ms
        if output_truncated:
            any_truncated = True

        san_tag, san_summary = detect_sanitizer_fault(stderr)
        if san_tag is not None:
            sanitizer_triggered = True
            if sanitizer_summary is None:
                sanitizer_summary = san_summary

        tc_passed = (
            not timed_out
            and not output_truncated
            and san_tag is None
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
            sanitizer_triggered=False,
            sanitizer_summary=None,
            output_truncated=any_truncated,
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
        sanitizer_triggered=sanitizer_triggered,
        sanitizer_summary=sanitizer_summary,
        output_truncated=any_truncated,
    )


def _build_free_run_result(run: dict[str, object]) -> ExecutionResult:
    """Build an ExecutionResult for ungraded playground execution with zero test cases."""
    stdout = str(run.get("stdout", ""))
    stderr = str(run.get("stderr", ""))
    exit_code = int(run.get("exit_code", 1))
    timed_out = bool(run.get("timed_out", False))
    output_truncated = bool(run.get("output_truncated", False))
    runtime_ms = int(run.get("runtime_ms", 0))
    san_tag, san_summary = detect_sanitizer_fault(stderr)
    passed = not timed_out and san_tag is None and exit_code == 0
    return ExecutionResult(
        phase="run",
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        timed_out=timed_out,
        runtime_ms=runtime_ms,
        passed=passed,
        test_results=[],
        sanitizer_triggered=san_tag is not None,
        sanitizer_summary=san_summary,
        output_truncated=output_truncated,
        execution_mode="free_run",
    )


def _execute_mock(
    source_code: str,
    test_cases: list[TestCaseSpec],
    time_limit_ms: int,
    *,
    free_run: bool = False,
) -> ExecutionResult:
    """Deterministic offline sandbox simulator for unit tests."""
    mode: Literal["free_run", "evaluate"] = "free_run" if free_run else "evaluate"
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
            execution_mode=mode,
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
            execution_mode=mode,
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
            execution_mode=mode,
        )

    if free_run:
        if "__MOCK_RUNTIME_ERROR__" in source_code:
            return ExecutionResult(
                phase="run",
                exit_code=1,
                stdout="",
                stderr="Mock runtime error",
                timed_out=False,
                runtime_ms=8,
                passed=False,
                test_results=[],
                execution_mode="free_run",
            )
        return ExecutionResult(
            phase="run",
            exit_code=0,
            stdout="Hi\n" if "__MOCK_PRINT_HI__" in source_code else "",
            stderr="",
            timed_out=False,
            runtime_ms=5,
            passed=True,
            test_results=[],
            execution_mode="free_run",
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


def _effective_memory_mb(
    memory_limit_mb: int, sanitize: bool, language: Language = "c"
) -> int:
    """Clamp question memory limit to [64, 512] MB, with floors for JVM (384 MB) and ASan (256 MB)."""
    clamped = max(64, min(512, int(memory_limit_mb)))
    if language == "java":
        return max(clamped, 384)
    return max(clamped, 256) if sanitize else clamped


def _build_docker_run_cmd(
    *,
    container_name: str,
    host_workspace_dir: str,
    memory_limit_mb: int,
    sanitize: bool,
    language: Language,
    entrypoint_cmd: list[str],
    mount_target: str = "/workspace",
    extra_tmpfs: list[str] | None = None,
) -> list[str]:
    """Construct hardened docker run command with honest cgroup memory limits and read-only mount."""
    use_asan = sanitize and language in ("c", "cpp")
    mem_mb = _effective_memory_mb(
        memory_limit_mb, sanitize=use_asan, language=language
    )
    tmpfs_size = "64m" if language == "java" else "32m"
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
        f"/tmp:rw,exec,nosuid,size={tmpfs_size}",
    ]
    for tmpfs_spec in extra_tmpfs or []:
        cmd.extend(["--tmpfs", tmpfs_spec])
    if use_asan:
        for key, val in _ASAN_ENV.items():
            cmd.extend(["-e", f"{key}={val}"])
    cmd.extend(
        [
            "-v",
            f"{host_workspace_dir}:{mount_target}:ro",
            settings.SANDBOX_DOCKER_IMAGE,
            *entrypoint_cmd,
        ]
    )
    return cmd


async def _kill_process_tree(
    proc: asyncio.subprocess.Process,
    container_name: str | None = None,
) -> None:
    """Terminate an active container (docker kill) or local process tree cleanly."""
    if container_name:
        try:
            killer = await asyncio.create_subprocess_exec(
                "docker",
                "kill",
                container_name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(killer.wait(), timeout=3.0)
        except Exception:
            pass

    if proc.returncode is None:
        if os.name == "nt":
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(proc.wait(), timeout=0.5)
            except Exception:
                try:
                    tk = await asyncio.create_subprocess_exec(
                        "taskkill",
                        "/F",
                        "/T",
                        "/PID",
                        str(proc.pid),
                        stdout=asyncio.subprocess.DEVNULL,
                        stderr=asyncio.subprocess.DEVNULL,
                    )
                    await asyncio.wait_for(tk.wait(), timeout=2.0)
                except Exception:
                    pass
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
        if proc.returncode is None:
            try:
                await asyncio.wait_for(proc.wait(), timeout=1.0)
            except Exception:
                pass


async def _run_bounded_subprocess(
    cmd: list[str],
    *,
    stdin_bytes: bytes = b"",
    wall_timeout_sec: float = 5.0,
    max_output_bytes: int = MAX_OUTPUT_BYTES,
    cwd: Path | str | None = None,
    env: dict[str, str] | None = None,
    container_name: str | None = None,
) -> tuple[int, str, str, bool, bool, int]:
    """Run an async subprocess with bounded stdout/stderr readers and strict wall-time enforcement."""
    popen_kwargs: dict[str, object] = {
        "stdin": asyncio.subprocess.PIPE,
        "stdout": asyncio.subprocess.PIPE,
        "stderr": asyncio.subprocess.PIPE,
    }
    if cwd is not None:
        popen_kwargs["cwd"] = str(cwd)
    if env is not None:
        popen_kwargs["env"] = env
    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True

    t0 = time.monotonic_ns()
    try:
        proc = await asyncio.create_subprocess_exec(*cmd, **popen_kwargs)
    except FileNotFoundError as exc:
        raise SandboxInfraError(f"Executable not found: {cmd[0]}") from exc

    stdout_buf = bytearray()
    stderr_buf = bytearray()
    truncated = False
    timed_out = False

    async def _feed_stdin() -> None:
        if proc.stdin is None:
            return
        try:
            if stdin_bytes:
                proc.stdin.write(stdin_bytes)
                await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass

    async def _drain_bounded(
        stream: asyncio.StreamReader | None, target: bytearray
    ) -> None:
        nonlocal truncated
        if stream is None:
            return
        while True:
            chunk = await stream.read(4096)
            if not chunk:
                break
            remaining = max_output_bytes - len(target)
            if remaining > 0:
                target.extend(chunk[:remaining])
            if len(chunk) > remaining:
                truncated = True
                await _kill_process_tree(proc, container_name=container_name)
                break

    stdin_task = asyncio.create_task(_feed_stdin())
    out_task = asyncio.create_task(_drain_bounded(proc.stdout, stdout_buf))
    err_task = asyncio.create_task(_drain_bounded(proc.stderr, stderr_buf))

    try:
        await asyncio.wait_for(
            asyncio.gather(stdin_task, out_task, err_task, proc.wait()),
            timeout=wall_timeout_sec,
        )
    except asyncio.TimeoutError:
        timed_out = True
        await _kill_process_tree(proc, container_name=container_name)
        for task in (stdin_task, out_task, err_task):
            if not task.done():
                task.cancel()
        await asyncio.gather(stdin_task, out_task, err_task, return_exceptions=True)

    elapsed_ms = int((time.monotonic_ns() - t0) / 1_000_000)
    exit_code = 124 if timed_out else (proc.returncode if proc.returncode is not None else 1)
    stdout_text = stdout_buf.decode("utf-8", errors="replace").replace("\r\n", "\n")
    stderr_text = _scrub_host_paths(
        stderr_buf.decode("utf-8", errors="replace").replace("\r\n", "\n")
    )
    return exit_code, stdout_text, stderr_text, timed_out, truncated, elapsed_ms


def _run_docker_json(
    files: dict[str, str],
    entry_script_name: str,
    wall_timeout: float,
    memory_limit_mb: int,
    max_stdout_bytes: int,
    language: Language = "c",
) -> dict[str, object]:
    """Mount read-only files into a hardened Docker sandbox and parse final JSON report (used by trace)."""
    container_name = f"codemon_sbx_{uuid4().hex[:12]}"
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        for name, content in files.items():
            (tmp_path / name).write_text(content, encoding="utf-8", newline="\n")

        cmd = _build_docker_run_cmd(
            container_name=container_name,
            host_workspace_dir=tmp_path.as_posix(),
            memory_limit_mb=memory_limit_mb,
            sanitize=False,
            language=language,
            entrypoint_cmd=["/bin/sh", f"/src/{entry_script_name}"],
            mount_target="/src",
            extra_tmpfs=["/workspace:rw,exec,size=32m,uid=1000,gid=1000"],
        )

        async def _run() -> tuple[int, str, str, bool, bool, int]:
            return await _run_bounded_subprocess(
                cmd,
                wall_timeout_sec=wall_timeout,
                max_output_bytes=max_stdout_bytes,
                container_name=container_name,
            )

        returncode, raw_stdout, stderr_text, timed_out, _, _ = asyncio.run(_run())
        if timed_out:
            raise SandboxInfraError(
                f"Sandbox container exceeded wall timeout ({wall_timeout:.1f}s)"
            )
        if returncode in (125, 126, 127):
            raise SandboxInfraError(
                f"Docker sandbox failed (exit {returncode}): {stderr_text.strip()}"
            )
        raw_stdout = raw_stdout.strip()
        if not raw_stdout:
            raise SandboxInfraError(
                f"Sandbox produced no output (exit {returncode}): {stderr_text.strip()}"
            )
        last_line = raw_stdout.splitlines()[-1]
        try:
            report = json.loads(last_line)
        except json.JSONDecodeError as exc:
            raise SandboxInfraError(
                f"Invalid sandbox JSON output: {last_line[:200]}"
            ) from exc
        if not isinstance(report, dict):
            raise SandboxInfraError("Sandbox JSON output must be an object")
        return report


async def _execute_docker_async(
    language: Language,
    source_code: str,
    test_cases: list[TestCaseSpec],
    time_limit_ms: int,
    memory_limit_mb: int,
    sanitize: bool = True,
    *,
    free_run: bool = False,
    custom_stdin: str = "",
) -> ExecutionResult:
    """Execute user code in hardened ephemeral Docker containers with zero test files on disk."""
    mode: Literal["free_run", "evaluate"] = "free_run" if free_run else "evaluate"
    run_specs = (
        [TestCaseSpec(stdin=custom_stdin, expected_stdout="", is_hidden=False)]
        if free_run
        else test_cases
    )
    filename_map: dict[Language, str] = {
        "c": "main.c",
        "cpp": "main.cpp",
        "java": "Main.java",
        "python": "main.py",
    }
    source_filename = filename_map[language]
    effective_source = (
        _normalize_java_source(source_code) if language == "java" else source_code
    )
    time_limit_sec = max(0.5, time_limit_ms / 1000.0)

    compiled_shell: str | None = None
    if language == "c":
        compile_cmd = (
            "gcc -O1 -g -std=c17 -fsanitize=address,undefined -fno-omit-frame-pointer "
            "/workspace/main.c -o /tmp/a.out"
            if sanitize
            else "gcc -O1 -std=c17 -Wall -Wextra /workspace/main.c -o /tmp/a.out"
        )
        compiled_shell = (
            f"{compile_cmd} 2>/tmp/c.err || "
            f"{{ echo '{_COMPILE_ERR_SENTINEL}' >&2; cat /tmp/c.err >&2; exit 200; }}; "
            f"exec /tmp/a.out"
        )
    elif language == "cpp":
        compile_cmd = (
            "g++ -O1 -g -std=c++20 -fsanitize=address,undefined -fno-omit-frame-pointer "
            "/workspace/main.cpp -o /tmp/a.out"
            if sanitize
            else "g++ -O1 -g -std=c++20 /workspace/main.cpp -o /tmp/a.out"
        )
        compiled_shell = (
            f"{compile_cmd} 2>/tmp/c.err || "
            f"{{ echo '{_COMPILE_ERR_SENTINEL}' >&2; cat /tmp/c.err >&2; exit 200; }}; "
            f"exec /tmp/a.out"
        )
    elif language == "java":
        compiled_shell = (
            "javac -d /tmp /workspace/Main.java 2>/tmp/c.err || "
            f"{{ echo '{_COMPILE_ERR_SENTINEL}' >&2; cat /tmp/c.err >&2; exit 200; }}; "
            "exec java -XX:+UseSerialGC -XX:MaxMetaspaceSize=64m -Xmx192m -cp /tmp Main"
        )

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        # Mount ONLY the user source file; never write test inputs to disk.
        (tmp_path / source_filename).write_text(
            effective_source, encoding="utf-8", newline="\n"
        )
        host_dir = tmp_path.as_posix()

        raw_runs: list[dict[str, object]] = []
        for tc in run_specs:
            container_name = f"codemon_sbx_{uuid4().hex[:12]}"
            entrypoint = (
                ["/bin/sh", "-c", compiled_shell]
                if compiled_shell is not None
                else ["python3", "-I", "/workspace/main.py"]
            )
            cmd = _build_docker_run_cmd(
                container_name=container_name,
                host_workspace_dir=host_dir,
                memory_limit_mb=memory_limit_mb,
                sanitize=sanitize,
                language=language,
                entrypoint_cmd=entrypoint,
            )
            wall_timeout = time_limit_sec + (
                10.0 if language in ("c", "cpp", "java") else 5.0
            )
            exit_code, stdout_text, stderr_text, timed_out, truncated, elapsed_ms = (
                await _run_bounded_subprocess(
                    cmd,
                    stdin_bytes=tc.stdin.encode("utf-8"),
                    wall_timeout_sec=wall_timeout,
                    max_output_bytes=MAX_OUTPUT_BYTES,
                    container_name=container_name,
                )
            )

            if exit_code in (125, 126, 127) and not timed_out and not truncated:
                raise SandboxInfraError(
                    f"Docker sandbox failed (exit {exit_code}): {stderr_text.strip()}"
                )

            if (
                language in ("c", "cpp", "java")
                and stderr_text.startswith(_COMPILE_ERR_SENTINEL)
            ):
                compile_err = stderr_text[len(_COMPILE_ERR_SENTINEL) :].lstrip("\r\n")
                if language in ("cpp", "java") and (
                    "g++: not found" in compile_err
                    or "javac: not found" in compile_err
                    or "java: not found" in compile_err
                ):
                    return await _execute_local_async(
                        language=language,
                        source_code=source_code,
                        test_cases=test_cases,
                        time_limit_ms=time_limit_ms,
                        sanitize=sanitize,
                        free_run=free_run,
                        custom_stdin=custom_stdin,
                    )
                return ExecutionResult(
                    phase="compile",
                    exit_code=1,
                    stdout="",
                    stderr=compile_err,
                    timed_out=False,
                    runtime_ms=elapsed_ms,
                    passed=False,
                    test_results=[],
                    output_truncated=truncated,
                    execution_mode=mode,
                )

            if exit_code == 137 and not timed_out and not truncated:
                stderr_text = (stderr_text + "\nMemory Limit Exceeded (OOM)").strip()

            raw_runs.append(
                {
                    "exit_code": exit_code,
                    "stdout": stdout_text,
                    "stderr": stderr_text,
                    "timed_out": timed_out,
                    "output_truncated": truncated,
                    "runtime_ms": elapsed_ms,
                }
            )

        return (
            _build_free_run_result(raw_runs[0])
            if free_run and raw_runs
            else _aggregate_run_results(test_cases, raw_runs)
        )


async def _execute_local_async(
    language: Language,
    source_code: str,
    test_cases: list[TestCaseSpec],
    time_limit_ms: int = 2000,
    sanitize: bool = True,
    *,
    free_run: bool = False,
    custom_stdin: str = "",
) -> ExecutionResult:
    """Run code locally via bounded async subprocesses (stdin-only, zero test files on disk)."""
    mode: Literal["free_run", "evaluate"] = "free_run" if free_run else "evaluate"
    run_specs = (
        [TestCaseSpec(stdin=custom_stdin, expected_stdout="", is_hidden=False)]
        if free_run
        else test_cases
    )
    time_limit_sec = max(0.5, time_limit_ms / 1000.0)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        tmp_path = Path(tmpdir)
        exe_path: Path | None = None
        java_bin: str | None = None
        run_env = os.environ.copy()

        if language in ("c", "cpp"):
            compiler_name = "gcc" if language == "c" else "g++"
            std_flag = "-std=c17" if language == "c" else "-std=c++20"
            src_name = "main.c" if language == "c" else "main.cpp"
            compiler_bin = shutil.which(compiler_name)
            if compiler_bin is None:
                raise SandboxInfraError(f"{compiler_name} is not available on PATH")
            (tmp_path / src_name).write_text(
                source_code, encoding="utf-8", newline="\n"
            )
            exe_name = "a.exe" if os.name == "nt" else "a.out"
            exe_path = tmp_path / exe_name

            compiled = False
            if sanitize:
                c_code, _, c_err, _, _, c_ms = await _run_bounded_subprocess(
                    [
                        compiler_bin,
                        "-O1",
                        "-g",
                        std_flag,
                        "-fsanitize=address,undefined",
                        "-fno-omit-frame-pointer",
                        src_name,
                        "-o",
                        exe_name,
                    ],
                    wall_timeout_sec=18.0,
                    cwd=tmp_path,
                )
                if c_code == 0:
                    compiled = True
                    run_env.update(_ASAN_ENV)
                elif not any(
                    tok in c_err.lower()
                    for tok in ("libasan", "cannot find -lasan", "unrecognized", "sanitize")
                ):
                    return ExecutionResult(
                        phase="compile",
                        exit_code=c_code,
                        stdout="",
                        stderr=c_err,
                        timed_out=False,
                        runtime_ms=c_ms,
                        passed=False,
                        test_results=[],
                        execution_mode=mode,
                    )

            if not compiled:
                c_code, _, c_err, _, _, c_ms = await _run_bounded_subprocess(
                    [
                        compiler_bin,
                        "-O1",
                        std_flag,
                        "-Wall",
                        "-Wextra",
                        src_name,
                        "-o",
                        exe_name,
                    ],
                    wall_timeout_sec=18.0,
                    cwd=tmp_path,
                )
                if c_code != 0:
                    return ExecutionResult(
                        phase="compile",
                        exit_code=c_code,
                        stdout="",
                        stderr=c_err,
                        timed_out=False,
                        runtime_ms=c_ms,
                        passed=False,
                        test_results=[],
                        execution_mode=mode,
                    )
        elif language == "java":
            javac_bin = shutil.which("javac")
            java_bin = shutil.which("java")
            if javac_bin is None or java_bin is None:
                raise SandboxInfraError("javac/java is not available on PATH")
            (tmp_path / "Main.java").write_text(
                _normalize_java_source(source_code), encoding="utf-8", newline="\n"
            )
            c_code, _, c_err, _, _, c_ms = await _run_bounded_subprocess(
                [javac_bin, "-d", str(tmp_path), "Main.java"],
                wall_timeout_sec=15.0,
                cwd=tmp_path,
            )
            if c_code != 0:
                return ExecutionResult(
                    phase="compile",
                    exit_code=c_code,
                    stdout="",
                    stderr=c_err,
                    timed_out=False,
                    runtime_ms=c_ms,
                    passed=False,
                    test_results=[],
                    execution_mode=mode,
                )
        else:
            (tmp_path / "main.py").write_text(source_code, encoding="utf-8", newline="\n")

        raw_runs: list[dict[str, object]] = []
        for tc in run_specs:
            if language in ("c", "cpp") and exe_path is not None:
                cmd = [str(exe_path)]
            elif language == "java" and java_bin is not None:
                cmd = [
                    java_bin,
                    "-XX:+UseSerialGC",
                    "-XX:MaxMetaspaceSize=64m",
                    "-Xmx192m",
                    "-cp",
                    str(tmp_path),
                    "Main",
                ]
            else:
                cmd = [sys.executable, "-I", "main.py"]
            exit_code, stdout_text, stderr_text, timed_out, truncated, elapsed_ms = (
                await _run_bounded_subprocess(
                    cmd,
                    stdin_bytes=tc.stdin.encode("utf-8"),
                    wall_timeout_sec=time_limit_sec + (3.0 if language == "java" else 0.0),
                    max_output_bytes=MAX_OUTPUT_BYTES,
                    cwd=tmp_path,
                    env=run_env,
                )
            )
            raw_runs.append(
                {
                    "exit_code": exit_code,
                    "stdout": stdout_text,
                    "stderr": stderr_text,
                    "timed_out": timed_out,
                    "output_truncated": truncated,
                    "runtime_ms": elapsed_ms,
                }
            )
        return (
            _build_free_run_result(raw_runs[0])
            if free_run and raw_runs
            else _aggregate_run_results(test_cases, raw_runs)
        )


async def execute_code(
    language: Language,
    source_code: str,
    test_cases: list[TestCaseSpec],
    time_limit_ms: int = 2000,
    memory_limit_mb: int = 128,
    sanitize: bool = True,
    free_run: bool = False,
    custom_stdin: str = "",
) -> ExecutionResult:
    """Execute code against test cases (or as ungraded free_run) in sandbox."""
    async with _SANDBOX_SEMAPHORE:
        if settings.SANDBOX_MODE == "mock":
            return _execute_mock(
                source_code=source_code,
                test_cases=test_cases,
                time_limit_ms=time_limit_ms,
                free_run=free_run,
            )
        return await _execute_docker_async(
            language=language,
            source_code=source_code,
            test_cases=test_cases,
            time_limit_ms=time_limit_ms,
            memory_limit_mb=memory_limit_mb,
            sanitize=sanitize,
            free_run=free_run,
            custom_stdin=custom_stdin,
        )


@dataclass(frozen=True)
class BatchedCandidateInput:
    candidate_id: str
    source_code: str


@dataclass(frozen=True)
class BatchedCaseOutcome:
    passed: bool
    kind: Literal["pass", "wrong_output", "crash", "timeout"]
    error_tag: ErrorTag | None
    stdout: str
    stderr: str


@dataclass(frozen=True)
class BatchedCandidateOutcome:
    candidate_id: str
    compiled: bool
    compile_stderr: str = ""
    visible_passed: bool = False
    visible_outcomes: list[BatchedCaseOutcome] = field(default_factory=list)
    hidden_outcomes: list[BatchedCaseOutcome] = field(default_factory=list)


_BATCH_EVAL_DRIVER = """
import json, os, subprocess, sys

def norm(text):
    return "\\n".join(line.rstrip() for line in text.replace("\\r\\n", "\\n").split("\\n")).strip("\\n")

payload = json.loads(sys.stdin.read())
lang = payload["language"]
candidates = payload["candidates"]
visible_tests = payload["visible_tests"]
hidden_tests = payload["hidden_tests"]
stop_on_visible_fail = bool(payload.get("stop_on_visible_fail", True))
run_hidden_on_visible_fail = bool(payload.get("run_hidden_on_visible_fail", False))
per_case_timeout = float(payload.get("per_case_timeout_s", 1.5))

def run_cases(cmd, cases, stop_early):
    out = []
    all_ok = True
    for tc in cases:
        try:
            p = subprocess.run(
                cmd,
                input=tc["stdin"],
                capture_output=True,
                text=True,
                timeout=per_case_timeout,
            )
            stdout = (p.stdout or "")[:65536]
            stderr = (p.stderr or "")[:16384]
            rc = int(p.returncode)
            timed_out = False
        except subprocess.TimeoutExpired as exc:
            out_b = exc.stdout or b""
            err_b = exc.stderr or b""
            stdout = (out_b.decode("utf-8", errors="replace") if isinstance(out_b, bytes) else str(out_b))[:65536]
            stderr = (err_b.decode("utf-8", errors="replace") if isinstance(err_b, bytes) else str(err_b))[:16384]
            rc = 124
            timed_out = True
        passed = (not timed_out) and (rc == 0) and (norm(stdout) == norm(tc["expected_stdout"]))
        out.append({
            "rc": rc,
            "stdout": stdout,
            "stderr": stderr,
            "timed_out": timed_out,
            "passed": passed,
        })
        if not passed:
            all_ok = False
            if stop_early:
                break
    return all_ok, out

report = []
for idx, cand in enumerate(candidates):
    cid = cand["id"]
    code = cand["code"]
    src_path = f"/tmp/cand_{idx}.c" if lang == "c" else f"/tmp/cand_{idx}.py"
    bin_path = f"/tmp/cand_{idx}.out"
    with open(src_path, "w", encoding="utf-8", newline="\\n") as f:
        f.write(code)
    if lang == "c":
        comp = subprocess.run(
            [
                "gcc", "-O1", "-g", "-std=c17",
                "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                src_path, "-o", bin_path,
            ],
            capture_output=True,
            text=True,
            timeout=10.0,
        )
        if comp.returncode != 0:
            report.append({
                "id": cid,
                "compiled": False,
                "compile_stderr": (comp.stderr or "")[:4000],
                "visible_passed": False,
                "visible_results": [],
                "hidden_results": [],
            })
            for p in (src_path, bin_path):
                if os.path.exists(p):
                    os.remove(p)
            continue
        cmd = [bin_path]
    else:
        try:
            compile(code, src_path, "exec")
        except SyntaxError as exc:
            report.append({
                "id": cid,
                "compiled": False,
                "compile_stderr": f"SyntaxError: {exc}",
                "visible_passed": False,
                "visible_results": [],
                "hidden_results": [],
            })
            if os.path.exists(src_path):
                os.remove(src_path)
            continue
        cmd = ["python3", "-I", src_path]

    vis_ok, vis_res = run_cases(cmd, visible_tests, stop_on_visible_fail)
    hid_res = []
    if vis_ok or run_hidden_on_visible_fail:
        _, hid_res = run_cases(cmd, hidden_tests, False)

    report.append({
        "id": cid,
        "compiled": True,
        "compile_stderr": "",
        "visible_passed": vis_ok,
        "visible_results": vis_res,
        "hidden_results": hid_res,
    })
    for p in (src_path, bin_path):
        if os.path.exists(p):
            os.remove(p)

print(json.dumps({"candidates": report}))
""".strip()


def _classify_batched_case(
    raw: dict[str, Any],
    expected_stdout: str,
    *,
    language: Language,
    outputs_match_fn: Callable[[str, str], bool] | None = None,
) -> BatchedCaseOutcome:
    timed_out = bool(raw.get("timed_out", False))
    stdout = str(raw.get("stdout", ""))
    stderr = str(raw.get("stderr", ""))
    rc = int(raw.get("rc", 0))

    if timed_out:
        return BatchedCaseOutcome(
            passed=False,
            kind="timeout",
            error_tag="infinite_loop",
            stdout=stdout,
            stderr=stderr,
        )

    san_tag, _ = detect_sanitizer_fault(stderr)
    if san_tag is not None or rc != 0:
        err_tag = classify_error(
            language=language,
            phase="run",
            exit_code=rc,
            stderr=stderr,
            passed=False,
            timed_out=False,
        )
        return BatchedCaseOutcome(
            passed=False,
            kind="crash",
            error_tag=err_tag,
            stdout=stdout,
            stderr=stderr,
        )

    matched = (
        outputs_match_fn(stdout, expected_stdout)
        if outputs_match_fn is not None
        else normalize_output(stdout) == normalize_output(expected_stdout)
    )
    if not matched:
        return BatchedCaseOutcome(
            passed=False,
            kind="wrong_output",
            error_tag="logic_mismatch",
            stdout=stdout,
            stderr=stderr,
        )

    return BatchedCaseOutcome(
        passed=True,
        kind="pass",
        error_tag=None,
        stdout=stdout,
        stderr=stderr,
    )


async def evaluate_candidates_batched(
    language: Language,
    candidates: list[BatchedCandidateInput],
    visible_tests: list[TestCaseSpec],
    hidden_tests: list[TestCaseSpec],
    *,
    stop_on_visible_fail: bool = True,
    run_hidden_on_visible_fail: bool = False,
    per_case_timeout_s: float = 1.5,
    wall_timeout_s: float = 16.0,
    outputs_match_fn: Callable[[str, str], bool] | None = None,
) -> list[BatchedCandidateOutcome]:
    """Compile and evaluate multiple candidates across visible + hidden tests in ONE isolated sandbox."""
    if not candidates:
        return []

    if settings.SANDBOX_MODE == "mock":
        outcomes: list[BatchedCandidateOutcome] = []
        for cand in candidates:
            vis_res = _execute_mock(
                cand.source_code,
                visible_tests,
                time_limit_ms=int(per_case_timeout_s * 1000),
            )
            if vis_res.phase == "compile":
                outcomes.append(
                    BatchedCandidateOutcome(
                        candidate_id=cand.candidate_id,
                        compiled=False,
                        compile_stderr=vis_res.stderr,
                    )
                )
                continue
            vis_outcomes = [
                BatchedCaseOutcome(
                    passed=r.passed,
                    kind=(
                        "pass"
                        if r.passed
                        else ("timeout" if vis_res.timed_out else "wrong_output")
                    ),
                    error_tag=None if r.passed else "logic_mismatch",
                    stdout=r.actual_stdout,
                    stderr=r.stderr,
                )
                for r in vis_res.test_results
            ]
            vis_ok = vis_res.passed
            hid_outcomes: list[BatchedCaseOutcome] = []
            if vis_ok or run_hidden_on_visible_fail:
                hid_res = _execute_mock(
                    cand.source_code,
                    hidden_tests,
                    time_limit_ms=int(per_case_timeout_s * 1000),
                )
                hid_outcomes = [
                    BatchedCaseOutcome(
                        passed=r.passed,
                        kind=(
                            "pass"
                            if r.passed
                            else ("timeout" if hid_res.timed_out else "wrong_output")
                        ),
                        error_tag=None if r.passed else "logic_mismatch",
                        stdout=r.actual_stdout,
                        stderr=r.stderr,
                    )
                    for r in hid_res.test_results
                ]
            outcomes.append(
                BatchedCandidateOutcome(
                    candidate_id=cand.candidate_id,
                    compiled=True,
                    visible_passed=vis_ok,
                    visible_outcomes=vis_outcomes,
                    hidden_outcomes=hid_outcomes,
                )
            )
        return outcomes

    payload = json.dumps(
        {
            "language": language,
            "candidates": [
                {"id": c.candidate_id, "code": c.source_code} for c in candidates
            ],
            "visible_tests": [
                {"stdin": tc.stdin, "expected_stdout": tc.expected_stdout}
                for tc in visible_tests
            ],
            "hidden_tests": [
                {"stdin": tc.stdin, "expected_stdout": tc.expected_stdout}
                for tc in hidden_tests
            ],
            "stop_on_visible_fail": stop_on_visible_fail,
            "run_hidden_on_visible_fail": run_hidden_on_visible_fail,
            "per_case_timeout_s": per_case_timeout_s,
        }
    ).encode("utf-8")

    async with _SANDBOX_SEMAPHORE:
        with tempfile.TemporaryDirectory() as tmpdir:
            container_name = f"codemon_batch_{uuid4().hex[:12]}"
            cmd = _build_docker_run_cmd(
                container_name=container_name,
                host_workspace_dir=Path(tmpdir).as_posix(),
                memory_limit_mb=256 if language == "c" else 192,
                sanitize=(language == "c"),
                language=language,
                entrypoint_cmd=["python3", "-I", "-c", _BATCH_EVAL_DRIVER],
            )
            exit_code, stdout_text, stderr_text, timed_out, _, _ = (
                await _run_bounded_subprocess(
                    cmd,
                    stdin_bytes=payload,
                    wall_timeout_sec=max(4.0, wall_timeout_s),
                    max_output_bytes=MAX_OUTPUT_BYTES * 4,
                    container_name=container_name,
                )
            )

    if timed_out:
        raise SandboxInfraError("Batched sandbox evaluation timed out")
    if exit_code != 0 or not stdout_text.strip():
        raise SandboxInfraError(
            f"Batched sandbox failed (exit {exit_code}): {stderr_text.strip()[:400]}"
        )

    last_line = stdout_text.strip().splitlines()[-1]
    try:
        parsed = json.loads(last_line)
    except json.JSONDecodeError as exc:
        raise SandboxInfraError(
            f"Invalid batched sandbox JSON: {last_line[:200]}"
        ) from exc

    raw_by_id = {
        str(item["id"]): item for item in (parsed.get("candidates") or [])
    }
    results: list[BatchedCandidateOutcome] = []
    for cand in candidates:
        item = raw_by_id.get(cand.candidate_id)
        if item is None:
            results.append(
                BatchedCandidateOutcome(
                    candidate_id=cand.candidate_id,
                    compiled=False,
                    compile_stderr="Missing candidate result from sandbox",
                )
            )
            continue
        if not item.get("compiled"):
            results.append(
                BatchedCandidateOutcome(
                    candidate_id=cand.candidate_id,
                    compiled=False,
                    compile_stderr=_scrub_host_paths(str(item.get("compile_stderr", ""))),
                )
            )
            continue
        vis_raw = list(item.get("visible_results") or [])
        hid_raw = list(item.get("hidden_results") or [])
        vis_outcomes = [
            _classify_batched_case(
                raw_tc,
                visible_tests[i].expected_stdout,
                language=language,
                outputs_match_fn=outputs_match_fn,
            )
            for i, raw_tc in enumerate(vis_raw)
            if i < len(visible_tests)
        ]
        hid_outcomes = [
            _classify_batched_case(
                raw_tc,
                hidden_tests[i].expected_stdout,
                language=language,
                outputs_match_fn=outputs_match_fn,
            )
            for i, raw_tc in enumerate(hid_raw)
            if i < len(hidden_tests)
        ]
        vis_ok = len(vis_outcomes) == len(visible_tests) and all(
            o.passed for o in vis_outcomes
        )
        results.append(
            BatchedCandidateOutcome(
                candidate_id=cand.candidate_id,
                compiled=True,
                visible_passed=vis_ok,
                visible_outcomes=vis_outcomes,
                hidden_outcomes=hid_outcomes,
            )
        )
    return results


# ---------------------------------------------------------------------------
# Phase 2A: Deterministic Execution Trace Engine (Python sys.settrace + C17)
# ---------------------------------------------------------------------------

from app.services.sandbox_trace_templates import _PYTHON_TRACE_DRIVER, _build_docker_trace_script

from app.services.c_ast_tracer import instrument_c_trace as _instrument_c_trace
from app.services.cpp_ast_tracer import instrument_cpp_trace as _instrument_cpp_trace
from app.services.java_ast_tracer import instrument_java_trace as _instrument_java_trace

_HOST_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[\\/][^\s:\"]+[\\/]|/(?:tmp|workspace|src|var|private)(?:/[^\s:\"]+)*?/)(main\.(?:c|cpp|py)|instrumented\.(?:c|cpp)|Main\.java)"
)


def _scrub_trace_error(stderr: str | None) -> str | None:
    if not stderr:
        return None
    def _repl(m: re.Match[str]) -> str:
        fn = m.group(1)
        if fn.endswith(".cpp"):
            return "main.cpp"
        if fn.endswith(".c"):
            return "main.c"
        if fn.endswith(".java"):
            return "Main.java"
        return "main.py"
    cleaned = _HOST_PATH_RE.sub(_repl, stderr)
    cleaned = cleaned.replace("instrumented.cpp", "main.cpp").replace("instrumented.c", "main.c").strip()
    return cleaned or None


def _parse_struct_fields_list(raw_fields: object) -> list[TraceStructField]:
    if not isinstance(raw_fields, list):
        return []
    out: list[TraceStructField] = []
    for rf in raw_fields:
        if not isinstance(rf, dict):
            continue
        out.append(
            TraceStructField(
                name=str(rf.get("name", "")),
                type_name=str(rf.get("type_name", "")),
                value=str(rf.get("value", "")),
                points_to=str(rf["points_to"]) if rf.get("points_to") is not None else None,
            )
        )
    return out


def _parse_heap_blocks_list(raw_blocks: object) -> list[TraceHeapBlock]:
    if not isinstance(raw_blocks, list):
        return []
    out: list[TraceHeapBlock] = []
    for rb in raw_blocks:
        if not isinstance(rb, dict):
            continue
        out.append(
            TraceHeapBlock(
                address=str(rb.get("address", "")),
                size_bytes=int(rb.get("size_bytes", 0)),
                type_label=str(rb["type_label"]) if rb.get("type_label") is not None else None,
                alloc_line=int(rb.get("alloc_line", 0)),
                freed=bool(rb.get("freed", False)),
                freed_line=int(rb["freed_line"]) if rb.get("freed_line") is not None else None,
                leaked=bool(rb.get("leaked", False)),
                preview=str(rb["preview"]) if rb.get("preview") is not None else None,
                fields=_parse_struct_fields_list(rb.get("fields")),
            )
        )
    return out


def _build_steps_with_diffs(raw_steps: list[dict[str, object]]) -> list[TraceStep]:
    """Convert raw step dicts into TraceStep DTOs with deterministic `changed` flags."""
    prev_state: dict[tuple[int, str, str], tuple[str, str | None, tuple[tuple[str, str, str | None], ...]]] = {}
    out_steps: list[TraceStep] = []

    for idx, raw in enumerate(raw_steps):
        cur_state: dict[tuple[int, str, str], tuple[str, str | None, tuple[tuple[str, str, str | None], ...]]] = {}
        frames_out: list[TraceStackFrame] = []
        raw_frames = raw.get("frames", [])
        if not isinstance(raw_frames, list):
            raw_frames = []

        for f_idx, fr in enumerate(raw_frames):
            if not isinstance(fr, dict):
                continue
            fn_name = str(fr.get("function", "main"))
            raw_vars = fr.get("variables", [])
            if not isinstance(raw_vars, list):
                raw_vars = []
            vars_out: list[TraceVariable] = []
            for rv in raw_vars:
                if not isinstance(rv, dict):
                    continue
                v_name = str(rv.get("name", ""))
                v_type = str(rv.get("type_name", ""))
                v_val = str(rv.get("value", ""))
                v_addr = str(rv["address"]) if rv.get("address") is not None else None
                v_pts = str(rv["points_to"]) if rv.get("points_to") is not None else None
                v_unsup = bool(rv.get("unsupported", False))
                v_fields = _parse_struct_fields_list(rv.get("fields"))
                fields_sig = tuple((f.name, f.value, f.points_to) for f in v_fields)

                state_key = (f_idx, fn_name, v_name)
                changed = prev_state.get(state_key) != (v_val, v_pts, fields_sig)
                cur_state[state_key] = (v_val, v_pts, fields_sig)

                vars_out.append(
                    TraceVariable(
                        name=v_name,
                        type_name=v_type,
                        value=v_val,
                        address=None if v_unsup else v_addr,
                        points_to=None if v_unsup else v_pts,
                        changed=changed,
                        unsupported=v_unsup,
                        fields=v_fields,
                    )
                )
            frames_out.append(TraceStackFrame(function=fn_name, variables=vars_out))

        prev_state = cur_state
        out_steps.append(
            TraceStep(
                step_index=idx,
                line=int(raw.get("line", 1)),
                function=str(raw.get("function", "main")),
                frames=frames_out,
                stdout=str(raw.get("stdout", ""))[:_MAX_TRACE_STEP_STDOUT],
                heap_blocks=_parse_heap_blocks_list(raw.get("heap_blocks")),
            )
        )

    return out_steps


def _parse_c_trace_jsonl(
    jsonl_text: str, stdout_bytes: bytes, max_steps: int
) -> tuple[list[dict[str, object]], bool, int, str | None]:
    """Parse flushed C trace JSONL lines, heap summaries, and slice cumulative stdout offsets."""
    raw_steps: list[dict[str, object]] = []
    truncated = False
    leaked_bytes = 0
    heap_error: str | None = None
    final_heap_blocks: list[object] | None = None

    for line in jsonl_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError:
            # Final line may be truncated if process was killed mid-step by wall timeout
            continue
        if not isinstance(obj, dict):
            continue
        ev = obj.get("event")
        if ev == "heap_error":
            if heap_error is None and obj.get("error"):
                heap_error = str(obj["error"])
            continue
        if ev == "heap_summary":
            leaked_bytes = max(0, int(obj.get("leaked_bytes", 0)))
            if heap_error is None and obj.get("heap_error"):
                heap_error = str(obj["heap_error"])
            if isinstance(obj.get("heap_blocks"), list):
                final_heap_blocks = obj["heap_blocks"]
            continue
        if ev == "truncated":
            truncated = True
            continue
        if ev == "step":
            if len(raw_steps) >= max_steps:
                truncated = True
                continue
            if isinstance(obj.get("stdout"), str):
                cum_stdout = (
                    str(obj["stdout"])
                    .replace("\r\n", "\n")[:_MAX_TRACE_STEP_STDOUT]
                )
            else:
                out_pos = max(0, int(obj.get("out_pos", 0)))
                cum_stdout = (
                    stdout_bytes[:out_pos]
                    .decode("utf-8", errors="replace")
                    .replace("\r\n", "\n")[:_MAX_TRACE_STEP_STDOUT]
                )
            raw_steps.append(
                {
                    "line": int(obj.get("line", 1)),
                    "function": str(obj.get("function", "main")),
                    "frames": obj.get("frames", []),
                    "stdout": cum_stdout,
                    "heap_blocks": obj.get("heap_blocks", []),
                }
            )

    if raw_steps and final_heap_blocks is not None:
        raw_steps[-1]["heap_blocks"] = final_heap_blocks

    return raw_steps, truncated, leaked_bytes, heap_error


def _finalize_trace_report(
    language: Language,
    report: dict[str, object],
    max_steps: int,
) -> WorkspaceTraceResponse:
    raw_status = str(report.get("status", "ok"))
    status_val: Literal["ok", "compile_error", "runtime_error", "timeout"] = (
        raw_status  # type: ignore[assignment]
        if raw_status in ("ok", "compile_error", "runtime_error", "timeout")
        else "runtime_error"
    )
    err_msg = _scrub_trace_error(
        str(report["error_message"]) if report.get("error_message") else None
    )
    exit_code = int(report.get("exit_code", 0 if status_val == "ok" else 1))
    truncated = bool(report.get("truncated", False))

    raw_steps_obj = report.get("steps", [])
    raw_steps = [s for s in raw_steps_obj if isinstance(s, dict)] if isinstance(raw_steps_obj, list) else []
    if len(raw_steps) > max_steps:
        raw_steps = raw_steps[:max_steps]
        truncated = True

    steps = _build_steps_with_diffs(raw_steps)

    classified_tag: str | None = None
    if status_val == "compile_error":
        classified_tag = classify_error(
            language=language,
            phase="compile",
            exit_code=exit_code or 1,
            stderr=err_msg or "",
            passed=False,
            timed_out=False,
        )
    elif status_val == "timeout":
        classified_tag = classify_error(
            language=language,
            phase="run",
            exit_code=124,
            stderr=err_msg or "TimeoutExpired",
            passed=False,
            timed_out=True,
        )
    elif status_val == "runtime_error":
        classified_tag = classify_error(
            language=language,
            phase="run",
            exit_code=exit_code or 1,
            stderr=err_msg or "",
            passed=False,
            timed_out=False,
        )

    return WorkspaceTraceResponse(
        status=status_val,
        error_message=err_msg,
        error_line=int(report["error_line"]) if report.get("error_line") is not None else None,
        classified_error_tag=classified_tag,
        truncated=truncated,
        steps=steps,
        leaked_bytes=max(0, int(report.get("leaked_bytes", 0))),
        heap_error=str(report["heap_error"]) if report.get("heap_error") else None,
    )


def _normalize_crash_stderr(exit_code: int, stderr_text: str) -> str:
    low_u32 = exit_code & 0xFFFFFFFF
    # POSIX SIGSEGV (-11 / 139) or Windows STATUS_ACCESS_VIOLATION (0xC0000005)
    if exit_code in (-11, 139) or low_u32 == 0xC0000005:
        if "SIGSEGV" not in stderr_text and "Segmentation fault" not in stderr_text:
            return (stderr_text + "\nSegmentation fault (SIGSEGV)").strip()
    # Windows STATUS_STACK_OVERFLOW (0xC00000FD)
    if low_u32 == 0xC00000FD and "StackOverflowError" not in stderr_text:
        return (stderr_text + "\nStackOverflowError: stack overflow").strip()
    if exit_code == 137 and "Memory Limit" not in stderr_text:
        return (stderr_text + "\nMemory Limit Exceeded (OOM)").strip()
    return stderr_text.strip()


def _unpack_c_raw_report(
    raw_report: dict[str, object], max_steps: int
) -> dict[str, object]:
    if not raw_report.get("c_raw"):
        return raw_report
    exit_code = int(raw_report.get("exit_code", 0))
    timed_out = bool(raw_report.get("timed_out", False))
    stderr_text = str(raw_report.get("stderr", ""))
    trace_jsonl = str(raw_report.get("trace_jsonl", ""))
    stdout_bytes = str(raw_report.get("stdout_b64", "")).encode("latin1")

    steps_raw, truncated, leaked_bytes, heap_error = _parse_c_trace_jsonl(
        trace_jsonl, stdout_bytes, max_steps
    )

    if timed_out:
        return {
            "status": "timeout",
            "exit_code": 124,
            "error_message": "Execution timed out",
            "truncated": True,
            "steps": steps_raw,
            "leaked_bytes": leaked_bytes,
            "heap_error": heap_error,
        }
    if exit_code != 0:
        err_msg = _normalize_crash_stderr(exit_code, stderr_text) or f"Process exited with code {exit_code}"
        return {
            "status": "runtime_error",
            "exit_code": exit_code,
            "error_message": err_msg,
            "truncated": truncated,
            "steps": steps_raw,
            "leaked_bytes": leaked_bytes,
            "heap_error": heap_error,
        }
    return {
        "status": "ok",
        "exit_code": 0,
        "error_message": None,
        "truncated": truncated,
        "steps": steps_raw,
        "leaked_bytes": leaked_bytes,
        "heap_error": heap_error,
    }


def _trace_docker_sync(
    language: Language,
    code: str,
    stdin: str,
    max_steps: int,
    time_limit_ms: int,
    memory_limit_mb: int,
) -> WorkspaceTraceResponse:
    files: dict[str, str] = {
        "input.txt": stdin,
        "run_trace.sh": _build_docker_trace_script(language, max_steps, time_limit_ms),
    }
    if language == "python":
        files["main.py"] = code
        files["trace_driver.py"] = _PYTHON_TRACE_DRIVER
    elif language == "cpp":
        files["main.cpp"] = code
        files["instrumented.cpp"] = _instrument_cpp_trace(code, max_steps=max_steps)
    elif language == "java":
        norm_java = _normalize_java_source(code)
        files["Main_raw.java"] = norm_java
        files["Main.java"] = _instrument_java_trace(norm_java, max_steps=max_steps)
    else:
        files["main.c"] = code
        files["instrumented.c"] = _instrument_c_trace(code, max_steps=max_steps)

    effective_mem = max(memory_limit_mb, 384) if language == "java" else memory_limit_mb
    wall_timeout = 18.0 + time_limit_ms / 1000.0
    try:
        raw_report = _run_docker_json(
            files=files,
            entry_script_name="run_trace.sh",
            wall_timeout=wall_timeout,
            memory_limit_mb=effective_mem,
            max_stdout_bytes=max(settings.SANDBOX_MAX_OUTPUT_CHARS * 40, 1_500_000),
        )
    except SandboxInfraError:
        if language in ("cpp", "java"):
            return _trace_local_sync(language, code, stdin, max_steps, time_limit_ms)
        raise
    unpacked = _unpack_c_raw_report(raw_report, max_steps)
    err_msg = str(unpacked.get("error_message") or "")
    if language in ("cpp", "java") and (
        "not found" in err_msg.lower() or "no such file" in err_msg.lower()
    ):
        return _trace_local_sync(language, code, stdin, max_steps, time_limit_ms)
    return _finalize_trace_report(language, unpacked, max_steps)


def _trace_local_sync(
    language: Language,
    code: str,
    stdin: str,
    max_steps: int,
    time_limit_ms: int,
) -> WorkspaceTraceResponse:
    """Offline/test-mode trace runner executing the identical Python/C17 trace harnesses."""
    if "__MOCK_INFRA_ERROR__" in code:
        raise SandboxInfraError("Mock Docker daemon unavailable")
    if "__MOCK_TIMEOUT__" in code:
        return _finalize_trace_report(
            language,
            {
                "status": "timeout",
                "exit_code": 124,
                "error_message": "Execution timed out",
                "truncated": True,
                "steps": [],
            },
            max_steps,
        )
    if "__MOCK_COMPILE_ERROR__" in code:
        return _finalize_trace_report(
            language,
            {
                "status": "compile_error",
                "exit_code": 1,
                "error_message": "main.c:3:5: error: expected ';' before 'return'",
                "truncated": False,
                "steps": [],
            },
            max_steps,
        )
    if "__MOCK_SEGFAULT__" in code:
        return _finalize_trace_report(
            language,
            {
                "status": "runtime_error",
                "exit_code": 139,
                "error_message": "Segmentation fault (core dumped)",
                "truncated": False,
                "steps": [],
            },
            max_steps,
        )

    time_limit_sec = max(0.5, time_limit_ms / 1000.0)
    # Windows error reporting can briefly lock a crashed .exe; don't fail the trace on cleanup.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        tmp_path = Path(tmpdir)
        (tmp_path / "input.txt").write_text(stdin, encoding="utf-8", newline="\n")

        if language == "python":
            (tmp_path / "main.py").write_text(code, encoding="utf-8", newline="\n")
            (tmp_path / "trace_driver.py").write_text(
                _PYTHON_TRACE_DRIVER, encoding="utf-8", newline="\n"
            )
            try:
                proc = subprocess.run(
                    [sys.executable, "-I", "trace_driver.py", str(int(max_steps))],
                    cwd=tmp_path,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=time_limit_sec,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return _finalize_trace_report(
                    "python",
                    {
                        "status": "timeout",
                        "exit_code": 124,
                        "error_message": "Execution timed out while tracing",
                        "truncated": True,
                        "steps": [],
                    },
                    max_steps,
                )

            lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
            if lines:
                report = json.loads(lines[-1])
            else:
                report = {
                    "status": "runtime_error",
                    "exit_code": proc.returncode or 1,
                    "error_message": proc.stderr or "Python trace exited unexpectedly",
                    "truncated": False,
                    "steps": [],
                }
            return _finalize_trace_report("python", report, max_steps)

        if language == "java":
            javac_bin = shutil.which("javac")
            java_bin = shutil.which("java")
            if javac_bin is None or java_bin is None:
                raise SandboxInfraError("javac/java is not available on PATH for local Java trace")

            norm_java = _normalize_java_source(code)
            raw_dir = tmp_path / "raw_chk"
            raw_dir.mkdir(exist_ok=True)
            (raw_dir / "Main.java").write_text(norm_java, encoding="utf-8", newline="\n")
            chk = subprocess.run(
                [javac_bin, "-d", str(raw_dir), str(raw_dir / "Main.java")],
                cwd=tmp_path,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15.0,
                check=False,
            )
            if chk.returncode != 0:
                return _finalize_trace_report(
                    "java",
                    {
                        "status": "compile_error",
                        "exit_code": chk.returncode,
                        "error_message": chk.stderr,
                        "truncated": False,
                        "steps": [],
                    },
                    max_steps,
                )

            instrumented_java = _instrument_java_trace(norm_java, max_steps=max_steps)
            (tmp_path / "Main.java").write_text(instrumented_java, encoding="utf-8", newline="\n")
            comp = subprocess.run(
                [javac_bin, "-d", str(tmp_path), "Main.java"],
                cwd=tmp_path,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15.0,
                check=False,
            )
            run_cp = tmp_path if comp.returncode == 0 else raw_dir

            in_path = tmp_path / "input.txt"
            out_path = tmp_path / "out_trace.txt"
            err_path = tmp_path / "err_trace.txt"
            timed_out = False
            exit_code = 0
            with (
                in_path.open("rb") as in_f,
                out_path.open("wb") as out_f,
                err_path.open("wb") as err_f,
            ):
                try:
                    run_proc = subprocess.run(
                        [
                            java_bin,
                            "-XX:+UseSerialGC",
                            "-XX:MaxMetaspaceSize=64m",
                            "-Xmx192m",
                            "-cp",
                            str(run_cp),
                            "Main",
                        ],
                        cwd=tmp_path,
                        stdin=in_f,
                        stdout=out_f,
                        stderr=err_f,
                        timeout=time_limit_sec + 3.0,
                        check=False,
                    )
                    exit_code = run_proc.returncode
                except subprocess.TimeoutExpired:
                    timed_out = True
                    exit_code = 124

            trace_file = tmp_path / "__codemon_trace.jsonl"
            trace_jsonl = (
                trace_file.read_text(encoding="utf-8", errors="replace")
                if trace_file.exists()
                else ""
            )
            stdout_bytes = out_path.read_bytes() if out_path.exists() else b""
            stderr_text = (
                err_path.read_text(encoding="utf-8", errors="replace")
                if err_path.exists()
                else ""
            )
            unpacked = _unpack_c_raw_report(
                {
                    "c_raw": True,
                    "exit_code": exit_code,
                    "timed_out": timed_out,
                    "stderr": stderr_text,
                    "trace_jsonl": trace_jsonl,
                    "stdout_b64": stdout_bytes.decode("latin1"),
                },
                max_steps=max_steps,
            )
            return _finalize_trace_report("java", unpacked, max_steps)

        is_cpp = language == "cpp"
        compiler_name = "g++" if is_cpp else "gcc"
        std_flag = "-std=c++20" if is_cpp else "-std=c17"
        src_name = "main.cpp" if is_cpp else "main.c"
        inst_name = "instrumented.cpp" if is_cpp else "instrumented.c"

        compiler_bin = shutil.which(compiler_name)
        if compiler_bin is None:
            raise SandboxInfraError(f"{compiler_name} is not available on PATH for local {language} trace")

        (tmp_path / src_name).write_text(code, encoding="utf-8", newline="\n")
        compile_timeout = 25.0 if is_cpp else 12.0
        chk = subprocess.run(
            [compiler_bin, "-O0", std_flag, "-fsyntax-only", src_name],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=compile_timeout,
            check=False,
        )
        if chk.returncode != 0:
            return _finalize_trace_report(
                language,
                {
                    "status": "compile_error",
                    "exit_code": chk.returncode,
                    "error_message": chk.stderr,
                    "truncated": False,
                    "steps": [],
                },
                max_steps,
            )

        instrumented = (
            _instrument_cpp_trace(code, max_steps=max_steps)
            if is_cpp
            else _instrument_c_trace(code, max_steps=max_steps)
        )
        (tmp_path / inst_name).write_text(
            instrumented, encoding="utf-8", newline="\n"
        )
        exe_name = "main_trace.exe" if os.name == "nt" else "main_trace"
        exe_path = tmp_path / exe_name

        comp = subprocess.run(
            [compiler_bin, "-O0", std_flag, "-w", inst_name, "-o", exe_name],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=compile_timeout,
            check=False,
        )
        if comp.returncode != 0:
            comp_raw = subprocess.run(
                [compiler_bin, "-O0", std_flag, src_name, "-o", exe_name],
                cwd=tmp_path,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=compile_timeout,
                check=False,
            )
            if comp_raw.returncode != 0:
                return _finalize_trace_report(
                    language,
                    {
                        "status": "compile_error",
                        "exit_code": comp_raw.returncode,
                        "error_message": comp_raw.stderr,
                        "truncated": False,
                        "steps": [],
                    },
                    max_steps,
                )

        if os.name == "nt":
            import ctypes

            # Suppress the WER crash dialog so a segfault exits immediately instead of hanging to timeout.
            ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002)  # SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX

        in_path = tmp_path / "input.txt"
        out_path = tmp_path / "out_trace.txt"
        err_path = tmp_path / "err_trace.txt"
        timed_out = False
        exit_code = 0
        with (
            in_path.open("rb") as in_f,
            out_path.open("wb") as out_f,
            err_path.open("wb") as err_f,
        ):
            try:
                run_proc = subprocess.run(
                    [str(exe_path)],
                    cwd=tmp_path,
                    stdin=in_f,
                    stdout=out_f,
                    stderr=err_f,
                    timeout=time_limit_sec,
                    check=False,
                )
                exit_code = run_proc.returncode
            except subprocess.TimeoutExpired:
                timed_out = True
                exit_code = 124

        trace_file = tmp_path / "__codemon_trace.jsonl"
        trace_jsonl = (
            trace_file.read_text(encoding="utf-8", errors="replace")
            if trace_file.exists()
            else ""
        )
        stdout_bytes = out_path.read_bytes() if out_path.exists() else b""
        stderr_text = (
            err_path.read_text(encoding="utf-8", errors="replace")
            if err_path.exists()
            else ""
        )

        unpacked = _unpack_c_raw_report(
            {
                "c_raw": True,
                "exit_code": exit_code,
                "timed_out": timed_out,
                "stderr": stderr_text,
                "trace_jsonl": trace_jsonl,
                "stdout_b64": stdout_bytes.decode("latin1"),
            },
            max_steps=max_steps,
        )
        return _finalize_trace_report(language, unpacked, max_steps)


async def trace_code(
    language: Language,
    code: str,
    stdin: str = "",
    max_steps: int = 120,
    time_limit_ms: int = 2000,
    memory_limit_mb: int = 128,
) -> WorkspaceTraceResponse:
    """Trace Python or C17 execution step-by-step in the isolated sandbox."""
    async with _SANDBOX_SEMAPHORE:
        if settings.SANDBOX_MODE == "mock":
            return await asyncio.to_thread(
                _trace_local_sync,
                language,
                code,
                stdin,
                max_steps,
                time_limit_ms,
            )
        return await asyncio.to_thread(
            _trace_docker_sync,
            language,
            code,
            stdin,
            max_steps,
            time_limit_ms,
            memory_limit_mb,
        )
