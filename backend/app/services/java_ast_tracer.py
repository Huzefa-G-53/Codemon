"""AST-based Java 17 trace instrumenter using tree-sitter-java with object/heap runtime."""

from __future__ import annotations

import tree_sitter_java as tsjava
from tree_sitter import Language as TsLanguage, Node, Parser

_JAVA_LANGUAGE = TsLanguage(tsjava.language())
_PARSER = Parser(_JAVA_LANGUAGE)

_JAVA_TRACER_CLASS = r"""
final class __CmTracer {
    private static final int MAX_STEPS = __MAX_STEPS_PLACEHOLDER__;
    private static final int MAX_HEAP = 64;
    private static final int MAX_STDOUT = 2048;

    private static final class VarSlot {
        final String name;
        final String typeName;
        Object value;
        final int scopeLvl;

        VarSlot(String name, String typeName, Object value, int scopeLvl) {
            this.name = name;
            this.typeName = typeName;
            this.value = value;
            this.scopeLvl = scopeLvl;
        }
    }

    private static final class Frame {
        final String function;
        final java.util.LinkedHashMap<String, VarSlot> vars = new java.util.LinkedHashMap<>();

        Frame(String function) {
            this.function = function;
        }
    }

    private static final java.util.ArrayList<Frame> frames = new java.util.ArrayList<>();
    private static final java.util.IdentityHashMap<Object, Integer> allocLines = new java.util.IdentityHashMap<>();
    private static java.io.PrintWriter writer = null;
    private static java.io.ByteArrayOutputStream stdoutCapture = null;
    private static int stepCount = 0;
    private static int currentLine = 1;
    private static boolean initialized = false;

    private static void ensureInit() {
        if (initialized) return;
        initialized = true;
        try {
            writer = new java.io.PrintWriter(
                new java.io.OutputStreamWriter(
                    new java.io.FileOutputStream("__codemon_trace.jsonl", false),
                    java.nio.charset.StandardCharsets.UTF_8
                ),
                true
            );
            final java.io.PrintStream origOut = System.out;
            stdoutCapture = new java.io.ByteArrayOutputStream();
            System.setOut(new java.io.PrintStream(new java.io.OutputStream() {
                @Override
                public void write(int b) {
                    origOut.write(b);
                    if (stdoutCapture.size() < MAX_STDOUT) stdoutCapture.write(b);
                }
                @Override
                public void write(byte[] b, int off, int len) {
                    origOut.write(b, off, len);
                    int rem = MAX_STDOUT - stdoutCapture.size();
                    if (rem > 0) stdoutCapture.write(b, off, Math.min(len, rem));
                }
                @Override
                public void flush() {
                    origOut.flush();
                }
            }, true));
        } catch (Throwable ignored) {
        }
    }

    static void enter(String fn, int line) {
        ensureInit();
        currentLine = line;
        frames.add(new Frame(fn));
    }

    static void exit() {
        if (!frames.isEmpty()) {
            frames.remove(frames.size() - 1);
        }
        if (frames.isEmpty() && writer != null) {
            writer.flush();
        }
    }

    static void set(String name, String typeName, Object value, int scopeLvl) {
        ensureInit();
        if (frames.isEmpty()) return;
        Frame top = frames.get(frames.size() - 1);
        top.vars.put(name, new VarSlot(name, typeName, value, scopeLvl));
        if (value != null && isHeapObject(value, typeName)) {
            if (!allocLines.containsKey(value)) {
                allocLines.put(value, currentLine);
            }
        }
    }

    static void popScope(int scopeLvl) {
        if (frames.isEmpty()) return;
        Frame top = frames.get(frames.size() - 1);
        java.util.Iterator<java.util.Map.Entry<String, VarSlot>> it = top.vars.entrySet().iterator();
        while (it.hasNext()) {
            if (it.next().getValue().scopeLvl >= scopeLvl) {
                it.remove();
            }
        }
    }

    private static boolean isPrimitiveTypeName(String t) {
        return "int".equals(t) || "long".equals(t) || "double".equals(t)
            || "float".equals(t) || "boolean".equals(t) || "char".equals(t)
            || "short".equals(t) || "byte".equals(t);
    }

    private static boolean isUserObject(Object obj) {
        if (obj == null) return false;
        Class<?> cls = obj.getClass();
        if (cls.isArray()) return false;
        String cname = cls.getName();
        return !cname.startsWith("java.")
            && !cname.startsWith("javax.")
            && !cname.startsWith("sun.")
            && !cname.startsWith("jdk.");
    }

    private static boolean isHeapObject(Object obj, String typeName) {
        if (obj == null) return false;
        if (isPrimitiveTypeName(typeName)) return false;
        if (obj instanceof String) return false;
        return obj.getClass().isArray() || isUserObject(obj);
    }

    private static String hexAddr(Object obj) {
        return String.format("0x%08x", System.identityHashCode(obj));
    }

    private static String escapeJson(String s) {
        if (s == null) return "null";
        StringBuilder sb = new StringBuilder(s.length() + 2);
        sb.append('"');
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c == '"') sb.append("\\\"");
            else if (c == '\\') sb.append("\\\\");
            else if (c == '\n') sb.append("\\n");
            else if (c == '\r') sb.append("\\r");
            else if (c == '\t') sb.append("\\t");
            else if (c < 0x20 || c >= 0x7f) sb.append(String.format("\\u%04x", (int) c));
            else sb.append(c);
        }
        sb.append('"');
        return sb.toString();
    }

    private static String formatArrayPreview(Object arr) {
        return formatArrayPreview(arr, 0);
    }

    private static String formatArrayPreview(Object arr, int depth) {
        if (depth >= 4) return "[...]";
        int len = java.lang.reflect.Array.getLength(arr);
        int show = Math.min(len, 8);
        StringBuilder sb = new StringBuilder("[");
        for (int i = 0; i < show; i++) {
            if (i > 0) sb.append(", ");
            Object elem = java.lang.reflect.Array.get(arr, i);
            if (elem == null) sb.append("NULL");
            else if (elem.getClass().isArray()) sb.append(formatArrayPreview(elem, depth + 1));
            else if (elem instanceof String) sb.append('"').append(elem).append('"');
            else if (elem instanceof Character) sb.append('\'').append(elem).append('\'');
            else if (isUserObject(elem)) sb.append(hexAddr(elem));
            else sb.append(elem);
        }
        if (len > show) sb.append(", ...");
        sb.append(']');
        return sb.toString();
    }

    private static int arraySizeBytes(Object arr) {
        int len = java.lang.reflect.Array.getLength(arr);
        Class<?> ct = arr.getClass().getComponentType();
        int esz = 8;
        if (ct == int.class || ct == float.class) esz = 4;
        else if (ct == long.class || ct == double.class) esz = 8;
        else if (ct == char.class || ct == short.class) esz = 2;
        else if (ct == byte.class || ct == boolean.class) esz = 1;
        return 16 + len * esz;
    }

    private static String serializeObjectFields(
        Object obj,
        java.util.ArrayDeque<Object> queue,
        java.util.HashSet<Integer> visitedIds
    ) {
        StringBuilder sb = new StringBuilder("[");
        boolean first = true;
        java.lang.reflect.Field[] fields = obj.getClass().getDeclaredFields();
        for (java.lang.reflect.Field f : fields) {
            int mods = f.getModifiers();
            if (java.lang.reflect.Modifier.isStatic(mods) || f.isSynthetic()) continue;
            try {
                f.setAccessible(true);
                Object fv = f.get(obj);
                String fname = f.getName();
                Class<?> ft = f.getType();
                String ftype = ft.getSimpleName();
                String valStr;
                String pts = null;
                if (ft.isPrimitive()) {
                    if (fv instanceof Character) valStr = "'" + fv + "'";
                    else valStr = String.valueOf(fv);
                } else if (fv == null) {
                    valStr = "NULL";
                    pts = "NULL";
                } else if (fv instanceof String) {
                    valStr = "\"" + fv + "\"";
                } else if (fv.getClass().isArray()) {
                    String addr = hexAddr(fv);
                    valStr = formatArrayPreview(fv);
                    pts = addr;
                    if (!allocLines.containsKey(fv)) allocLines.put(fv, currentLine);
                    int fid = System.identityHashCode(fv);
                    if (!visitedIds.contains(fid) && visitedIds.size() < MAX_HEAP) {
                        visitedIds.add(fid);
                        queue.add(fv);
                    }
                } else if (isUserObject(fv)) {
                    String addr = hexAddr(fv);
                    valStr = addr;
                    pts = addr;
                    if (!allocLines.containsKey(fv)) allocLines.put(fv, currentLine);
                    int fid = System.identityHashCode(fv);
                    if (!visitedIds.contains(fid) && visitedIds.size() < MAX_HEAP) {
                        visitedIds.add(fid);
                        queue.add(fv);
                    }
                } else {
                    valStr = String.valueOf(fv);
                }
                if (!first) sb.append(',');
                first = false;
                sb.append("{\"name\":").append(escapeJson(fname))
                  .append(",\"type_name\":").append(escapeJson(ftype))
                  .append(",\"value\":").append(escapeJson(valStr))
                  .append(",\"points_to\":").append(pts != null ? escapeJson(pts) : "null")
                  .append('}');
            } catch (Throwable ignored) {
            }
        }
        sb.append(']');
        return sb.toString();
    }

    static void step(int line) {
        ensureInit();
        currentLine = line;
        if (writer == null) return;
        if (stepCount >= MAX_STEPS) {
            writer.println("{\"event\":\"truncated\"}");
            writer.flush();
            System.exit(0);
        }
        stepCount++;
        System.out.flush();
        String curFn = frames.isEmpty() ? "main" : frames.get(frames.size() - 1).function;
        String cumStdout = stdoutCapture != null
            ? new String(stdoutCapture.toByteArray(), java.nio.charset.StandardCharsets.UTF_8)
            : "";

        java.util.ArrayDeque<Object> heapQueue = new java.util.ArrayDeque<>();
        java.util.HashSet<Integer> visitedIds = new java.util.HashSet<>();

        StringBuilder sb = new StringBuilder(512);
        sb.append("{\"event\":\"step\",\"line\":").append(line)
          .append(",\"function\":").append(escapeJson(curFn))
          .append(",\"stdout\":").append(escapeJson(cumStdout))
          .append(",\"frames\":[");

        for (int f = 0; f < frames.size(); f++) {
            if (f > 0) sb.append(',');
            Frame fr = frames.get(f);
            sb.append("{\"function\":").append(escapeJson(fr.function)).append(",\"variables\":[");
            int vi = 0;
            for (VarSlot v : fr.vars.values()) {
                if (vi > 0) sb.append(',');
                vi++;
                String valStr;
                String addrStr = null;
                String ptsStr = null;
                String fieldsJson = "[]";
                Object val = v.value;

                if (isPrimitiveTypeName(v.typeName)) {
                    if (val instanceof Character) valStr = "'" + val + "'";
                    else valStr = String.valueOf(val);
                } else if (val == null) {
                    valStr = "NULL";
                    ptsStr = "NULL";
                } else if (val instanceof String) {
                    valStr = "\"" + val + "\"";
                    addrStr = hexAddr(val);
                } else if (val.getClass().isArray()) {
                    String h = hexAddr(val);
                    valStr = formatArrayPreview(val);
                    addrStr = h;
                    ptsStr = h;
                    if (!allocLines.containsKey(val)) allocLines.put(val, line);
                    int vid = System.identityHashCode(val);
                    if (!visitedIds.contains(vid) && visitedIds.size() < MAX_HEAP) {
                        visitedIds.add(vid);
                        heapQueue.add(val);
                    }
                } else if (isUserObject(val)) {
                    String h = hexAddr(val);
                    valStr = h;
                    addrStr = h;
                    ptsStr = h;
                    if (!allocLines.containsKey(val)) allocLines.put(val, line);
                    int vid = System.identityHashCode(val);
                    if (!visitedIds.contains(vid) && visitedIds.size() < MAX_HEAP) {
                        visitedIds.add(vid);
                        heapQueue.add(val);
                    }
                    fieldsJson = serializeObjectFields(val, heapQueue, visitedIds);
                } else {
                    valStr = String.valueOf(val);
                    addrStr = hexAddr(val);
                }

                sb.append("{\"name\":").append(escapeJson(v.name))
                  .append(",\"type_name\":").append(escapeJson(v.typeName))
                  .append(",\"value\":").append(escapeJson(valStr))
                  .append(",\"address\":").append(addrStr != null ? escapeJson(addrStr) : "null")
                  .append(",\"points_to\":").append(ptsStr != null ? escapeJson(ptsStr) : "null")
                  .append(",\"fields\":").append(fieldsJson)
                  .append('}');
            }
            sb.append("]}");
        }

        sb.append("],\"heap_blocks\":[");
        boolean firstBlk = true;
        while (!heapQueue.isEmpty()) {
            Object obj = heapQueue.poll();
            if (!firstBlk) sb.append(',');
            firstBlk = false;
            String addr = hexAddr(obj);
            int allocLine = allocLines.getOrDefault(obj, line);
            if (obj.getClass().isArray()) {
                String tlabel = obj.getClass().getComponentType().getSimpleName() + "[]";
                String preview = formatArrayPreview(obj);
                int sz = arraySizeBytes(obj);
                sb.append("{\"address\":").append(escapeJson(addr))
                  .append(",\"size_bytes\":").append(sz)
                  .append(",\"type_label\":").append(escapeJson(tlabel))
                  .append(",\"alloc_line\":").append(allocLine)
                  .append(",\"freed\":false,\"freed_line\":null,\"leaked\":false")
                  .append(",\"preview\":").append(escapeJson(preview))
                  .append(",\"fields\":[]}");
            } else {
                String tlabel = obj.getClass().getSimpleName();
                String fieldsJson = serializeObjectFields(obj, heapQueue, visitedIds);
                int fcount = 0;
                for (java.lang.reflect.Field f : obj.getClass().getDeclaredFields()) {
                    if (!java.lang.reflect.Modifier.isStatic(f.getModifiers()) && !f.isSynthetic()) fcount++;
                }
                int sz = 16 + fcount * 8;
                sb.append("{\"address\":").append(escapeJson(addr))
                  .append(",\"size_bytes\":").append(sz)
                  .append(",\"type_label\":").append(escapeJson(tlabel))
                  .append(",\"alloc_line\":").append(allocLine)
                  .append(",\"freed\":false,\"freed_line\":null,\"leaked\":false")
                  .append(",\"preview\":").append(escapeJson(tlabel))
                  .append(",\"fields\":").append(fieldsJson).append('}');
            }
        }
        sb.append("]}");
        writer.println(sb.toString());
        writer.flush();
    }
}
"""


