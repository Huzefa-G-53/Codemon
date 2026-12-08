"""AST-based C17 trace instrumenter using tree-sitter-c with heap & struct runtime."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

import tree_sitter_c as tsc
from tree_sitter import Language as TsLanguage, Node, Parser

_C_LANGUAGE = TsLanguage(tsc.language())
_PARSER = Parser(_C_LANGUAGE)


@dataclass
class StructFieldInfo:
    name: str
    type_name: str
    kind: str  # CM_INT, CM_PTR_STRUCT, etc.
    is_pointer: bool = False
    target_struct: str | None = None


@dataclass
class StructDefInfo:
    c_type: str  # e.g. "struct Node" or "Node"
    safe_id: str  # e.g. "struct_Node"
    fields: list[StructFieldInfo] = field(default_factory=list)


_C_TRACE_PREAMBLE = r"""#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#ifdef __unix__
#include <unistd.h>
#endif

#define __CM_MAX_STEPS __MAX_STEPS_PLACEHOLDER__
#define __CM_MAX_FRAMES 48
#define __CM_MAX_VARS 64
#define __CM_MAX_HEAP 64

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
    CM_ARR_CHAR = 14,
    CM_STRUCT = 15,
    CM_PTR_STRUCT = 16,
    CM_ARR2D_INT = 17,
    CM_UNSUPPORTED = 18
} __cm_kind_t;

typedef void (*__cm_struct_ser_fn)(FILE *fp, const void *ptr);

typedef struct {
    const char *name;
    const char *type_name;
    __cm_kind_t kind;
    const void *addr;
    int count;
    int count2;
    int scope_lvl;
    __cm_struct_ser_fn ser;
} __cm_var_t;

typedef struct {
    const char *func;
    __cm_var_t vars[__CM_MAX_VARS];
    int nvars;
} __cm_frame_t;

typedef struct {
    void *addr;
    size_t size;
    const char *type_label;
    int alloc_line;
    int freed;
    int freed_line;
    __cm_struct_ser_fn ser;
} __CmHeapEntry;

static __cm_frame_t __cm_frames[__CM_MAX_FRAMES];
static int __cm_depth = 0;
static int __cm_step_count = 0;
static FILE *__cm_fp = NULL;
static __CmHeapEntry __cm_heap[__CM_MAX_HEAP];
static int __cm_heap_count = 0;
static const char *__cm_heap_error = NULL;
static int __cm_atexit_registered = 0;
static uintptr_t __cm_visited[__CM_MAX_HEAP];
static int __cm_visited_count = 0;

static void __cm_visit_reset(void) { __cm_visited_count = 0; }
static int __cm_visit_mark(const void *ptr) {
    if (ptr == NULL) return 0;
    uintptr_t u = (uintptr_t)ptr;
    for (int i = 0; i < __cm_visited_count; ++i) {
        if (__cm_visited[i] == u) return 0;
    }
    if (__cm_visited_count >= __CM_MAX_HEAP) return 0;
    __cm_visited[__cm_visited_count++] = u;
    return 1;
}
#ifdef __unix__
static int __cm_pipe[2] = {-1, -1};
#endif

static void __cm_atexit_flush(void);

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
    if (!__cm_atexit_registered) {
        __cm_atexit_registered = 1;
        atexit(__cm_atexit_flush);
    }
}

