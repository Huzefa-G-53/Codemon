import type { BugHuntInputSpec } from "@/types/bugHunt";

export interface ClientFormatFeedback {
  valid: boolean;
  hint: string;
  formatLabel: string;
}

export function describeInputSpec(spec: BugHuntInputSpec): string[] {
  const c = spec.constraints;
  const parts: string[] = [];

  if (spec.input_kind === "single_int") {
    parts.push("1 integer");
  } else if (spec.input_kind === "int_pair") {
    parts.push("2 space-separated integers");
  } else if (spec.input_kind === "int_list") {
    const lenDesc =
      c.min_length != null && c.max_length != null
        ? `${c.min_length}..${c.max_length}`
        : c.min_length != null
          ? `>= ${c.min_length}`
          : c.max_length != null
            ? `<= ${c.max_length}`
            : ">= 0";
    parts.push(`Line 1: N (${lenDesc}) · Line 2: N integers`);
    if (c.sorted) parts.push("must be sorted");
    if (c.distinct) parts.push("distinct values");
  } else if (spec.input_kind === "string") {
    const lenDesc =
      c.min_length != null && c.max_length != null
        ? `${c.min_length}..${c.max_length} chars`
        : c.max_length != null
          ? `<= ${c.max_length} chars`
          : "single-line string";
    parts.push(lenDesc);
    if (c.allowed_charset) {
      parts.push(
        c.allowed_charset.length <= 12
          ? `charset: ${c.allowed_charset}`
          : `charset: ${c.allowed_charset.slice(0, 12)}…`,
      );
    }
  } else if (spec.input_kind === "matrix_2d") {
    parts.push("Line 1: R C · next R lines: C integers");
  }

  if (c.min_value != null || c.max_value != null) {
    parts.push(
      `range [${c.min_value ?? "-∞"}, ${c.max_value ?? "+∞"}]`,
    );
  }
  parts.push(`max ${spec.max_stdin_chars} chars`);
  return parts;
}

