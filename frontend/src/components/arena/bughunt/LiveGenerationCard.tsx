"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Loader2, Sparkles } from "lucide-react";
import type {
  BugHuntLiveStage,
  BugHuntLiveStageEntry,
} from "@/types/bugHunt";

interface LiveGenerationCardProps {
  currentStage: BugHuntLiveStage;
  stages: BugHuntLiveStageEntry[];
}

const PIPELINE_STEPS: Array<{
  key: BugHuntLiveStage;
  label: string;
}> = [
  { key: "writing_code", label: "LLM writing code" },
  { key: "planting_bug", label: "Planting bug" },
  { key: "verifying", label: "Verifying in sandbox" },
  { key: "ready", label: "Ready" },
];

export function LiveGenerationCard({
  currentStage,
  stages,
}: LiveGenerationCardProps) {
  const [elapsedMs, setElapsedMs] = useState(0);

  useEffect(() => {
    const start = Date.now();
    const id = window.setInterval(() => {
      setElapsedMs(Date.now() - start);
    }, 100);
    return () => window.clearInterval(id);
  }, []);

  const timingByStage = new Map<BugHuntLiveStage, number>();
  for (const s of stages) {
    timingByStage.set(s.stage, s.elapsed_ms);
  }

  const stageOrder: BugHuntLiveStage[] = [
    "queued",
    "writing_code",
    "planting_bug",
    "verifying",
    "ready",
  ];
  const currentIdx = Math.max(0, stageOrder.indexOf(currentStage));
  const isFallback = currentStage === "fallback";

  return (
    <div
      data-testid="live-generation-card"
      className="rounded-[4px] border border-[#38BDF8]/40 bg-[#141822] px-4 py-3 text-[#F8FAFC]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex items-center gap-2 font-mono text-xs font-semibold uppercase tracking-wider text-[#7DD3FC]">
          <Sparkles className="h-3.5 w-3.5 text-[#38BDF8]" />
          {isFallback
            ? "Live fallback — loading verified pool challenge"
            : "Generating live challenge"}
        </div>
        <span className="font-mono text-xs tabular-nums text-[#94A3B8]">
          {(elapsedMs / 1000).toFixed(1)}s
        </span>
      </div>

      <div className="mt-2.5 flex flex-wrap items-center gap-2">
        {PIPELINE_STEPS.map((step, idx) => {
          const stepIdx = stageOrder.indexOf(step.key);
          const completed =
            !isFallback &&
            (currentStage === "ready" || currentIdx > stepIdx);
          const active = !isFallback && currentStage === step.key && currentStage !== "ready";
          const recordedMs = timingByStage.get(step.key);
          const displayLabel =
            step.key === "ready" && isFallback ? "Pool fallback" : step.label;

          return (
            <div key={step.key} className="flex items-center gap-2">
              {idx > 0 && (
                <span className="font-mono text-xs text-[#475569]">→</span>
              )}
              <span
                className={`inline-flex items-center gap-1.5 rounded-[3px] border px-2 py-1 font-mono text-[11px] ${
                  step.key === "ready" && isFallback
                    ? "border-[#F59E0B]/50 bg-[#F59E0B]/10 text-[#FDE68A]"
                    : completed
                      ? "border-[#15803D]/60 bg-[#15803D]/15 text-[#86EFAC]"
                      : active
                        ? "border-[#38BDF8]/60 bg-[#38BDF8]/15 text-[#BAE6FD]"
                        : "border-[#272E42] bg-[#0C0E14] text-[#64748B]"
                }`}
              >
                {completed ? (
                  <CheckCircle2 className="h-3 w-3 text-[#86EFAC]" />
                ) : active ? (
                  <Loader2 className="h-3 w-3 animate-spin text-[#38BDF8]" />
                ) : null}
                <span>{displayLabel}</span>
                {recordedMs !== undefined && (
                  <span className="text-[10px] tabular-nums opacity-75">
                    {(recordedMs / 1000).toFixed(1)}s
                  </span>
                )}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