static int __cm_safe_read(const void *ptr, void *dst, size_t sz, int known_valid) {
    if (ptr == NULL || sz == 0) return 0;
    if (known_valid) {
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
    if (v->kind == CM_ARR2D_INT) return (size_t)(v->count > 0 ? v->count : 1) * (size_t)(v->count2 > 0 ? v->count2 : 1) * sizeof(int);
    if (v->kind == CM_ARR_CHAR) return (size_t)(v->count > 0 ? v->count : 1) * sizeof(char);
    if (v->kind == CM_STRUCT) return (size_t)(v->count > 0 ? v->count : 1);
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

static const __CmHeapEntry *__cm_find_heap_target(const void *ptr) {
    if (ptr == NULL) return NULL;
    uintptr_t pu = (uintptr_t)ptr;
    for (int i = __cm_heap_count - 1; i >= 0; --i) {
        const __CmHeapEntry *e = &__cm_heap[i];
        uintptr_t base = (uintptr_t)e->addr;
        if (base != 0 && pu >= base && pu < base + e->size) {
            return e;
        }
    }
    return NULL;
}

static const void *__cm_resolve_target(const void *ptr, int *is_valid_out) {
    if (is_valid_out) *is_valid_out = 0;
    if (ptr == NULL) return NULL;
    const void *st = __cm_find_stack_target(ptr);
    if (st != NULL) {
        if (is_valid_out) *is_valid_out = 1;
        return st;
    }
    const __CmHeapEntry *he = __cm_find_heap_target(ptr);
    if (he != NULL) {
        if (is_valid_out) *is_valid_out = he->freed ? 0 : 1;
        return he->addr;
    }
    return NULL;
}

static void *__cm_malloc(size_t sz, int line) {
    __cm_ensure_init();
    void *p = (malloc)(sz);
    if (p != NULL && __cm_heap_count < __CM_MAX_HEAP) {
        __CmHeapEntry *e = &__cm_heap[__cm_heap_count++];
        e->addr = p;
        e->size = sz;
        e->type_label = NULL;
        e->alloc_line = line;
        e->freed = 0;
        e->freed_line = 0;
        e->ser = NULL;
    }
    return p;
}

static void *__cm_calloc(size_t nmemb, size_t sz, int line) {
    __cm_ensure_init();
    void *p = (calloc)(nmemb, sz);
    if (p != NULL && __cm_heap_count < __CM_MAX_HEAP) {
        __CmHeapEntry *e = &__cm_heap[__cm_heap_count++];
        e->addr = p;
        e->size = nmemb * sz;
        e->type_label = NULL;
        e->alloc_line = line;
        e->freed = 0;
        e->freed_line = 0;
        e->ser = NULL;
    }
    return p;
}

static void *__cm_realloc(void *ptr, size_t sz, int line) {
    __cm_ensure_init();
    if (ptr == NULL) return __cm_malloc(sz, line);
    void *np = (realloc)(ptr, sz);
    if (np != NULL) {
        for (int i = __cm_heap_count - 1; i >= 0; --i) {
            if (__cm_heap[i].addr == ptr && !__cm_heap[i].freed) {
                __cm_heap[i].addr = np;
                __cm_heap[i].size = sz;
                return np;
            }
        }
        if (__cm_heap_count < __CM_MAX_HEAP) {
            __CmHeapEntry *e = &__cm_heap[__cm_heap_count++];
            e->addr = np;
            e->size = sz;
            e->type_label = NULL;
            e->alloc_line = line;
            e->freed = 0;
            e->freed_line = 0;
            e->ser = NULL;
        }
    }
    return np;
}

static void __cm_free(void *ptr, int line) {
    __cm_ensure_init();
    if (ptr == NULL) return;
    for (int i = __cm_heap_count - 1; i >= 0; --i) {
        if (__cm_heap[i].addr == ptr) {
            if (__cm_heap[i].freed) {
                __cm_heap_error = "double_free";
                if (__cm_fp != NULL) {
                    fprintf(__cm_fp, "{\"event\":\"heap_error\",\"error\":\"double_free\",\"line\":%d}\n", line);
                    fflush(__cm_fp);
                }
                return;
            }
            __cm_heap[i].freed = 1;
            __cm_heap[i].freed_line = line;
            (free)(ptr);
            return;
        }
    }
    __cm_heap_error = "invalid_free";
    if (__cm_fp != NULL) {
        fprintf(__cm_fp, "{\"event\":\"heap_error\",\"error\":\"invalid_free\",\"line\":%d}\n", line);
        fflush(__cm_fp);
    }
}

static void __cm_heap_tag(const void *ptr, const char *type_label, __cm_struct_ser_fn ser) {
    if (ptr == NULL) return;
    for (int i = __cm_heap_count - 1; i >= 0; --i) {
        if (__cm_heap[i].addr == ptr && !__cm_heap[i].freed) {
            if (type_label != NULL) __cm_heap[i].type_label = type_label;
            if (ser != NULL) __cm_heap[i].ser = ser;
            return;
        }
    }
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
    v->count2 = 0;
    v->scope_lvl = scope_lvl;
    v->ser = NULL;
}

static void __cm_reg_arr2d(
    const char *name,
    const char *type_name,
    const void *addr,
    int rows,
    int cols,
    int scope_lvl
) {
    __cm_reg_var(name, type_name, CM_ARR2D_INT, addr, rows, scope_lvl);
    if (__cm_depth <= 0 || __cm_depth > __CM_MAX_FRAMES) return;
    __cm_frame_t *fr = &__cm_frames[__cm_depth - 1];
    for (int i = fr->nvars - 1; i >= 0; --i) {
        if (fr->vars[i].scope_lvl == scope_lvl && strcmp(fr->vars[i].name, name) == 0) {
            fr->vars[i].count2 = cols;
            return;
        }
    }
}

static void __cm_reg_struct_var(
    const char *name,
    const char *type_name,
    __cm_kind_t kind,
    const void *addr,
    int size_bytes,
    int scope_lvl,
    __cm_struct_ser_fn ser
) {
    __cm_reg_var(name, type_name, kind, addr, size_bytes, scope_lvl);
    if (__cm_depth <= 0 || __cm_depth > __CM_MAX_FRAMES) return;
    __cm_frame_t *fr = &__cm_frames[__cm_depth - 1];
    for (int i = fr->nvars - 1; i >= 0; --i) {
        if (fr->vars[i].scope_lvl == scope_lvl && strcmp(fr->vars[i].name, name) == 0) {
            fr->vars[i].ser = ser;
            return;
        }
    }
}

static void __cm_emit_heap_blocks(FILE *fp, int mark_leaked) {
    __cm_visit_reset();
    fputc('[', fp);
    for (int i = 0; i < __cm_heap_count; ++i) {
        const __CmHeapEntry *e = &__cm_heap[i];
        int can_ser = __cm_visit_mark(e->addr);
        if (i > 0) fputc(',', fp);
        char addr_hex[32];
        snprintf(addr_hex, sizeof(addr_hex), "0x%llx", (unsigned long long)(uintptr_t)e->addr);
        fprintf(fp, "{\"address\":");
        __cm_json_str(fp, addr_hex);
        fprintf(fp, ",\"size_bytes\":%zu,\"type_label\":", e->size);
        if (e->type_label != NULL) __cm_json_str(fp, e->type_label);
        else fputs("null", fp);
        fprintf(fp, ",\"alloc_line\":%d,\"freed\":%s,\"freed_line\":",
                e->alloc_line, e->freed ? "true" : "false");
        if (e->freed) fprintf(fp, "%d", e->freed_line);
        else fputs("null", fp);
        fprintf(fp, ",\"leaked\":%s,\"preview\":",
                (mark_leaked && !e->freed) ? "true" : "false");
        if (!e->freed && e->type_label != NULL && strcmp(e->type_label, "int") == 0 && e->size >= sizeof(int)) {
            int n = (int)(e->size / sizeof(int));
            int show = n > 6 ? 6 : n;
            const int *arr = (const int *)e->addr;
            char pbuf[128];
            size_t pos = (size_t)snprintf(pbuf, sizeof(pbuf), "[");
            for (int k = 0; k < show && pos + 16 < sizeof(pbuf); ++k) {
                pos += (size_t)snprintf(pbuf + pos, sizeof(pbuf) - pos, "%s%d", k > 0 ? ", " : "", arr[k]);
            }
            if (n > show && pos + 8 < sizeof(pbuf)) {
                pos += (size_t)snprintf(pbuf + pos, sizeof(pbuf) - pos, ", ...");
            }
            snprintf(pbuf + pos, sizeof(pbuf) - pos, "]");
            __cm_json_str(fp, pbuf);
        } else if (!e->freed && e->type_label != NULL) {
            __cm_json_str(fp, e->type_label);
        } else {
            fputs("null", fp);
        }
        fputs(",\"fields\":", fp);
        if (!e->freed && can_ser && e->ser != NULL && e->addr != NULL) {
            e->ser(fp, e->addr);
        } else {
            fputs("[]", fp);
        }
        fputc('}', fp);
    }
    fputc(']', fp);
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
        case CM_ARR2D_INT: {
            int rows = v->count;
            int cols = v->count2;
            int show_r = rows > 6 ? 6 : rows;
            int show_c = cols > 6 ? 6 : cols;
            const int *flat = (const int *)v->addr;
            size_t pos = (size_t)snprintf(val_buf, val_cap, "[");
            for (int r = 0; r < show_r && pos + 16 < val_cap; ++r) {
                pos += (size_t)snprintf(val_buf + pos, val_cap - pos, "%s[", r > 0 ? ", " : "");
                for (int c = 0; c < show_c && pos + 16 < val_cap; ++c) {
                    pos += (size_t)snprintf(val_buf + pos, val_cap - pos, "%s%d", c > 0 ? ", " : "", flat[r * cols + c]);
                }
                if (cols > show_c && pos + 8 < val_cap) {
                    pos += (size_t)snprintf(val_buf + pos, val_cap - pos, ", ...");
                }
                pos += (size_t)snprintf(val_buf + pos, val_cap - pos, "]");
            }
            if (rows > show_r && pos + 8 < val_cap) {
                pos += (size_t)snprintf(val_buf + pos, val_cap - pos, ", ...");
            }
            snprintf(val_buf + pos, val_cap - pos, "]");
            break;
        }
        case CM_UNSUPPORTED: {
            snprintf(val_buf, val_cap, "not visualized yet");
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
        case CM_STRUCT: {
            snprintf(val_buf, val_cap, "{%s}", v->type_name);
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
            int is_valid = 0;
            const void *target = __cm_resolve_target(p, &is_valid);
            if (target != NULL) {
                snprintf(pts_buf, pts_cap, "0x%llx", (unsigned long long)(uintptr_t)target);
            }
            if (v->kind == CM_PTR_INT) {
                int dv = 0;
                if (__cm_safe_read(p, &dv, sizeof(int), is_valid)) {
                    snprintf(val_buf, val_cap, "%s (-> %d)", p_hex, dv);
                } else {
                    snprintf(val_buf, val_cap, "%s", p_hex);
                }
            } else if (v->kind == CM_PTR_LONG) {
                long dv = 0;
                if (__cm_safe_read(p, &dv, sizeof(long), is_valid)) {
                    snprintf(val_buf, val_cap, "%s (-> %ld)", p_hex, dv);
                } else {
                    snprintf(val_buf, val_cap, "%s", p_hex);
                }
            } else if (v->kind == CM_PTR_FLOAT) {
                float dv = 0.0f;
                if (__cm_safe_read(p, &dv, sizeof(float), is_valid)) {
                    snprintf(val_buf, val_cap, "%s (-> %.4g)", p_hex, (double)dv);
                } else {
                    snprintf(val_buf, val_cap, "%s", p_hex);
                }
            } else if (v->kind == CM_PTR_DOUBLE) {
                double dv = 0.0;
                if (__cm_safe_read(p, &dv, sizeof(double), is_valid)) {
                    snprintf(val_buf, val_cap, "%s (-> %.6g)", p_hex, dv);
                } else {
                    snprintf(val_buf, val_cap, "%s", p_hex);
                }
            } else if (v->kind == CM_PTR_CHAR) {
                char ch = 0;
                if (__cm_safe_read(p, &ch, 1, is_valid)) {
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
    if (__cm_step_count >= __CM_MAX_STEPS) {
        fprintf(__cm_fp, "{\"event\":\"truncated\"}\n");
        fflush(__cm_fp);
        exit(0);
    }
    __cm_step_count++;
    fflush(stdout);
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
            char val_buf[512];
            char pts_buf[32];
            char addr_buf[32];
            __cm_format_var(v, val_buf, sizeof(val_buf), pts_buf, sizeof(pts_buf));
            snprintf(addr_buf, sizeof(addr_buf), "0x%llx", (unsigned long long)(uintptr_t)v->addr);
            if (i > 0) fputc(',', __cm_fp);
            fputs("{\"name\":", __cm_fp);
            __cm_json_str(__cm_fp, v->name);
            fputs(",\"type_name\":", __cm_fp);
            __cm_json_str(__cm_fp, v->type_name);
            fputs(",\"value\":", __cm_fp);
            __cm_json_str(__cm_fp, val_buf);
            fputs(",\"address\":", __cm_fp);
            if (v->kind == CM_UNSUPPORTED) fputs("null", __cm_fp);
            else __cm_json_str(__cm_fp, addr_buf);
            fputs(",\"points_to\":", __cm_fp);
            if (v->kind != CM_UNSUPPORTED && pts_buf[0] != '\0') __cm_json_str(__cm_fp, pts_buf);
            else fputs("null", __cm_fp);
            fprintf(__cm_fp, ",\"unsupported\":%s", v->kind == CM_UNSUPPORTED ? "true" : "false");
            fputs(",\"fields\":", __cm_fp);
            if (v->kind == CM_STRUCT && v->ser != NULL && v->addr != NULL) {
                v->ser(__cm_fp, v->addr);
            } else if (v->kind == CM_PTR_STRUCT && v->ser != NULL && v->addr != NULL) {
                const void *p = *(const void * const *)v->addr;
                int ok = 0;
                if (p != NULL && __cm_resolve_target(p, &ok) != NULL && ok) {
                    v->ser(__cm_fp, p);
                } else {
                    fputs("[]", __cm_fp);
                }
            } else {
                fputs("[]", __cm_fp);
            }
            fputc('}', __cm_fp);
        }
        fputs("]}", __cm_fp);
    }
    fputs("],\"heap_blocks\":", __cm_fp);
    __cm_emit_heap_blocks(__cm_fp, 0);
    fputs("}\n", __cm_fp);
    fflush(__cm_fp);
}

static void __cm_atexit_flush(void) {
    if (__cm_fp == NULL) return;
    size_t leaked = 0;
    for (int i = 0; i < __cm_heap_count; ++i) {
        if (!__cm_heap[i].freed) leaked += __cm_heap[i].size;
    }
    fprintf(__cm_fp, "{\"event\":\"heap_summary\",\"leaked_bytes\":%zu,\"heap_error\":", leaked);
    if (__cm_heap_error != NULL) __cm_json_str(__cm_fp, __cm_heap_error);
    else fputs("null", __cm_fp);
    fputs(",\"heap_blocks\":", __cm_fp);
    __cm_emit_heap_blocks(__cm_fp, 1);
    fputs("}\n", __cm_fp);
    fflush(__cm_fp);
    fclose(__cm_fp);
    __cm_fp = NULL;
}
"""


def _text(node: Node, src: bytes) -> str:
    return src[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _safe_ident(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", raw)


def _normalize_base_type(raw: str) -> str:
    tokens = [
        t
        for t in raw.split()
        if t not in {"const", "volatile", "static", "register", "auto", "extern", "unsigned", "signed"}
    ]
    return " ".join(tokens)


def _classify_scalar_or_ptr(
    base_type: str,
    ptr_depth: int,
    array_dims: list[str],
    structs: dict[str, StructDefInfo],
) -> tuple[str, str, StructDefInfo | None]:
    """Return (display_type, cm_kind, struct_def_or_None)."""
    norm = _normalize_base_type(base_type)
    sdef = structs.get(norm)
    if sdef is None and norm.startswith("struct "):
        sdef = structs.get(norm[7:].strip())
    if sdef is None and f"struct {norm}" in structs:
        sdef = structs[f"struct {norm}"]

    if array_dims:
        dim_str = "".join(f"[{d}]" for d in array_dims)
        if ptr_depth == 0:
            if norm == "int" and len(array_dims) == 1:
                return f"int{dim_str}", "CM_ARR_INT", None
            if norm == "int" and len(array_dims) == 2:
                return f"int{dim_str}", "CM_ARR2D_INT", None
            if norm == "char" and len(array_dims) == 1:
                return f"char{dim_str}", "CM_ARR_CHAR", None
        return f"{norm}{'*' * ptr_depth}{dim_str}", "CM_UNSUPPORTED", None

    if ptr_depth > 0:
        disp = f"{norm}{'*' * ptr_depth}"
        if ptr_depth == 1:
            if sdef is not None:
                return disp, "CM_PTR_STRUCT", sdef
            if norm == "int":
                return disp, "CM_PTR_INT", None
            if norm == "long":
                return disp, "CM_PTR_LONG", None
            if norm == "float":
                return disp, "CM_PTR_FLOAT", None
            if norm == "double":
                return disp, "CM_PTR_DOUBLE", None
            if norm == "char":
                return disp, "CM_PTR_CHAR", None
        return disp, "CM_PTR_VOID", None

    if sdef is not None:
        return sdef.c_type, "CM_STRUCT", sdef
    if norm in ("int", "short", "bool", "_Bool"):
        return norm, "CM_INT", None
    if norm == "long":
        return "long", "CM_LONG", None
    if norm == "long long":
        return "long long", "CM_LLONG", None
    if norm == "size_t":
        return "size_t", "CM_SIZE", None
    if norm == "float":
        return "float", "CM_FLOAT", None
    if norm == "double":
        return "double", "CM_DOUBLE", None
    if norm == "char":
        return "char", "CM_CHAR", None
    return norm or "unknown", "CM_UNSUPPORTED", None


def _unwrap_declarator(node: Node, src: bytes) -> tuple[str | None, int, list[str], bool]:
    """Extract (identifier_name, pointer_depth, array_dims, is_function_decl) from a C declarator."""
    ptr_depth = 0
    array_dims: list[str] = []
    cur: Node | None = node
    while cur is not None:
        if cur.type == "init_declarator":
            cur = cur.child_by_field_name("declarator")
        elif cur.type == "pointer_declarator":
            ptr_depth += 1
            cur = cur.child_by_field_name("declarator")
        elif cur.type == "array_declarator":
            size_node = cur.child_by_field_name("size")
            array_dims.append(_text(size_node, src).strip() if size_node else "")
            cur = cur.child_by_field_name("declarator")
        elif cur.type == "parenthesized_declarator":
            inner = next((c for c in cur.named_children), None)
            cur = inner
        elif cur.type == "function_declarator":
            array_dims.reverse()
            return None, ptr_depth, array_dims, True
        elif cur.type in ("identifier", "field_identifier", "type_identifier"):
            array_dims.reverse()
            return _text(cur, src), ptr_depth, array_dims, False
        else:
            break
    array_dims.reverse()
    return None, ptr_depth, array_dims, False


def _extract_decl_base_type(decl_node: Node, src: bytes) -> str:
    parts: list[str] = []
    for child in decl_node.children:
        if child.type in (
            "primitive_type",
            "sized_type_specifier",
            "type_identifier",
            "struct_specifier",
            "type_qualifier",
            "storage_class_specifier",
        ):
            if child.type == "struct_specifier":
                name_n = child.child_by_field_name("name")
                parts.append(f"struct {_text(name_n, src)}" if name_n else "struct")
            else:
                parts.append(_text(child, src))
    return " ".join(parts).strip()


def _parse_struct_fields(
    body_node: Node, src: bytes, structs: dict[str, StructDefInfo]
) -> list[StructFieldInfo]:
    fields: list[StructFieldInfo] = []
    for child in body_node.named_children:
        if child.type != "field_declaration":
            continue
        base_t = _extract_decl_base_type(child, src)
        for sub in child.named_children:
            if sub.type in (
                "field_identifier",
                "pointer_declarator",
                "array_declarator",
                "parenthesized_declarator",
            ):
                fname, pdepth, adims, is_fn = _unwrap_declarator(sub, src)
                if not fname or is_fn:
                    continue
                disp, kind, target = _classify_scalar_or_ptr(
                    base_t, pdepth, adims, structs
                )
                fields.append(
                    StructFieldInfo(
                        name=fname,
                        type_name=disp,
                        kind=kind,
                        is_pointer=(pdepth > 0),
                        target_struct=target.c_type if target else None,
                    )
                )
    return fields


def _collect_structs(root: Node, src: bytes) -> dict[str, StructDefInfo]:
    """Two-pass extraction of struct & typedef struct definitions."""
    structs: dict[str, StructDefInfo] = {}
    body_by_key: dict[str, Node] = {}

    def _pass1(node: Node) -> None:
        if node.type == "type_definition":
            spec = next(
                (c for c in node.named_children if c.type == "struct_specifier"), None
            )
            alias_node = node.child_by_field_name("declarator")
            if spec is not None and alias_node is not None:
                body = spec.child_by_field_name("body")
                if body is not None:
                    alias = _text(alias_node, src).strip()
                    sdef = StructDefInfo(c_type=alias, safe_id=_safe_ident(alias))
                    structs[alias] = sdef
                    body_by_key[alias] = body
                    tag = spec.child_by_field_name("name")
                    if tag is not None:
                        tag_key = f"struct {_text(tag, src).strip()}"
                        structs[tag_key] = sdef
                        body_by_key[tag_key] = body
        elif node.type == "struct_specifier":
            body = node.child_by_field_name("body")
            tag = node.child_by_field_name("name")
            if body is not None and tag is not None:
                tag_key = f"struct {_text(tag, src).strip()}"
                if tag_key not in structs:
                    sdef = StructDefInfo(c_type=tag_key, safe_id=_safe_ident(tag_key))
                    structs[tag_key] = sdef
                    body_by_key[tag_key] = body
        for ch in node.named_children:
            _pass1(ch)

    _pass1(root)
    visited_ids: set[int] = set()
    for key, sdef in structs.items():
        if id(sdef) in visited_ids:
            continue
        visited_ids.add(id(sdef))
        body = body_by_key.get(key)
        if body is not None:
            sdef.fields = _parse_struct_fields(body, src, structs)
    return structs


def _emit_struct_serializer(sdef: StructDefInfo) -> str:
    lines = [
        f"static void __cm_ser_{sdef.safe_id}(FILE *fp, const void *ptr) {{",
        f"    const {sdef.c_type} *s = (const {sdef.c_type} *)ptr;",
        "    fputc('[', fp);",
    ]
    for idx, fld in enumerate(sdef.fields):
        if idx > 0:
            lines.append("    fputc(',', fp);")
        lines.append("    {")
        lines.append("        char vbuf[96]; char pbuf[32]; vbuf[0]='\\0'; pbuf[0]='\\0';")
        if fld.is_pointer:
            lines.append(f"        const void *pv = (const void *)(s->{fld.name});")
            lines.append("        if (pv == NULL) { snprintf(vbuf, sizeof(vbuf), \"NULL\"); snprintf(pbuf, sizeof(pbuf), \"NULL\"); }")
            lines.append("        else {")
            lines.append("            snprintf(vbuf, sizeof(vbuf), \"0x%llx\", (unsigned long long)(uintptr_t)pv);")
            lines.append("            int ok = 0; const void *tgt = __cm_resolve_target(pv, &ok);")
            lines.append("            if (tgt != NULL) snprintf(pbuf, sizeof(pbuf), \"0x%llx\", (unsigned long long)(uintptr_t)tgt);")
            lines.append("        }")
        elif fld.kind == "CM_INT":
            lines.append(f"        snprintf(vbuf, sizeof(vbuf), \"%d\", (int)(s->{fld.name}));")
        elif fld.kind == "CM_LONG":
            lines.append(f"        snprintf(vbuf, sizeof(vbuf), \"%ld\", (long)(s->{fld.name}));")
        elif fld.kind == "CM_LLONG":
            lines.append(f"        snprintf(vbuf, sizeof(vbuf), \"%lld\", (long long)(s->{fld.name}));")
        elif fld.kind == "CM_SIZE":
            lines.append(f"        snprintf(vbuf, sizeof(vbuf), \"%zu\", (size_t)(s->{fld.name}));")
        elif fld.kind == "CM_FLOAT":
            lines.append(f"        snprintf(vbuf, sizeof(vbuf), \"%.4g\", (double)(s->{fld.name}));")
        elif fld.kind == "CM_DOUBLE":
            lines.append(f"        snprintf(vbuf, sizeof(vbuf), \"%.6g\", (double)(s->{fld.name}));")
        elif fld.kind == "CM_CHAR":
            lines.append(f"        snprintf(vbuf, sizeof(vbuf), \"'%c'\", (char)(s->{fld.name}));")
        else:
            lines.append("        snprintf(vbuf, sizeof(vbuf), \"...\");")
        lines.append(f'        fputs("{{\\"name\\":", fp); __cm_json_str(fp, "{fld.name}");')
        lines.append(f'        fputs(",\\"type_name\\":", fp); __cm_json_str(fp, "{fld.type_name}");')
        lines.append('        fputs(",\\"value\\":", fp); __cm_json_str(fp, vbuf);')
        lines.append('        fputs(",\\"points_to\\":", fp);')
        lines.append('        if (pbuf[0] != \'\\0\') __cm_json_str(fp, pbuf); else fputs("null", fp);')
        lines.append("        fputc('}', fp);")
        lines.append("    }")
    lines.append("    fputc(']', fp);")
    lines.append("}")
    return "\n".join(lines)


def _rewrite_heap_calls(node: Node, src: bytes) -> str:
    """Rewrite malloc/calloc/realloc/free call expressions to pass exact 1-based source line."""
    edits: list[tuple[int, int, str]] = []

    def _walk(n: Node) -> None:
        if n.type == "call_expression":
            fn = n.child_by_field_name("function")
            args = n.child_by_field_name("arguments")
            if fn is not None and args is not None and fn.type == "identifier":
                fname = _text(fn, src)
                if fname in ("malloc", "calloc", "realloc", "free"):
                    line_no = fn.start_point[0] + 1
                    inner_args = [
                        _rewrite_heap_calls(c, src) for c in args.named_children
                    ]
                    joined = ", ".join(inner_args)
                    repl = f"__cm_{fname}({joined}, {line_no})"
                    edits.append((n.start_byte, n.end_byte, repl))
                    return
        for ch in n.children:
            _walk(ch)

    _walk(node)
    if not edits:
        return _text(node, src)

    base = node.start_byte
    raw = src[node.start_byte : node.end_byte]
    out_parts: list[bytes] = []
    cursor = 0
    for s_b, e_b, repl in sorted(edits, key=lambda x: x[0]):
        rel_s = s_b - base
        rel_e = e_b - base
        if rel_s < cursor:
            continue
        out_parts.append(raw[cursor:rel_s])
        out_parts.append(repl.encode("utf-8"))
        cursor = rel_e
    out_parts.append(raw[cursor:])
    return b"".join(out_parts).decode("utf-8", errors="replace")


def _contains_heap_alloc(node: Node, src: bytes) -> bool:
    if node.type == "call_expression":
        fn = node.child_by_field_name("function")
        if fn is not None and _text(fn, src) in ("malloc", "calloc", "realloc"):
            return True
    return any(_contains_heap_alloc(c, src) for c in node.children)


def _make_reg_call(
    name: str,
    disp: str,
    kind: str,
    sdef: StructDefInfo | None,
    array_dims: list[str],
    scope_lvl: int,
    is_param: bool = False,
) -> str:
    if kind in ("CM_STRUCT", "CM_PTR_STRUCT") and sdef is not None:
        sz_expr = f"(int)sizeof({sdef.c_type})" if kind == "CM_STRUCT" else "0"
        return (
            f'__cm_reg_struct_var("{name}", "{disp}", {kind}, '
            f"(const void *)&{name}, {sz_expr}, {scope_lvl}, __cm_ser_{sdef.safe_id});"
        )
    if kind == "CM_ARR2D_INT" and not is_param:
        rows_expr = f"(int)(sizeof({name})/sizeof({name}[0]))"
        cols_expr = f"(int)(sizeof({name}[0])/sizeof({name}[0][0]))"
        return (
            f'__cm_reg_arr2d("{name}", "{disp}", '
            f"(const void *)&{name}[0][0], {rows_expr}, {cols_expr}, {scope_lvl});"
        )
    if kind in ("CM_ARR_INT", "CM_ARR_CHAR") and not is_param:
        count_expr = f"(int)(sizeof({name})/sizeof({name}[0]))"
        return (
            f'__cm_reg_var("{name}", "{disp}", {kind}, '
            f"(const void *){name}, {count_expr}, {scope_lvl});"
        )
    if is_param and array_dims:
        # C array parameters decay to pointers
        ptr_kind = "CM_PTR_INT" if disp.startswith("int") else "CM_PTR_CHAR" if disp.startswith("char") else "CM_PTR_VOID"
        return (
            f'__cm_reg_var("{name}", "{disp}", {ptr_kind}, '
            f"(const void *)&{name}, 0, {scope_lvl});"
        )
    return (
        f'__cm_reg_var("{name}", "{disp}", {kind}, '
        f"(const void *)&{name}, 0, {scope_lvl});"
    )


def _heap_tag_call(
    var_name: str,
    base_type: str,
    sdef: StructDefInfo | None,
) -> str:
    norm = _normalize_base_type(base_type)
    label = sdef.c_type if sdef is not None else (norm or "void")
    ser = f"__cm_ser_{sdef.safe_id}" if sdef is not None else "NULL"
    return f'__cm_heap_tag((const void *){var_name}, "{label}", {ser});'


def instrument_c_trace(code: str, max_steps: int = 30) -> str:
    """Parse C17 source with tree-sitter-c and inject frame, scope, heap, and struct tracing."""
    src = code.encode("utf-8")
    tree = _PARSER.parse(src)
    root = tree.root_node
    structs = _collect_structs(root, src)
    emitted_serializers: set[int] = set()

    # Map var_name -> (base_type, StructDefInfo | None) inside current function
    var_types: dict[str, tuple[str, StructDefInfo | None]] = {}

    def _resolve_lhs_type(lhs_node: Node) -> tuple[str, StructDefInfo | None] | None:
        if lhs_node.type == "identifier":
            return var_types.get(_text(lhs_node, src).strip())
        if lhs_node.type == "parenthesized_expression":
            inner = next((c for c in lhs_node.named_children), None)
            return _resolve_lhs_type(inner) if inner is not None else None
        if lhs_node.type == "field_expression":
            arg_n = lhs_node.child_by_field_name("argument")
            fld_n = lhs_node.child_by_field_name("field")
            if arg_n is None or fld_n is None:
                return None
            parent_info = _resolve_lhs_type(arg_n)
            if parent_info is None or parent_info[1] is None:
                return None
            fld_name = _text(fld_n, src).strip()
            for f in parent_info[1].fields:
                if f.name == fld_name:
                    if f.target_struct:
                        target_sdef = structs.get(f.target_struct)
                        if target_sdef is None and f.target_struct.startswith("struct "):
                            target_sdef = structs.get(f.target_struct[7:].strip())
                        return (f.target_struct, target_sdef)
                    return (f.type_name.rstrip("*").strip(), None)
        return None

    def _emit_stmt_as_block(stmt: Node, scope_lvl: int, is_void_fn: bool) -> str:
        if stmt.type == "compound_statement":
            return _emit_compound(stmt, scope_lvl, is_void_fn)
        inner = _emit_statement(stmt, scope_lvl, is_void_fn)
        return f"{{\n{inner}\n__cm_pop_scope({scope_lvl});\n}}"

    def _emit_declaration(decl: Node, scope_lvl: int) -> tuple[str, list[str]]:
        base_t = _extract_decl_base_type(decl, src)
        rewritten = _rewrite_heap_calls(decl, src)
        regs: list[str] = []
        for child in decl.named_children:
            if child.type in (
                "init_declarator",
                "identifier",
                "pointer_declarator",
                "array_declarator",
                "parenthesized_declarator",
            ):
                vname, pdepth, adims, is_fn = _unwrap_declarator(child, src)
                if not vname or is_fn:
                    continue
                disp, kind, sdef = _classify_scalar_or_ptr(base_t, pdepth, adims, structs)
                var_types[vname] = (base_t, sdef)
                regs.append(_make_reg_call(vname, disp, kind, sdef, adims, scope_lvl))
                if pdepth > 0 and child.type == "init_declarator":
                    val_n = child.child_by_field_name("value")
                    if val_n is not None and _contains_heap_alloc(val_n, src):
                        regs.append(_heap_tag_call(vname, base_t, sdef))
        return rewritten, regs

    def _emit_statement(stmt: Node, scope_lvl: int, is_void_fn: bool) -> str:
        stype = stmt.type
        end_line = stmt.end_point[0] + 1

        if stype == "compound_statement":
            return _emit_compound(stmt, scope_lvl + 1, is_void_fn)

        if stype == "declaration":
            rewritten, regs = _emit_declaration(stmt, scope_lvl)
            lines = [rewritten, *regs, f"__cm_step({end_line});"]
            return "\n".join(lines)

        if stype == "expression_statement":
            rewritten = _rewrite_heap_calls(stmt, src)
            extra: list[str] = []
            # Detect `lhs = malloc(...)` to tag heap block with pointer's type/struct serializer
            expr = next((c for c in stmt.named_children), None)
            if expr is not None and expr.type == "assignment_expression":
                lhs = expr.child_by_field_name("left")
                rhs = expr.child_by_field_name("right")
                if lhs is not None and rhs is not None and _contains_heap_alloc(rhs, src):
                    lhs_text = _text(lhs, src).strip()
                    resolved = _resolve_lhs_type(lhs)
                    if resolved is not None:
                        bt, sdef = resolved
                        extra.append(_heap_tag_call(f"({lhs_text})", bt, sdef))
            return "\n".join([rewritten, *extra, f"__cm_step({end_line});"])

        if stype == "return_statement":
            expr = next((c for c in stmt.named_children), None)
            if expr is None or is_void_fn:
                return "{ __cm_pop_frame(); return; }"
            expr_txt = _rewrite_heap_calls(expr, src)
            return f"return ({{ __typeof__({expr_txt}) __cm_rv = ({expr_txt}); __cm_pop_frame(); __cm_rv; }});"

        if stype == "if_statement":
            cond = stmt.child_by_field_name("condition")
            cons = stmt.child_by_field_name("consequence")
            alt = stmt.child_by_field_name("alternative")
            cond_txt = _rewrite_heap_calls(cond, src) if cond else "(1)"
            out = f"if {cond_txt} {_emit_stmt_as_block(cons, scope_lvl + 1, is_void_fn)}" if cons else ""
            if alt is not None:
                alt_body = next((c for c in alt.named_children), None)
                if alt_body is not None:
                    if alt_body.type == "if_statement":
                        out += f" else {_emit_statement(alt_body, scope_lvl, is_void_fn)}"
                    else:
                        out += f" else {_emit_stmt_as_block(alt_body, scope_lvl + 1, is_void_fn)}"
            return out

        if stype == "while_statement":
            cond = stmt.child_by_field_name("condition")
            body = stmt.child_by_field_name("body")
            cond_txt = _rewrite_heap_calls(cond, src) if cond else "(1)"
            body_txt = _emit_stmt_as_block(body, scope_lvl + 1, is_void_fn) if body else "{}"
            return f"while {cond_txt} {body_txt}"

        if stype == "do_statement":
            body = stmt.child_by_field_name("body")
            cond = stmt.child_by_field_name("condition")
            cond_txt = _rewrite_heap_calls(cond, src) if cond else "(0)"
            body_txt = _emit_stmt_as_block(body, scope_lvl + 1, is_void_fn) if body else "{}"
            return f"do {body_txt} while {cond_txt};"

        if stype == "for_statement":
            init_n = stmt.child_by_field_name("initializer")
            cond_n = stmt.child_by_field_name("condition")
            upd_n = stmt.child_by_field_name("update")
            body_n = stmt.child_by_field_name("body")
            for_line = stmt.start_point[0] + 1

            init_regs: list[str] = []
            if init_n is not None and init_n.type == "declaration":
                init_txt, init_regs = _emit_declaration(init_n, scope_lvl + 1)
                init_part = init_txt
            elif init_n is not None:
                init_part = _rewrite_heap_calls(init_n, src) + ";"
            else:
                init_part = ";"

            cond_part = _rewrite_heap_calls(cond_n, src) if cond_n else ""
            upd_part = _rewrite_heap_calls(upd_n, src) if upd_n else ""

            inner_body = (
                _emit_compound_inner(body_n, scope_lvl + 2, is_void_fn)
                if body_n is not None and body_n.type == "compound_statement"
                else (_emit_statement(body_n, scope_lvl + 2, is_void_fn) if body_n else "")
            )
            prefix = "\n".join([*init_regs, f"__cm_step({for_line});"])
            return (
                f"for ({init_part} {cond_part}; {upd_part}) {{\n"
                f"{prefix}\n{inner_body}\n"
                f"__cm_pop_scope({scope_lvl + 2});\n"
                f"}}\n__cm_pop_scope({scope_lvl + 1});"
            )

        if stype == "switch_statement":
            cond = stmt.child_by_field_name("condition")
            body = stmt.child_by_field_name("body")
            cond_txt = _rewrite_heap_calls(cond, src) if cond else "(0)"
            if body is None:
                return f"switch {cond_txt} {{}}"
            cases_out: list[str] = []
            for ch in body.named_children:
                if ch.type == "case_statement":
                    # Emit case/default label followed by instrumented statements
                    label_end = ch.start_byte
                    for sub in ch.children:
                        if sub.type == ":":
                            label_end = sub.end_byte
                            break
                    label_txt = src[ch.start_byte : label_end].decode("utf-8", errors="replace")
                    stmts_txt = "\n".join(
                        _emit_statement(sub, scope_lvl + 1, is_void_fn)
                        for sub in ch.named_children
                        if sub.start_byte >= label_end
                    )
                    cases_out.append(f"{label_txt}\n{stmts_txt}")
                else:
                    cases_out.append(_emit_statement(ch, scope_lvl + 1, is_void_fn))
            return f"switch {cond_txt} {{\n" + "\n".join(cases_out) + f"\n}}\n__cm_pop_scope({scope_lvl + 1});"

        return _rewrite_heap_calls(stmt, src)

    def _emit_compound_inner(
        comp: Node, scope_lvl: int, is_void_fn: bool
    ) -> str:
        parts: list[str] = []
        for ch in comp.named_children:
            if ch.type == "comment":
                continue
            parts.append(_emit_statement(ch, scope_lvl, is_void_fn))
        return "\n".join(parts)

    def _emit_compound(
        comp: Node, scope_lvl: int, is_void_fn: bool
    ) -> str:
        inner = _emit_compound_inner(comp, scope_lvl, is_void_fn)
        pop_line = (
            "__cm_pop_frame();" if scope_lvl == 0 else f"__cm_pop_scope({scope_lvl});"
        )
        return f"{{\n{inner}\n{pop_line}\n}}"

    def _emit_function(fn_node: Node) -> str:
        var_types.clear()
        decl = fn_node.child_by_field_name("declarator")
        body = fn_node.child_by_field_name("body")
        if decl is None or body is None:
            return _text(fn_node, src)

        # Extract function name and parameter list
        fn_name = "func"
        param_list: Node | None = None
        cur: Node | None = decl
        while cur is not None:
            if cur.type == "function_declarator":
                name_n = cur.child_by_field_name("declarator")
                if name_n is not None:
                    fn_name = _text(name_n, src).strip()
                param_list = cur.child_by_field_name("parameters")
                break
            cur = cur.child_by_field_name("declarator")

        ret_type_txt = src[fn_node.start_byte : decl.start_byte].decode(
            "utf-8", errors="replace"
        ).strip()
        is_void_fn = ret_type_txt == "void" and not _text(decl, src).lstrip().startswith("*")

        param_regs: list[str] = []
        if param_list is not None:
            for p in param_list.named_children:
                if p.type != "parameter_declaration":
                    continue
                p_decl = p.child_by_field_name("declarator")
                if p_decl is None:
                    continue
                p_base = _extract_decl_base_type(p, src)
                pname, pdepth, adims, is_fn = _unwrap_declarator(p_decl, src)
                if not pname or is_fn:
                    continue
                disp, kind, sdef = _classify_scalar_or_ptr(p_base, pdepth, adims, structs)
                var_types[pname] = (p_base, sdef)
                param_regs.append(
                    _make_reg_call(pname, disp, kind, sdef, adims, 0, is_param=True)
                )

        header = src[fn_node.start_byte : body.start_byte].decode("utf-8", errors="replace")
        inner = _emit_compound_inner(body, 0, is_void_fn)
        prolog = "\n".join([f'__cm_push_frame("{fn_name}");', *param_regs])
        return f"{header}{{\n{prolog}\n{inner}\n__cm_pop_frame();\n}}"

    out_chunks: list[str] = [
        _C_TRACE_PREAMBLE.replace("__MAX_STEPS_PLACEHOLDER__", str(int(max_steps)))
    ]

    pending_serializers: list[StructDefInfo] = []

    def _flush_serializers() -> None:
        while pending_serializers:
            sdef = pending_serializers.pop(0)
            if id(sdef) not in emitted_serializers:
                emitted_serializers.add(id(sdef))
                out_chunks.append(_emit_struct_serializer(sdef))

    for child in root.children:
        if child.type == "function_definition":
            _flush_serializers()
            out_chunks.append(_emit_function(child))
        else:
            out_chunks.append(_text(child, src))
            if child.type in ("struct_specifier", "type_definition", "declaration"):
                stack = [child]
                while stack:
                    cur = stack.pop()
                    if cur.type == "type_definition":
                        alias_n = cur.child_by_field_name("declarator")
                        if alias_n is not None:
                            sdef = structs.get(_text(alias_n, src).strip())
                            if sdef is not None and id(sdef) not in emitted_serializers:
                                pending_serializers.append(sdef)
                    elif cur.type == "struct_specifier" and cur.child_by_field_name("body") is not None:
                        tag_n = cur.child_by_field_name("name")
                        if tag_n is not None:
                            sdef = structs.get(f"struct {_text(tag_n, src).strip()}")
                            if sdef is not None and id(sdef) not in emitted_serializers:
                                pending_serializers.append(sdef)
                    stack.extend(cur.named_children)
            if child.type in (";", "type_definition", "declaration"):
                _flush_serializers()

    _flush_serializers()
    return "\n".join(out_chunks) + "\n"
