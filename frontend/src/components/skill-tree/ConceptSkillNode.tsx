"use client";

import { Handle, type Node, type NodeProps, Position } from "@xyflow/react";
import { ArrowRight, CheckCircle2, Lock } from "lucide-react";
import type { ConceptSkillNodeData } from "@/lib/dagreLayout";
import type { ConceptType } from "@/types/workspace";

const CONCEPT_TYPE_SHORT: Record<ConceptType, string> = {
  foundational_logic: "Logic",
  memory_and_pointers: "Memory & Pointers",
  recursive_abstraction: "Recursion",
  pointer_data_structures: "Data Structures",
};

export function ConceptSkillNode({
  data,
  sourcePosition = Position.Bottom,
  targetPosition = Position.Top,
}: NodeProps<Node<ConceptSkillNodeData>>) {
  const { node } = data;
  const masteryPct = Math.round(node.p_mastery * 100);
  const unlockPct = Math.round(node.unlock_progress * 100);

  const cardStyle =
    node.status === "MASTERED"
      ? "bg-[#FFFFFF] border-[1.5px] border-[#15803D] border-b-[3px] border-b-[#0F5C2C]"
      : node.status === "UNLOCKED"
        ? "bg-[#FFFFFF] border-[1.5px] border-[#E04F33] border-b-[3px] border-b-[#A8321B]"
        : "bg-[#F1EFEA] border-[1.5px] border-[#E4E1D8] opacity-85";

  return (
    <div
      className={`flex h-[132px] w-[268px] cursor-pointer flex-col justify-between rounded-xl p-4 text-[#141518] transition-all ${cardStyle}`}
    >
      <Handle
        type="target"
        position={targetPosition}
        className="!h-2.5 !w-2.5 !border-[#F8F7F4] !bg-[#8A8D96]"
      />

      {/* Top Row: Status Badge + Type */}
      <div className="flex items-center justify-between gap-2">
        {node.status === "MASTERED" ? (
          <span className="inline-flex items-center gap-1 rounded-full border border-[#BBF7D0] bg-[#ECFDF3] px-2 py-0.5 text-[10px] font-semibold text-[#15803D]">
            <CheckCircle2 className="h-3 w-3" />
            Mastered
          </span>
        ) : node.status === "UNLOCKED" ? (
          <span className="inline-flex items-center rounded-md bg-[#E04F33] px-2 py-0.5 font-mono text-[10px] font-bold tracking-wider text-white">
            START
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 rounded-full border border-[#E4E1D8] bg-[#FFFFFF] px-2 py-0.5 text-[10px] font-medium text-[#8A8D96]">
            <Lock className="h-3 w-3" />
            Locked
          </span>
        )}

        <span className="font-mono text-[10px] font-medium text-[#52555E]">
          {CONCEPT_TYPE_SHORT[node.concept_type] ?? node.concept_type}
        </span>
      </div>

      {/* Title */}
      <h3 className="line-clamp-1 text-[13px] font-bold text-[#141518]">
        {node.title}
      </h3>

      {/* Bottom: Progress Bar + Action / Requirement */}
      <div className="space-y-1.5">
        {node.status === "LOCKED" ? (
          <>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#E4E1D8]">
              <div
                className="h-full bg-[#8A8D96] transition-all"
                style={{ width: `${unlockPct}%` }}
              />
            </div>
            <p className="line-clamp-1 text-[10px] text-[#52555E]">
              Requires: {node.missing_prerequisite_titles.join(", ")}
            </p>
          </>
        ) : (
          <>
            <div className="flex items-center gap-2">
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#F1EFEA]">
                <div
                  className={`h-full transition-all ${
                    node.status === "MASTERED"
                      ? "bg-[#15803D]"
                      : "bg-[#E04F33]"
                  }`}
                  style={{ width: `${Math.max(4, masteryPct)}%` }}
                />
              </div>
              <span className="tabular-metrics text-[10px] font-semibold text-[#52555E]">
                {masteryPct}%
              </span>
            </div>
            <div className="flex items-center justify-between text-[11px] font-semibold">
              <span
                className={
                  node.status === "MASTERED"
                    ? "text-[#15803D]"
                    : "text-[#E04F33]"
                }
              >
                {node.status === "MASTERED"
                  ? "Review Chapter"
                  : "Enter Studio"}
              </span>
              <ArrowRight
                className={`h-3.5 w-3.5 ${
                  node.status === "MASTERED"
                    ? "text-[#15803D]"
                    : "text-[#E04F33]"
                }`}
              />
            </div>
          </>
        )}
      </div>

      <Handle
        type="source"
        position={sourcePosition}
        className="!h-2.5 !w-2.5 !border-[#F8F7F4] !bg-[#8A8D96]"
      />
    </div>
  );
}
