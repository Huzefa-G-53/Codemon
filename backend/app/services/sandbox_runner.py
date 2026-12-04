import asyncio
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Literal
from uuid import uuid4

from app.core.config import settings
from app.schemas.workspace import (
    TraceStackFrame,
    TraceStep,
    TraceVariable,
    WorkspaceTraceResponse,
)
from app.services.domain_types import (
    ExecutionResult,
    Language,
    SandboxInfraError,
    TestCaseResult,
    TestCaseSpec,
)
from app.services.error_classifier import classify_error

_SANDBOX_SEMAPHORE = asyncio.Semaphore(settings.SANDBOX_MAX_CONCURRENT)
_MAX_TRACE_STEP_STDOUT = 2048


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


def _run_docker_json(
    files: dict[str, str],
    entry_script_name: str,
    wall_timeout: float,
    memory_limit_mb: int,
    max_stdout_bytes: int,
) -> dict[str, object]:
    """Mount read-only files into a hardened Docker sandbox and parse final JSON report."""
    container_name = f"codemon-sbx-{uuid4().hex[:12]}"
    mem_mb = max(memory_limit_mb, 256)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        for name, content in files.items():
            (tmp_path / name).write_text(content, encoding="utf-8", newline="\n")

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
            f"/src/{entry_script_name}",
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
            if not isinstance(report, dict):
                raise SandboxInfraError("Sandbox JSON output must be an object")
            return report
        finally:
            subprocess.run(
                ["docker", "rm", "-f", container_name],
                capture_output=True,
                check=False,
            )


def _execute_docker_sync(
    language: Language,
    source_code: str,
    test_cases: list[TestCaseSpec],
    time_limit_ms: int,
    memory_limit_mb: int,
) -> ExecutionResult:
    """Run user code in a hardened ephemeral Docker container (blocking, called via to_thread)."""
    source_filename = "main.c" if language == "c" else "main.py"
    files: dict[str, str] = {source_filename: source_code}
    for idx, tc in enumerate(test_cases):
        files[f"input_{idx}.txt"] = tc.stdin
    files["run_suite.sh"] = _build_run_suite_script(
        language=language,
        num_cases=len(test_cases),
        time_limit_ms=time_limit_ms,
        max_output_chars=settings.SANDBOX_MAX_OUTPUT_CHARS,
    )
    wall_timeout = 15.0 + len(test_cases) * (time_limit_ms / 1000.0 + 1.0)
    report = _run_docker_json(
        files=files,
        entry_script_name="run_suite.sh",
        wall_timeout=wall_timeout,
        memory_limit_mb=memory_limit_mb,
        max_stdout_bytes=settings.SANDBOX_MAX_OUTPUT_CHARS * 4,
    )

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
    if not isinstance(runs, list) or len(runs) != len(test_cases):
        raise SandboxInfraError(
            f"Sandbox returned {len(runs) if isinstance(runs, list) else 0} runs for {len(test_cases)} test cases"
        )
    return _aggregate_run_results(test_cases, runs)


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


# ---------------------------------------------------------------------------
# Phase 2A: Deterministic Execution Trace Engine (Python sys.settrace + C17)
# ---------------------------------------------------------------------------

_PYTHON_TRACE_DRIVER = """import io
import json
import reprlib
import sys
import traceback
import types

MAX_STEPS = int(sys.argv[1])
MAX_STDOUT = 2048
USER_FILE = "main.py"

_repr = reprlib.Repr()
_repr.maxlist = 8
_repr.maxdict = 8
_repr.maxtuple = 8
_repr.maxset = 8
_repr.maxstring = 80
_repr.maxother = 80


class _TraceLimitReached(BaseException):
    pass


def _read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


source_text = _read_text("main.py")
stdin_text = _read_text("input.txt")

try:
    code_obj = compile(source_text, USER_FILE, "exec")
except SyntaxError as exc:
    msg = "".join(traceback.format_exception_only(type(exc), exc)).strip()
    print(json.dumps({
        "status": "compile_error",
        "exit_code": 1,
        "error_message": msg,
        "truncated": False,
        "steps": [],
    }))
    raise SystemExit(0)

stdout_buf = io.StringIO()
orig_stdout = sys.stdout
orig_stdin = sys.stdin

steps = []
truncated = False
pending = {}

_SKIP_TYPES = (
    types.ModuleType,
    types.FunctionType,
    types.BuiltinFunctionType,
    types.MethodType,
    type,
)


def _collect_user_frames(top_frame):
    chain = []
    cur = top_frame
    while cur is not None:
        if cur.f_code.co_filename == USER_FILE:
            chain.append(cur)
        cur = cur.f_back
    chain.reverse()
    return chain


def _is_trackable(name: str, val: object) -> bool:
    if name.startswith("__"):
        return False
    if isinstance(val, _SKIP_TYPES) or val is _TraceLimitReached:
        return False
    return True


def _snapshot_frames(top_frame):
    user_frames = _collect_user_frames(top_frame)
    known_addrs = set()
    for fr in user_frames:
        for k, v in fr.f_locals.items():
            if _is_trackable(k, v):
                known_addrs.add(hex(id(v)))

    out_frames = []
    for fr in user_frames:
        vars_out = []
        for k, v in fr.f_locals.items():
            if not _is_trackable(k, v):
                continue
            tname = type(v).__name__
            try:
                vstr = _repr.repr(v)
            except Exception:
                vstr = f"<{tname}>"
            addr = hex(id(v))
            points_to = None
            if not isinstance(v, (int, float, str, bytes, bool, list, dict, set, tuple, type(None))):
                if hasattr(v, "next"):
                    nxt = getattr(v, "next", None)
                    if nxt is None:
                        points_to = "NULL"
                    elif hex(id(nxt)) in known_addrs and hex(id(nxt)) != addr:
                        points_to = hex(id(nxt))
            vars_out.append({
                "name": str(k),
                "type_name": tname,
                "value": vstr,
                "address": addr,
                "points_to": points_to,
            })
        out_frames.append({
            "function": fr.f_code.co_name,
            "variables": vars_out,
        })
    return out_frames


def _emit_step(frame, lineno: int) -> None:
    global truncated
    if len(steps) >= MAX_STEPS:
        truncated = True
        raise _TraceLimitReached()
    steps.append({
        "line": int(lineno),
        "function": frame.f_code.co_name,
        "frames": _snapshot_frames(frame),
        "stdout": stdout_buf.getvalue()[:MAX_STDOUT],
    })


def _tracer(frame, event, arg):
    if frame.f_code.co_filename != USER_FILE:
        return None
    fid = id(frame)
    if event == "line":
        if fid in pending:
            prev_f, prev_line = pending[fid]
            _emit_step(prev_f, prev_line)
        pending[fid] = (frame, frame.f_lineno)
        return _tracer
    if event == "return":
        if fid in pending:
            prev_f, prev_line = pending.pop(fid)
            _emit_step(prev_f, prev_line)
        return _tracer
    if event == "exception":
        pending.pop(fid, None)
        return _tracer
    return _tracer


status = "ok"
exit_code = 0
error_message = None

sys.stdin = io.StringIO(stdin_text)
sys.stdout = stdout_buf
sys.setrecursionlimit(200)

try:
    module_globals = {"__name__": "__main__", "__file__": USER_FILE}
    sys.settrace(_tracer)
    exec(code_obj, module_globals)
except _TraceLimitReached:
    status = "ok"
except SystemExit as exc:
    if exc.code not in (None, 0):
        status = "runtime_error"
        exit_code = int(exc.code) if isinstance(exc.code, int) else 1
        error_message = f"SystemExit: {exc.code}"
except BaseException as exc:
    sys.settrace(None)
    status = "runtime_error"
    exit_code = 1
    user_tb = [
        f for f in traceback.extract_tb(exc.__traceback__)
        if f.filename == USER_FILE
    ]
    lines = ["Traceback (most recent call last):\\n"] if user_tb else []
    lines.extend(traceback.format_list(user_tb))
    lines.extend(traceback.format_exception_only(type(exc), exc))
    error_message = "".join(lines).strip()
finally:
    sys.settrace(None)
    sys.stdout = orig_stdout
    sys.stdin = orig_stdin

print(json.dumps({
    "status": status,
    "exit_code": exit_code,
    "error_message": error_message,
    "truncated": truncated,
    "steps": steps,
}))
"""

