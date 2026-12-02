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
  Columns3,
  Lock,
  Rows3,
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
    <div className="relative h-screen w-full overflow-hidden bg-[#F8F7F4] text-[#141518]">
      {/* Floating Top-Left Atelier Control Bar */}
      <div className="atelier-card absolute left-5 top-5 z-20 flex flex-wrap items-center gap-4 px-4 py-2.5">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#52555E] transition-colors hover:text-[#141518]"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Studio
        </Link>

        <span className="h-4 w-[1px] bg-[#E4E1D8]" />

        <div className="tabular-metrics flex items-center gap-3 text-xs font-semibold">
          <span className="text-[#15803D]">
            Mastered {tree.summary.mastered_count} / {tree.summary.total_nodes}
          </span>
          <span className="text-[#E04F33]">
            Unlocked {tree.summary.unlocked_count}
          </span>
          <span className="text-[#8A8D96]">
            Locked {tree.summary.locked_count}
          </span>
        </div>

        <span className="h-4 w-[1px] bg-[#E4E1D8]" />

        <div className="flex items-center rounded-lg border border-[#E4E1D8] bg-[#F1EFEA] p-0.5">
          <button
            type="button"
            onClick={() => setDirection("TB")}
            className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-all ${
              direction === "TB"
                ? "bg-[#FFFFFF] font-semibold text-[#141518] shadow-2xs"
                : "text-[#52555E] hover:text-[#141518]"
            }`}
          >
            <Rows3 className="h-3.5 w-3.5" />
            Vertical
          </button>
          <button
            type="button"
            onClick={() => setDirection("LR")}
            className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-all ${
              direction === "LR"
                ? "bg-[#FFFFFF] font-semibold text-[#141518] shadow-2xs"
                : "text-[#52555E] hover:text-[#141518]"
            }`}
          >
            <Columns3 className="h-3.5 w-3.5" />
            Horizontal
          </button>
        </div>
      </div>

      {/* React Flow Canvas */}
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodeClick={handleNodeClick}
        fitView
        fitViewOptions={{ padding: 0.22 }}
        proOptions={{ hideAttribution: true }}
      >
        <Background color="#D5D0C3" gap={24} size={1.5} />
        <Controls className="!border-[1.5px] !border-[#E4E1D8] !bg-[#FFFFFF] !text-[#141518]" />
        <MiniMap
          className="!border-[1.5px] !border-[#E4E1D8] !bg-[#FFFFFF]"
          nodeColor={(n) => {
            const data = n.data as ConceptSkillNodeData | undefined;
            if (data?.node.status === "MASTERED") return "#15803D";
            if (data?.node.status === "UNLOCKED") return "#E04F33";
            return "#D5D0C3";
          }}
          maskColor="rgba(248, 247, 244, 0.72)"
        />
      </ReactFlow>

      {/* Locked Prerequisite Drawer */}
      {lockedNoticeNode && (
        <div className="atelier-card absolute bottom-5 left-1/2 z-30 flex w-[92%] max-w-xl -translate-x-1/2 items-center justify-between gap-4 border-[#E04F33] px-5 py-3.5">
          <div className="flex items-start gap-3">
            <Lock className="mt-0.5 h-4 w-4 shrink-0 text-[#E04F33]" />
            <div className="text-xs">
              <div className="font-bold text-[#141518]">
                {lockedNoticeNode.title} is locked
              </div>
              <p className="mt-0.5 text-[#52555E]">
                Missing prerequisites:{" "}
                <span className="font-semibold text-[#141518]">
                  {lockedNoticeNode.missing_prerequisite_titles.join(", ")}
                </span>
              </p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {missingPrereqNodes[0] && (
              <button
                type="button"
                onClick={() =>
                  router.push(`/workspace/${missingPrereqNodes[0].slug}`)
                }
                className="atelier-btn-primary inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs"
              >
                Jump to Prerequisite
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            )}
            <button
              type="button"
              onClick={() => setLockedNoticeNode(null)}
              className="rounded-lg p-1 text-[#8A8D96] transition-colors hover:bg-[#F1EFEA] hover:text-[#141518]"
              aria-label="Close locked notice"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
