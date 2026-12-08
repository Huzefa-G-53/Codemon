"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Brain,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  HardDrive,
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

function parseArrayElements(value: string): string[] | null {
  const trimmed = value.trim();
  if (
    trimmed.length < 3 ||
    !(
      (trimmed.startsWith("[") && trimmed.endsWith("]")) ||
      (trimmed.startsWith("{") && trimmed.endsWith("}"))
    )
  ) {
    return null;
  }
  const inner = trimmed.slice(1, -1).trim();
  if (!inner || inner.includes("[") || inner.includes("{") || inner.includes(":")) {
    return null;
  }
  const parts = inner.split(",").map((p) => p.trim()).filter(Boolean);
  if (parts.length === 0 || parts.length > 16) return null;
  return parts;
}

function NullGroundBadge() {
  return (
    <span className="inline-flex items-center gap-1 rounded border border-[#F43F5E]/50 bg-[#BE123C]/25 px-1.5 py-0.5 text-[10px] font-bold text-[#FECDD3]">
      <svg
        width="12"
        height="11"
        viewBox="0 0 12 11"
        fill="none"
        aria-hidden="true"
        className="shrink-0"
      >
        <path
          d="M6 1V5.5M2 5.5H10M3.5 7.75H8.5M5 10H7"
          stroke="currentColor"
          strokeWidth="1.25"
          strokeLinecap="round"
        />
      </svg>
      NULL
    </span>
  );
}

interface PointerArrowSpec {
  id: string;
  d: string;
  color: string;
  dashed: boolean;
  highlighted: boolean;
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
  const predictModeEnabled = useWorkspaceStore((s) => s.predictModeEnabled);
  const answeredCheckpoints = useWorkspaceStore((s) => s.answeredCheckpoints);
  const predictSubmitting = useWorkspaceStore((s) => s.predictSubmitting);
  const isStreamingChat = useWorkspaceStore((s) => s.isStreamingChat);

  const runCodeTrace = useWorkspaceStore((s) => s.runCodeTrace);
  const setActiveTraceStepIndex = useWorkspaceStore(
    (s) => s.setActiveTraceStepIndex,
  );
  const setPredictModeEnabled = useWorkspaceStore(
    (s) => s.setPredictModeEnabled,
  );
  const answerTraceCheckpoint = useWorkspaceStore(
    (s) => s.answerTraceCheckpoint,
  );
  const sendMentorMessage = useWorkspaceStore((s) => s.sendMentorMessage);

  const [pendingCheckpointId, setPendingCheckpointId] = useState<string | null>(
    null,
  );
  const [skippedCheckpoints, setSkippedCheckpoints] = useState<
    Record<string, boolean>
  >({});
  const [hoveredPointerTarget, setHoveredPointerTarget] = useState<
    string | null
  >(null);
  const [pointerArrows, setPointerArrows] = useState<PointerArrowSpec[]>([]);
  const canvasRef = useRef<HTMLDivElement | null>(null);
  const sourceAnchorsRef = useRef<
    Map<string, { el: HTMLElement; targetAddr: string; fromHeap: boolean }>
  >(new Map());
  const targetAnchorsRef = useRef<
    Map<string, { el: HTMLElement; isHeap: boolean; danger: boolean }>
  >(new Map());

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
  const checkpoints = traceResult?.checkpoints ?? [];
  const safeIndex =
    steps.length > 0 ? Math.min(activeTraceStepIndex, steps.length - 1) : 0;
  const activeStep = steps[safeIndex] ?? null;
  const lastStep = steps.length > 0 ? steps[steps.length - 1] : null;
  const heapBlocks = activeStep?.heap_blocks ?? [];
  const isFinalStep = steps.length > 0 && safeIndex === steps.length - 1;
  const activeCheckpoint =
    pendingCheckpointId !== null
      ? (checkpoints.find(
          (c) =>
            c.checkpoint_id === pendingCheckpointId &&
            c.step_index === safeIndex,
        ) ?? null)
      : null;

  const handleStepTo = (targetIdx: number) => {
    if (predictModeEnabled && targetIdx > safeIndex) {
      const blocking = checkpoints.find(
        (c) =>
          c.step_index >= safeIndex &&
          c.step_index < targetIdx &&
          !answeredCheckpoints[c.checkpoint_id] &&
          !skippedCheckpoints[c.checkpoint_id],
      );
      if (blocking) {
        setActiveTraceStepIndex(blocking.step_index);
        setPendingCheckpointId(blocking.checkpoint_id);
        return;
      }
    }
    setPendingCheckpointId(null);
    setActiveTraceStepIndex(targetIdx);
  };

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