_C_TRACE_PREAMBLE_TEMPLATE = r"""#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#ifdef __unix__
#include <unistd.h>
#endif

#define __CM_MAX_STEPS __MAX_STEPS_PLACEHOLDER__
#define __CM_MAX_FRAMES 48
#define __CM_MAX_VARS 64

typedef enum {
    CM_INT = 0,
    CM_LONG = 1,
    CM_LLONG = 2,
    CM_SIZE = 3,
    CM_FLOAT = 4,
    CM_DOUBLE = 5,
    CM_CHAR = 6,
    CM_PTR_INT = 7,
    CM_PTR_LONG = 8,
    CM_PTR_FLOAT = 9,
    CM_PTR_DOUBLE = 10,
    CM_PTR_CHAR = 11,
    CM_PTR_VOID = 12,
    CM_ARR_INT = 13,
    CM_ARR_CHAR = 14
} __cm_kind_t;

typedef struct {
    const char *name;
    const char *type_name;
    __cm_kind_t kind;
    const void *addr;
    int count;
    int scope_lvl;
} __cm_var_t;

typedef struct {
    const char *func;
    __cm_var_t vars[__CM_MAX_VARS];
    int nvars;
} __cm_frame_t;

static __cm_frame_t __cm_frames[__CM_MAX_FRAMES];
static int __cm_depth = 0;
static int __cm_step_count = 0;
static FILE *__cm_fp = NULL;
#ifdef __unix__
static int __cm_pipe[2] = {-1, -1};
#endif

static void __cm_ensure_init(void) {
    if (__cm_fp != NULL) return;
    setvbuf(stdout, NULL, _IONBF, 0);
    __cm_fp = fopen("__codemon_trace.jsonl", "wb");
#ifdef __unix__
    if (pipe(__cm_pipe) != 0) {
        __cm_pipe[0] = -1;
        __cm_pipe[1] = -1;
    }
#endif
}

static int __cm_safe_read(const void *ptr, void *dst, size_t sz, int known_stack) {
    if (ptr == NULL || sz == 0) return 0;
    if (known_stack) {
        memcpy(dst, ptr, sz);
        return 1;
    }
#ifdef __unix__
    if (__cm_pipe[1] >= 0) {
        ssize_t w = write(__cm_pipe[1], ptr, sz);
        if (w == (ssize_t)sz) {
            ssize_t r = read(__cm_pipe[0], dst, sz);
            return r == (ssize_t)sz;
        }
    }
#endif
    return 0;
}

static void __cm_json_str(FILE *fp, const char *s) {
    fputc('"', fp);
    if (s != NULL) {
        for (const unsigned char *p = (const unsigned char *)s; *p != '\0'; ++p) {
            unsigned char c = *p;
            if (c == '"') fputs("\\\"", fp);
            else if (c == '\\') fputs("\\\\", fp);
            else if (c == '\n') fputs("\\n", fp);
            else if (c == '\r') fputs("\\r", fp);
            else if (c == '\t') fputs("\\t", fp);
            else if (c < 0x20 || c >= 0x7f) fprintf(fp, "\\u%04x", (unsigned int)c);
            else fputc((int)c, fp);
        }
    }
    fputc('"', fp);
}

static size_t __cm_var_span_bytes(const __cm_var_t *v) {
    if (v->kind == CM_ARR_INT) return (size_t)(v->count > 0 ? v->count : 1) * sizeof(int);
    if (v->kind == CM_ARR_CHAR) return (size_t)(v->count > 0 ? v->count : 1) * sizeof(char);
    if (v->kind == CM_INT) return sizeof(int);
    if (v->kind == CM_LONG) return sizeof(long);
    if (v->kind == CM_LLONG) return sizeof(long long);
    if (v->kind == CM_SIZE) return sizeof(size_t);
    if (v->kind == CM_FLOAT) return sizeof(float);
    if (v->kind == CM_DOUBLE) return sizeof(double);
    if (v->kind == CM_CHAR) return sizeof(char);
    return sizeof(void *);
}

static const void *__cm_find_stack_target(const void *ptr) {
    if (ptr == NULL) return NULL;
    uintptr_t pu = (uintptr_t)ptr;
    for (int f = 0; f < __cm_depth; ++f) {
        for (int i = 0; i < __cm_frames[f].nvars; ++i) {
            const __cm_var_t *v = &__cm_frames[f].vars[i];
            uintptr_t vu = (uintptr_t)v->addr;
            size_t span = __cm_var_span_bytes(v);
            if (pu == vu || (pu > vu && pu < vu + span)) {
                return v->addr;
            }
        }
    }
    return NULL;
}

static void __cm_push_frame(const char *func) {
    __cm_ensure_init();
    if (__cm_depth < __CM_MAX_FRAMES) {
        __cm_frames[__cm_depth].func = func;
        __cm_frames[__cm_depth].nvars = 0;
    }
    __cm_depth++;
}

static void __cm_pop_frame(void) {
    if (__cm_depth > 0) __cm_depth--;
}

static void __cm_pop_scope(int scope_lvl) {
    if (__cm_depth <= 0 || __cm_depth > __CM_MAX_FRAMES) return;
    __cm_frame_t *fr = &__cm_frames[__cm_depth - 1];
    while (fr->nvars > 0 && fr->vars[fr->nvars - 1].scope_lvl >= scope_lvl) {
        fr->nvars--;
    }
}

static void __cm_reg_var(
    const char *name,
    const char *type_name,
    __cm_kind_t kind,
    const void *addr,
    int count,
    int scope_lvl
) {
    if (__cm_depth <= 0 || __cm_depth > __CM_MAX_FRAMES) return;
    __cm_frame_t *fr = &__cm_frames[__cm_depth - 1];
    for (int i = fr->nvars - 1; i >= 0; --i) {
        if (fr->vars[i].scope_lvl == scope_lvl && strcmp(fr->vars[i].name, name) == 0) {
            fr->vars[i].addr = addr;
            fr->vars[i].count = count;
            return;
        }
    }
    if (fr->nvars >= __CM_MAX_VARS) return;
    __cm_var_t *v = &fr->vars[fr->nvars++];
    v->name = name;
    v->type_name = type_name;
    v->kind = kind;
    v->addr = addr;
    v->count = count;
    v->scope_lvl = scope_lvl;
}

static void __cm_format_var(const __cm_var_t *v, char *val_buf, size_t val_cap, char *pts_buf, size_t pts_cap) {
    val_buf[0] = '\0';
    pts_buf[0] = '\0';
    if (v->addr == NULL) {
        snprintf(val_buf, val_cap, "?");
        return;
    }
    switch (v->kind) {
        case CM_INT:
            snprintf(val_buf, val_cap, "%d", *(const int *)v->addr);
            break;
        case CM_LONG:
            snprintf(val_buf, val_cap, "%ld", *(const long *)v->addr);
            break;
        case CM_LLONG:
            snprintf(val_buf, val_cap, "%lld", *(const long long *)v->addr);
            break;
        case CM_SIZE:
            snprintf(val_buf, val_cap, "%zu", *(const size_t *)v->addr);
            break;
        case CM_FLOAT:
            snprintf(val_buf, val_cap, "%.4g", (double)*(const float *)v->addr);
            break;
        case CM_DOUBLE:
            snprintf(val_buf, val_cap, "%.6g", *(const double *)v->addr);
            break;
        case CM_CHAR: {
            unsigned char c = *(const unsigned char *)v->addr;
            if (c == '\0') snprintf(val_buf, val_cap, "'\\0'");
            else if (c == '\n') snprintf(val_buf, val_cap, "'\\n'");
            else if (c >= 32 && c <= 126) snprintf(val_buf, val_cap, "'%c'", (char)c);
            else snprintf(val_buf, val_cap, "%u", (unsigned int)c);
            break;
        }
        case CM_ARR_INT: {
            int n = v->count;
            int show = n > 8 ? 8 : n;
            const int *arr = (const int *)v->addr;
            size_t pos = (size_t)snprintf(val_buf, val_cap, "[");
            for (int i = 0; i < show && pos + 16 < val_cap; ++i) {
                pos += (size_t)snprintf(val_buf + pos, val_cap - pos, "%s%d", i > 0 ? ", " : "", arr[i]);
            }
            if (n > show && pos + 8 < val_cap) {
                pos += (size_t)snprintf(val_buf + pos, val_cap - pos, ", ...");
            }
            snprintf(val_buf + pos, val_cap - pos, "]");
            break;
        }
        case CM_ARR_CHAR: {
            int cap = v->count > 32 ? 32 : v->count;
            const char *s = (const char *)v->addr;
            int len = 0;
            while (len < cap && s[len] != '\0') len++;
            snprintf(val_buf, val_cap, "\"%.*s\"", len, s);
            break;
        }
        default: {
            const void *p = *(const void * const *)v->addr;
            if (p == NULL) {
                snprintf(val_buf, val_cap, "NULL");
                snprintf(pts_buf, pts_cap, "NULL");
                break;
            }
            char p_hex[32];
            snprintf(p_hex, sizeof(p_hex), "0x%llx", (unsigned long long)(uintptr_t)p);
            const void *stack_target = __cm_find_stack_target(p);
            int is_stack = stack_target != NULL;
            if (stack_target != NULL) {
                snprintf(pts_buf, pts_cap, "0x%llx", (unsigned long long)(uintptr_t)stack_target);
            }
            if (v->kind == CM_PTR_INT) {
                int dv = 0;
                if (__cm_safe_read(p, &dv, sizeof(int), is_stack)) {
                    snprintf(val_buf, val_cap, "%s (-> %d)", p_hex, dv);
                } else {
                    snprintf(val_buf, val_cap, "%s", p_hex);
                }
            } else if (v->kind == CM_PTR_LONG) {
                long dv = 0;
                if (__cm_safe_read(p, &dv, sizeof(long), is_stack)) {
                    snprintf(val_buf, val_cap, "%s (-> %ld)", p_hex, dv);
                } else {
                    snprintf(val_buf, val_cap, "%s", p_hex);
                }
            } else if (v->kind == CM_PTR_FLOAT) {
                float dv = 0.0f;
                if (__cm_safe_read(p, &dv, sizeof(float), is_stack)) {
                    snprintf(val_buf, val_cap, "%s (-> %.4g)", p_hex, (double)dv);
                } else {
                    snprintf(val_buf, val_cap, "%s", p_hex);
                }
            } else if (v->kind == CM_PTR_DOUBLE) {
                double dv = 0.0;
                if (__cm_safe_read(p, &dv, sizeof(double), is_stack)) {
                    snprintf(val_buf, val_cap, "%s (-> %.6g)", p_hex, dv);
                } else {
                    snprintf(val_buf, val_cap, "%s", p_hex);
                }
            } else if (v->kind == CM_PTR_CHAR) {
                char ch = 0;
                if (__cm_safe_read(p, &ch, 1, is_stack)) {
                    if (ch >= 32 && ch <= 126) snprintf(val_buf, val_cap, "%s (-> '%c')", p_hex, ch);
                    else if (ch == '\0') snprintf(val_buf, val_cap, "%s (-> '\\0')", p_hex);
                    else snprintf(val_buf, val_cap, "%s", p_hex);
                } else {
                    snprintf(val_buf, val_cap, "%s", p_hex);
                }
            } else {
                snprintf(val_buf, val_cap, "%s", p_hex);
            }
            break;
        }
    }
}

static void __cm_step(int line) {
    __cm_ensure_init();
    if (__cm_fp == NULL) return;
    fflush(stdout);
    if (__cm_step_count >= __CM_MAX_STEPS) {
        fputs("{\"event\":\"truncated\"}\n", __cm_fp);
        fflush(__cm_fp);
        fclose(__cm_fp);
        __cm_fp = NULL;
        _Exit(0);
    }
    __cm_step_count++;
    long out_pos = ftell(stdout);
    if (out_pos < 0) out_pos = 0;

    int active_depth = __cm_depth < __CM_MAX_FRAMES ? __cm_depth : __CM_MAX_FRAMES;
    const char *cur_fn = active_depth > 0 ? __cm_frames[active_depth - 1].func : "main";

    fprintf(__cm_fp, "{\"event\":\"step\",\"line\":%d,\"function\":", line);
    __cm_json_str(__cm_fp, cur_fn);
    fprintf(__cm_fp, ",\"out_pos\":%ld,\"frames\":[", out_pos);

    for (int f = 0; f < active_depth; ++f) {
        if (f > 0) fputc(',', __cm_fp);
        fputs("{\"function\":", __cm_fp);
        __cm_json_str(__cm_fp, __cm_frames[f].func);
        fputs(",\"variables\":[", __cm_fp);
        for (int i = 0; i < __cm_frames[f].nvars; ++i) {
            const __cm_var_t *v = &__cm_frames[f].vars[i];
            if (i > 0) fputc(',', __cm_fp);
            char addr_buf[32];
            char val_buf[160];
            char pts_buf[32];
            snprintf(addr_buf, sizeof(addr_buf), "0x%llx", (unsigned long long)(uintptr_t)v->addr);
            __cm_format_var(v, val_buf, sizeof(val_buf), pts_buf, sizeof(pts_buf));

            fputs("{\"name\":", __cm_fp);
            __cm_json_str(__cm_fp, v->name);
            fputs(",\"type_name\":", __cm_fp);
            __cm_json_str(__cm_fp, v->type_name);
            fputs(",\"value\":", __cm_fp);
            __cm_json_str(__cm_fp, val_buf);
            fputs(",\"address\":", __cm_fp);
            __cm_json_str(__cm_fp, addr_buf);
            fputs(",\"points_to\":", __cm_fp);
            if (pts_buf[0] != '\0') __cm_json_str(__cm_fp, pts_buf);
            else fputs("null", __cm_fp);
            fputc('}', __cm_fp);
        }
        fputs("]}", __cm_fp);
    }
    fputs("]}\n", __cm_fp);
    fflush(__cm_fp);
}
"""

