"use client";

import { motion, useReducedMotion } from "motion/react";
import type { MistakeBreakdown } from "@/lib/api";
import { MOTION_EASINGS } from "@/components/motion/tokens";

const ERROR_CATEGORIES: Array<{ key: string; label: string }> = [
  { key: "syntax_compile", label: "Syntax & Compile" },
  { key: "memory_safety", label: "Memory Safety" },
  { key: "logic_boundary", label: "Boundary / Edge Cases" },
  { key: "logic_state_mutation", label: "State Mutation" },
  { key: "algorithmic_complexity", label: "Complexity / Loops" },
  { key: "timeout_pressure", label: "Arena Clock Pressure" },
];

interface MistakeSignatureChartProps {
  breakdown: MistakeBreakdown;
}

export function MistakeSignatureChart({
  breakdown,
}: MistakeSignatureChartProps) {
  const prefersReducedMotion = useReducedMotion();
  const maxVal = Math.max(
    1,
    ...ERROR_CATEGORIES.flatMap(({ key }) => [
      breakdown.practice[key] ?? 0,
      breakdown.arena[key] ?? 0,
    ]),
  );
  const totalHits = ERROR_CATEGORIES.reduce(
    (acc, { key }) =>
      acc + (breakdown.practice[key] ?? 0) + (breakdown.arena[key] ?? 0),
    0,
  );

  const topCategory = ERROR_CATEGORIES.reduce<{ label: string; count: number } | null>(
    (best, cat) => {
      const sum = (breakdown.practice[cat.key] ?? 0) + (breakdown.arena[cat.key] ?? 0);
      if (!best || sum > best.count) return { label: cat.label, count: sum };
      return best;
    },
    null,
  );

  return (
    <section className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <p className="text-xs font-medium text-[var(--fg-secondary)]">
            Fault Signature Matrix
          </p>
          <h3 className="mt-1 text-lg font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
            {totalHits > 0 && topCategory
              ? `${topCategory.label} accounts for ${topCategory.count} of ${totalHits} categorized faults.`
              : "Untimed coding faults contrasted against Arena clock pressure."}
          </h3>
        </div>
        <div className="flex items-center gap-4 text-xs font-medium text-[var(--fg-secondary)]">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 bg-[var(--accent)]" />
            Practice
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 bg-[var(--fg-primary)] opacity-70" />
            Arena
          </span>
        </div>
      </div>

      {totalHits === 0 ? (
        <p className="mt-4 text-sm text-[var(--fg-secondary)]">
          No categorized failures recorded yet across Practice or Arena.
        </p>
      ) : (
        <div className="mt-5 space-y-3.5">
          {ERROR_CATEGORIES.map(({ key, label }, idx) => {
            const pCount = breakdown.practice[key] ?? 0;
            const aCount = breakdown.arena[key] ?? 0;
            const pWidth = Math.round((pCount / maxVal) * 100);
            const aWidth = Math.round((aCount / maxVal) * 100);
            return (
              <div key={key} className="space-y-1.5">
                <div className="flex items-center justify-between text-[13.5px]">
                  <span className="font-medium text-[var(--fg-primary)]">
                    {label}
                  </span>
                  <span className="tabular-nums text-[var(--fg-secondary)]">
                    {pCount} practice · {aCount} arena
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div className="h-[4px] overflow-hidden bg-[var(--bg-surface-2)]">
                    <motion.div
                      initial={prefersReducedMotion ? false : { scaleX: 0 }}
                      whileInView={{ scaleX: 1 }}
                      viewport={{ once: true, amount: 0.2 }}
                      transition={{
                        duration: 0.6,
                        delay: idx * 0.04,
                        ease: MOTION_EASINGS.expoOut,
                      }}
                      className="h-full origin-left bg-[var(--accent)]"
                      style={{ width: `${pWidth}%` }}
                    />
                  </div>
                  <div className="h-[4px] overflow-hidden bg-[var(--bg-surface-2)]">
                    <motion.div
                      initial={prefersReducedMotion ? false : { scaleX: 0 }}
                      whileInView={{ scaleX: 1 }}
                      viewport={{ once: true, amount: 0.2 }}
                      transition={{
                        duration: 0.6,
                        delay: idx * 0.04 + 0.05,
                        ease: MOTION_EASINGS.expoOut,
                      }}
                      className="h-full origin-left bg-[var(--fg-primary)] opacity-55"
                      style={{ width: `${aWidth}%` }}
                    />
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
