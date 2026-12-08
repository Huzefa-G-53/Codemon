"use client";

import { Cpu, Gauge, MemoryStick, Wrench } from "lucide-react";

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
  icon: typeof Cpu;
  baseColor: string;
  bonusColor: string;
}> = [
  {
    key: "logic",
    label: "Logic",
    icon: Cpu,
    baseColor: "bg-sky-500",
    bonusColor: "bg-cyan-300",
  },
  {
    key: "efficiency",
    label: "Efficiency",
    icon: Gauge,
    baseColor: "bg-emerald-500",
    bonusColor: "bg-lime-300",
  },
  {
    key: "memory",
    label: "Memory",
    icon: MemoryStick,
    baseColor: "bg-violet-500",
    bonusColor: "bg-fuchsia-300",
  },
  {
    key: "debugging",
    label: "Debugging",
    icon: Wrench,
    baseColor: "bg-amber-500",
    bonusColor: "bg-yellow-300",
  },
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
      {STAT_ROWS.map(({ key, label, icon: Icon, baseColor, bonusColor }) => {
        const effVal = Math.min(99, Math.max(0, effective[key] ?? 0));
        const baseVal = Math.min(effVal, Math.max(0, base[key] ?? effVal));
        const bonusVal = Math.max(0, effVal - baseVal);

        return (
          <div key={key} className="space-y-0.5">
            <div className="flex items-center justify-between text-[11px]">
              <span className="inline-flex items-center gap-1.5 text-slate-300 font-medium">
                <Icon className="h-3 w-3 text-slate-400" />
                {label}
              </span>
              <span className="font-mono text-xs text-slate-100 tabular-nums">
                {effVal}
                {bonusVal > 0 && (
                  <span className="ml-1 text-[11px] font-semibold text-emerald-300">
                    (+{bonusVal})
                  </span>
                )}
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800/90 flex">
              <div
                className={`h-full ${baseColor} transition-all duration-300`}
                style={{ width: `${baseVal}%` }}
              />
              {bonusVal > 0 && (
                <div
                  className={`h-full ${bonusColor} transition-all duration-300`}
                  style={{ width: `${bonusVal}%` }}
                />
              )}
            </div>
          </div>
        );
      })}

      {!compact && (
        <div className="pt-1.5 border-t border-slate-800/80 space-y-1.5">
          <div className="flex items-center justify-between text-[11px] text-slate-400">
            <span>Arena Record</span>
            <span className="font-mono text-slate-200">
              {arenaWins}W – {arenaLosses}L
            </span>
          </div>

          {nextLeague && nextLeagueRequirements && (
            <p className="text-[11px] leading-snug text-slate-300 bg-slate-950/60 border border-slate-800 rounded-lg px-2.5 py-1.5">
              <span className="font-semibold text-amber-300 uppercase tracking-wide mr-1">
                Next ({nextLeague}):
              </span>
              {nextLeagueRequirements}
            </p>
          )}

          {isBotCappedTier && (
            <p className="text-[10px] font-medium text-sky-300/90 bg-sky-500/10 border border-sky-500/25 rounded-md px-2 py-1">
              PvP Ranked wins required to break Silver &amp; unlock Gold (+5+ stats).
            </p>
          )}
        </div>
      )}
    </div>
  );
}
