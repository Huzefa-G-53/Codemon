"use client";

import { MOTION_DURATIONS_MS, MOTION_EASINGS } from "@/components/motion/tokens";

interface MeterProps {
  label: string;
  valueText: string;
  percent: number;
  thresholdPercent?: number;
  tone?: "accent" | "success" | "neutral";
}

export function Meter({
  label,
  valueText,
  percent,
  thresholdPercent,
  tone = "accent",
}: MeterProps) {
  const clamped = Math.max(0, Math.min(100, percent));
  const fill = tone === "accent" ? "var(--accent)" : "var(--fg-primary)";

  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between text-sm">
        <span className="font-medium text-[var(--fg-secondary)]">{label}</span>
        <span className="tabular-nums font-medium text-[var(--fg-primary)]">
          {valueText}
        </span>
      </div>
      <div className="relative h-[3px] w-full bg-[var(--border)]">
        <div
          className="h-full"
          style={{
            width: `${clamped}%`,
            backgroundColor: fill,
            transition: `width ${MOTION_DURATIONS_MS.slow}ms ${MOTION_EASINGS.expoOutCss}`,
          }}
        />
        {thresholdPercent !== undefined && (
          <div
            aria-hidden="true"
            className="absolute -top-[4px] h-[11px] w-[1.5px] bg-[var(--fg-primary)]"
            style={{ left: `${thresholdPercent}%` }}
          />
        )}
      </div>
    </div>
  );
}