_CTok = tuple[str, str, int, int, int]  # (kind, text, start, end, line)

_TWO_CHAR_PUNCT = {
    "==", "!=", "<=", ">=", "->", "&&", "||",
    "++", "--", "+=", "-=", "*=", "/=", "%=", "<<", ">>",
}
_C_CONTROL_KEYWORDS = {
    "if", "else", "while", "for", "do", "switch",
    "return", "break", "continue", "goto", "case", "default",
    "typedef", "extern", "static", "sizeof",
}
_C_QUALIFIERS = {"const", "volatile", "register", "restrict", "inline", "_Noreturn"}
_C_SIGN_MODS = {"signed", "unsigned"}
_C_BASE_SCALARS: dict[str, tuple[str, str]] = {
    "int": ("int", "CM_INT"),
    "short": ("int", "CM_INT"),
    "bool": ("int", "CM_INT"),
    "_Bool": ("int", "CM_INT"),
    "int8_t": ("int", "CM_INT"),
    "uint8_t": ("int", "CM_INT"),
    "int16_t": ("int", "CM_INT"),
    "uint16_t": ("int", "CM_INT"),
    "int32_t": ("int", "CM_INT"),
    "uint32_t": ("int", "CM_INT"),
    "long": ("long", "CM_LONG"),
    "ssize_t": ("long", "CM_LONG"),
    "int64_t": ("long", "CM_LLONG"),
    "intptr_t": ("long", "CM_LLONG"),
    "size_t": ("size_t", "CM_SIZE"),
    "uint64_t": ("size_t", "CM_SIZE"),
    "uintptr_t": ("size_t", "CM_SIZE"),
    "float": ("float", "CM_FLOAT"),
    "double": ("double", "CM_DOUBLE"),
    "char": ("char", "CM_CHAR"),
}
_PTR_KIND_BY_BASE: dict[str, str] = {
    "int": "CM_PTR_INT",
    "long": "CM_PTR_LONG",
    "long long": "CM_PTR_LONG",
    "float": "CM_PTR_FLOAT",
    "double": "CM_PTR_DOUBLE",
    "char": "CM_PTR_CHAR",
}


