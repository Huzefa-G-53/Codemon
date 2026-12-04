"use client";

import { Sparkles, ShieldCheck } from "lucide-react";
import { GlareCard } from "@/components/primitives/GlareCard";
import { NumberTicker } from "@/components/primitives/NumberTicker";
import { TiltCard } from "@/components/primitives/TiltCard";
import { ConceptArtwork } from "@/components/ui/ConceptArtwork";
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
  LOG: "Algorithmic & Control-Flow Logic",
  MEM: "Pointer & Memory Safety",
  SYN: "C17 / Python Syntax Accuracy",
  DBG: "Debugging & Verification Velocity",
  TRN: "Execution & Call-Stack Tracing",
  PWR: "Mastery-Scaled Attack Power",
};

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

  const cardBody = (
    <GlareCard
      rarity={rarity}
      className={`h-full rounded-2xl border border-b-[3px] text-[#141518] shadow-sm transition-all ${
        selected
          ? "border-[#1D4ED8] border-b-[#1E40AF] ring-2 ring-[#60A5FA]/70"
          : theme.frame
      }`}
    >
      <div className="flex h-full flex-col justify-between">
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

            <div className="flex items-center gap-1.5">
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
              <ConceptArtwork
                conceptType={card.concept_type}
                accent={
                  rarity === "FOIL"
                    ? "forest"
                    : rarity === "GOLD" || rarity === "BRONZE"
                      ? "vermilion"
                      : "cobalt"
                }
                className={compact ? "h-[46px] w-[104px]" : "h-[60px] w-[124px]"}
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
                title={`${label}: ${STAT_TOOLTIPS[label]} (${val}/99)`}
                className="space-y-0.5"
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
