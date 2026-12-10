"use client";

import { useRef, type PointerEvent } from "react";
import { Sparkles, ShieldCheck } from "lucide-react";
import { LeagueBadge } from "@/components/cards/CardLeagueFrame";
import { AnimatedNumber } from "@/components/ui/AnimatedNumber";
import type { BattleCard, CardRarity } from "@/types/battle";

interface RarityTheme {
  frame: string;
  headerBg: string;
  crestBg: string;
  badgeClass: string;
  ovrText: string;
  barColor: string;
  subLabel: string;
  label: string;
}

const RARITY_THEMES: Record<CardRarity, RarityTheme> = {
  BRONZE: {
    frame: "border-[var(--border)] bg-[var(--bg-surface)]",
    headerBg: "border-b border-[var(--border)] bg-[var(--bg-surface-2)]",
    crestBg: "border-[var(--border)] bg-[var(--bg-canvas)]",
    badgeClass: "border-[var(--border-strong)] bg-[var(--bg-canvas)] text-[var(--fg-secondary)]",
    ovrText: "text-[var(--fg-primary)]",
    barColor: "bg-[var(--fg-secondary)]",
    subLabel: "Bronze",
    label: "Bronze",
  },
  SILVER: {
    frame: "border-[var(--border-strong)] bg-[var(--bg-surface)]",
    headerBg: "border-b border-[var(--border)] bg-[var(--bg-surface-2)]",
    crestBg: "border-[var(--border)] bg-[var(--bg-canvas)]",
    badgeClass: "border-[var(--border-strong)] bg-[var(--bg-canvas)] text-[var(--fg-primary)]",
    ovrText: "text-[var(--fg-primary)]",
    barColor: "bg-[var(--fg-primary)]",
    subLabel: "Silver",
    label: "Silver",
  },
  GOLD: {
    frame: "border-[var(--fg-primary)]/45 bg-[var(--bg-surface)]",
    headerBg: "border-b border-[var(--border-strong)] bg-[var(--bg-elevated)]",
    crestBg: "border-[var(--border)] bg-[var(--bg-canvas)]",
    badgeClass: "border-[var(--fg-primary)]/45 bg-[var(--bg-canvas)] text-[var(--fg-primary)]",
    ovrText: "text-[var(--fg-primary)]",
    barColor: "bg-[var(--fg-primary)]",
    subLabel: "Gold",
    label: "Gold",
  },
  FOIL: {
    frame: "border-[var(--accent)] bg-[var(--bg-surface)]",
    headerBg: "border-b border-[var(--accent-border)] bg-[var(--accent-soft)]",
    crestBg: "border-[var(--border)] bg-[var(--bg-canvas)]",
    badgeClass: "border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)]",
    ovrText: "text-[var(--accent)]",
    barColor: "bg-[var(--accent)]",
    subLabel: "Foil",
    label: "Foil",
  },
};

const STAT_TOOLTIPS: Record<string, string> = {
  LOG: "LOG · Mastery & Transfer Logic Passes",
  MEM: "MEM · Memory-Safe Execution Ratio",
  SYN: "SYN · First-Compile Syntax Precision",
  DBG: "DBG · Live Arena Bug-Patch Rate",
  TRN: "TRN · Execution Trace Predictions",
  PWR: "PWR · Weighted Composite Attack Rating",
};