def _scan_c_tokens(src: str) -> list[_CTok]:
    """Tokenize C17 source while preserving byte offsets and 1-based line numbers."""
    toks: list[_CTok] = []
    n = len(src)
    i = 0
    line = 1
    at_line_start = True

    while i < n:
        ch = src[i]
        if ch == "\n":
            line += 1
            at_line_start = True
            i += 1
            continue
        if ch in (" ", "\t", "\r", "\f", "\v"):
            i += 1
            continue

        start = i
        start_line = line

        if ch == "#" and at_line_start:
            while i < n:
                if src[i] == "\\" and i + 1 < n and src[i + 1] == "\n":
                    line += 1
                    i += 2
                    continue
                if src[i] == "\n":
                    break
                i += 1
            toks.append(("PREPROC", src[start:i], start, i, start_line))
            at_line_start = False
            continue

        at_line_start = False

        if ch == "/" and i + 1 < n and src[i + 1] == "/":
            i += 2
            while i < n and src[i] != "\n":
                i += 1
            toks.append(("COMMENT", src[start:i], start, i, start_line))
            continue

        if ch == "/" and i + 1 < n and src[i + 1] == "*":
            i += 2
            while i < n:
                if src[i] == "\n":
                    line += 1
                if src[i] == "*" and i + 1 < n and src[i + 1] == "/":
                    i += 2
                    break
                i += 1
            toks.append(("COMMENT", src[start:i], start, i, start_line))
            continue

        if ch in ('"', "'"):
            quote = ch
            i += 1
            while i < n:
                if src[i] == "\\":
                    if i + 1 < n and src[i + 1] == "\n":
                        line += 1
                    i += 2
                    continue
                if src[i] == "\n":
                    line += 1
                if src[i] == quote:
                    i += 1
                    break
                i += 1
            toks.append(("STRING", src[start:i], start, i, start_line))
            continue

        if ch.isalpha() or ch == "_":
            i += 1
            while i < n and (src[i].isalnum() or src[i] == "_"):
                i += 1
            toks.append(("IDENT", src[start:i], start, i, start_line))
            continue

        if ch.isdigit():
            i += 1
            while i < n and (src[i].isalnum() or src[i] in ("_", ".")):
                i += 1
            toks.append(("NUMBER", src[start:i], start, i, start_line))
            continue

        if i + 1 < n and src[i : i + 2] in _TWO_CHAR_PUNCT:
            toks.append(("PUNCT", src[i : i + 2], i, i + 2, start_line))
            i += 2
            continue

        toks.append(("PUNCT", ch, i, i + 1, start_line))
        i += 1

    return toks


def _build_pair_map(toks: list[_CTok]) -> dict[int, int]:
    pairs: dict[int, int] = {}
    stack: list[tuple[str, int]] = []
    match_open = {")": "(", "}": "{", "]": "["}
    for idx, (kind, text, _, _, _) in enumerate(toks):
        if kind != "PUNCT":
            continue
        if text in ("(", "{", "["):
            stack.append((text, idx))
        elif text in match_open:
            want = match_open[text]
            while stack:
                top_ch, top_idx = stack.pop()
                if top_ch == want:
                    pairs[top_idx] = idx
                    break
    return pairs


def _split_top_level_commas(
    toks: list[_CTok], pairs: dict[int, int], start_idx: int, end_idx: int
) -> list[tuple[int, int]]:
    segments: list[tuple[int, int]] = []
    cur = start_idx
    idx = start_idx
    while idx < end_idx:
        kind, text, _, _, _ = toks[idx]
        if kind == "PUNCT" and text in ("(", "{", "[") and idx in pairs:
            idx = pairs[idx] + 1
            continue
        if kind == "PUNCT" and text == ",":
            if cur < idx:
                segments.append((cur, idx))
            cur = idx + 1
        idx += 1
    if cur < end_idx:
        segments.append((cur, end_idx))
    return segments


_CDeclVar = tuple[str, str, str, bool]  # (name, type_display, cm_kind, is_array)