def _text(node: Node, src: bytes) -> str:
    return src[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _js_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _ends_with_terminator(stmt: Node) -> bool:
    if stmt.type in ("return_statement", "throw_statement", "break_statement", "continue_statement"):
        return True
    if stmt.type == "block" and stmt.named_children:
        last = stmt.named_children[-1]
        return _ends_with_terminator(last)
    return False


def _collect_assigned_var_names(node: Node, src: bytes) -> list[str]:
    names: list[str] = []

    def _walk(n: Node) -> None:
        if n.type == "assignment_expression":
            lhs = n.child_by_field_name("left")
            if lhs is not None and lhs.type == "identifier":
                names.append(_text(lhs, src))
        elif n.type == "update_expression":
            for ch in n.named_children:
                if ch.type == "identifier":
                    names.append(_text(ch, src))
        for ch in n.named_children:
            _walk(ch)

    _walk(node)
    return names


def instrument_java_trace(code: str, max_steps: int = 120) -> str:
    """Parse Java source with tree-sitter-java and inject __CmTracer frame & heap tracing."""
    bounded_steps = max(1, min(int(max_steps), 250))
    src = code.encode("utf-8")
    tree = _PARSER.parse(src)
    root = tree.root_node

    # Track variable (type_name, scope_lvl) within the current method
    var_env: dict[str, tuple[str, int]] = {}

    def _emit_decl_sets(decl: Node, scope_lvl: int) -> list[str]:
        type_n = decl.child_by_field_name("type")
        type_str = _text(type_n, src).strip() if type_n is not None else "Object"
        sets: list[str] = []
        for ch in decl.named_children:
            if ch.type == "variable_declarator":
                name_n = ch.child_by_field_name("name")
                val_n = ch.child_by_field_name("value")
                if name_n is not None:
                    vname = _text(name_n, src).strip()
                    var_env[vname] = (type_str, scope_lvl)
                    if val_n is not None:
                        sets.append(
                            f'__CmTracer.set("{_js_escape(vname)}", "{_js_escape(type_str)}", {vname}, {scope_lvl});'
                        )
        return sets

    def _emit_stmt_as_block(stmt: Node, scope_lvl: int) -> str:
        if stmt.type == "block":
            return _emit_block(stmt, scope_lvl)
        inner = _emit_statement(stmt, scope_lvl)
        if _ends_with_terminator(stmt):
            return f"{{\n{inner}\n}}"
        return f"{{\n{inner}\n__CmTracer.popScope({scope_lvl});\n}}"

    def _emit_block_inner(block: Node, scope_lvl: int) -> str:
        parts: list[str] = []
        for ch in block.named_children:
            if ch.type in ("line_comment", "block_comment"):
                continue
            parts.append(_emit_statement(ch, scope_lvl))
        return "\n".join(parts)

    def _emit_block(block: Node, scope_lvl: int) -> str:
        inner = _emit_block_inner(block, scope_lvl)
        if _ends_with_terminator(block):
            return f"{{\n{inner}\n}}"
        return f"{{\n{inner}\n__CmTracer.popScope({scope_lvl});\n}}"

    def _emit_statement(stmt: Node, scope_lvl: int) -> str:
        stype = stmt.type
        end_line = stmt.end_point[0] + 1
        start_line = stmt.start_point[0] + 1

        if stype == "block":
            return _emit_block(stmt, scope_lvl + 1)

        if stype == "local_variable_declaration":
            raw_txt = _text(stmt, src)
            sets = _emit_decl_sets(stmt, scope_lvl)
            return "\n".join([raw_txt, *sets, f"__CmTracer.step({end_line});"])

        if stype == "expression_statement":
            raw_txt = _text(stmt, src)
            updates: list[str] = []
            seen: set[str] = set()
            for vname in _collect_assigned_var_names(stmt, src):
                if vname in var_env and vname not in seen:
                    seen.add(vname)
                    tname, sc = var_env[vname]
                    updates.append(
                        f'__CmTracer.set("{_js_escape(vname)}", "{_js_escape(tname)}", {vname}, {sc});'
                    )
            return "\n".join([raw_txt, *updates, f"__CmTracer.step({end_line});"])

        if stype == "return_statement":
            raw_txt = _text(stmt, src)
            return f"__CmTracer.step({start_line});\n{raw_txt}"

        if stype == "if_statement":
            cond = stmt.child_by_field_name("condition")
            cons = stmt.child_by_field_name("consequence")
            alt = stmt.child_by_field_name("alternative")
            cond_txt = _text(cond, src) if cond else "(true)"
            out = f"if {cond_txt} {_emit_stmt_as_block(cons, scope_lvl + 1)}" if cons else ""
            if alt is not None:
                if alt.type == "if_statement":
                    out += f" else {_emit_statement(alt, scope_lvl)}"
                else:
                    out += f" else {_emit_stmt_as_block(alt, scope_lvl + 1)}"
            return out

        if stype == "while_statement":
            cond = stmt.child_by_field_name("condition")
            body = stmt.child_by_field_name("body")
            cond_txt = _text(cond, src) if cond else "(true)"
            body_txt = _emit_stmt_as_block(body, scope_lvl + 1) if body else "{}"
            return f"while {cond_txt} {body_txt}"

        if stype == "do_statement":
            body = stmt.child_by_field_name("body")
            cond = stmt.child_by_field_name("condition")
            cond_txt = _text(cond, src) if cond else "(false)"
            body_txt = _emit_stmt_as_block(body, scope_lvl + 1) if body else "{}"
            return f"do {body_txt} while {cond_txt};"

        if stype == "for_statement":
            body_n = stmt.child_by_field_name("body")
            header = (
                src[stmt.start_byte : body_n.start_byte].decode("utf-8", errors="replace")
                if body_n is not None
                else _text(stmt, src)
            )
            init_sets: list[str] = []
            init_n = stmt.child_by_field_name("init")
            if init_n is not None and init_n.type == "local_variable_declaration":
                init_sets = _emit_decl_sets(init_n, scope_lvl + 1)
            inner_body = (
                _emit_block_inner(body_n, scope_lvl + 2)
                if body_n is not None and body_n.type == "block"
                else (_emit_statement(body_n, scope_lvl + 2) if body_n is not None else "")
            )
            prefix = "\n".join([*init_sets, f"__CmTracer.step({start_line});"])
            tail = "" if (body_n is not None and _ends_with_terminator(body_n)) else f"\n__CmTracer.popScope({scope_lvl + 2});"
            return (
                f"{header} {{\n"
                f"{prefix}\n{inner_body}{tail}\n"
                f"}}\n__CmTracer.popScope({scope_lvl + 1});"
            )

        if stype == "enhanced_for_statement":
            body_n = stmt.child_by_field_name("body")
            type_n = stmt.child_by_field_name("type")
            name_n = stmt.child_by_field_name("name")
            header = (
                src[stmt.start_byte : body_n.start_byte].decode("utf-8", errors="replace")
                if body_n is not None
                else _text(stmt, src)
            )
            init_sets: list[str] = []
            if type_n is not None and name_n is not None:
                tstr = _text(type_n, src).strip()
                vname = _text(name_n, src).strip()
                var_env[vname] = (tstr, scope_lvl + 1)
                init_sets.append(
                    f'__CmTracer.set("{_js_escape(vname)}", "{_js_escape(tstr)}", {vname}, {scope_lvl + 1});'
                )
            inner_body = (
                _emit_block_inner(body_n, scope_lvl + 2)
                if body_n is not None and body_n.type == "block"
                else (_emit_statement(body_n, scope_lvl + 2) if body_n is not None else "")
            )
            prefix = "\n".join([*init_sets, f"__CmTracer.step({start_line});"])
            tail = "" if (body_n is not None and _ends_with_terminator(body_n)) else f"\n__CmTracer.popScope({scope_lvl + 2});"
            return (
                f"{header} {{\n"
                f"{prefix}\n{inner_body}{tail}\n"
                f"}}\n__CmTracer.popScope({scope_lvl + 1});"
            )

        return _text(stmt, src)

    def _emit_method(method_node: Node) -> str:
        body = method_node.child_by_field_name("body")
        name_n = method_node.child_by_field_name("name")
        params_n = method_node.child_by_field_name("parameters")
        if body is None or name_n is None:
            return _text(method_node, src)

        var_env.clear()
        fn_name = _text(name_n, src).strip()
        start_line = method_node.start_point[0] + 1
        param_sets: list[str] = []
        if params_n is not None:
            for p in params_n.named_children:
                if p.type == "formal_parameter":
                    pt = p.child_by_field_name("type")
                    pn = p.child_by_field_name("name")
                    if pt is not None and pn is not None:
                        tstr = _text(pt, src).strip()
                        pname = _text(pn, src).strip()
                        if fn_name == "main" and tstr == "String[]":
                            continue
                        var_env[pname] = (tstr, 0)
                        param_sets.append(
                            f'__CmTracer.set("{_js_escape(pname)}", "{_js_escape(tstr)}", {pname}, 0);'
                        )

        header = src[method_node.start_byte : body.start_byte].decode("utf-8", errors="replace")
        inner = _emit_block_inner(body, 0)
        prolog_lines = [f'__CmTracer.enter("{_js_escape(fn_name)}", {start_line});', *param_sets]
        if param_sets:
            prolog_lines.append(f"__CmTracer.step({start_line});")
        prolog = "\n".join(prolog_lines)
        return f"{header}{{\n{prolog}\ntry {{\n{inner}\n}} finally {{\n__CmTracer.exit();\n}}\n}}"

    # Collect byte-range replacements for every method_declaration in the file
    edits: list[tuple[int, int, str]] = []

    def _walk_classes(node: Node) -> None:
        if node.type == "method_declaration":
            edits.append((node.start_byte, node.end_byte, _emit_method(node)))
            return
        for ch in node.named_children:
            _walk_classes(ch)

    _walk_classes(root)

    if edits:
        parts: list[bytes] = []
        cursor = 0
        for s_b, e_b, repl in sorted(edits, key=lambda x: x[0]):
            if s_b < cursor:
                continue
            parts.append(src[cursor:s_b])
            parts.append(repl.encode("utf-8"))
            cursor = e_b
        parts.append(src[cursor:])
        instrumented_body = b"".join(parts).decode("utf-8", errors="replace")
    else:
        instrumented_body = code

    tracer_cls = _JAVA_TRACER_CLASS.replace("__MAX_STEPS_PLACEHOLDER__", str(bounded_steps))
    return instrumented_body.rstrip() + "\n" + tracer_cls + "\n"
