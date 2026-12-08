"use client";

import { useRef, type PointerEvent } from "react";
import { Sparkles, ShieldCheck } from "lucide-react";
import { LeagueBadge } from "@/components/cards/CardLeagueFrame";
import { GlareCard } from "@/components/primitives/GlareCard";
import { NumberTicker } from "@/components/primitives/NumberTicker";
import { TiltCard } from "@/components/primitives/TiltCard";
import { BorderBeam } from "@/components/ui/border-beam";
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
    frame:
      "border-[#C49A6C] border-b-[#8F6538] bg-gradient-to-b from-[#FFFDF9] to-[#FBF5EC]",
    headerBg: "bg-gradient-to-r from-[#F9EDE0] via-[#FFF6EB] to-[#F5E1CC]",
    crestBg: "border-[#E6C7A3] bg-[#FFF8F0]",
    badgeClass: "border-[#E6C7A3] bg-white text-[#92400E]",
    ovrText: "text-[#92400E]",
    barColor: "bg-[#B45309]",
    subLabel: "BRONZE",
    label: "BRONZE",
  },
  SILVER: {
    frame:
      "border-[#94A3B8] border-b-[#475569] bg-gradient-to-b from-[#FFFFFF] to-[#F1F5F9]",
    headerBg: "bg-gradient-to-r from-[#E2E8F0] via-[#F8FAFC] to-[#CBD5E1]",
    crestBg: "border-[#CBD5E1] bg-[#F8FAFC]",
    badgeClass: "border-[#CBD5E1] bg-white text-[#334155]",
    ovrText: "text-[#1E293B]",
    barColor: "bg-[#475569]",
    subLabel: "SILVER",
    label: "SILVER",
  },
  GOLD: {
    frame:
      "border-[#F59E0B] border-b-[#B45309] bg-gradient-to-b from-[#FFFDF5] to-[#FEF3C7]/45",
    headerBg: "bg-gradient-to-r from-[#FDE68A] via-[#FEF9C3] to-[#FCD34D]",
    crestBg: "border-[#FCD34D] bg-[#FFFBEB]",
    badgeClass: "border-[#F59E0B] bg-white text-[#92400E]",
    ovrText: "text-[#92400E]",
    barColor: "bg-[#D97706]",
    subLabel: "GOLD",
    label: "GOLD",
  },
  FOIL: {
    frame:
      "border-[#15803D] border-b-[#0E5A2B] bg-gradient-to-b from-[#F7FEFA] via-[#F4F8FF] to-[#ECFDF5]",
    headerBg:
      "bg-gradient-to-r from-[#BBF7D0] via-[#DBEAFE] via-50% to-[#FDE68A]",
    crestBg: "border-[#86EFAC] bg-gradient-to-br from-[#ECFDF5] to-[#EEF3FE]",
    badgeClass: "border-[#86EFAC] bg-white text-[#15803D]",
    ovrText: "text-[#15803D]",
    barColor: "bg-[#15803D]",
    subLabel: "PRISM FOIL",
    label: "FOIL",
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
  const primary =
    rarity === "FOIL"
      ? "#15803D"
      : rarity === "GOLD"
        ? "#D97706"
        : rarity === "SILVER"
          ? "#334155"
          : "#92400E";
  const secondary = rarity === "FOIL" ? "#1D4ED8" : "#E04F33";
  const sizeClass = compact ? "h-[48px] w-[108px]" : "h-[64px] w-[132px]";

  // Multi-layered bespoke geometric heraldry per concept domain
  if (slug.includes("pointer")) {
    return (
      <svg viewBox="0 0 120 60" fill="none" className={sizeClass} aria-hidden="true">
        <rect x="8" y="16" width="32" height="28" rx="6" stroke={primary} strokeWidth="2" fill="white" fillOpacity="0.6" />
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
            <rect x={x} y="19" width="24" height="22" rx="5" stroke={primary} strokeWidth="2" fill="white" fillOpacity="0.7" />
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
            fill="white"
            fillOpacity="0.75"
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
      className="group/foil relative h-full rounded-2xl"
    >
      <GlareCard
        rarity={rarity}
        className={`relative h-full overflow-hidden rounded-2xl border border-b-[3px] text-[#141518] shadow-sm transition-all ${
          selected
            ? "border-[#1D4ED8] border-b-[#1E40AF] ring-2 ring-[#60A5FA]/70"
            : theme.frame
        }`}
      >
        {(rarity === "FOIL" || rarity === "GOLD") && (
          <BorderBeam
            size={rarity === "FOIL" ? 84 : 64}
            duration={rarity === "FOIL" ? 5 : 7}
            colorFrom={rarity === "FOIL" ? "#15803D" : "#F59E0B"}
            colorTo={rarity === "FOIL" ? "#1D4ED8" : "#E04F33"}
          />
        )}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 z-10 opacity-0 transition-opacity duration-300 group-hover/foil:opacity-100"
          style={{
            background:
              rarity === "FOIL"
                ? "radial-gradient(240px circle at var(--pointer-x, 50%) var(--pointer-y, 50%), rgba(21,128,61,0.18), rgba(29,78,216,0.10) 42%, transparent 72%)"
                : "radial-gradient(220px circle at var(--pointer-x, 50%) var(--pointer-y, 50%), rgba(245,158,11,0.16), transparent 70%)",
          }}
        />
        <div className="relative z-20 flex h-full flex-col justify-between">
        <div>
          {/* Metallic Crest Header */}
          <div
            className={`flex items-center justify-between gap-2 border-b border-black/10 ${
              compact ? "px-3 py-2" : "px-4 py-2.5"
            } ${theme.headerBg}`}
          >
            <div className="flex items-baseline gap-1.5 leading-none">
              <NumberTicker
                value={ovr}
                className={`${
                  compact ? "text-2xl" : "text-3xl"
                } font-black tracking-tight ${theme.ovrText}`}
              />
              <span className="font-mono text-[10px] font-bold tracking-wider text-[#3F434D]">
                OVR
              </span>
            </div>

            <div className="flex items-center gap-1.5 flex-wrap justify-end">
              {card.card_league && (
                <LeagueBadge league={card.card_league} compact />
              )}
              <span
                className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[9.5px] font-bold tracking-wider ${theme.badgeClass}`}
              >
                {rarity === "FOIL" && <Sparkles className="h-2.5 w-2.5" />}
                {theme.subLabel}
              </span>
              {card.is_sealed && (
                <span
                  title="Mastered Concept: 1.25x Sealed Attack Multiplier"
                  className="inline-flex items-center gap-0.5 rounded-full bg-[#15803D] px-2 py-0.5 font-mono text-[9.5px] font-bold text-white"
                >
                  <ShieldCheck className="h-2.5 w-2.5" />
                  1.25x
                </span>
              )}
              {counterBadge && (
                <span
                  title="Specialty Counter: 1.3x Bonus Damage against this Boss"
                  className="inline-flex items-center rounded-full bg-[#E04F33] px-2 py-0.5 font-mono text-[9.5px] font-black tracking-wide text-white"
                >
                  1.3x COUNTER
                </span>
              )}
            </div>
          </div>

          {/* Concept Crest Artwork */}
          <div className={compact ? "px-3 pt-2.5" : "px-4 pt-3"}>
            <div
              className={`flex items-center justify-center rounded-xl border ${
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
                className={`line-clamp-1 font-extrabold tracking-tight text-[#141518] ${
                  compact ? "text-xs" : "text-sm"
                }`}
              >
                {card.title}
              </h4>
              <span className="shrink-0 rounded bg-[#141518] px-1.5 py-0.5 font-mono text-[10px] font-bold tabular-nums text-white">
                ATK {card.attack_power}
              </span>
            </div>
          </div>

          {/* 6 BKT-Derived Sub-Stats Grid with Tooltips */}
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
                <div className="flex items-center justify-between font-mono text-[10px] tabular-nums">
                  <span className="font-bold text-[#52555E]">{label}</span>
                  <span className="font-extrabold text-[#141518]">{val}</span>
                </div>
                <div className="h-1 w-full overflow-hidden rounded-full bg-black/10">
                  <div
                    className={`h-full rounded-full ${theme.barColor}`}
                    style={{ width: `${val}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Footer Action */}
        {actionLabel && (
          <div
            className={`border-t border-black/10 ${
              compact ? "px-3 py-2" : "px-4 py-2.5"
            }`}
          >
            <div className="flex items-center justify-between text-[11px] font-bold text-[#141518]">
              <span>{actionLabel}</span>
              <span className="font-mono text-[#E04F33]">→</span>
            </div>
          </div>
        )}
        </div>
      </GlareCard>
    </div>
  );

  if (!onSelect) {
    return (
      <TiltCard className="h-full">
        {cardBody}
      </TiltCard>
    );
  }

  return (
    <TiltCard className="h-full">
      <button
        type="button"
        disabled={disabled}
        onClick={() => onSelect(card)}
        className={`h-full w-full text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E04F33] focus-visible:ring-offset-2 rounded-2xl ${
          disabled
            ? "cursor-not-allowed opacity-55"
            : "cursor-pointer"
        }`}
      >
        {cardBody}
      </button>
    </TiltCard>
  );
}