def _parse_c_decl_tokens(
    toks: list[_CTok],
    pairs: dict[int, int],
    start_idx: int,
    end_idx: int,
    typedef_names: set[str],
    as_param: bool = False,
) -> list[_CDeclVar] | None:
    """Parse tracked C17 variable declarations; returns None when tokens are not a declaration."""
    # shortcut: tracks standard C scalars, 1D arrays, and pointers; complex declarators (fn ptrs, 2D arrays) are skipped cleanly.
    if start_idx >= end_idx:
        return None
    first_kind, first_text, _, _, _ = toks[start_idx]
    if first_kind != "IDENT" or first_text in _C_CONTROL_KEYWORDS:
        return None

    # Reject struct/union/enum body definitions (`struct Node { ... }`) where `{` precedes `=`.
    for k in range(start_idx, end_idx):
        if toks[k][0] == "PUNCT" and toks[k][1] == "=":
            break
        if toks[k][0] == "PUNCT" and toks[k][1] == "{":
            return None

    idx = start_idx
    saw_sign = False
    long_count = 0
    base_label: str | None = None
    scalar_kind: str | None = None

    while idx < end_idx and toks[idx][0] == "IDENT":
        word = toks[idx][1]
        if word in _C_QUALIFIERS:
            idx += 1
            continue
        if word in _C_SIGN_MODS:
            saw_sign = True
            idx += 1
            continue
        if word == "long":
            long_count += 1
            idx += 1
            continue
        if word in ("struct", "union", "enum") and idx + 1 < end_idx and toks[idx + 1][0] == "IDENT":
            base_label = f"{word} {toks[idx + 1][1]}"
            scalar_kind = None
            idx += 2
            break
        if word == "void" and base_label is None and long_count == 0 and not saw_sign:
            base_label = "void"
            scalar_kind = None
            idx += 1
            break
        if word in _C_BASE_SCALARS and base_label is None:
            base_label, scalar_kind = _C_BASE_SCALARS[word]
            idx += 1
            break
        if word in typedef_names and base_label is None and long_count == 0 and not saw_sign:
            base_label = word
            scalar_kind = None
            idx += 1
            break
        break

    while idx < end_idx and toks[idx][0] == "IDENT" and toks[idx][1] in _C_QUALIFIERS:
        idx += 1

    if long_count >= 2:
        base_label = "long long"
        scalar_kind = "CM_LLONG"
    elif long_count == 1 and base_label in (None, "int"):
        base_label = "long"
        scalar_kind = "CM_LONG"
    elif base_label is None and saw_sign:
        base_label = "int"
        scalar_kind = "CM_INT"

    if base_label is None or idx >= end_idx:
        return None

    # Validate first declarator begins with `*` or `IDENT` (not binary op like `x * y` when typedef collided).
    if not (
        (toks[idx][0] == "PUNCT" and toks[idx][1] == "*")
        or toks[idx][0] == "IDENT"
    ):
        return None

    results: list[_CDeclVar] = []
    segments = (
        [(idx, end_idx)]
        if as_param
        else _split_top_level_commas(toks, pairs, idx, end_idx)
    )

    for seg_start, seg_end in segments:
        # Strip `= initializer` at top level of declarator
        decl_end = seg_end
        p = seg_start
        while p < seg_end:
            if toks[p][0] == "PUNCT" and toks[p][1] in ("(", "{", "[") and p in pairs:
                p = pairs[p] + 1
                continue
            if toks[p][0] == "PUNCT" and toks[p][1] == "=":
                decl_end = p
                break
            p += 1

        d = seg_start
        stars = 0
        while d < decl_end:
            if toks[d][0] == "PUNCT" and toks[d][1] == "*":
                stars += 1
                d += 1
            elif toks[d][0] == "IDENT" and toks[d][1] in _C_QUALIFIERS:
                d += 1
            else:
                break

        if d >= decl_end or toks[d][0] != "IDENT":
            continue
        var_name = toks[d][1]
        if var_name in _C_CONTROL_KEYWORDS:
            continue
        after = d + 1

        # Skip function prototypes (`int helper(int a);`)
        if after < decl_end and toks[after][0] == "PUNCT" and toks[after][1] == "(":
            return None

        if after == decl_end:
            if stars == 0:
                if scalar_kind is not None:
                    results.append((var_name, base_label, scalar_kind, False))
            elif stars == 1:
                ptr_kind = _PTR_KIND_BY_BASE.get(base_label, "CM_PTR_VOID")
                results.append((var_name, f"{base_label}*", ptr_kind, False))
            else:
                results.append((var_name, f"{base_label}{'*' * stars}", "CM_PTR_VOID", False))
        elif (
            stars == 0
            and toks[after][0] == "PUNCT"
            and toks[after][1] == "["
            and after in pairs
            and pairs[after] == decl_end - 1
        ):
            if as_param:
                ptr_kind = _PTR_KIND_BY_BASE.get(base_label, "CM_PTR_VOID")
                results.append((var_name, f"{base_label}*", ptr_kind, False))
            elif base_label == "int":
                results.append((var_name, "int[]", "CM_ARR_INT", True))
            elif base_label == "char":
                results.append((var_name, "char[]", "CM_ARR_CHAR", True))

    return results


def _format_reg_calls(decls: list[_CDeclVar], scope_lvl: int) -> str:
    parts: list[str] = []
    for name, type_disp, cm_kind, is_arr in decls:
        if is_arr:
            parts.append(
                f'__cm_reg_var("{name}", "{type_disp}", {cm_kind}, '
                f"(const void *)({name}), (int)(sizeof({name}) / sizeof(({name})[0])), {scope_lvl});"
            )
        else:
            parts.append(
                f'__cm_reg_var("{name}", "{type_disp}", {cm_kind}, '
                f"(const void *)&({name}), 1, {scope_lvl});"
            )
    return " ".join(parts)


