"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Background,
  Controls,
  MiniMap,
  type Node,
  ReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  GitBranch,
  Lock,
  Rows3,
  Columns3,
  Unlock,
  X,
} from "lucide-react";
import { ConceptSkillNode } from "@/components/skill-tree/ConceptSkillNode";
import {
  type ConceptSkillNodeData,
  layoutSkillTree,
} from "@/lib/dagreLayout";
import type { SkillTreeNode, SkillTreeResponse } from "@/types/skillTree";

const nodeTypes = {
  conceptSkill: ConceptSkillNode,
};

interface SkillTreeCanvasProps {
  tree: SkillTreeResponse;
}

export function SkillTreeCanvas({ tree }: SkillTreeCanvasProps) {
  const router = useRouter();
  const [direction, setDirection] = useState<"TB" | "LR">("TB");
  const [lockedNoticeNode, setLockedNoticeNode] =
    useState<SkillTreeNode | null>(null);

  const { nodes, edges } = useMemo(
    () => layoutSkillTree(tree.nodes, tree.edges, direction),
    [tree.nodes, tree.edges, direction],
  );

  const nodeById = useMemo(
    () => new Map(tree.nodes.map((n) => [n.id, n])),
    [tree.nodes],
  );

  const handleNodeClick = (
    _: React.MouseEvent,
    flowNode: Node<ConceptSkillNodeData>,
  ) => {
    const clicked = flowNode.data.node;
    if (clicked.status === "LOCKED") {
      setLockedNoticeNode(clicked);
      return;
    }
    router.push(`/workspace/${clicked.slug}`);
  };

  const missingPrereqNodes = useMemo(() => {
    if (!lockedNoticeNode) return [];
    return lockedNoticeNode.prerequisite_ids
      .map((pid) => nodeById.get(pid))
      .filter(
        (p): p is SkillTreeNode => p !== undefined && p.status !== "MASTERED",
      );
  }, [lockedNoticeNode, nodeById]);

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-slate-950 text-slate-100">
      {/* Top Bar */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/95 px-5 py-3">
        <div className="flex items-center gap-3">
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:bg-slate-700 hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Home
          </Link>
          <div className="flex items-center gap-2">
            <GitBranch className="h-4 w-4 text-indigo-400" />
            <h1 className="text-sm font-semibold tracking-tight text-white">
              Concept Dependency Skill Tree
            </h1>
          </div>
        </div>

        {/* Summary Counters */}
        <div className="flex flex-wrap items-center gap-2.5 text-xs">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 font-medium text-emerald-300">
            <CheckCircle2 className="h-3.5 w-3.5" />
            Mastered {tree.summary.mastered_count} / {tree.summary.total_nodes}
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 font-medium text-cyan-300">
            <Unlock className="h-3.5 w-3.5" />
            Unlocked {tree.summary.unlocked_count}
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-3 py-1 font-medium text-slate-400">
            <Lock className="h-3.5 w-3.5" />
            Locked {tree.summary.locked_count}
          </span>
        </div>

        {/* Orientation Toggle */}
        <div className="flex items-center rounded-lg border border-slate-800 bg-slate-950 p-0.5">
          <button
            type="button"
            onClick={() => setDirection("TB")}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition ${
              direction === "TB"
                ? "bg-indigo-600 text-white"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Rows3 className="h-3.5 w-3.5" />
            Vertical DAG
          </button>
          <button
            type="button"
            onClick={() => setDirection("LR")}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition ${
              direction === "LR"
                ? "bg-indigo-600 text-white"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Columns3 className="h-3.5 w-3.5" />
            Horizontal DAG
          </button>
        </div>
      </header>

      {/* React Flow Canvas */}
      <main className="relative flex-1">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          onNodeClick={handleNodeClick}
          fitView
          fitViewOptions={{ padding: 0.2 }}
          proOptions={{ hideAttribution: true }}
        >
          <Background color="#1e293b" gap={20} size={1} />
          <Controls className="!border-slate-800 !bg-slate-900" />
          <MiniMap
            className="!border-slate-800 !bg-slate-900"
            nodeColor={(n) => {
              const data = n.data as ConceptSkillNodeData | undefined;
              const status = data?.node.status;
              if (status === "MASTERED") return "#10b981";
              if (status === "UNLOCKED") return "#6366f1";
              return "#334155";
            }}
          />
        </ReactFlow>

        {/* Bottom-Right Locked Prerequisite Drawer */}
        {lockedNoticeNode && (
          <aside className="absolute right-5 bottom-5 z-20 w-80 rounded-2xl border border-slate-700 bg-slate-900/95 p-4 shadow-2xl backdrop-blur">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-amber-300">
                <Lock className="h-4 w-4 shrink-0" />
                <span>{lockedNoticeNode.title} is Locked</span>
              </div>
              <button
                type="button"
                onClick={() => setLockedNoticeNode(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
                aria-label="Close prerequisite notice"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>

            <p className="mt-2 text-xs leading-relaxed text-slate-300">
              Reach <strong>80% mastery</strong> (with at least 4 valid
              attempts) on the required prerequisite concepts first:
            </p>

            <div className="mt-3 space-y-2">
              {missingPrereqNodes.map((prereq) => (
                <div
                  key={prereq.id}
                  className="flex items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950 px-3 py-2 text-xs"
                >
                  <div className="min-w-0">
                    <p className="truncate font-medium text-slate-200">
                      {prereq.title}
                    </p>
                    <p className="font-mono text-[10px] text-slate-500">
                      {Math.round(prereq.p_mastery * 100)}% ·{" "}
                      {prereq.valid_attempts_count}/4 attempts
                    </p>
                  </div>
                  {prereq.status !== "LOCKED" && (
                    <Link
                      href={`/workspace/${prereq.slug}`}
                      className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1 text-[11px] font-semibold text-white transition hover:bg-indigo-500"
                    >
                      Go
                      <ArrowRight className="h-3 w-3" />
                    </Link>
                  )}
                </div>
              ))}
            </div>
          </aside>
        )}
      </main>
    </div>
  );
}
