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
    shortLabel: "Locked",
    border: "border-[var(--border)]",
    bg: "bg-[var(--bg-surface)]",
    badgeBg: "bg-[var(--bg-surface-2)]",
    badgeText: "text-[var(--fg-secondary)]",
    badgeBorder: "border-[var(--border)]",
    glow: "",
    accentHex: "var(--border-strong)",
  },
  bronze: {
    label: "Bronze",
    shortLabel: "Bronze",
    border: "border-[var(--border-strong)]",
    bg: "bg-[var(--bg-surface)]",
    badgeBg: "bg-[var(--bg-surface-2)]",
    badgeText: "text-[var(--fg-primary)]",
    badgeBorder: "border-[var(--border-strong)]",
    glow: "",
    accentHex: "var(--fg-muted)",
  },
  silver: {
    label: "Silver",
    shortLabel: "Silver",
    border: "border-[var(--border-strong)]",
    bg: "bg-[var(--bg-surface)]",
    badgeBg: "bg-[var(--bg-surface-2)]",
    badgeText: "text-[var(--fg-primary)]",
    badgeBorder: "border-[var(--border-strong)]",
    glow: "",
    accentHex: "var(--fg-secondary)",
  },
  gold: {
    label: "Gold",
    shortLabel: "Gold",
    border: "border-[var(--border-strong)]",
    bg: "bg-[var(--bg-surface)]",
    badgeBg: "bg-[var(--bg-elevated)]",
    badgeText: "text-[var(--fg-primary)]",
    badgeBorder: "border-[var(--border-strong)]",
    glow: "",
    accentHex: "var(--fg-primary)",
  },
  diamond: {
    label: "Diamond",
    shortLabel: "Diamond",
    border: "border-[var(--accent)]",
    bg: "bg-[var(--bg-surface)]",
    badgeBg: "bg-[var(--accent-soft)]",
    badgeText: "text-[var(--accent)]",
    badgeBorder: "border-[var(--accent-border)]",
    glow: "",
    accentHex: "var(--accent)",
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
      className={`inline-flex items-center gap-1 rounded-[2px] border px-2 py-0.5 text-xs font-medium ${t.badgeBg} ${t.badgeText} ${t.badgeBorder} ${className}`}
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

  return (
    <div
      className={`relative overflow-hidden rounded-[2px] border p-4 transition-colors ${theme.border} ${theme.bg} ${className}`}
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute top-0 left-0 right-0 h-[1.5px]"
        style={{ backgroundColor: theme.accentHex, opacity: locked ? 0.35 : 0.9 }}
      />
      <div className="relative z-10">{children}</div>
    </div>
  );
}
