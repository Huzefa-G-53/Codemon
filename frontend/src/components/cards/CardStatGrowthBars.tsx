"use client";

import type { CardFourStats, CardLeague } from "@/types/battle";

interface CardStatGrowthBarsProps {
  baseStats?: CardFourStats | null;
  effectiveStats?: CardFourStats | null;
  league?: CardLeague;
  nextLeague?: CardLeague | null;
  nextLeagueRequirements?: string;
  arenaWins?: number;
  arenaLosses?: number;
  compact?: boolean;
}

const STAT_ROWS: Array<{
  key: keyof CardFourStats;
  label: string;
}> = [
  { key: "logic", label: "Logic" },
  { key: "efficiency", label: "Efficiency" },
  { key: "memory", label: "Memory" },
  { key: "debugging", label: "Debugging" },
];

export function CardStatGrowthBars({
  baseStats,
  effectiveStats,
  arenaWins = 0,
  arenaLosses = 0,
  compact = false,
}: CardStatGrowthBarsProps) {
  const effective = effectiveStats ?? baseStats;
  if (!effective) return null;
  const base = baseStats ?? effective;
  const totalMatches = arenaWins + arenaLosses;

  return (
    <div className={compact ? "space-y-2" : "space-y-3"}>
      {STAT_ROWS.map(({ key, label }) => {
        const effVal = Math.min(99, Math.max(0, effective[key] ?? 0));
        const baseVal = Math.min(effVal, Math.max(0, base[key] ?? effVal));
        const bonusVal = Math.max(0, effVal - baseVal);

        return (
          <div key={key} className="space-y-1">
            <div className="flex items-center justify-between text-[12px]">
              <span className="text-[var(--fg-secondary)]">{label}</span>
              <span className="font-mono tabular-nums text-[var(--fg-primary)]">
                {effVal}
                {bonusVal > 0 && (
                  <span className="ml-1.5 text-[var(--fg-muted)] opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus-within:opacity-100">
                    +{bonusVal}
                  </span>
                )}
              </span>
            </div>
            <div className="h-[3px] w-full overflow-hidden rounded-full bg-[var(--bg-canvas)]">
              <div
                className="h-full rounded-full bg-[var(--fg-secondary)] transition-all duration-300"
                style={{ width: `${effVal}%` }}
              />
            </div>
          </div>
        );
      })}

      {!compact && totalMatches > 0 && (
        <div className="pt-2 text-[12px] text-[var(--fg-muted)]">
          <span className="font-mono tabular-nums">
            {arenaWins}W – {arenaLosses}L
          </span>{" "}
          in arena duels
        </div>
      )}
    </div>
  );
}
