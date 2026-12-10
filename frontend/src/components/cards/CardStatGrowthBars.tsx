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
  code: string;
  label: string;
}> = [
  { key: "logic", code: "LOG", label: "Logic" },
  { key: "efficiency", code: "EFF", label: "Efficiency" },
  { key: "memory", code: "MEM", label: "Memory" },
  { key: "debugging", code: "DBG", label: "Debugging" },
];

export function CardStatGrowthBars({
  baseStats,
  effectiveStats,
  league = "unranked",
  nextLeague,
  nextLeagueRequirements,
  arenaWins = 0,
  arenaLosses = 0,
  compact = false,
}: CardStatGrowthBarsProps) {
  const effective = effectiveStats ?? baseStats;
  if (!effective) return null;
  const base = baseStats ?? effective;

  const isBotCappedTier = league === "silver";

  return (
    <div className={compact ? "space-y-1.5" : "space-y-2.5"}>
      {STAT_ROWS.map(({ key, code, label }) => {
        const effVal = Math.min(99, Math.max(0, effective[key] ?? 0));
        const baseVal = Math.min(effVal, Math.max(0, base[key] ?? effVal));
        const bonusVal = Math.max(0, effVal - baseVal);

        return (
          <div key={key} className="space-y-1">
            <div className="flex items-center justify-between text-xs font-medium">
              <span className="text-[var(--fg-secondary)]">
                <span className="mr-1.5 text-[var(--fg-muted)]">{code}</span>
                {label}
              </span>
              <span className="tabular-nums text-[var(--fg-primary)]">
                {effVal}
                {bonusVal > 0 && (
                  <span className="ml-1 text-xs text-[var(--accent)]">
                    +{bonusVal}
                  </span>
                )}
              </span>
            </div>
            <div className="flex h-[3px] w-full overflow-hidden bg-[var(--bg-surface-2)]">
              <div
                className="h-full bg-[var(--fg-primary)] transition-all duration-300"
                style={{ width: `${baseVal}%` }}
              />
              {bonusVal > 0 && (
                <div
                  className="h-full bg-[var(--accent)] transition-all duration-300"
                  style={{ width: `${bonusVal}%` }}
                />
              )}
            </div>
          </div>
        );
      })}

      {!compact && (
        <div className="space-y-1.5 border-t border-[var(--border)] pt-2">
          <div className="flex items-center justify-between text-xs text-[var(--fg-secondary)]">
            <span>Record</span>
            <span className="font-medium tabular-nums text-[var(--fg-primary)]">
              {arenaWins}W — {arenaLosses}L
            </span>
          </div>

          {nextLeague && nextLeagueRequirements && (
            <p className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-2.5 py-1.5 text-xs leading-snug text-[var(--fg-secondary)]">
              <span className="mr-1 font-medium text-[var(--accent)]">
                Next ({nextLeague}):
              </span>
              {nextLeagueRequirements}
            </p>
          )}

          {isBotCappedTier && (
            <p className="rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface-2)] px-2.5 py-1.5 text-xs text-[var(--fg-secondary)]">
              PvP Ranked wins required to break Silver &amp; unlock Gold.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