  const recomputeArrows = useCallback(() => {
    const container = canvasRef.current;
    if (!container) return;
    const cRect = container.getBoundingClientRect();
    const next: PointerArrowSpec[] = [];

    sourceAnchorsRef.current.forEach((src, id) => {
      const target = targetAnchorsRef.current.get(src.targetAddr);
      if (!target) return;
      const sRect = src.el.getBoundingClientRect();
      const tRect = target.el.getBoundingClientRect();
      if (sRect.width === 0 || tRect.width === 0) return;

      const x1 = sRect.right - cRect.left;
      const y1 = sRect.top + sRect.height / 2 - cRect.top;
      const goingRight = tRect.left >= sRect.right - 8;
      const x2 = goingRight
        ? tRect.left - cRect.left
        : tRect.right - cRect.left;
      const y2 = tRect.top + Math.min(20, tRect.height / 2) - cRect.top;

      const dx = Math.max(28, Math.abs(x2 - x1) * 0.45);
      const cx1 = x1 + dx;
      const cx2 = goingRight ? x2 - dx : x2 + dx;

      const color = target.danger
        ? "#E04F33"
        : target.isHeap
          ? "#15803D"
          : "#1D4ED8";

      next.push({
        id,
        d: `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${cx1.toFixed(1)} ${y1.toFixed(1)}, ${cx2.toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`,
        color,
        dashed: target.danger,
        highlighted: hoveredPointerTarget === src.targetAddr,
      });
    });

    setPointerArrows(next);
  }, [hoveredPointerTarget]);

