"use client";

import { AnimatedNumber } from "@/components/ui/AnimatedNumber";

interface StatProps {
  label: string;
  value: number;
  suffix?: string;
  prefix?: string;
  meta?: string;
  className?: string;
}

export function Stat({
  label,
  value,
  suffix = "",
  prefix = "",
  meta,
  className = "",
}: StatProps) {
  return (
    <div className={className}>
      <p className="text-sm font-medium text-[var(--fg-secondary)]">{label}</p>
      <p
        className="mt-3 font-medium leading-[0.95] tracking-[-0.04em] tabular-nums text-[var(--fg-primary)]"
        style={{ fontSize: "clamp(2.4rem, 4.6vw, 4.2rem)" }}
      >
        <AnimatedNumber value={value} prefix={prefix} suffix={suffix} />
        {meta && (
          <span className="ml-1.5 text-lg font-normal text-[var(--fg-muted)]">
            {meta}
          </span>
        )}
      </p>
    </div>
  );
}
