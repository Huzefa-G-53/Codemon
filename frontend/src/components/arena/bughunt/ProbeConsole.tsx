"use client";

import { useMemo } from "react";
import {
  AlertOctagon,
  CheckCircle2,
  Clock,
  Loader2,
  Play,
  ShieldAlert,
  Terminal,
  XCircle,
} from "lucide-react";
import type {
  BugHuntInputSpec,
  BugHuntProbeVerdict,
  BugHuntVerdictType,
} from "@/types/bugHunt";
import { validateClientProbeInput } from "@/components/arena/bughunt/inputFormatHelper";

export interface ProbeHistoryEntry {
  id: number;
  stdin: string;
  verdict: BugHuntProbeVerdict;
}

interface ProbeConsoleProps {
  inputSpec: BugHuntInputSpec;
  stdin: string;
  onChangeStdin: (next: string) => void;
  onSubmitProbe: () => void;
  busy: boolean;
  finished: boolean;
  probeBudget: number;
  probesUsed: number;
  probesRemaining: number;
  history: ProbeHistoryEntry[];
}

function pipColor(verdict?: BugHuntVerdictType): string {
  if (!verdict) return "border-[var(--border-strong)] bg-[var(--bg-canvas)]";
  if (
    verdict === "BROKEN_OUTPUT" ||
    verdict === "BROKEN_CRASH" ||
    verdict === "BROKEN_TIMEOUT"
  ) {
    return "border-[var(--accent)] bg-[var(--accent)]";
  }
  if (verdict === "SURVIVED") {
    return "border-[var(--fg-primary)] bg-[var(--fg-primary)]";
  }
  return "border-[var(--border-strong)] bg-[var(--fg-muted)]";
}

function verdictBadge(verdict: BugHuntVerdictType): {
  label: string;
  classes: string;
  icon: typeof CheckCircle2;
} {
  switch (verdict) {
    case "BROKEN_CRASH":
      return {
        label: "Crash / Sanitizer",
        classes: "border-[var(--danger-border)] text-[var(--danger)]",
        icon: AlertOctagon,
      };
    case "BROKEN_OUTPUT":
      return {
        label: "Output Mismatch",
        classes: "border-[var(--accent-border)] text-[var(--accent)]",
        icon: XCircle,
      };
    case "BROKEN_TIMEOUT":
      return {
        label: "Timeout",
        classes: "border-[var(--accent-border)] text-[var(--accent)]",
        icon: Clock,
      };
    case "INVALID_INPUT":
      return {
        label: "Invalid Input",
        classes: "border-[var(--border-strong)] text-[var(--fg-secondary)]",
        icon: ShieldAlert,
      };
    default:
      return {
        label: "Passed",
        classes: "border-[var(--border-strong)] text-[var(--fg-primary)]",
        icon: CheckCircle2,
      };
  }
}

