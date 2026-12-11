"use client";

import { useEffect, useState } from "react";
import { Check, Loader2 } from "lucide-react";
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
  { key: "writing_code", label: "Writing code" },
  { key: "planting_bug", label: "Planting bug" },
  { key: "verifying", label: "Verifying" },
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
      className="rounded-lg border border-[var(--border)] bg-[var(--bg-surface)] px-4 py-3 text-[var(--fg-primary)]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-medium text-[var(--fg-primary)]">
          {isFallback
            ? "Loading verified pool challenge"
            : "Generating challenge"}
        </span>
        <span className="font-mono text-xs tabular-nums text-[var(--fg-secondary)]">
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
                <span className="text-xs text-[var(--fg-muted)]">/</span>
              )}
              <span
                className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium ${
                  active
                    ? "border-[var(--accent)] bg-[var(--bg-canvas)] text-[var(--accent)]"
                    : completed
                      ? "border-[var(--border-strong)] bg-[var(--bg-canvas)] text-[var(--fg-primary)]"
                      : "border-[var(--border)] bg-[var(--bg-canvas)] text-[var(--fg-muted)]"
                }`}
              >
                {completed ? (
                  <Check className="h-3 w-3 text-[var(--fg-primary)]" />
                ) : active ? (
                  <Loader2 className="h-3 w-3 animate-spin text-[var(--accent)]" />
                ) : null}
                <span>{displayLabel}</span>
                {recordedMs !== undefined && (
                  <span className="font-mono text-[11px] tabular-nums text-[var(--fg-secondary)]">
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
