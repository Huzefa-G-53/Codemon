"use client";

import { Lock, ShieldCheck, Sparkles } from "lucide-react";
import { LeagueBadge } from "@/components/cards/CardLeagueFrame";
import { AnimatedNumber } from "@/components/ui/AnimatedNumber";
import type { BattleCard, CardRarity } from "@/types/battle";

const RARITY_LABELS: Record<CardRarity, string> = {
  BRONZE: "Bronze",
  SILVER: "Silver",
  GOLD: "Gold",
  FOIL: "Foil",
};

function ConceptIcon({
  slug,
  isFoil,
}: {
  slug: string;
  isFoil: boolean;
}) {
  const stroke = isFoil ? "var(--accent)" : "var(--fg-secondary)";
  const accent = "var(--accent)";
  const sizeClass = "h-7 w-7 shrink-0";

  if (slug.includes("pointer")) {
    return (
      <svg viewBox="0 0 32 32" fill="none" className={sizeClass} aria-hidden="true">
        <rect x="3" y="9" width="10" height="14" rx="3" stroke={stroke} strokeWidth="1.6" />
        <circle cx="8" cy="16" r="2" fill={accent} />
        <path d="M13 16 H25" stroke={accent} strokeWidth="1.6" strokeLinecap="round" />
        <path d="M22 12.5 L26 16 L22 19.5" stroke={accent} strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  }
  if (slug.includes("linked-list")) {
    return (
      <svg viewBox="0 0 32 32" fill="none" className={sizeClass} aria-hidden="true">
        <rect x="2" y="10" width="9" height="12" rx="2" stroke={stroke} strokeWidth="1.6" />
        <rect x="21" y="10" width="9" height="12" rx="2" stroke={stroke} strokeWidth="1.6" />
        <path d="M11 16 H21" stroke={accent} strokeWidth="1.6" strokeLinecap="round" />
        <circle cx="6.5" cy="16" r="1.5" fill={accent} />
        <circle cx="25.5" cy="16" r="1.5" fill={stroke} />
      </svg>
    );
  }
  if (slug.includes("array")) {
    return (
      <svg viewBox="0 0 32 32" fill="none" className={sizeClass} aria-hidden="true">
        <rect x="3" y="11" width="6.5" height="10" rx="1.5" stroke={stroke} strokeWidth="1.5" />
        <rect x="12.75" y="11" width="6.5" height="10" rx="1.5" stroke={accent} strokeWidth="1.6" />
        <rect x="22.5" y="11" width="6.5" height="10" rx="1.5" stroke={stroke} strokeWidth="1.5" />
      </svg>
    );
  }
  if (slug.includes("recursion")) {
    return (
      <svg viewBox="0 0 32 32" fill="none" className={sizeClass} aria-hidden="true">
        <polygon points="16,4 28,26 4,26" stroke={stroke} strokeWidth="1.6" strokeLinejoin="round" />
        <polygon points="16,12 22,23 10,23" stroke={accent} strokeWidth="1.5" strokeLinejoin="round" />
      </svg>
    );
  }
  if (slug.includes("function")) {
    return (
      <svg viewBox="0 0 32 32" fill="none" className={sizeClass} aria-hidden="true">
        <rect x="5" y="19" width="22" height="5" rx="1.5" stroke={stroke} strokeWidth="1.5" />
        <rect x="7" y="13" width="18" height="5" rx="1.5" stroke={stroke} strokeWidth="1.5" />
        <rect x="9" y="7" width="14" height="5" rx="1.5" stroke={accent} strokeWidth="1.6" />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 32 32" fill="none" className={sizeClass} aria-hidden="true">
      <polygon points="16,5 25,16 16,27 7,16" stroke={stroke} strokeWidth="1.6" strokeLinejoin="round" />
      <circle cx="16" cy="16" r="2.2" fill={accent} />
    </svg>
  );
}

function getTopTwoStats(card: BattleCard): Array<{ label: string; value: number }> {
  const ovr = card.ovr ?? Math.round(42 + 51 * card.p_mastery);
  const s = card.stats ?? {
    ovr,
    rarity: card.rarity ?? "BRONZE",
    logic: ovr,
    memory: ovr,
    syntax: ovr,
    debug: ovr,
    tracing: ovr,
    power: ovr,
  };

  const candidates: Array<{ label: string; value: number }> = [
    { label: "Logic", value: s.logic },
    { label: "Memory", value: s.memory },
    { label: "Syntax", value: s.syntax },
    { label: "Debugging", value: s.debug },
    { label: "Tracing", value: s.tracing },
  ];

  return [...candidates]
    .sort((a, b) => b.value - a.value)
    .slice(0, 2);
}

interface FifaConceptCardProps {
  card: BattleCard;
  onSelect?: (card: BattleCard) => void;
  disabled?: boolean;
  actionLabel?: string;
  selected?: boolean;
  compact?: boolean;
  counterBadge?: boolean;
}

export function FifaConceptCard({
  card,
  onSelect,
  disabled = false,
  selected = false,
  compact = false,
  counterBadge = false,
}: FifaConceptCardProps) {
  const rarity = card.rarity ?? "BRONZE";
  const ovr = card.ovr ?? Math.round(42 + 51 * card.p_mastery);
  const topStats = getTopTwoStats(card);
  const isUnranked = card.card_league === "unranked";

  // Max 2 badges per card: rank + optional counter/sealed bonus
  const hasLeague = Boolean(card.card_league);
  const showCounterBadge = counterBadge;
  const showSealedBadge = !counterBadge && card.is_sealed;

  const cardSurface = (
    <div
      className={`group relative flex h-full flex-col justify-between rounded-[8px] transition-all duration-150 ${
        compact ? "p-5" : "p-6"
      } ${
        selected
          ? "bg-[var(--bg-elevated)] ring-1 ring-[var(--accent)]"
          : "bg-[var(--bg-surface)] hover:bg-[var(--bg-elevated)]"
      } ${isUnranked && !disabled ? "opacity-55 hover:opacity-85" : ""}`}
    >
      {/* Top Row: Large OVR + max 2 badges */}
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-baseline gap-1.5 leading-none">
          <AnimatedNumber
            value={ovr}
            className="font-mono text-[32px] font-semibold tracking-[-0.03em] tabular-nums text-[var(--fg-primary)]"
          />
          <span className="text-[12px] text-[var(--fg-muted)]">OVR</span>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-1.5">
          {hasLeague ? (
            <LeagueBadge league={card.card_league} compact />
          ) : (
            <span className="inline-flex items-center gap-1 rounded-full bg-[var(--bg-elevated)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--fg-secondary)]">
              {rarity === "FOIL" && <Sparkles className="h-3 w-3 text-[var(--accent)]" />}
              {RARITY_LABELS[rarity]}
            </span>
          )}

          {showCounterBadge && (
            <span
              title="Specialty Counter: 1.3x bonus damage against this boss"
              className="inline-flex items-center rounded-full bg-[var(--accent-soft)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--accent)]"
            >
              1.3x counter
            </span>
          )}

          {showSealedBadge && (
            <span
              title="Mastered Concept: 1.25x sealed attack multiplier"
              className="inline-flex items-center gap-1 rounded-full bg-[var(--bg-elevated)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--fg-secondary)]"
            >
              <ShieldCheck className="h-3 w-3" />
              1.25x
            </span>
          )}
        </div>
      </div>

      {/* Middle Row: ONE icon + Concept Name + ATK */}
      <div className="mt-5 flex items-start gap-3">
        <ConceptIcon slug={card.slug} isFoil={rarity === "FOIL"} />
        <div className="min-w-0 flex-1">
          <h4 className="line-clamp-2 text-[16px] font-medium leading-snug text-[var(--fg-primary)]">
            {card.title}
          </h4>
          <div className="mt-1 flex items-center gap-2 font-mono text-[12px] tabular-nums text-[var(--fg-secondary)]">
            <span>ATK {card.attack_power}</span>
            {isUnranked && (
              <span className="inline-flex items-center gap-1 text-[var(--fg-muted)]">
                <Lock className="h-3 w-3" />
                Locked
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Bottom Row: Top 2 relevant stats + single Play affordance on hover */}
      <div className="mt-5 flex items-center justify-between gap-3 pt-2">
        <div className="flex items-center gap-4 text-[12px]">
          {topStats.map((st) => (
            <div key={st.label} className="flex items-baseline gap-1.5">
              <span className="text-[var(--fg-muted)]">{st.label}</span>
              <span className="font-mono tabular-nums text-[var(--fg-secondary)]">
                {st.value}
              </span>
            </div>
          ))}
        </div>

        {onSelect && !disabled && (
          <span className="shrink-0 text-[12px] font-medium text-[var(--accent)] opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus-visible:opacity-100">
            {selected ? "Selected" : "Play →"}
          </span>
        )}
      </div>
    </div>
  );

  if (!onSelect) {
    return <div className="h-full">{cardSurface}</div>;
  }

  return (
    <button
      type="button"
      disabled={disabled}
      onClick={() => onSelect(card)}
      className={`group h-full w-full rounded-[8px] text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] ${
        disabled
          ? "cursor-not-allowed opacity-45"
          : "cursor-pointer"
      }`}
    >
      {cardSurface}
    </button>
  );
}