function ConceptHeraldry({
  slug,
  rarity,
  compact,
}: {
  slug: string;
  rarity: CardRarity;
  compact: boolean;
}) {
  const primary = rarity === "FOIL" ? "var(--accent)" : "var(--fg-primary)";
  const secondary = "var(--accent)";
  const sizeClass = compact ? "h-[48px] w-[108px]" : "h-[64px] w-[132px]";

  // Multi-layered bespoke geometric heraldry per concept domain
  if (slug.includes("pointer")) {
    return (
      <svg viewBox="0 0 120 60" fill="none" className={sizeClass} aria-hidden="true">
        <rect x="8" y="16" width="32" height="28" rx="6" stroke={primary} strokeWidth="2" fill="var(--bg-surface)" />
        <circle cx="24" cy="30" r="4.5" fill={secondary} />
        <path d="M29 30 C 48 30, 56 14, 76 24" stroke={secondary} strokeWidth="2.2" strokeLinecap="round" />
        <path d="M72 19 L78 24.5 L71 27" stroke={secondary} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        <rect x="80" y="14" width="32" height="32" rx="7" stroke={primary} strokeWidth="2.2" fill={primary} fillOpacity="0.1" />
        <path d="M88 26 H104 M88 34 H100" stroke={primary} strokeWidth="2" strokeLinecap="round" />
      </svg>
    );
  }
  if (slug.includes("linked-list")) {
    return (
      <svg viewBox="0 0 120 60" fill="none" className={sizeClass} aria-hidden="true">
        {[10, 48, 86].map((x, idx) => (
          <g key={x}>
            <rect x={x} y="19" width="24" height="22" rx="5" stroke={primary} strokeWidth="2" fill="var(--bg-surface)" />
            <line x1={x + 15} y1="19" x2={x + 15} y2="41" stroke={primary} strokeWidth="1.5" strokeOpacity="0.5" />
            <circle cx={x + 7.5} cy="30" r="2.8" fill={idx === 0 ? secondary : primary} />
            {idx < 2 && (
              <path d={`M${x + 20} 30 H${x + 37}`} stroke={secondary} strokeWidth="2" strokeLinecap="round" />
            )}
          </g>
        ))}
      </svg>
    );
  }
  if (slug.includes("array")) {
    return (
      <svg viewBox="0 0 120 60" fill="none" className={sizeClass} aria-hidden="true">
        {[12, 36, 60, 84].map((x, idx) => (
          <g key={x}>
            <rect
              x={x}
              y="18"
              width="24"
              height="24"
              rx="3"
              stroke={primary}
              strokeWidth="2"
              fill={idx === 2 ? secondary : primary}
              fillOpacity={idx === 2 ? "0.18" : "0.06"}
            />
            <circle cx={x + 12} cy="30" r="3" fill={idx === 2 ? secondary : primary} />
          </g>
        ))}
        <path d="M12 49 H108" stroke={primary} strokeWidth="1.4" strokeDasharray="3 3" strokeOpacity="0.6" />
      </svg>
    );
  }
  if (slug.includes("recursion")) {
    return (
      <svg viewBox="0 0 120 60" fill="none" className={sizeClass} aria-hidden="true">
        <polygon points="60,8 96,50 24,50" stroke={primary} strokeWidth="2" fill={primary} fillOpacity="0.07" />
        <polygon points="60,18 82,45 38,45" stroke={secondary} strokeWidth="1.8" fill="none" />
        <polygon points="60,28 70,41 50,41" stroke={primary} strokeWidth="1.6" fill={secondary} fillOpacity="0.2" />
      </svg>
    );
  }
  if (slug.includes("function")) {
    return (
      <svg viewBox="0 0 120 60" fill="none" className={sizeClass} aria-hidden="true">
        {[0, 1, 2].map((i) => (
          <rect
            key={i}
            x={26 + i * 6}
            y={38 - i * 12}
            width={68 - i * 12}
            height="12"
            rx="4"
            stroke={i === 2 ? secondary : primary}
            strokeWidth="2"
            fill="var(--bg-surface)"
          />
        ))}
      </svg>
    );
  }
  // variables-control-flow / default diamond branch crest
  return (
    <svg viewBox="0 0 120 60" fill="none" className={sizeClass} aria-hidden="true">
      <polygon points="60,10 80,30 60,50 40,30" stroke={primary} strokeWidth="2.2" fill={primary} fillOpacity="0.1" />
      <path d="M20 30 H40 M80 30 H100" stroke={secondary} strokeWidth="2.2" strokeLinecap="round" />
      <circle cx="20" cy="30" r="3.5" fill={primary} />
      <circle cx="100" cy="30" r="3.5" fill={secondary} />
      <circle cx="60" cy="30" r="4" fill={secondary} />
    </svg>
  );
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
  actionLabel,
  selected = false,
  compact = false,
  counterBadge = false,
}: FifaConceptCardProps) {
  const rarity = card.rarity ?? "BRONZE";
  const theme = RARITY_THEMES[rarity];
  const ovr = card.ovr ?? Math.round(42 + 51 * card.p_mastery);
  const stats = card.stats ?? {
    ovr,
    rarity,
    logic: ovr,
    memory: ovr,
    syntax: ovr,
    debug: ovr,
    tracing: ovr,
    power: ovr,
  };

  const statItems: Array<[string, number]> = [
    ["LOG", stats.logic],
    ["MEM", stats.memory],
    ["SYN", stats.syntax],
    ["DBG", stats.debug],
    ["TRN", stats.tracing],
    ["PWR", stats.power],
  ];

  const specularRef = useRef<HTMLDivElement | null>(null);

  const handlePointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const el = specularRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const x = ((e.clientX - rect.left) / Math.max(1, rect.width)) * 100;
    const y = ((e.clientY - rect.top) / Math.max(1, rect.height)) * 100;
    el.style.setProperty("--pointer-x", `${x.toFixed(1)}%`);
    el.style.setProperty("--pointer-y", `${y.toFixed(1)}%`);
  };

  const cardBody = (
    <div
      ref={specularRef}
      onPointerMove={handlePointerMove}
      className="relative h-full"
    >
      <div
        className={`relative h-full overflow-hidden rounded-[2px] border text-[var(--text-primary)] transition-colors ${
          selected
            ? "border-[var(--accent)]"
            : theme.frame
        }`}
      >
        <div className="relative z-20 flex h-full flex-col justify-between">
        <div>
          <div
            className={`flex items-center justify-between gap-2 ${
              compact ? "px-3 py-2" : "px-4 py-2.5"
            } ${theme.headerBg}`}
          >
            <div className="flex items-baseline gap-1.5 leading-none">
              <AnimatedNumber
                value={ovr}
                className={`${
                  compact ? "text-2xl" : "text-3xl"
                } font-medium tracking-[-0.04em] tabular-nums ${theme.ovrText}`}
              />
              <span className="text-xs font-medium text-[var(--fg-secondary)]">
                OVR
              </span>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-1.5">
              {card.card_league && (
                <LeagueBadge league={card.card_league} compact />
              )}
              <span
                className={`inline-flex items-center gap-1 rounded-[2px] border px-2 py-0.5 text-xs font-medium ${theme.badgeClass}`}
              >
                {rarity === "FOIL" && <Sparkles className="h-3 w-3" />}
                {theme.subLabel}
              </span>
              {card.is_sealed && (
                <span
                  title="Mastered Concept: 1.25x Sealed Attack Multiplier"
                  className="inline-flex items-center gap-0.5 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2 py-0.5 text-xs font-medium text-[var(--fg-primary)]"
                >
                  <ShieldCheck className="h-3 w-3 text-[var(--accent)]" />
                  1.25x
                </span>
              )}
              {counterBadge && (
                <span
                  title="Specialty Counter: 1.3x Bonus Damage against this Boss"
                  className="inline-flex items-center rounded-[2px] bg-[var(--accent)] px-2 py-0.5 text-xs font-medium text-[var(--accent-fg)]"
                >
                  1.3x Counter
                </span>
              )}
            </div>
          </div>

          <div className={compact ? "px-3 pt-2.5" : "px-4 pt-3"}>
            <div
              className={`flex items-center justify-center rounded-[2px] border ${
                compact ? "p-1.5" : "p-2.5"
              } ${theme.crestBg}`}
            >
              <ConceptHeraldry
                slug={card.slug}
                rarity={rarity}
                compact={compact}
              />
            </div>

            <div className="mt-2.5 flex items-start justify-between gap-2">
              <h4
                className={`line-clamp-1 font-medium tracking-[-0.01em] text-[var(--fg-primary)] ${
                  compact ? "text-xs" : "text-sm"
                }`}
              >
                {card.title}
              </h4>
              <span className="shrink-0 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface-2)] px-1.5 py-0.5 text-xs font-medium tabular-nums text-[var(--fg-primary)]">
                ATK {card.attack_power}
              </span>
            </div>
          </div>

          <div
            className={`grid grid-cols-2 gap-x-3 gap-y-1.5 ${
              compact ? "px-3 py-2.5" : "px-4 py-3"
            }`}
          >
            {statItems.map(([label, val]) => (
              <div
                key={label}
                title={`${STAT_TOOLTIPS[label]} (${val}/99)`}
                className="cursor-help space-y-0.5"
              >
                <div className="flex items-center justify-between text-xs tabular-nums">
                  <span className="text-[var(--fg-secondary)]">{label}</span>
                  <span className="font-medium text-[var(--fg-primary)]">{val}</span>
                </div>
                <div className="h-[2px] w-full overflow-hidden bg-[var(--bg-surface-2)]">
                  <div
                    className={`h-full ${theme.barColor}`}
                    style={{ width: `${val}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>

        {actionLabel && (
          <div
            className={`border-t border-[var(--border)] ${
              compact ? "px-3 py-2" : "px-4 py-2.5"
            }`}
          >
            <div className="flex items-center justify-between text-xs font-medium text-[var(--fg-primary)]">
              <span>{actionLabel}</span>
              <span className="text-[var(--accent)]">→</span>
            </div>
          </div>
        )}
        </div>
      </div>
    </div>
  );

  if (!onSelect) {
    return <div className="h-full">{cardBody}</div>;
  }

  return (
    <div className="h-full">
      <button
        type="button"
        disabled={disabled}
        onClick={() => onSelect(card)}
        className={`h-full w-full text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] ${
          disabled
            ? "cursor-not-allowed opacity-55"
            : "cursor-pointer"
        }`}
      >
        {cardBody}
      </button>
    </div>
  );
}