export function ProbeConsole({
  inputSpec,
  stdin,
  onChangeStdin,
  onSubmitProbe,
  busy,
  finished,
  probeBudget,
  probesUsed,
  probesRemaining,
  history,
}: ProbeConsoleProps) {
  const feedback = useMemo(
    () => validateClientProbeInput(stdin, inputSpec),
    [stdin, inputSpec],
  );

  const consumedEntries = useMemo(
    () => history.filter((h) => h.verdict.probe_consumed),
    [history],
  );

  const canProbe =
    !busy && !finished && probesRemaining > 0 && stdin.length > 0;

  return (
    <div className="flex flex-col rounded-lg border border-[var(--border)] bg-[var(--bg-surface)] text-[var(--fg-primary)]">
      {/* Header + Probe Pips */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-3">
        <div className="flex items-center gap-2">
          <Terminal className="h-3.5 w-3.5 text-[var(--fg-secondary)]" />
          <span className="text-xs font-medium text-[var(--fg-secondary)]">
            Probe Console
          </span>
        </div>
        <div
          className="flex items-center gap-2"
          aria-label={`Probes used: ${probesUsed} of ${probeBudget}`}
        >
          <div className="flex items-center gap-1.5">
            {Array.from({ length: probeBudget }).map((_, idx) => {
              const entry = consumedEntries[idx];
              return (
                <span
                  key={idx}
                  title={
                    entry
                      ? `Probe ${idx + 1}: ${entry.verdict.verdict}`
                      : `Probe slot ${idx + 1}: unused`
                  }
                  className={`h-2 w-2 rounded-full border transition-colors ${pipColor(
                    entry?.verdict.verdict,
                  )}`}
                />
              );
            })}
          </div>
          <span className="font-mono text-[11px] tabular-nums text-[var(--fg-secondary)]">
            {probesRemaining}/{probeBudget}
          </span>
        </div>
      </div>

      {/* Stdin Input Editor */}
      <div className="space-y-3 p-4">
        <div className="flex items-center justify-between gap-2">
          <label
            htmlFor="bughunt-probe-stdin"
            className="text-xs font-medium text-[var(--fg-secondary)]"
          >
            Stdin
          </label>
          <span
            className={`font-mono text-[11px] ${
              feedback.valid ? "text-[var(--fg-secondary)]" : "text-[var(--accent)]"
            }`}
          >
            {feedback.hint}
          </span>
        </div>

        <textarea
          id="bughunt-probe-stdin"
          value={stdin}
          disabled={finished || probesRemaining <= 0}
          onChange={(e) => onChangeStdin(e.target.value)}
          onKeyDown={(e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && canProbe) {
              e.preventDefault();
              onSubmitProbe();
            }
          }}
          rows={3}
          spellCheck={false}
          placeholder="Enter test stdin..."
          className="w-full resize-y rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none disabled:opacity-60"
        />

        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-mono text-[11px] text-[var(--fg-muted)]">
            {feedback.formatLabel}
          </span>
          <button
            type="button"
            disabled={!canProbe}
            onClick={onSubmitProbe}
            className="inline-flex h-9 cursor-pointer items-center gap-2 rounded-md bg-[var(--fg-primary)] px-4 text-xs font-medium text-[var(--bg-canvas)] transition-colors hover:bg-[var(--accent)] hover:text-[var(--accent-fg)] disabled:cursor-not-allowed disabled:opacity-40"
          >
            {busy ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            Run Probe
          </button>
        </div>
      </div>

      {/* Verdict Stack */}
      {history.length > 0 && (
        <div className="space-y-2.5 border-t border-[var(--border)] p-4">
          <div className="text-xs font-medium text-[var(--fg-secondary)]">
            Results ({history.length})
          </div>
          <div className="max-h-[340px] space-y-2.5 overflow-y-auto pr-1">
            {[...history].reverse().map((item) => {
              const badge = verdictBadge(item.verdict.verdict);
              const Icon = badge.icon;
              return (
                <div
                  key={item.id}
                  className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-md border bg-[var(--bg-surface)] px-2 py-0.5 font-mono text-[11px] font-medium ${badge.classes}`}
                    >
                      <Icon className="h-3 w-3 shrink-0" />
                      {badge.label}
                    </span>
                    <div className="flex items-center gap-2 font-mono text-[11px] text-[var(--fg-secondary)]">
                      {item.verdict.error_tag && (
                        <span className="rounded-md border border-[var(--border)] px-1.5 py-0.5 text-[var(--fg-primary)]">
                          {item.verdict.error_tag}
                        </span>
                      )}
                      {item.verdict.runtime_ms > 0 && (
                        <span>{item.verdict.runtime_ms}ms</span>
                      )}
                    </div>
                  </div>

                  {/* Input */}
                  <div className="mt-2 font-mono text-[11px] text-[var(--fg-secondary)]">
                    stdin:{" "}
                    <span className="break-all text-[var(--fg-primary)]">
                      {JSON.stringify(item.stdin.trim())}
                    </span>
                  </div>

                  {/* Invalid reason */}
                  {item.verdict.verdict === "INVALID_INPUT" &&
                    item.verdict.reason && (
                      <div className="mt-2 rounded-md border border-[var(--border)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono text-[11px] text-[var(--fg-secondary)]">
                        {item.verdict.reason}
                      </div>
                    )}

                  {/* Crash / Sanitizer summary */}
                  {item.verdict.verdict === "BROKEN_CRASH" && (
                    <div className="mt-2 space-y-1.5 rounded-md border border-[var(--danger-border)] bg-[var(--bg-surface)] p-2.5">
                      <div className="font-mono text-xs font-medium text-[var(--danger)]">
                        {item.verdict.sanitizer_summary ||
                          "Runtime crash or sanitizer violation"}
                      </div>
                      {item.verdict.stderr_excerpt && (
                        <pre className="overflow-x-auto whitespace-pre-wrap break-words font-mono text-[11px] leading-relaxed text-[var(--fg-secondary)]">
                          {item.verdict.stderr_excerpt}
                        </pre>
                      )}
                    </div>
                  )}

                  {/* Expected vs Actual */}
                  {item.verdict.verdict !== "INVALID_INPUT" && (
                    <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                      <div className="rounded-md border border-[var(--border)] bg-[var(--bg-surface)] p-2">
                        <div className="font-mono text-[10px] uppercase tracking-wider text-[var(--fg-muted)]">
                          Expected
                        </div>
                        <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap break-all font-mono text-xs text-[var(--fg-primary)]">
                          {item.verdict.expected_stdout.trim() || "(empty)"}
                        </pre>
                      </div>
                      <div className="rounded-md border border-[var(--border)] bg-[var(--bg-surface)] p-2">
                        <div
                          className={`font-mono text-[10px] uppercase tracking-wider ${
                            item.verdict.verdict === "SURVIVED"
                              ? "text-[var(--fg-muted)]"
                              : "text-[var(--accent)]"
                          }`}
                        >
                          Actual
                        </div>
                        <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap break-all font-mono text-xs text-[var(--fg-primary)]">
                          {item.verdict.actual_stdout.trim() || "(empty)"}
                        </pre>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