  useEffect(() => {
    const raf = window.requestAnimationFrame(recomputeArrows);
    const el = canvasRef.current;
    if (!el || typeof ResizeObserver === "undefined") {
      return () => window.cancelAnimationFrame(raf);
    }
    const ro = new ResizeObserver(() => recomputeArrows());
    ro.observe(el);
    return () => {
      window.cancelAnimationFrame(raf);
      ro.disconnect();
    };
  }, [activeStep, recomputeArrows]);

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
              Trace capped at {steps.length} steps
            </span>
          )}
          {isStale && (
            <span className="rounded-md border border-[#E04F33]/40 bg-[#E04F33]/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-[#E04F33]">
              Code edited
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {checkpoints.length > 0 && (
            <button
              type="button"
              onClick={() => {
                setPredictModeEnabled(!predictModeEnabled);
                if (predictModeEnabled) setPendingCheckpointId(null);
              }}
              className={`inline-flex cursor-pointer items-center gap-1 rounded-md border px-2 py-1 font-mono text-[10px] font-bold transition-colors ${
                predictModeEnabled
                  ? "border-[#1D4ED8]/40 bg-[#1D4ED8]/15 text-[#3B82F6]"
                  : isDark
                    ? "border-[#2A2D36] bg-[#16181D] text-[#A1A5B0]"
                    : "border-[#E2DFD7] bg-[#F7F6F2] text-[#52555E]"
              }`}
            >
              <Brain className="h-3 w-3" />
              Predict: {predictModeEnabled ? "ON" : "OFF"}
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              setPendingCheckpointId(null);
              void runCodeTrace(effectiveSlug);
            }}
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
      </div>

      {/* Step Scrubber Bar */}
      <div className="mt-3 flex items-center gap-2.5">
        <button
          type="button"
          disabled={safeIndex === 0}
          onClick={() => handleStepTo(safeIndex - 1)}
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
          onChange={(e) => handleStepTo(Number(e.target.value))}
          className="h-1.5 flex-1 cursor-pointer accent-[#1D4ED8]"
        />

        <button
          type="button"
          disabled={safeIndex >= steps.length - 1}
          onClick={() => handleStepTo(safeIndex + 1)}
          aria-label="Next trace step"
          className="inline-flex cursor-pointer items-center gap-1 rounded-lg bg-[#141518] px-2.5 py-1 text-xs font-semibold text-white transition-colors hover:bg-[#2A2D36] disabled:cursor-not-allowed disabled:opacity-40"
        >
          Next
          <ChevronRight className="h-3.5 w-3.5" />
        </button>
      </div>

      {/* Predict-Before-Step Comprehension Checkpoint Card */}
      {activeCheckpoint && (
        <div className="mt-3 rounded-lg border border-[#3B82F6]/60 bg-[#1D4ED8]/10 p-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 font-mono text-[11px] font-bold uppercase tracking-wider text-[#3B82F6]">
              <Brain className="h-3.5 w-3.5" />
              Predict Before Stepping · Line {activeCheckpoint.next_line}
            </div>
            {!answeredCheckpoints[activeCheckpoint.checkpoint_id] && (
              <button
                type="button"
                onClick={() => {
                  setSkippedCheckpoints((prev) => ({
                    ...prev,
                    [activeCheckpoint.checkpoint_id]: true,
                  }));
                  setPendingCheckpointId(null);
                  setActiveTraceStepIndex(safeIndex + 1);
                }}
                className="cursor-pointer font-mono text-[10px] font-semibold text-[#64748B] hover:underline"
              >
                Skip Prediction
              </button>
            )}
          </div>

          <p className="mt-1.5 font-medium">{activeCheckpoint.prompt}</p>

          <div className="mt-2.5 grid grid-cols-2 gap-2">
            {activeCheckpoint.options.map((opt) => {
              const answered =
                answeredCheckpoints[activeCheckpoint.checkpoint_id];
              const isSelected = answered?.selected === opt;
              const isCorrectOpt = answered?.expected === opt;
              let btnStyle = isDark
                ? "border-[#2A2D36] bg-[#16181D] text-white hover:border-[#3B82F6]"
                : "border-[#E2DFD7] bg-white text-[#141518] hover:border-[#1D4ED8]";
              if (answered) {
                if (isCorrectOpt) {
                  btnStyle =
                    "border-[#15803D] bg-[#15803D]/20 text-[#15803D] font-bold";
                } else if (isSelected && !answered.correct) {
                  btnStyle =
                    "border-[#E04F33] bg-[#E04F33]/20 text-[#E04F33] font-bold";
                }
              }
              return (
                <button
                  key={opt}
                  type="button"
                  disabled={Boolean(answered) || predictSubmitting}
                  onClick={() =>
                    void answerTraceCheckpoint(
                      effectiveSlug,
                      activeCheckpoint.checkpoint_id,
                      opt,
                    )
                  }
                  className={`cursor-pointer truncate rounded-lg border px-2.5 py-1.5 text-left font-mono text-[11px] transition-colors disabled:cursor-default ${btnStyle}`}
                >
                  {opt}
                </button>
              );
            })}
          </div>

          {answeredCheckpoints[activeCheckpoint.checkpoint_id] && (
            <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-[#3B82F6]/25 pt-2">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold">
                {answeredCheckpoints[activeCheckpoint.checkpoint_id].correct ? (
                  <span className="inline-flex items-center gap-1 text-[#15803D]">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Correct — +TRN Comprehension Verified
                  </span>
                ) : (
                  <span className="text-[#E04F33]">
                    Expected{" "}
                    <code className="font-mono">
                      {
                        answeredCheckpoints[activeCheckpoint.checkpoint_id]
                          .expected
                      }
                    </code>
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={() => {
                  setPendingCheckpointId(null);
                  setActiveTraceStepIndex(safeIndex + 1);
                }}
                className="inline-flex cursor-pointer items-center gap-1 rounded-md bg-[#1D4ED8] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#1E40AF]"
              >
                Reveal Step →
              </button>
            </div>
          )}
        </div>
      )}

      {/* Heap Fault & Memory Leak Summary Banners */}
      {traceResult.heap_error && (
        <div className="mt-3 flex items-center gap-2 rounded-lg border border-[#E04F33]/60 bg-[#E04F33]/15 px-3 py-2 text-xs font-semibold text-[#E04F33]">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>
            Heap Fault Detected:{" "}
            <code className="font-mono">{traceResult.heap_error}</code>
          </span>
        </div>
      )}

      {isFinalStep && (traceResult.leaked_bytes ?? 0) > 0 && (
        <div className="mt-2.5 flex items-center justify-between rounded-lg border border-[#E04F33]/50 bg-[#E04F33]/15 px-3 py-2 font-mono text-[11px] font-bold text-[#E04F33]">
          <span>
            Memory Leak: {traceResult.leaked_bytes} bytes unfreed at program
            exit
          </span>
        </div>
      )}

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

      {/* Spatial Two-Column Stack & Heap Memory Canvas + SVG Bezier Pointer Overlay */}
      <div
        ref={canvasRef}
        onScroll={recomputeArrows}
        className={`relative mt-3 max-h-80 overflow-y-auto pr-0.5 ${
          heapBlocks.length > 0
            ? "grid grid-cols-1 gap-5 lg:grid-cols-2"
            : "space-y-2.5"
        }`}
      >
        {/* Synchronized SVG Cubic Bezier Pointer Overlay */}
        {pointerArrows.length > 0 && (
          <svg
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 z-10 h-full w-full overflow-visible"
          >
            <defs>
              <marker
                id="codemon-arrow-cobalt"
                viewBox="0 0 8 8"
                refX="6"
                refY="4"
                markerWidth="5.5"
                markerHeight="5.5"
                orient="auto-start-reverse"
              >
                <path d="M 0 1 L 7 4 L 0 7 z" fill="#1D4ED8" />
              </marker>
              <marker
                id="codemon-arrow-emerald"
                viewBox="0 0 8 8"
                refX="6"
                refY="4"
                markerWidth="5.5"
                markerHeight="5.5"
                orient="auto-start-reverse"
              >
                <path d="M 0 1 L 7 4 L 0 7 z" fill="#15803D" />
              </marker>
              <marker
                id="codemon-arrow-vermilion"
                viewBox="0 0 8 8"
                refX="6"
                refY="4"
                markerWidth="5.5"
                markerHeight="5.5"
                orient="auto-start-reverse"
              >
                <path d="M 0 1 L 7 4 L 0 7 z" fill="#E04F33" />
              </marker>
            </defs>
            {pointerArrows.map((arrow) => {
              const markerId =
                arrow.color === "#E04F33"
                  ? "url(#codemon-arrow-vermilion)"
                  : arrow.color === "#15803D"
                    ? "url(#codemon-arrow-emerald)"
                    : "url(#codemon-arrow-cobalt)";
              return (
                <g key={arrow.id}>
                  <path
                    d={arrow.d}
                    fill="none"
                    stroke={arrow.color}
                    strokeWidth={arrow.highlighted ? 2.4 : 1.6}
                    strokeDasharray={arrow.dashed ? "5 3" : undefined}
                    strokeOpacity={arrow.highlighted ? 0.95 : 0.72}
                    markerEnd={markerId}
                  />
                  {!arrow.dashed && (
                    <circle r="2.6" fill={arrow.color} opacity="0.9">
                      <animateMotion
                        dur="2.2s"
                        repeatCount="indefinite"
                        path={arrow.d}
                      />
                    </circle>
                  )}
                </g>
              );
            })}
          </svg>
        )}

        {/* Left Column: Stack Frames */}
        <div className="space-y-2.5">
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
                      const isUnsupported = Boolean(v.unsupported);
                      const targetName =
                        !isUnsupported && v.points_to && v.points_to !== "NULL"
                          ? addressToName.get(v.points_to)
                          : undefined;
                      const arrayEls = isUnsupported ? null : parseArrayElements(v.value);
                      const isTargetHighlighted =
                        !isUnsupported &&
                        v.address !== null &&
                        hoveredPointerTarget === v.address;

                      return (
                        <div
                          key={v.name}
                          ref={(el) => {
                            if (!isUnsupported && v.address && v.address !== "NULL") {
                              if (el) {
                                targetAnchorsRef.current.set(v.address, {
                                  el,
                                  isHeap: false,
                                  danger: false,
                                });
                              } else {
                                targetAnchorsRef.current.delete(v.address);
                              }
                            }
                          }}
                          onMouseEnter={() => {
                            if (!isUnsupported && v.points_to && v.points_to !== "NULL") {
                              setHoveredPointerTarget(v.points_to);
                            }
                          }}
                          onMouseLeave={() => setHoveredPointerTarget(null)}
                          className={`rounded-lg border bg-[#16181D] px-2.5 py-2 font-mono text-white transition-all ${
                            isTargetHighlighted
                              ? "border-[#38BDF8] ring-2 ring-[#38BDF8]/60"
                              : v.changed
                                ? "border-[#E04F33] ring-1 ring-[#E04F33]/50"
                                : "border-[#2A2D36]"
                          } ${arrayEls ? "sm:col-span-2" : ""}`}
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
                              {!isUnsupported && v.address && (
                                <span
                                  title={v.address}
                                  className="text-[10px] text-[#94A3B8]"
                                >
                                  {shortHex(v.address)}
                                </span>
                              )}
                            </div>
                          </div>

                          {isUnsupported ? (
                            <div className="mt-1.5">
                              <span className="inline-flex items-center rounded-md border border-[#334155] bg-[#1E293B]/70 px-2 py-0.5 text-[10px] font-medium text-[#94A3B8]">
                                not visualized yet
                              </span>
                            </div>
                          ) : arrayEls ? (
                            <div className="mt-2 flex flex-wrap gap-1">
                              {arrayEls.map((elVal, idx) => (
                                <div
                                  key={idx}
                                  className="flex min-w-[44px] flex-col items-center rounded border border-[#2A2D36] bg-[#0C0E14] px-1.5 py-1"
                                >
                                  <span className="text-[9px] text-[#60A5FA]">
                                    [{idx}]
                                  </span>
                                  <span className="text-xs font-bold text-white">
                                    {elVal}
                                  </span>
                                  <span className="text-[8.5px] text-[#64748B]">
                                    +{idx * 4}
                                  </span>
                                </div>
                              ))}
                            </div>
                          ) : (
                            <div className="mt-1.5 flex flex-wrap items-center justify-between gap-1.5">
                              <span className="break-all text-xs font-semibold text-[#F8FAFC]">
                                {v.value}
                              </span>

                              {v.points_to !== null &&
                                (v.points_to === "NULL" ? (
                                  <NullGroundBadge />
                                ) : (
                                  <span
                                    ref={(el) => {
                                      const srcId = `stack:${fIdx}:${v.name}`;
                                      if (el && v.points_to) {
                                        sourceAnchorsRef.current.set(srcId, {
                                          el,
                                          targetAddr: v.points_to,
                                          fromHeap: false,
                                        });
                                      } else {
                                        sourceAnchorsRef.current.delete(srcId);
                                      }
                                    }}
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
                          )}

                          {v.fields && v.fields.length > 0 && (
                            <div className="mt-2 space-y-1 border-t border-[#2A2D36] pt-1.5">
                              {v.fields.map((fld) => (
                                <div
                                  key={fld.name}
                                  onMouseEnter={() => {
                                    if (
                                      fld.points_to &&
                                      fld.points_to !== "NULL"
                                    ) {
                                      setHoveredPointerTarget(fld.points_to);
                                    }
                                  }}
                                  onMouseLeave={() =>
                                    setHoveredPointerTarget(null)
                                  }
                                  className="flex items-center justify-between gap-1.5 text-[10px]"
                                >
                                  <span className="text-[#94A3B8]">
                                    .{fld.name}
                                  </span>
                                  <div className="flex items-center gap-1">
                                    <span className="text-[#E2E8F0]">
                                      {fld.value}
                                    </span>
                                    {fld.points_to !== null &&
                                      (fld.points_to === "NULL" ? (
                                        <NullGroundBadge />
                                      ) : (
                                        <span
                                          ref={(el) => {
                                            const srcId = `sfield:${fIdx}:${v.name}.${fld.name}`;
                                            if (el && fld.points_to) {
                                              sourceAnchorsRef.current.set(
                                                srcId,
                                                {
                                                  el,
                                                  targetAddr: fld.points_to,
                                                  fromHeap: false,
                                                },
                                              );
                                            } else {
                                              sourceAnchorsRef.current.delete(
                                                srcId,
                                              );
                                            }
                                          }}
                                          className="rounded bg-[#1D4ED8]/30 px-1 py-0.5 text-[9px] font-bold text-[#BAE6FD]"
                                        >
                                          → {shortHex(fld.points_to)}
                                        </span>
                                      ))}
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Right Column: Heap Memory Arena (malloc / calloc) */}
        {heapBlocks.length > 0 && (
          <div
            className={`rounded-lg border p-2.5 ${
              isDark
                ? "border-[#2A2D36] bg-[#16181D]/70"
                : "border-[#E2DFD7] bg-[#F7F6F2]"
            }`}
          >
            <div className="mb-2 flex items-center gap-1.5 font-mono text-[11px] font-bold uppercase tracking-wider text-[#15803D]">
              <HardDrive className="h-3.5 w-3.5" />
              Heap Allocations (malloc / calloc)
            </div>
            <div className="space-y-2">
              {heapBlocks.map((blk) => {
                const isHighlighted = hoveredPointerTarget === blk.address;
                return (
                  <div
                    key={`${blk.address}-${blk.alloc_line}`}
                    ref={(el) => {
                      if (el) {
                        targetAnchorsRef.current.set(blk.address, {
                          el,
                          isHeap: true,
                          danger: Boolean(blk.freed || blk.leaked),
                        });
                      } else {
                        targetAnchorsRef.current.delete(blk.address);
                      }
                    }}
                    className={`rounded-lg border bg-[#16181D] px-2.5 py-2 font-mono text-white transition-all ${
                      isHighlighted
                        ? "border-[#38BDF8] ring-2 ring-[#38BDF8]/60"
                        : blk.leaked
                          ? "border-[#E04F33] ring-1 ring-[#E04F33]/40"
                          : blk.freed
                            ? "border-[#2A2D36] opacity-65"
                            : "border-[#2A2D36]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <div className="flex items-center gap-1.5">
                        <span
                          title={blk.address}
                          className="text-xs font-bold text-[#86EFAC]"
                        >
                          {shortHex(blk.address)}
                        </span>
                        {blk.type_label && (
                          <span className="rounded bg-[#272A34] px-1.5 py-0.5 text-[10px] text-[#E2E8F0]">
                            {blk.type_label}
                          </span>
                        )}
                      </div>
                      {blk.leaked ? (
                        <span className="rounded border border-[#E04F33]/60 bg-[#E04F33]/25 px-1.5 py-0.5 text-[9px] font-bold text-[#FCA5A5]">
                          LEAKED · {blk.size_bytes}B UNFREED
                        </span>
                      ) : blk.freed ? (
                        <span className="rounded bg-[#334155] px-1.5 py-0.5 text-[9px] font-semibold text-[#CBD5E1]">
                          FREED L{blk.freed_line ?? "?"}
                        </span>
                      ) : (
                        <span className="rounded bg-[#15803D]/25 px-1.5 py-0.5 text-[9px] font-bold text-[#86EFAC]">
                          LIVE
                        </span>
                      )}
                    </div>

                    <div className="mt-1 flex items-center justify-between text-[10px] text-[#94A3B8]">
                      <span>{blk.size_bytes} B</span>
                      <span>alloc Line {blk.alloc_line}</span>
                    </div>

                    {blk.fields.length > 0 ? (
                      <div className="mt-1.5 space-y-1 border-t border-[#2A2D36] pt-1.5">
                        {blk.fields.map((fld) => (
                          <div
                            key={fld.name}
                            onMouseEnter={() => {
                              if (fld.points_to && fld.points_to !== "NULL") {
                                setHoveredPointerTarget(fld.points_to);
                              }
                            }}
                            onMouseLeave={() => setHoveredPointerTarget(null)}
                            className="flex items-center justify-between gap-1.5 text-[10px]"
                          >
                            <span className="text-[#94A3B8]">.{fld.name}</span>
                            <div className="flex items-center gap-1">
                              <span className="text-[#F8FAFC]">
                                {fld.value}
                              </span>
                              {fld.points_to !== null &&
                                (fld.points_to === "NULL" ? (
                                  <NullGroundBadge />
                                ) : (
                                  <span
                                    ref={(el) => {
                                      const srcId = `hfield:${blk.address}:${fld.name}`;
                                      if (el && fld.points_to) {
                                        sourceAnchorsRef.current.set(srcId, {
                                          el,
                                          targetAddr: fld.points_to,
                                          fromHeap: true,
                                        });
                                      } else {
                                        sourceAnchorsRef.current.delete(srcId);
                                      }
                                    }}
                                    className="rounded bg-[#15803D]/30 px-1 py-0.5 text-[9px] font-bold text-[#86EFAC]"
                                  >
                                    → {shortHex(fld.points_to)}
                                  </span>
                                ))}
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      blk.preview && (
                        <div className="mt-1.5 truncate text-[11px] text-[#E2E8F0]">
                          {blk.preview}
                        </div>
                      )
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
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
