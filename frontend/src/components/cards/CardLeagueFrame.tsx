"use client";

import type { ReactNode } from "react";
import { Crown, Lock, Shield, Sparkles, Trophy } from "lucide-react";

import type { CardLeague } from "@/types/battle";

export interface LeagueTheme {
  label: string;
  shortLabel: string;
  surface: string;
  badgeBg: string;
  badgeText: string;
}

export const LEAGUE_THEMES: Record<CardLeague, LeagueTheme> = {
  unranked: {
    label: "Unranked",
    shortLabel: "Locked",
    surface: "bg-[var(--bg-surface)]",
    badgeBg: "bg-[var(--bg-elevated)]",
    badgeText: "text-[var(--fg-muted)]",
  },
  bronze: {
    label: "Bronze",
    shortLabel: "Bronze",
    surface: "bg-[var(--bg-surface)]",
    badgeBg: "bg-[var(--bg-elevated)]",
    badgeText: "text-[var(--fg-secondary)]",
  },
  silver: {
    label: "Silver",
    shortLabel: "Silver",
    surface: "bg-[var(--bg-surface)]",
    badgeBg: "bg-[var(--bg-elevated)]",
    badgeText: "text-[var(--fg-primary)]",
  },
  gold: {
    label: "Gold",
    shortLabel: "Gold",
    surface: "bg-[var(--bg-surface)]",
    badgeBg: "bg-[var(--bg-elevated)]",
    badgeText: "text-[var(--fg-primary)]",
  },
  diamond: {
    label: "Diamond",
    shortLabel: "Diamond",
    surface: "bg-[var(--bg-surface)]",
    badgeBg: "bg-[var(--accent-soft)]",
    badgeText: "text-[var(--fg-primary)]",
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
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[12px] font-medium ${t.badgeBg} ${t.badgeText} ${className}`}
    >
      <Icon className={compact ? "h-3 w-3" : "h-3.5 w-3.5"} strokeWidth={1.6} />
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

  return (
    <div
      className={`group relative rounded-[8px] p-6 transition-colors ${theme.surface} ${
        locked ? "opacity-65 hover:opacity-95" : "hover:bg-[var(--bg-elevated)]"
      } ${className}`}
    >
      {children}
    </div>
  );
}
