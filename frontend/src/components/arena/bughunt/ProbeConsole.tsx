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
  if (!verdict) return "border-[#272E42] bg-[#0C0E14]";
  if (
    verdict === "BROKEN_OUTPUT" ||
    verdict === "BROKEN_CRASH" ||
    verdict === "BROKEN_TIMEOUT"
  ) {
    return "border-[#E04F33] bg-[#E04F33] shadow-[0_0_8px_rgba(224,79,51,0.5)]";
  }
  if (verdict === "SURVIVED") {
    return "border-[#15803D] bg-[#15803D]/80";
  }
  return "border-[#F59E0B] bg-[#F59E0B]";
}

function verdictBadge(verdict: BugHuntVerdictType): {
  label: string;
  classes: string;
  icon: typeof CheckCircle2;
} {
  switch (verdict) {
    case "BROKEN_CRASH":
      return {
        label: "BROKEN · CRASH / SANITIZER",
        classes: "border-[#EF4444]/50 bg-[#EF4444]/15 text-[#FCA5A5]",
        icon: AlertOctagon,
      };
    case "BROKEN_OUTPUT":
      return {
        label: "BROKEN · OUTPUT MISMATCH",
        classes: "border-[#E04F33]/60 bg-[#E04F33]/15 text-[#FDBA74]",
        icon: XCircle,
      };
    case "BROKEN_TIMEOUT":
      return {
        label: "BROKEN · TIMEOUT",
        classes: "border-[#F59E0B]/50 bg-[#F59E0B]/15 text-[#FDE68A]",
        icon: Clock,
      };
    case "INVALID_INPUT":
      return {
        label: "INVALID INPUT · NO PROBE USED",
        classes: "border-[#F59E0B]/40 bg-[#F59E0B]/10 text-[#FCD34D]",
        icon: ShieldAlert,
      };
    default:
      return {
        label: "SURVIVED · MATCHES ORACLE",
        classes: "border-[#15803D]/50 bg-[#15803D]/15 text-[#86EFAC]",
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
    <div className="flex flex-col rounded-[4px] border border-[#272E42] bg-[#141822] text-[#F8FAFC]">
      {/* Header + 6 Probe Pips */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#272E42] px-4 py-3">
        <div className="flex items-center gap-2">
          <Terminal className="h-4 w-4 text-[#E04F33]" />
          <span className="font-mono text-xs font-semibold uppercase tracking-wider text-[#F8FAFC]">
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
                  className={`h-2.5 w-2.5 rounded-full border transition-all ${pipColor(
                    entry?.verdict.verdict,
                  )}`}
                />
              );
            })}
          </div>
          <span className="font-mono text-[11px] uppercase tracking-wider tabular-nums text-[#94A3B8]">
            {probesRemaining}/{probeBudget} left
          </span>
        </div>
      </div>

      {/* Stdin Input Editor + Live Format Hint */}
      <div className="space-y-2.5 p-4">
        <div className="flex items-center justify-between gap-2">
          <label
            htmlFor="bughunt-probe-stdin"
            className="font-mono text-[11px] uppercase tracking-wider text-[#94A3B8]"
          >
            Craft Adversarial Stdin
          </label>
          <span
            className={`font-mono text-[11px] ${
              feedback.valid ? "text-[#86EFAC]" : "text-[#FCD34D]"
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
          placeholder="Type stdin matching the input spec..."
          className="w-full resize-y rounded-[4px] border border-[#2A2D36] bg-[#16181D] px-3 py-2 font-mono text-[13px] text-[#F8FAFC] placeholder:text-[#64748B] focus:border-[#E04F33] focus:outline-none disabled:opacity-60"
        />

        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-mono text-[11px] text-[#94A3B8]">
            {feedback.formatLabel}
          </span>
          <button
            type="button"
            disabled={!canProbe}
            onClick={onSubmitProbe}
            className="inline-flex cursor-pointer items-center gap-2 rounded-[4px] border-b-2 border-[#A8321B] bg-[#E04F33] px-4 py-2 font-mono text-xs font-semibold uppercase tracking-wider text-white transition-all hover:bg-[#C94126] active:translate-y-[1px] disabled:cursor-not-allowed disabled:border-[#272E42] disabled:bg-[#1B2130] disabled:text-[#64748B]"
          >
            {busy ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            Probe
            <kbd className="rounded-[2px] border border-white/25 px-1 text-[10px]">
              ⌘↵
            </kbd>
          </button>
        </div>
      </div>

      {/* Verdict Stack */}
      {history.length > 0 && (
        <div className="space-y-3 border-t border-[#272E42] bg-[#0C0E14]/60 p-4">
          <div className="font-mono text-[11px] uppercase tracking-wider text-[#94A3B8]">
            Probe Verdict Stack ({history.length})
          </div>
          <div className="max-h-[340px] space-y-2.5 overflow-y-auto pr-1">
            {[...history].reverse().map((item) => {
              const badge = verdictBadge(item.verdict.verdict);
              const Icon = badge.icon;
              return (
                <div
                  key={item.id}
                  className="rounded-[4px] border border-[#272E42] bg-[#141822] p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-[2px] border px-2 py-0.5 font-mono text-[11px] font-medium ${badge.classes}`}
                    >
                      <Icon className="h-3.5 w-3.5 shrink-0" />
                      {badge.label}
                    </span>
                    <div className="flex items-center gap-2 font-mono text-[11px] text-[#94A3B8]">
                      {item.verdict.error_tag && (
                        <span className="rounded-[2px] border border-[#272E42] bg-[#1B2130] px-1.5 py-0.5 text-[#CBD5E1]">
                          {item.verdict.error_tag}
                        </span>
                      )}
                      {item.verdict.runtime_ms > 0 && (
                        <span>{item.verdict.runtime_ms}ms</span>
                      )}
                    </div>
                  </div>

                  {/* Input pill */}
                  <div className="mt-2 font-mono text-[11px] text-[#94A3B8]">
                    stdin:{" "}
                    <span className="break-all text-[#F8FAFC]">
                      {JSON.stringify(item.stdin.trim())}
                    </span>
                  </div>

                  {/* Invalid reason */}
                  {item.verdict.verdict === "INVALID_INPUT" &&
                    item.verdict.reason && (
                      <div className="mt-2 rounded-[3px] border border-[#F59E0B]/30 bg-[#F59E0B]/10 px-2.5 py-1.5 font-mono text-[11px] text-[#FDE68A]">
                        {item.verdict.reason}
                      </div>
                    )}

                  {/* Crash / Sanitizer summary */}
                  {item.verdict.verdict === "BROKEN_CRASH" && (
                    <div className="mt-2 space-y-1.5 rounded-[3px] border border-[#EF4444]/40 bg-[#EF4444]/10 p-2.5">
                      <div className="font-mono text-xs font-semibold text-[#FCA5A5]">
                        {item.verdict.sanitizer_summary ||
                          "Runtime crash or sanitizer violation"}
                      </div>
                      {item.verdict.stderr_excerpt && (
                        <pre className="overflow-x-auto whitespace-pre-wrap break-words font-mono text-[11px] leading-relaxed text-[#FECACA]/90">
                          {item.verdict.stderr_excerpt}
                        </pre>
                      )}
                    </div>
                  )}

                  {/* Expected vs Actual Side by Side */}
                  {item.verdict.verdict !== "INVALID_INPUT" && (
                    <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                      <div className="rounded-[3px] border border-[#272E42] bg-[#16181D] p-2">
                        <div className="font-mono text-[10px] uppercase tracking-wider text-[#86EFAC]">
                          Expected (Oracle)
                        </div>
                        <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap break-all font-mono text-xs text-[#F8FAFC]">
                          {item.verdict.expected_stdout.trim() || "(empty)"}
                        </pre>
                      </div>
                      <div className="rounded-[3px] border border-[#272E42] bg-[#16181D] p-2">
                        <div
                          className={`font-mono text-[10px] uppercase tracking-wider ${
                            item.verdict.verdict === "SURVIVED"
                              ? "text-[#86EFAC]"
                              : "text-[#FCA5A5]"
                          }`}
                        >
                          Actual (AI Code)
                        </div>
                        <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap break-all font-mono text-xs text-[#F8FAFC]">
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
