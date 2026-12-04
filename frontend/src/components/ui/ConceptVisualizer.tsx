"use client";

import { useMemo } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Loader2,
  MessageSquare,
  RotateCw,
  Terminal,
} from "lucide-react";
import { getActiveCodeKey, useWorkspaceStore } from "@/store/useWorkspaceStore";
import type { ConceptType, WorkspaceStage } from "@/types/workspace";

interface ConceptVisualizerProps {
  conceptType?: ConceptType;
  slug?: string;
  variant?: "light" | "dark";
}

function shortHex(addr: string | null): string {
  if (!addr) return "";
  if (addr === "NULL" || addr.length <= 10) return addr;
  if (addr.startsWith("0x")) {
    return `0x…${addr.slice(-4)}`;
  }
  return addr;
}

export function ConceptVisualizer({
  slug,
  variant = "light",
}: ConceptVisualizerProps) {
  const storeSlug = useWorkspaceStore((s) => s.conceptSlug);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const language = useWorkspaceStore((s) => s.language);
  const codeByKey = useWorkspaceStore((s) => s.codeByKey);

  const traceResult = useWorkspaceStore((s) => s.traceResult);
  const tracedCodeSnapshot = useWorkspaceStore((s) => s.tracedCodeSnapshot);
  const traceLoading = useWorkspaceStore((s) => s.traceLoading);
  const activeTraceStepIndex = useWorkspaceStore((s) => s.activeTraceStepIndex);
  const isStreamingChat = useWorkspaceStore((s) => s.isStreamingChat);

  const runCodeTrace = useWorkspaceStore((s) => s.runCodeTrace);
  const setActiveTraceStepIndex = useWorkspaceStore(
    (s) => s.setActiveTraceStepIndex,
  );
  const sendMentorMessage = useWorkspaceStore((s) => s.sendMentorMessage);

  const effectiveSlug = slug || storeSlug;
  const stage: WorkspaceStage = stageByConcept[effectiveSlug] ?? "learn";
  const activeKey = getActiveCodeKey(
    stage,
    effectiveSlug,
    activeQuestionId,
    language,
  );
  const currentCode = codeByKey[activeKey] ?? "";
  const isStale =
    traceResult !== null &&
    tracedCodeSnapshot !== null &&
    currentCode !== tracedCodeSnapshot;

  const isDark = variant === "dark";
  const shellClass = isDark
    ? "rounded-xl border border-[#2A2D36] bg-[#111317] p-3.5 text-white"
    : "rounded-xl border border-[#E2DFD7] bg-white p-4 text-[#141518]";
  const subTextClass = isDark ? "text-[#A1A5B0]" : "text-[#52555E]";

  const steps = traceResult?.steps ?? [];
  const safeIndex =
    steps.length > 0 ? Math.min(activeTraceStepIndex, steps.length - 1) : 0;
  const activeStep = steps[safeIndex] ?? null;
  const lastStep = steps.length > 0 ? steps[steps.length - 1] : null;

  const addressToName = useMemo(() => {
    const map = new Map<string, string>();
    if (!activeStep) return map;
    for (const frame of activeStep.frames) {
      for (const v of frame.variables) {
        if (v.address && v.address !== "NULL") {
          const label =
            frame.function === activeStep.function
              ? v.name
              : `${frame.function}.${v.name}`;
          if (!map.has(v.address)) {
            map.set(v.address, label);
          }
        }
      }
    }
    return map;
  }, [activeStep]);

  // 1. Loading State
  if (traceLoading) {
    return (
      <div className={shellClass}>
        <div className="flex items-center justify-center gap-2.5 py-8 font-mono text-xs">
          <Loader2 className="h-4 w-4 animate-spin text-[#3B82F6]" />
          <span className={subTextClass}>
            Tracing live {language === "c" ? "C17" : "Python"} stack frames &amp;
            memory addresses...
          </span>
        </div>
      </div>
    );
  }

  // 2. Initial / Empty State
  if (!traceResult) {
    return (
      <div className={shellClass}>
        <div className="flex flex-col items-start justify-between gap-3 sm:flex-row sm:items-center">
          <div>
            <div className="font-mono text-[11px] font-bold uppercase tracking-wider text-[#3B82F6]">
              Deterministic Execution Tracer
            </div>
            <p className={`mt-1 text-xs leading-relaxed ${subTextClass}`}>
              Step through live C17 &amp; Python stack frames, addresses, and
              pointer targets from your editor code.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void runCodeTrace(effectiveSlug)}
            className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-lg bg-[#1D4ED8] px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#1E40AF]"
          >
            <Activity className="h-3.5 w-3.5" />
            Trace Current Code
          </button>
        </div>
      </div>
    );
  }

  // 3. Compile Error or Zero-Step Error State
  if (traceResult.status !== "ok" && steps.length === 0) {
    return (
      <div className={shellClass}>
        <div className="rounded-lg border border-[#BE123C]/50 bg-[#BE123C]/10 p-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-bold text-[#BE123C]">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>
                {traceResult.status === "compile_error"
                  ? "Compilation Error"
                  : traceResult.status === "timeout"
                    ? "Execution Timed Out"
                    : "Runtime Error"}
              </span>
              {traceResult.classified_error_tag && (
                <span className="rounded-full border border-[#BE123C]/40 bg-[#BE123C]/15 px-2 py-0.5 font-mono text-[10px]">
                  {traceResult.classified_error_tag}
                </span>
              )}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={isStreamingChat}
                onClick={() =>
                  void sendMentorMessage(
                    `Help me understand this ${traceResult.status.replace("_", " ")} while tracing my ${language} code.`,
                  )
                }
                className="inline-flex cursor-pointer items-center gap-1 rounded-md bg-[#16181D] px-2.5 py-1 text-[11px] font-semibold text-white transition-colors hover:bg-[#272A34] disabled:opacity-50"
              >
                <MessageSquare className="h-3 w-3" />
                Ask Mentor →
              </button>
              <button
                type="button"
                onClick={() => void runCodeTrace(effectiveSlug)}
                className="inline-flex cursor-pointer items-center gap-1 rounded-md bg-[#1D4ED8] px-2.5 py-1 text-[11px] font-semibold text-white transition-colors hover:bg-[#1E40AF]"
              >
                <RotateCw className="h-3 w-3" />
                Re-Trace
              </button>
            </div>
          </div>

          {traceResult.error_message && (
            <pre className="mt-2.5 max-h-36 overflow-auto rounded-md bg-[#16181D] p-2.5 font-mono text-[11px] leading-relaxed text-[#FECDD3]">
              {traceResult.error_message}
            </pre>
          )}
        </div>
      </div>
    );
  }

  // 4. Valid Trace With Zero Executable Steps
  if (!activeStep) {
    return (
      <div className={shellClass}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className={`text-xs ${subTextClass}`}>
            No executable statements were reached during tracing. Add statements
            inside your entry code and trace again.
          </p>
          <button
            type="button"
            onClick={() => void runCodeTrace(effectiveSlug)}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#1D4ED8] px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#1E40AF]"
          >
            <RotateCw className="h-3.5 w-3.5" />
            Re-Trace
          </button>
        </div>
      </div>
    );
  }

  // 5. Full Real Execution Step Scrubber + Stack Frame & Pointer Cards
  return (
    <div className={shellClass}>
      {/* Header Metadata & Re-Trace Trigger */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="rounded-md bg-[#1D4ED8] px-2 py-0.5 font-mono text-[11px] font-bold tabular-nums text-white">
            Step {safeIndex + 1} / {steps.length}
          </span>
          <span className="rounded-md border border-[#3B82F6]/40 bg-[#3B82F6]/15 px-2 py-0.5 font-mono text-[11px] font-semibold text-[#2563EB]">
            Line {activeStep.line}
          </span>
          <span
            className={`rounded-md px-2 py-0.5 font-mono text-[11px] font-semibold ${
              isDark
                ? "bg-[#272A34] text-[#E2E8F0]"
                : "border border-[#E2DFD7] bg-[#F7F6F2] text-[#141518]"
            }`}
          >
            {activeStep.function === "<module>"
              ? "<module>"
              : `${activeStep.function}()`}
          </span>
          {traceResult.truncated && (
            <span className="rounded-md border border-[#F59E0B]/40 bg-[#F59E0B]/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-[#B45309]">
              Truncated
            </span>
          )}
          {isStale && (
            <span className="rounded-md border border-[#E04F33]/40 bg-[#E04F33]/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-[#E04F33]">
              Code edited
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={() => void runCodeTrace(effectiveSlug)}
          className={`inline-flex cursor-pointer items-center gap-1 rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${
            isStale
              ? "bg-[#E04F33] text-white hover:bg-[#C94126]"
              : isDark
                ? "bg-[#272A34] text-white hover:bg-[#343846]"
                : "border border-[#E2DFD7] bg-[#F7F6F2] text-[#141518] hover:bg-[#ECEAE3]"
          }`}
        >
          <RotateCw className="h-3 w-3" />
          Re-Trace
        </button>
      </div>

      {/* Step Scrubber Bar */}
      <div className="mt-3 flex items-center gap-2.5">
        <button
          type="button"
          disabled={safeIndex === 0}
          onClick={() => setActiveTraceStepIndex(safeIndex - 1)}
          aria-label="Previous trace step"
          className={`inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
            isDark
              ? "border-[#2A2D36] bg-[#16181D] text-white hover:bg-[#272A34]"
              : "border-[#E2DFD7] bg-[#F7F6F2] text-[#141518] hover:bg-[#ECEAE3]"
          }`}
        >
          <ChevronLeft className="h-3.5 w-3.5" />
          Prev
        </button>

        <input
          type="range"
          aria-label="Scrub execution trace step"
          min={0}
          max={Math.max(0, steps.length - 1)}
          value={safeIndex}
          onChange={(e) => setActiveTraceStepIndex(Number(e.target.value))}
          className="h-1.5 flex-1 cursor-pointer accent-[#1D4ED8]"
        />

        <button
          type="button"
          disabled={safeIndex >= steps.length - 1}
          onClick={() => setActiveTraceStepIndex(safeIndex + 1)}
          aria-label="Next trace step"
          className="inline-flex cursor-pointer items-center gap-1 rounded-lg bg-[#141518] px-2.5 py-1 text-xs font-semibold text-white transition-colors hover:bg-[#2A2D36] disabled:cursor-not-allowed disabled:opacity-40"
        >
          Next
          <ChevronRight className="h-3.5 w-3.5" />
        </button>
      </div>

      {/* Runtime Crash / Timeout Pre-Crash Alert Banner */}
      {(traceResult.status === "runtime_error" ||
        traceResult.status === "timeout") &&
        lastStep && (
          <div className="mt-3 rounded-lg border border-[#BE123C]/50 bg-[#BE123C]/10 p-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 font-semibold text-[#BE123C]">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>
                  {traceResult.status === "timeout"
                    ? `Execution timed out after Line ${lastStep.line}`
                    : `Execution crashed after Line ${lastStep.line}`}
                  {traceResult.classified_error_tag
                    ? ` (${traceResult.classified_error_tag})`
                    : ""}
                </span>
              </div>

              <button
                type="button"
                disabled={isStreamingChat}
                onClick={() =>
                  void sendMentorMessage(
                    `My ${language} code crashed after Line ${lastStep.line} (${traceResult.classified_error_tag ?? "runtime_error"}). Help me inspect the variable/pointer state right before the crash.`,
                  )
                }
                className="inline-flex cursor-pointer items-center gap-1 rounded-md bg-[#BE123C] px-2.5 py-1 text-[11px] font-semibold text-white transition-colors hover:bg-[#9F1239] disabled:opacity-50"
              >
                Ask Mentor about crash
                <ArrowRight className="h-3 w-3" />
              </button>
            </div>
            {traceResult.error_message && (
              <p className="mt-1.5 font-mono text-[11px] text-[#BE123C]">
                {traceResult.error_message}
              </p>
            )}
          </div>
        )}

      {/* Stack Frames & Pointer Target Cards */}
      <div className="mt-3 max-h-64 space-y-2.5 overflow-y-auto pr-0.5">
        {activeStep.frames.map((frame, fIdx) => {
          const isTopFrame = fIdx === activeStep.frames.length - 1;
          return (
            <div
              key={`${frame.function}-${fIdx}`}
              className={`rounded-lg border p-2.5 ${
                isDark
                  ? "border-[#2A2D36] bg-[#16181D]/70"
                  : "border-[#E2DFD7] bg-[#F7F6F2]"
              }`}
            >
              <div className="mb-2 flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 font-mono text-[11px] font-bold">
                  <span>
                    {frame.function === "<module>"
                      ? "<module>"
                      : `${frame.function}()`}
                  </span>
                  <span className="text-[10px] font-normal text-[#64748B]">
                    frame #{fIdx}
                  </span>
                </div>
                {isTopFrame && (
                  <span className="rounded bg-[#1D4ED8]/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#3B82F6]">
                    ACTIVE
                  </span>
                )}
              </div>

              {frame.variables.length === 0 ? (
                <div className="font-mono text-[11px] text-[#64748B]">
                  No tracked locals initialized in this frame yet.
                </div>
              ) : (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {frame.variables.map((v) => {
                    const targetName =
                      v.points_to && v.points_to !== "NULL"
                        ? addressToName.get(v.points_to)
                        : undefined;

                    return (
                      <div
                        key={v.name}
                        className={`rounded-lg border bg-[#16181D] px-2.5 py-2 font-mono text-white transition-all ${
                          v.changed
                            ? "border-[#E04F33] ring-1 ring-[#E04F33]/50"
                            : "border-[#2A2D36]"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1.5">
                          <div className="flex min-w-0 items-center gap-1.5">
                            <span className="truncate text-xs font-bold text-white">
                              {v.name}
                            </span>
                            <span className="shrink-0 rounded bg-[#272A34] px-1.5 py-0.5 text-[10px] text-[#A1A5B0]">
                              {v.type_name}
                            </span>
                          </div>

                          <div className="flex shrink-0 items-center gap-1.5">
                            {v.changed && (
                              <span className="rounded bg-[#E04F33]/25 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wider text-[#FCA5A5]">
                                changed
                              </span>
                            )}
                            {v.address && (
                              <span
                                title={v.address}
                                className="text-[10px] text-[#94A3B8]"
                              >
                                {shortHex(v.address)}
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="mt-1.5 flex flex-wrap items-center justify-between gap-1.5">
                          <span className="break-all text-xs font-semibold text-[#F8FAFC]">
                            {v.value}
                          </span>

                          {v.points_to !== null &&
                            (v.points_to === "NULL" ? (
                              <span className="inline-flex items-center rounded border border-[#F43F5E]/50 bg-[#BE123C]/25 px-1.5 py-0.5 text-[10px] font-bold text-[#FECDD3]">
                                → NULL
                              </span>
                            ) : (
                              <span
                                title={v.points_to}
                                className="inline-flex items-center rounded border border-[#38BDF8]/40 bg-[#1D4ED8]/30 px-1.5 py-0.5 text-[10px] font-semibold text-[#BAE6FD]"
                              >
                                →{" "}
                                {targetName
                                  ? `${targetName} (${shortHex(v.points_to)})`
                                  : shortHex(v.points_to)}
                              </span>
                            ))}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Stdout at Step */}
      {activeStep.stdout.length > 0 && (
        <div className="mt-3 rounded-lg border border-[#2A2D36] bg-[#16181D] px-3 py-2">
          <div className="mb-1 flex items-center gap-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#A1A5B0]">
            <Terminal className="h-3 w-3 text-[#22C55E]" />
            Stdout at Step {safeIndex + 1}
          </div>
          <pre className="max-h-20 overflow-auto font-mono text-xs text-[#DCFCE7]">
            {activeStep.stdout}
          </pre>
        </div>
      )}
    </div>
  );
}