export function validateClientProbeInput(
  stdin: string,
  spec: BugHuntInputSpec,
): ClientFormatFeedback {
  const formatLabel = describeInputSpec(spec).join(" · ");
  if (stdin.includes("\0")) {
    return { valid: false, hint: "Null bytes are not allowed.", formatLabel };
  }
  if (stdin.length > spec.max_stdin_chars) {
    return {
      valid: false,
      hint: `Exceeds max ${spec.max_stdin_chars} characters (${stdin.length}).`,
      formatLabel,
    };
  }

  const c = spec.constraints;
  const cleaned = stdin.replace(/\r\n/g, "\n");

  if (spec.input_kind === "string") {
    const text = cleaned.endsWith("\n") ? cleaned.slice(0, -1) : cleaned;
    if (text.includes("\n")) {
      return { valid: false, hint: "Expected a single-line string.", formatLabel };
    }
    if (c.min_length != null && text.length < c.min_length) {
      return {
        valid: false,
        hint: `Length ${text.length} < min ${c.min_length}.`,
        formatLabel,
      };
    }
    if (c.max_length != null && text.length > c.max_length) {
      return {
        valid: false,
        hint: `Length ${text.length} > max ${c.max_length}.`,
        formatLabel,
      };
    }
    if (c.allowed_charset) {
      const allowed = new Set(c.allowed_charset.split(""));
      const bad = [...text].find((ch) => !allowed.has(ch));
      if (bad) {
        return {
          valid: false,
          hint: `Character "${bad}" is outside allowed charset.`,
          formatLabel,
        };
      }
    }
    return {
      valid: true,
      hint: `Ready (${text.length} char${text.length === 1 ? "" : "s"}).`,
      formatLabel,
    };
  }

  const tokens = cleaned.trim().split(/\s+/).filter(Boolean);
  const intRe = /^[+-]?\d+$/;

  if (spec.input_kind === "single_int") {
    if (tokens.length !== 1) {
      return {
        valid: false,
        hint: `Expected 1 integer, got ${tokens.length}.`,
        formatLabel,
      };
    }
    if (!intRe.test(tokens[0])) {
      return { valid: false, hint: `"${tokens[0]}" is not an integer.`, formatLabel };
    }
    const v = Number(tokens[0]);
    if (c.min_value != null && v < c.min_value) {
      return { valid: false, hint: `${v} < min ${c.min_value}.`, formatLabel };
    }
    if (c.max_value != null && v > c.max_value) {
      return { valid: false, hint: `${v} > max ${c.max_value}.`, formatLabel };
    }
    return { valid: true, hint: `Valid integer (${v}).`, formatLabel };
  }

  if (spec.input_kind === "int_pair") {
    if (tokens.length !== 2) {
      return {
        valid: false,
        hint: `Expected 2 integers, got ${tokens.length}.`,
        formatLabel,
      };
    }
    for (const tok of tokens) {
      if (!intRe.test(tok)) {
        return { valid: false, hint: `"${tok}" is not an integer.`, formatLabel };
      }
      const v = Number(tok);
      if (c.min_value != null && v < c.min_value) {
        return { valid: false, hint: `${v} < min ${c.min_value}.`, formatLabel };
      }
      if (c.max_value != null && v > c.max_value) {
        return { valid: false, hint: `${v} > max ${c.max_value}.`, formatLabel };
      }
    }
    return { valid: true, hint: `Valid pair (${tokens[0]}, ${tokens[1]}).`, formatLabel };
  }

  if (spec.input_kind === "int_list") {
    const extra = c.extra_header_ints ?? 0;
    if (tokens.length < 1 + extra) {
      return {
        valid: false,
        hint: "Enter length N on line 1, then N integers on line 2.",
        formatLabel,
      };
    }
    if (!intRe.test(tokens[0])) {
      return { valid: false, hint: "First token N must be an integer.", formatLabel };
    }
    const n = Number(tokens[0]);
    if (n < 0) {
      return { valid: false, hint: "Length N must be >= 0.", formatLabel };
    }
    if (c.min_length != null && n < c.min_length) {
      return { valid: false, hint: `N=${n} < min length ${c.min_length}.`, formatLabel };
    }
    if (c.max_length != null && n > c.max_length) {
      return { valid: false, hint: `N=${n} > max length ${c.max_length}.`, formatLabel };
    }
    const elemTokens = tokens.slice(1 + extra);
    if (elemTokens.length !== n) {
      return {
        valid: false,
        hint: `Header says N=${n}, but ${elemTokens.length} element(s) provided.`,
        formatLabel,
      };
    }
    const vals: number[] = [];
    for (const tok of elemTokens) {
      if (!intRe.test(tok)) {
        return { valid: false, hint: `"${tok}" is not an integer.`, formatLabel };
      }
      const v = Number(tok);
      if (c.min_value != null && v < c.min_value) {
        return { valid: false, hint: `${v} < min ${c.min_value}.`, formatLabel };
      }
      if (c.max_value != null && v > c.max_value) {
        return { valid: false, hint: `${v} > max ${c.max_value}.`, formatLabel };
      }
      vals.push(v);
    }
    if (c.sorted) {
      for (let i = 1; i < vals.length; i++) {
        if (vals[i] < vals[i - 1]) {
          return {
            valid: false,
            hint: "Elements must be sorted in non-decreasing order.",
            formatLabel,
          };
        }
      }
    }
    if (c.distinct && new Set(vals).size !== vals.length) {
      return {
        valid: false,
        hint: "Elements must be distinct.",
        formatLabel,
      };
    }
    return { valid: true, hint: `Ready (N=${n}).`, formatLabel };
  }

  // matrix_2d
  if (tokens.length < 2 || !intRe.test(tokens[0]) || !intRe.test(tokens[1])) {
    return { valid: false, hint: "Start with integer dimensions R C.", formatLabel };
  }
  const r = Number(tokens[0]);
  const cols = Number(tokens[1]);
  if (r < 1 || cols < 1) {
    return { valid: false, hint: "Dimensions R and C must be >= 1.", formatLabel };
  }
  if (tokens.length - 2 !== r * cols) {
    return {
      valid: false,
      hint: `Expected ${r * cols} entries for ${r}x${cols}, got ${tokens.length - 2}.`,
      formatLabel,
    };
  }
  return { valid: true, hint: `Ready (${r}x${cols} matrix).`, formatLabel };
}
