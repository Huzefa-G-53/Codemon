"""Container driver scripts and Python sys.settrace templates for sandbox tracing."""

from app.services.domain_types import Language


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


_PRIMITIVE_TYPES = (int, float, str, bytes, bool, list, dict, set, tuple, type(None))
_SCALAR_TYPES = (int, float, str, bytes, bool, type(None))


def _is_user_obj(val) -> bool:
    if isinstance(val, _PRIMITIVE_TYPES) or isinstance(val, _SKIP_TYPES) or val is _TraceLimitReached:
        return False
    return hasattr(val, "__dict__") and isinstance(getattr(val, "__dict__", None), dict)


def _format_py_value(val, user_objs, depth=0):
    \"\"\"Return (formatted_str, unsupported_bool) while collecting nested user objects for heap_blocks.\"\"\"
    if val is None:
        return "None", False
    if isinstance(val, _SCALAR_TYPES):
        try:
            return _repr.repr(val), False
        except Exception:
            return "not visualized yet", True
    if _is_user_obj(val):
        user_objs.append(val)
        return hex(id(val)), False
    if isinstance(val, (list, tuple, set)):
        if depth >= 3:
            return "[...]" if isinstance(val, list) else ("(...)" if isinstance(val, tuple) else "{...}"), False
        items = list(val)
        parts = []
        for elem in items[:8]:
            estr, e_unsup = _format_py_value(elem, user_objs, depth + 1)
            parts.append("..." if e_unsup else estr)
        if len(items) > 8:
            parts.append("...")
        inner = ", ".join(parts)
        if isinstance(val, list):
            return f"[{inner}]", False
        if isinstance(val, tuple):
            return f"({inner}{',' if len(items) == 1 else ''})", False
        return (f"{{{inner}}}" if items else "set()"), False
    if isinstance(val, dict):
        if depth >= 3:
            return "{...}", False
        items = list(val.items())
        parts = []
        for dk, dv in items[:8]:
            kstr, k_unsup = _format_py_value(dk, user_objs, depth + 1)
            vstr, v_unsup = _format_py_value(dv, user_objs, depth + 1)
            parts.append(f"{'...' if k_unsup else kstr}: {'...' if v_unsup else vstr}")
        if len(items) > 8:
            parts.append("...")
        return "{" + ", ".join(parts) + "}", False
    return "not visualized yet", True


def _serialize_py_heap(root_objs, line_no):
    visited = set()
    queue = []
    heap_blocks = []

    def _enqueue(o):
        oid = id(o)
        if oid not in visited and len(visited) < 64:
            visited.add(oid)
            queue.append(o)

    for obj in root_objs:
        _enqueue(obj)

    while queue:
        obj = queue.pop(0)
        oid = id(obj)
        addr = hex(oid)
        tname = type(obj).__name__
        fields = []
        raw_dict = getattr(obj, "__dict__", None)
        if isinstance(raw_dict, dict):
            for fname, fval in list(raw_dict.items())[:12]:
                if str(fname).startswith("__"):
                    continue
                ftname = type(fval).__name__
                if fval is None:
                    fields.append({"name": str(fname), "type_name": ftname, "value": "NULL", "points_to": "NULL"})
                elif _is_user_obj(fval):
                    faddr = hex(id(fval))
                    fields.append({"name": str(fname), "type_name": ftname, "value": faddr, "points_to": faddr})
                    _enqueue(fval)
                else:
                    nested_objs = []
                    fvstr, _ = _format_py_value(fval, nested_objs, depth=1)
                    for no in nested_objs:
                        _enqueue(no)
                    pts = hex(id(nested_objs[0])) if len(nested_objs) == 1 and isinstance(fval, (list, tuple)) and len(fval) == 1 else None
                    fields.append({"name": str(fname), "type_name": ftname, "value": fvstr, "points_to": pts})
        heap_blocks.append({
            "address": addr,
            "size_bytes": 16 + len(fields) * 8,
            "type_label": tname,
            "alloc_line": int(line_no),
            "freed": False,
            "freed_line": None,
            "leaked": False,
            "preview": tname,
            "fields": fields,
        })
    return heap_blocks


def _snapshot_frames(top_frame, line_no=1):
    user_frames = _collect_user_frames(top_frame)
    user_objs = []
    out_frames = []
    for fr in user_frames:
        vars_out = []
        for k, v in fr.f_locals.items():
            if not _is_trackable(k, v):
                continue
            tname = type(v).__name__
            addr = hex(id(v))
            points_to = None
            unsupported = False
            if _is_user_obj(v):
                user_objs.append(v)
                vstr = addr
                points_to = addr
            else:
                vstr, unsupported = _format_py_value(v, user_objs, depth=0)
                if unsupported:
                    addr = None
                    points_to = None
            vars_out.append({
                "name": str(k),
                "type_name": tname,
                "value": vstr,
                "address": addr,
                "points_to": points_to,
                "unsupported": unsupported,
            })
        out_frames.append({
            "function": fr.f_code.co_name,
            "variables": vars_out,
        })
    return out_frames, _serialize_py_heap(user_objs, line_no)


