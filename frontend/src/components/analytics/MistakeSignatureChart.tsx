"use client";

import type { MistakeBreakdown } from "@/lib/api";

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

  return (
    <section className="rounded-3xl border border-[#E2DFD7] border-b-[3px] border-b-[#D4CFC4] bg-white p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-base font-extrabold text-[#141518]">
            Practice vs. Arena Mistake Signature
          </h3>
          <p className="text-xs text-[#52555E]">
            Contrasts untimed coding errors against timed Arena regressions.
          </p>
        </div>
        <div className="flex items-center gap-3 font-mono text-[10px] font-bold uppercase text-[#5F626B]">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-[#1D4ED8]" />
            Practice
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-[#E04F33]" />
            Arena
          </span>
        </div>
      </div>

      {totalHits === 0 ? (
        <p className="mt-4 text-xs text-[#52555E]">
          No categorized failures recorded yet across Practice or Arena.
        </p>
      ) : (
        <div className="mt-4 space-y-3">
          {ERROR_CATEGORIES.map(({ key, label }) => {
            const pCount = breakdown.practice[key] ?? 0;
            const aCount = breakdown.arena[key] ?? 0;
            const pWidth = Math.round((pCount / maxVal) * 100);
            const aWidth = Math.round((aCount / maxVal) * 100);
            return (
              <div key={key} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-[#141518]">{label}</span>
                  <span className="font-mono text-[11px] text-[#5F626B]">
                    {pCount} practice · {aCount} arena
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div className="h-2 overflow-hidden rounded-full bg-[#EFECE5]">
                    <div
                      className="h-full rounded-full bg-[#1D4ED8] transition-all"
                      style={{ width: `${pWidth}%` }}
                    />
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-[#EFECE5]">
                    <div
                      className="h-full rounded-full bg-[#E04F33] transition-all"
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
