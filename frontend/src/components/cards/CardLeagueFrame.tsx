"use client";

import type { ReactNode } from "react";
import { Crown, Lock, Shield, Sparkles, Trophy } from "lucide-react";

import type { CardLeague } from "@/types/battle";

export interface LeagueTheme {
  label: string;
  shortLabel: string;
  border: string;
  bg: string;
  badgeBg: string;
  badgeText: string;
  badgeBorder: string;
  glow: string;
  accentHex: string;
}

export const LEAGUE_THEMES: Record<CardLeague, LeagueTheme> = {
  unranked: {
    label: "Unranked",
    shortLabel: "LOCKED",
    border: "border-slate-700/80",
    bg: "bg-slate-900/65",
    badgeBg: "bg-slate-800/90",
    badgeText: "text-slate-400",
    badgeBorder: "border-slate-700",
    glow: "",
    accentHex: "#64748B",
  },
  bronze: {
    label: "Bronze",
    shortLabel: "BRONZE",
    border: "border-[#CD7F32]/70",
    bg: "bg-gradient-to-b from-[#2a1b10]/90 via-slate-900/90 to-slate-950/95",
    badgeBg: "bg-[#CD7F32]/20",
    badgeText: "text-[#F0A868]",
    badgeBorder: "border-[#CD7F32]/60",
    glow: "shadow-[0_0_20px_-6px_rgba(205,127,50,0.45)]",
    accentHex: "#CD7F32",
  },
  silver: {
    label: "Silver",
    shortLabel: "SILVER",
    border: "border-[#CBD5E1]/70",
    bg: "bg-gradient-to-b from-slate-700/35 via-slate-900/90 to-slate-950/95",
    badgeBg: "bg-slate-200/15",
    badgeText: "text-[#E2E8F0]",
    badgeBorder: "border-[#C0C0C0]/60",
    glow: "shadow-[0_0_22px_-6px_rgba(226,232,240,0.4)]",
    accentHex: "#C0C0C0",
  },
  gold: {
    label: "Gold",
    shortLabel: "GOLD",
    border: "border-[#F59E0B]/80",
    bg: "bg-gradient-to-b from-amber-500/20 via-slate-900/90 to-slate-950/95",
    badgeBg: "bg-[#F59E0B]/20",
    badgeText: "text-[#FCD34D]",
    badgeBorder: "border-[#F59E0B]/70",
    glow: "shadow-[0_0_26px_-6px_rgba(245,158,11,0.5)]",
    accentHex: "#F59E0B",
  },
  diamond: {
    label: "Diamond",
    shortLabel: "DIAMOND",
    border: "border-[#38BDF8]/80",
    bg: "bg-gradient-to-br from-[#38BDF8]/20 via-[#A855F7]/15 to-slate-950/95",
    badgeBg: "bg-gradient-to-r from-[#38BDF8]/25 to-[#A855F7]/25",
    badgeText: "text-sky-200",
    badgeBorder: "border-[#38BDF8]/70",
    glow: "shadow-[0_0_30px_-6px_rgba(56,189,248,0.55)]",
    accentHex: "#38BDF8",
  },
};

export function LeagueBadge({
  league = "unranked",
  compact = false,
  className = "",
}: {
  league?: CardLeague;
  compact?: boolean;
  className?: string;
}) {
  const t = LEAGUE_THEMES[league] ?? LEAGUE_THEMES.unranked;
  const Icon =
    league === "diamond"
      ? Sparkles
      : league === "gold"
        ? Crown
        : league === "silver"
          ? Trophy
          : league === "bronze"
            ? Shield
            : Lock;

  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border font-semibold uppercase tracking-wider ${
        compact ? "px-2 py-0.5 text-[10px]" : "px-2.5 py-0.5 text-[11px]"
      } ${t.badgeBg} ${t.badgeText} ${t.badgeBorder} ${className}`}
    >
      <Icon className={compact ? "h-2.5 w-2.5" : "h-3 w-3"} />
      {t.label}
    </span>
  );
}

interface CardLeagueFrameProps {
  league?: CardLeague;
  locked?: boolean;
  className?: string;
  children: ReactNode;
}

export function CardLeagueFrame({
  league = "unranked",
  locked = league === "unranked",
  className = "",
  children,
}: CardLeagueFrameProps) {
  const theme = LEAGUE_THEMES[league] ?? LEAGUE_THEMES.unranked;
  const isDiamond = league === "diamond";

  return (
    <div
      className={`relative overflow-hidden rounded-2xl border p-4 transition-all ${theme.border} ${theme.bg} ${theme.glow} ${
        locked ? "opacity-80" : ""
      } ${className}`}
    >
      {isDiamond && (
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 bg-[linear-gradient(120deg,transparent_20%,rgba(56,189,248,0.14)_45%,rgba(168,85,247,0.16)_55%,transparent_80%)] animate-pulse"
        />
      )}
      <div className="relative z-10">{children}</div>
    </div>
  );
}