def _instrument_c_trace(source_code: str, max_steps: int = 30) -> str:
    """Instrument user-space C17 functions to emit live stack, pointer, and array snapshots."""
    raw_toks = _scan_c_tokens(source_code)
    toks = [t for t in raw_toks if t[0] not in ("COMMENT", "PREPROC")]
    pairs = _build_pair_map(toks)
    edits: list[tuple[int, int, str]] = []

    # First pass: collect file-scope typedef names so `Node *p = ...;` is recognized accurately.
    typedef_names: set[str] = set()
    ti = 0
    while ti < len(toks):
        if toks[ti][0] == "PUNCT" and toks[ti][1] == "{" and ti in pairs:
            ti = pairs[ti] + 1
            continue
        if toks[ti][0] == "IDENT" and toks[ti][1] == "typedef":
            semi = ti + 1
            while semi < len(toks):
                if toks[semi][0] == "PUNCT" and toks[semi][1] in ("(", "{", "[") and semi in pairs:
                    semi = pairs[semi] + 1
                    continue
                if toks[semi][0] == "PUNCT" and toks[semi][1] == ";":
                    if semi - 1 > ti and toks[semi - 1][0] == "IDENT":
                        typedef_names.add(toks[semi - 1][1])
                    break
                semi += 1
            ti = semi + 1
            continue
        ti += 1

    def find_stmt_semi(idx: int, limit: int) -> int | None:
        cur = idx
        while cur < limit:
            if toks[cur][0] == "PUNCT" and toks[cur][1] in ("(", "{", "[") and cur in pairs:
                cur = pairs[cur] + 1
                continue
            if toks[cur][0] == "PUNCT" and toks[cur][1] == ";":
                return cur
            cur += 1
        return None

    def instrument_stmt(
        idx: int,
        limit: int,
        scope_lvl: int,
        ret_is_void: bool,
        braceless_branch: bool,
        extra_block_decls: list[_CDeclVar] | None = None,
    ) -> int:
        # Advance past `case ...:` / `default:` / `label:` prefixes
        while idx < limit:
            if toks[idx][0] == "IDENT" and toks[idx][1] == "case":
                colon = idx + 1
                while colon < limit and not (toks[colon][0] == "PUNCT" and toks[colon][1] == ":"):
                    if toks[colon][0] == "PUNCT" and toks[colon][1] in ("(", "[") and colon in pairs:
                        colon = pairs[colon] + 1
                        continue
                    colon += 1
                if colon < limit:
                    idx = colon + 1
                    continue
            if (
                toks[idx][0] == "IDENT"
                and idx + 1 < limit
                and toks[idx + 1][0] == "PUNCT"
                and toks[idx + 1][1] == ":"
            ):
                idx += 2
                continue
            break

        if idx >= limit:
            return limit

        kind, text, start_off, end_off, line_no = toks[idx]

        # Nested `{ ... }` block
        if kind == "PUNCT" and text == "{" and idx in pairs:
            close_idx = pairs[idx]
            instrument_block(
                idx,
                close_idx,
                scope_lvl + 1,
                ret_is_void=ret_is_void,
                entry_prefix=_format_reg_calls(extra_block_decls, scope_lvl + 1)
                if extra_block_decls
                else "",
                is_func_root=False,
            )
            return close_idx + 1

        # Empty `;`
        if kind == "PUNCT" and text == ";":
            return idx + 1

        # `if (...) <stmt> [else <stmt>]`
        if kind == "IDENT" and text == "if":
            if idx + 1 < limit and toks[idx + 1][0] == "PUNCT" and toks[idx + 1][1] == "(" and (idx + 1) in pairs:
                after_cond = pairs[idx + 1] + 1
                is_block = after_cond < limit and toks[after_cond][0] == "PUNCT" and toks[after_cond][1] == "{"
                nxt = instrument_stmt(
                    after_cond, limit, scope_lvl, ret_is_void, braceless_branch=not is_block
                )
                if nxt < limit and toks[nxt][0] == "IDENT" and toks[nxt][1] == "else":
                    else_body = nxt + 1
                    else_is_block = (
                        else_body < limit
                        and toks[else_body][0] == "PUNCT"
                        and toks[else_body][1] == "{"
                    )
                    nxt = instrument_stmt(
                        else_body, limit, scope_lvl, ret_is_void, braceless_branch=not else_is_block
                    )
                return nxt

        # `while (...) <stmt>`
        if kind == "IDENT" and text == "while":
            if idx + 1 < limit and toks[idx + 1][0] == "PUNCT" and toks[idx + 1][1] == "(" and (idx + 1) in pairs:
                after_cond = pairs[idx + 1] + 1
                if after_cond < limit and toks[after_cond][0] == "PUNCT" and toks[after_cond][1] == ";":
                    edits.append((toks[after_cond][2], toks[after_cond][3], f"{{ __cm_step({line_no}); }}"))
                    return after_cond + 1
                is_block = after_cond < limit and toks[after_cond][0] == "PUNCT" and toks[after_cond][1] == "{"
                if is_block and pairs.get(after_cond) == after_cond + 1:
                    edits.append((toks[after_cond][3], toks[after_cond][3], f" __cm_step({line_no}); "))
                    return after_cond + 2
                return instrument_stmt(
                    after_cond, limit, scope_lvl, ret_is_void, braceless_branch=not is_block
                )

        # `for (init; cond; inc) <stmt>`
        if kind == "IDENT" and text == "for":
            if idx + 1 < limit and toks[idx + 1][0] == "PUNCT" and toks[idx + 1][1] == "(" and (idx + 1) in pairs:
                paren_open = idx + 1
                paren_close = pairs[paren_open]
                init_semi = find_stmt_semi(paren_open + 1, paren_close)
                for_decls: list[_CDeclVar] = []
                if init_semi is not None:
                    parsed_for = _parse_c_decl_tokens(
                        toks, pairs, paren_open + 1, init_semi, typedef_names, as_param=False
                    )
                    if parsed_for:
                        for_decls = parsed_for
                after_for = paren_close + 1
                if after_for < limit and toks[after_for][0] == "PUNCT" and toks[after_for][1] == ";":
                    edits.append((toks[after_for][2], toks[after_for][3], f"{{ __cm_step({line_no}); }}"))
                    return after_for + 1
                is_block = after_for < limit and toks[after_for][0] == "PUNCT" and toks[after_for][1] == "{"
                if is_block and pairs.get(after_for) == after_for + 1:
                    reg = _format_reg_calls(for_decls, scope_lvl + 1)
                    edits.append(
                        (
                            toks[after_for][3],
                            toks[after_for][3],
                            f" {reg} __cm_step({line_no}); __cm_pop_scope({scope_lvl + 1}); ",
                        )
                    )
                    return after_for + 2
                return instrument_stmt(
                    after_for,
                    limit,
                    scope_lvl,
                    ret_is_void,
                    braceless_branch=not is_block,
                    extra_block_decls=for_decls,
                )

        # `do <stmt> while (...);`
        if kind == "IDENT" and text == "do":
            body_idx = idx + 1
            is_block = body_idx < limit and toks[body_idx][0] == "PUNCT" and toks[body_idx][1] == "{"
            after_body = instrument_stmt(
                body_idx, limit, scope_lvl, ret_is_void, braceless_branch=not is_block
            )
            if after_body < limit and toks[after_body][0] == "IDENT" and toks[after_body][1] == "while":
                semi = find_stmt_semi(after_body + 1, limit)
                if semi is not None:
                    if not braceless_branch:
                        edits.append((toks[semi][3], toks[semi][3], f" __cm_step({toks[after_body][4]});"))
                    return semi + 1
            return after_body

        # `switch (...) { ... }`
        if kind == "IDENT" and text == "switch":
            if idx + 1 < limit and toks[idx + 1][0] == "PUNCT" and toks[idx + 1][1] == "(" and (idx + 1) in pairs:
                after_cond = pairs[idx + 1] + 1
                return instrument_stmt(
                    after_cond, limit, scope_lvl, ret_is_void, braceless_branch=False
                )

        semi_idx = find_stmt_semi(idx, limit)
        if semi_idx is None:
            return limit
        semi_end = toks[semi_idx][3]

        # `return [expr];`
        if kind == "IDENT" and text == "return":
            if semi_idx == idx + 1 or ret_is_void:
                expr_src = source_code[end_off : toks[semi_idx][2]].strip()
                run_expr = f"{expr_src}; " if expr_src else ""
                edits.append(
                    (
                        start_off,
                        semi_end,
                        f"{{ {run_expr}__cm_step({line_no}); __cm_pop_frame(); return; }}",
                    )
                )
            else:
                expr_src = source_code[end_off : toks[semi_idx][2]].strip()
                edits.append(
                    (
                        start_off,
                        semi_end,
                        f"{{ __typeof__(((void)0, ({expr_src}))) __cm_ret = ({expr_src}); "
                        f"__cm_step({line_no}); __cm_pop_frame(); return __cm_ret; }}",
                    )
                )
            return semi_idx + 1

        # `break;` / `continue;`
        if kind == "IDENT" and text in ("break", "continue") and semi_idx == idx + 1:
            edits.append((start_off, semi_end, f"{{ __cm_step({line_no}); {text}; }}"))
            return semi_idx + 1

        # `goto ...;`
        if kind == "IDENT" and text == "goto":
            return semi_idx + 1

        # Local declaration (`int x = 10, *p = &x;`)
        decls = _parse_c_decl_tokens(
            toks, pairs, idx, semi_idx, typedef_names, as_param=False
        )
        if decls is not None:
            if not braceless_branch and len(decls) > 0:
                reg_code = _format_reg_calls(decls, scope_lvl)
                edits.append((semi_end, semi_end, f" {reg_code} __cm_step({line_no});"))
            elif not braceless_branch:
                # Non-empty valid declaration of untracked type still steps if initialized with `=`
                has_eq = any(toks[k][0] == "PUNCT" and toks[k][1] == "=" for k in range(idx, semi_idx))
                if has_eq:
                    edits.append((semi_end, semi_end, f" __cm_step({line_no});"))
            return semi_idx + 1

        # Skip `typedef` / `static` / `extern` / `struct Foo { ... };`
        if kind == "IDENT" and text in ("typedef", "static", "extern", "struct", "union", "enum"):
            return semi_idx + 1

        # Ordinary executable expression statement
        if braceless_branch:
            stmt_src = source_code[start_off:semi_end]
            reg_prefix = (
                f"{_format_reg_calls(extra_block_decls, scope_lvl + 1)} "
                if extra_block_decls
                else ""
            )
            pop_suffix = (
                f" __cm_pop_scope({scope_lvl + 1});" if extra_block_decls else ""
            )
            edits.append(
                (start_off, semi_end, f"{{ {reg_prefix}{stmt_src} __cm_step({line_no});{pop_suffix} }}")
            )
        else:
            edits.append((semi_end, semi_end, f" __cm_step({line_no});"))
        return semi_idx + 1

    def instrument_block(
        open_brace_idx: int,
        close_brace_idx: int,
        scope_lvl: int,
        ret_is_void: bool,
        entry_prefix: str,
        is_func_root: bool,
    ) -> None:
        if entry_prefix:
            open_end = toks[open_brace_idx][3]
            edits.append((open_end, open_end, f" {entry_prefix}"))

        cur = open_brace_idx + 1
        while cur < close_brace_idx:
            nxt = instrument_stmt(
                cur, close_brace_idx, scope_lvl, ret_is_void, braceless_branch=False
            )
            cur = max(nxt, cur + 1)

        close_start = toks[close_brace_idx][2]
        if is_func_root:
            edits.append((close_start, close_start, " __cm_pop_frame(); "))
        else:
            edits.append((close_start, close_start, f" __cm_pop_scope({scope_lvl}); "))

    # Second pass: find top-level function definitions `<ret> <name>(<params>) { ... }`
    idx = 0
    last_top_boundary = 0
    while idx < len(toks):
        kind, text, _, _, _ = toks[idx]
        if kind == "PUNCT" and text == ";":
            idx += 1
            last_top_boundary = idx
            continue
        if kind == "PUNCT" and text == "{" and idx in pairs:
            # Check if `{` is a function body: preceded by `(<params>)` preceded by `IDENT`
            is_func = False
            if idx >= 2 and toks[idx - 1][0] == "PUNCT" and toks[idx - 1][1] == ")":
                paren_open = next(
                    (k for k, v in pairs.items() if v == idx - 1), None
                )
                if (
                    paren_open is not None
                    and paren_open >= last_top_boundary + 1
                    and toks[paren_open - 1][0] == "IDENT"
                ):
                    fn_name = toks[paren_open - 1][1]
                    ret_toks = toks[last_top_boundary : paren_open - 1]
                    if (
                        fn_name not in _C_CONTROL_KEYWORDS
                        and len(ret_toks) > 0
                        and ret_toks[0][1] != "typedef"
                    ):
                        is_func = True
                        ret_is_void = (
                            all(t[1] in (_C_QUALIFIERS | {"void", "static"}) for t in ret_toks)
                            and any(t[1] == "void" for t in ret_toks)
                            and not any(t[0] == "PUNCT" and t[1] == "*" for t in ret_toks)
                        )
                        param_decls: list[_CDeclVar] = []
                        param_segs = _split_top_level_commas(
                            toks, pairs, paren_open + 1, idx - 1
                        )
                        for p_start, p_end in param_segs:
                            if p_end == p_start + 1 and toks[p_start][1] == "void":
                                continue
                            parsed_p = _parse_c_decl_tokens(
                                toks, pairs, p_start, p_end, typedef_names, as_param=True
                            )
                            if parsed_p:
                                param_decls.extend(parsed_p)

                        entry = f'__cm_push_frame("{fn_name}");'
                        if param_decls:
                            entry += " " + _format_reg_calls(param_decls, 1)

                        close_brace = pairs[idx]
                        instrument_block(
                            idx,
                            close_brace,
                            scope_lvl=1,
                            ret_is_void=ret_is_void,
                            entry_prefix=entry,
                            is_func_root=True,
                        )
                        idx = close_brace + 1
                        last_top_boundary = idx
                        continue

            close_brace = pairs[idx]
            idx = close_brace + 1
            continue

        idx += 1

    # Apply non-overlapping edits in reverse offset order
    edits_sorted = sorted(edits, key=lambda e: (e[0], e[1]), reverse=True)
    patched = source_code
    for s_off, e_off, repl in edits_sorted:
        patched = patched[:s_off] + repl + patched[e_off:]

    preamble = _C_TRACE_PREAMBLE_TEMPLATE.replace(
        "__MAX_STEPS_PLACEHOLDER__", str(int(max_steps))
    )
    return preamble + "\n" + patched


