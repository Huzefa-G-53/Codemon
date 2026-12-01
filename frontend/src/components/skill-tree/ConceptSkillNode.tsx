"use client";

import { Handle, type Node, type NodeProps, Position } from "@xyflow/react";
import { ArrowRight, CheckCircle2, Lock, Sparkles } from "lucide-react";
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
      ? "border-emerald-500/70 bg-slate-900/95 shadow-[0_0_24px_rgba(16,185,129,0.22)] hover:border-emerald-400"
      : node.status === "UNLOCKED"
        ? "border-indigo-500/80 bg-slate-900/95 shadow-[0_0_24px_rgba(99,102,241,0.2)] hover:border-cyan-400"
        : "border-slate-800 bg-slate-900/70 opacity-85 hover:border-slate-700";

  return (
    <div
      className={`flex h-[128px] w-[260px] cursor-pointer flex-col justify-between rounded-2xl border p-3.5 text-slate-100 transition ${cardStyle}`}
    >
      <Handle
        type="target"
        position={targetPosition}
        className="!h-2.5 !w-2.5 !border-slate-900 !bg-slate-500"
      />

      {/* Top Row: Status Badge + Type */}
      <div className="flex items-center justify-between gap-2">
        {node.status === "MASTERED" ? (
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
            <CheckCircle2 className="h-3 w-3" />
            Mastered
          </span>
        ) : node.status === "UNLOCKED" ? (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/40 bg-cyan-500/10 px-2 py-0.5 text-[10px] font-semibold text-cyan-300">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-cyan-400" />
            Ready to Learn
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-800/80 px-2 py-0.5 text-[10px] font-medium text-slate-400">
            <Lock className="h-3 w-3" />
            Locked
          </span>
        )}

        <span className="rounded bg-slate-950/90 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
          {CONCEPT_TYPE_SHORT[node.concept_type] ?? node.concept_type}
        </span>
      </div>

      {/* Title */}
      <h3 className="line-clamp-1 text-xs font-semibold text-white">
        {node.title}
      </h3>

      {/* Bottom: Progress Bar + Action / Requirement */}
      <div className="space-y-1.5">
        {node.status === "LOCKED" ? (
          <>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full bg-slate-600 transition-all"
                style={{ width: `${unlockPct}%` }}
              />
            </div>
            <p className="line-clamp-1 text-[10px] text-slate-400">
              Requires: {node.missing_prerequisite_titles.join(", ")}
            </p>
          </>
        ) : (
          <>
            <div className="flex items-center gap-2">
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-800">
                <div
                  className={`h-full transition-all ${
                    node.status === "MASTERED"
                      ? "bg-emerald-500"
                      : "bg-indigo-500"
                  }`}
                  style={{ width: `${Math.max(4, masteryPct)}%` }}
                />
              </div>
              <span className="font-mono text-[10px] text-slate-300">
                {masteryPct}%
              </span>
            </div>
            <div className="flex items-center justify-between text-[10px] font-medium">
              <span
                className={
                  node.status === "MASTERED"
                    ? "text-emerald-300"
                    : "text-cyan-300"
                }
              >
                {node.status === "MASTERED"
                  ? "Review / Practice"
                  : "Start Learning"}
              </span>
              {node.status === "MASTERED" ? (
                <ArrowRight className="h-3 w-3 text-emerald-300" />
              ) : (
                <Sparkles className="h-3 w-3 text-cyan-300" />
              )}
            </div>
          </>
        )}
      </div>

      <Handle
        type="source"
        position={sourcePosition}
        className="!h-2.5 !w-2.5 !border-slate-900 !bg-slate-500"
      />
    </div>
  );
}
