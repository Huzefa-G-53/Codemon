"use client";

import { Handle, type Node, type NodeProps, Position } from "@xyflow/react";
import { ArrowRight, CheckCircle2, Lock } from "lucide-react";
import { LeagueBadge } from "@/components/cards/CardLeagueFrame";
import { ConceptArtwork } from "@/components/ui/ConceptArtwork";
import type { ConceptSkillNodeData } from "@/lib/dagreLayout";

export function ConceptSkillNode({
  data,
  sourcePosition = Position.Bottom,
  targetPosition = Position.Top,
}: NodeProps<Node<ConceptSkillNodeData>>) {
  const { node } = data;
  const masteryPct = Math.round(
    (node.effective_mastery ?? node.p_mastery) * 100,
  );
  const unlockPct = Math.round(node.unlock_progress * 100);
  const needsCalibration = Boolean(node.needs_calibration);

  const isMastered = node.status === "MASTERED";
  const isUnlocked = node.status === "UNLOCKED";
  const isLocked = node.status === "LOCKED";

  const cardStyle = isMastered
    ? "cursor-pointer bg-white border border-[#15803D] border-b-[3px] border-b-[#0E5A2B] hover:-translate-y-0.5"
    : isUnlocked
      ? "cursor-pointer bg-white border border-[#E04F33] border-b-[3px] border-b-[#A8321B] hover:-translate-y-0.5"
      : "cursor-not-allowed bg-[#F1EFEA] border border-[#E2DFD7] border-b-2 border-b-[#D4CFC4] opacity-90";

  return (
    <div
      tabIndex={0}
      role="button"
      aria-disabled={isLocked}
      aria-label={`${node.title} — ${node.status}`}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          e.currentTarget.click();
        }
      }}
      className={`flex h-[176px] w-[276px] flex-col justify-between rounded-xl p-3.5 text-[#141518] transition-all focus-visible:ring-2 focus-visible:ring-[#E04F33] focus-visible:outline-none ${cardStyle}`}
    >
      <Handle
        type="target"
        position={targetPosition}
        className="!h-2.5 !w-2.5 !border-[#F7F6F2] !bg-[#5C5F69]"
      />

      {/* Top Row: Status Badge + Tier */}
      <div className="flex items-center justify-between gap-2">
        {needsCalibration ? (
          <span className="inline-flex items-center rounded-full border border-[#FDE68A] bg-[#FEF7EC] px-2 py-0.5 font-mono text-[10px] font-bold text-[#B45309]">
            NEEDS CALIBRATION
          </span>
        ) : isMastered ? (
          <span className="inline-flex items-center gap-1 rounded-full border border-[#BBF7D0] bg-[#ECFDF3] px-2 py-0.5 font-mono text-[10px] font-bold text-[#15803D]">
            <CheckCircle2 className="h-3 w-3" />
            MASTERED
          </span>
        ) : isUnlocked ? (
          <span className="inline-flex items-center rounded-md bg-[#E04F33] px-2 py-0.5 font-mono text-[10px] font-bold tracking-wider text-white">
            START
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 rounded-full border border-[#E2DFD7] bg-white px-2 py-0.5 font-mono text-[10px] font-semibold text-[#5C5F69]">
            <Lock className="h-3 w-3" />
            LOCKED
          </span>
        )}

        <div className="flex items-center gap-1.5">
          {!isLocked && node.card_league && (
            <LeagueBadge league={node.card_league} compact />
          )}
          <span className="font-mono text-[10px] font-semibold text-[#5C5F69]">
            T{node.difficulty_tier}
          </span>
        </div>
      </div>

      {/* Compact Artwork Header */}
      <div className="flex items-center gap-3 rounded-lg border border-[#ECE9E1] bg-[#F7F6F2] px-2.5 py-1.5">
        <ConceptArtwork
          conceptType={node.concept_type}
          accent={isMastered ? "forest" : isUnlocked ? "vermilion" : "muted"}
          className="h-[42px] w-[70px] shrink-0"
        />
        <h3 className="line-clamp-2 text-xs font-bold leading-snug text-[#141518]">
          {node.title}
        </h3>
      </div>

      {/* Bottom: Mastery Bar + Action Footer */}
      <div className="space-y-1.5">
        {isLocked ? (
          <>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#E2DFD7]">
              <div
                className="h-full bg-[#5C5F69] transition-all"
                style={{ width: `${unlockPct}%` }}
              />
            </div>
            <p className="line-clamp-1 text-[10px] font-medium text-[#52555E]">
              Requires: {node.missing_prerequisite_titles.join(", ")}
            </p>
          </>
        ) : (
          <>
            <div className="flex items-center gap-2">
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#F1EFEA]">
                <div
                  className={`h-full transition-all ${
                    isMastered ? "bg-[#15803D]" : "bg-[#E04F33]"
                  }`}
                  style={{ width: `${Math.max(4, masteryPct)}%` }}
                />
              </div>
              <span className="font-mono text-[10px] font-semibold tabular-nums text-[#52555E]">
                {masteryPct}%
              </span>
            </div>
            <div className="flex items-center justify-between text-[11px] font-semibold">
              <span className={isMastered ? "text-[#15803D]" : "text-[#E04F33]"}>
                {isMastered ? "Review Chapter" : "Enter Studio"}
              </span>
              <ArrowRight
                className={`h-3.5 w-3.5 ${
                  isMastered ? "text-[#15803D]" : "text-[#E04F33]"
                }`}
              />
            </div>
          </>
        )}
      </div>

      <Handle
        type="source"
        position={sourcePosition}
        className="!h-2.5 !w-2.5 !border-[#F7F6F2] !bg-[#5C5F69]"
      />
    </div>
  );
}