_HOST_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[\\/][^\s:\"]+[\\/]|/(?:tmp|workspace|src|var|private)(?:/[^\s:\"]+)*?/)(main\.(?:c|py)|instrumented\.c)"
)


def _scrub_trace_error(stderr: str | None) -> str | None:
    if not stderr:
        return None
    cleaned = _HOST_PATH_RE.sub(
        lambda m: "main.c" if m.group(1).endswith(".c") else "main.py",
        stderr,
    )
    cleaned = cleaned.replace("instrumented.c", "main.c").strip()
    return cleaned or None


def _build_steps_with_diffs(raw_steps: list[dict[str, object]]) -> list[TraceStep]:
    """Convert raw step dicts into TraceStep DTOs with deterministic `changed` flags."""
    prev_state: dict[tuple[int, str, str], tuple[str, str | None]] = {}
    out_steps: list[TraceStep] = []

    for idx, raw in enumerate(raw_steps):
        cur_state: dict[tuple[int, str, str], tuple[str, str | None]] = {}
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

                state_key = (f_idx, fn_name, v_name)
                changed = prev_state.get(state_key) != (v_val, v_pts)
                cur_state[state_key] = (v_val, v_pts)

                vars_out.append(
                    TraceVariable(
                        name=v_name,
                        type_name=v_type,
                        value=v_val,
                        address=v_addr,
                        points_to=v_pts,
                        changed=changed,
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
            )
        )

    return out_steps