def _emit_step(frame, lineno: int, force: bool = False) -> None:
    global truncated
    if not force and len(steps) >= MAX_STEPS:
        truncated = True
        raise _TraceLimitReached()
    frames_snap, heap_snap = _snapshot_frames(frame, lineno)
    steps.append({
        "line": int(lineno),
        "function": frame.f_code.co_name,
        "frames": frames_snap,
        "stdout": stdout_buf.getvalue()[:MAX_STDOUT],
        "heap_blocks": heap_snap,
    })


last_exc_val = None


def _tracer(frame, event, arg):
    global last_exc_val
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
        exc_type, exc_val, _ = arg
        if exc_type is not _TraceLimitReached:
            pending.pop(fid, None)
            if exc_val is not last_exc_val:
                last_exc_val = exc_val
                _emit_step(frame, frame.f_lineno, force=True)
        return _tracer
    return _tracer


status = "ok"
exit_code = 0
error_message = None
error_line = None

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
    if user_tb:
        error_line = int(user_tb[-1].lineno)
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
    "error_line": error_line,
    "truncated": truncated,
    "steps": steps,
}))
"""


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
        raw = read_text("drv_out.txt", 1048576).strip()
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
elif LANGUAGE == "java":
    with open("compile_err.txt", "wb") as err_f:
        chk = subprocess.run(
            ["timeout", "15s", "javac", "-d", "/tmp/chk", "Main_raw.java"],
            stdout=subprocess.DEVNULL,
            stderr=err_f,
        )
    if chk.returncode != 0:
        print(json.dumps({{
            "status": "compile_error",
            "exit_code": chk.returncode,
            "error_message": read_text("compile_err.txt").replace("Main_raw.java", "Main.java"),
            "truncated": False,
            "steps": [],
        }}))
        raise SystemExit(0)

    comp = subprocess.run(
        ["timeout", "15s", "javac", "-d", "/workspace", "Main.java"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if comp.returncode != 0:
        with open("compile_err.txt", "wb") as err_f:
            comp_raw = subprocess.run(
                ["timeout", "15s", "javac", "-d", "/workspace", "Main_raw.java"],
                stdout=subprocess.DEVNULL,
                stderr=err_f,
            )
        if comp_raw.returncode != 0:
            print(json.dumps({{
                "status": "compile_error",
                "exit_code": comp_raw.returncode,
                "error_message": read_text("compile_err.txt").replace("Main_raw.java", "Main.java"),
                "truncated": False,
                "steps": [],
            }}))
            raise SystemExit(0)

    java_timeout = TIME_LIMIT_SEC + 3.0
    with open("input.txt", "rb") as in_f, open("out_trace.txt", "wb") as out_f, open("err_trace.txt", "wb") as err_f:
        run_proc = subprocess.run(
            ["timeout", f"{{java_timeout}}s", "java", "-XX:+UseSerialGC", "-XX:MaxMetaspaceSize=64m", "-Xmx192m", "-cp", "/workspace", "Main"],
            stdin=in_f,
            stdout=out_f,
            stderr=err_f,
        )

    print(json.dumps({{
        "c_raw": True,
        "exit_code": run_proc.returncode,
        "timed_out": run_proc.returncode == 124,
        "stderr": read_text("err_trace.txt"),
        "trace_jsonl": read_text("__codemon_trace.jsonl", 1048576),
        "stdout_b64": read_bytes("out_trace.txt", 32768).decode("latin1"),
    }}))
else:
    compiler = "g++" if LANGUAGE == "cpp" else "gcc"
    std_flag = "-std=c++20" if LANGUAGE == "cpp" else "-std=c17"
    src_file = "main.cpp" if LANGUAGE == "cpp" else "main.c"
    inst_file = "instrumented.cpp" if LANGUAGE == "cpp" else "instrumented.c"
    with open("compile_err.txt", "wb") as err_f:
        chk = subprocess.run(
            ["timeout", "10s", compiler, "-O0", std_flag, "-fsyntax-only", src_file],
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
        ["timeout", "10s", compiler, "-O0", std_flag, "-w", inst_file, "-o", "main_trace"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if comp.returncode != 0:
        with open("compile_err.txt", "wb") as err_f:
            comp_raw = subprocess.run(
                ["timeout", "10s", compiler, "-O0", std_flag, src_file, "-o", "main_trace"],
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
        "trace_jsonl": read_text("__codemon_trace.jsonl", 1048576),
        "stdout_b64": read_bytes("out_trace.txt", 32768).decode("latin1"),
    }}))
CODEMON_TRACE_EOF
"""