def _parse_c_trace_jsonl(
    jsonl_text: str, stdout_bytes: bytes, max_steps: int
) -> tuple[list[dict[str, object]], bool]:
    """Parse flushed C trace JSONL lines and slice cumulative stdout offsets."""
    raw_steps: list[dict[str, object]] = []
    truncated = False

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
        if ev == "truncated":
            truncated = True
            break
        if ev == "step":
            if len(raw_steps) >= max_steps:
                truncated = True
                break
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
                }
            )

    return raw_steps, truncated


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
        classified_error_tag=classified_tag,
        truncated=truncated,
        steps=steps,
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


def _build_docker_trace_script(
    language: Language, max_steps: int, time_limit_ms: int
) -> str:
    time_limit_sec = max(0.5, time_limit_ms / 1000.0)
    return f"""#!/bin/sh
cp /src/* /workspace/
cd /workspace || exit 1

python3 - <<'CODEMON_TRACE_EOF'
import json
import subprocess

LANGUAGE = {language!r}
MAX_STEPS = {int(max_steps)}
TIME_LIMIT_SEC = {time_limit_sec!r}

def read_text(path: str, cap: int = 16384) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(cap)
    except OSError:
        return ""

def read_bytes(path: str, cap: int = 65536) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read(cap)
    except OSError:
        return b""

if LANGUAGE == "python":
    with open("drv_out.txt", "wb") as out_f, open("drv_err.txt", "wb") as err_f:
        proc = subprocess.run(
            ["timeout", f"{{TIME_LIMIT_SEC}}s", "python3", "-I", "trace_driver.py", str(MAX_STEPS)],
            stdout=out_f,
            stderr=err_f,
        )
    if proc.returncode == 124:
        print(json.dumps({{
            "status": "timeout",
            "exit_code": 124,
            "error_message": "Execution timed out while tracing",
            "truncated": True,
            "steps": [],
        }}))
    else:
        raw = read_text("drv_out.txt", 262144).strip()
        lines = [ln for ln in raw.splitlines() if ln.strip()]
        if lines:
            print(lines[-1])
        else:
            print(json.dumps({{
                "status": "runtime_error",
                "exit_code": proc.returncode or 1,
                "error_message": read_text("drv_err.txt") or "Python trace exited unexpectedly",
                "truncated": False,
                "steps": [],
            }}))
else:
    with open("compile_err.txt", "wb") as err_f:
        chk = subprocess.run(
            ["timeout", "10s", "gcc", "-O0", "-std=c17", "-fsyntax-only", "main.c"],
            stdout=subprocess.DEVNULL,
            stderr=err_f,
        )
    if chk.returncode != 0:
        print(json.dumps({{
            "status": "compile_error",
            "exit_code": chk.returncode,
            "error_message": read_text("compile_err.txt"),
            "truncated": False,
            "steps": [],
        }}))
        raise SystemExit(0)

    comp = subprocess.run(
        ["timeout", "10s", "gcc", "-O0", "-std=c17", "-w", "instrumented.c", "-o", "main_trace"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if comp.returncode != 0:
        with open("compile_err.txt", "wb") as err_f:
            comp_raw = subprocess.run(
                ["timeout", "10s", "gcc", "-O0", "-std=c17", "main.c", "-o", "main_trace"],
                stdout=subprocess.DEVNULL,
                stderr=err_f,
            )
        if comp_raw.returncode != 0:
            print(json.dumps({{
                "status": "compile_error",
                "exit_code": comp_raw.returncode,
                "error_message": read_text("compile_err.txt"),
                "truncated": False,
                "steps": [],
            }}))
            raise SystemExit(0)

    with open("input.txt", "rb") as in_f, open("out_trace.txt", "wb") as out_f, open("err_trace.txt", "wb") as err_f:
        run_proc = subprocess.run(
            ["timeout", f"{{TIME_LIMIT_SEC}}s", "./main_trace"],
            stdin=in_f,
            stdout=out_f,
            stderr=err_f,
        )

    print(json.dumps({{
        "c_raw": True,
        "exit_code": run_proc.returncode,
        "timed_out": run_proc.returncode == 124,
        "stderr": read_text("err_trace.txt"),
        "trace_jsonl": read_text("__codemon_trace.jsonl", 262144),
        "stdout_b64": read_bytes("out_trace.txt", 32768).decode("latin1"),
    }}))
CODEMON_TRACE_EOF
"""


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

    steps_raw, truncated = _parse_c_trace_jsonl(trace_jsonl, stdout_bytes, max_steps)

    if timed_out:
        return {
            "status": "timeout",
            "exit_code": 124,
            "error_message": "Execution timed out",
            "truncated": True,
            "steps": steps_raw,
        }
    if exit_code != 0:
        err_msg = _normalize_crash_stderr(exit_code, stderr_text) or f"Process exited with code {exit_code}"
        return {
            "status": "runtime_error",
            "exit_code": exit_code,
            "error_message": err_msg,
            "truncated": truncated,
            "steps": steps_raw,
        }
    return {
        "status": "ok",
        "exit_code": 0,
        "error_message": None,
        "truncated": truncated,
        "steps": steps_raw,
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
    else:
        files["main.c"] = code
        files["instrumented.c"] = _instrument_c_trace(code, max_steps=max_steps)

    wall_timeout = 15.0 + time_limit_ms / 1000.0
    raw_report = _run_docker_json(
        files=files,
        entry_script_name="run_trace.sh",
        wall_timeout=wall_timeout,
        memory_limit_mb=memory_limit_mb,
        max_stdout_bytes=settings.SANDBOX_MAX_OUTPUT_CHARS * 20,
    )
    unpacked = _unpack_c_raw_report(raw_report, max_steps)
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

        gcc_bin = shutil.which("gcc")
        if gcc_bin is None:
            raise SandboxInfraError("gcc is not available on PATH for local C trace")

        (tmp_path / "main.c").write_text(code, encoding="utf-8", newline="\n")
        chk = subprocess.run(
            [gcc_bin, "-O0", "-std=c17", "-fsyntax-only", "main.c"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10.0,
            check=False,
        )
        if chk.returncode != 0:
            return _finalize_trace_report(
                "c",
                {
                    "status": "compile_error",
                    "exit_code": chk.returncode,
                    "error_message": chk.stderr,
                    "truncated": False,
                    "steps": [],
                },
                max_steps,
            )

        instrumented = _instrument_c_trace(code, max_steps=max_steps)
        (tmp_path / "instrumented.c").write_text(
            instrumented, encoding="utf-8", newline="\n"
        )
        exe_name = "main_trace.exe" if os.name == "nt" else "main_trace"
        exe_path = tmp_path / exe_name

        comp = subprocess.run(
            [gcc_bin, "-O0", "-std=c17", "-w", "instrumented.c", "-o", exe_name],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10.0,
            check=False,
        )
        if comp.returncode != 0:
            comp_raw = subprocess.run(
                [gcc_bin, "-O0", "-std=c17", "main.c", "-o", exe_name],
                cwd=tmp_path,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10.0,
                check=False,
            )
            if comp_raw.returncode != 0:
                return _finalize_trace_report(
                    "c",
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
        return _finalize_trace_report("c", unpacked, max_steps)


async def trace_code(
    language: Language,
    code: str,
    stdin: str = "",
    max_steps: int = 30,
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
