"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import {
  Background,
  Controls,
  MiniMap,
  type Node,
  ReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Code2,
  Columns3,
  Lock,
  Rows3,
  Sparkles,
  Swords,
  X,
} from "lucide-react";
import { FifaConceptCard } from "@/components/arena/FifaConceptCard";
import { ConceptSkillNode } from "@/components/skill-tree/ConceptSkillNode";
import { DiagnosticTestOutModal } from "@/components/skill-tree/DiagnosticTestOutModal";
import {
  type ConceptSkillNodeData,
  layoutSkillTree,
} from "@/lib/dagreLayout";
import type { BattleCard } from "@/types/battle";
import type { SkillTreeNode, SkillTreeResponse } from "@/types/skillTree";

const nodeTypes = {
  conceptSkill: ConceptSkillNode,
};

interface SkillTreeCanvasProps {
  tree: SkillTreeResponse;
  deck?: BattleCard[];
}

function buildFallbackCard(node: SkillTreeNode): BattleCard {
  const ovr = Math.min(
    99,
    Math.max(40, Math.round(42 + 51 * node.p_mastery + Math.min(6, node.valid_attempts_count))),
  );
  const rarity =
    ovr >= 90 ? "FOIL" : ovr >= 80 ? "GOLD" : ovr >= 65 ? "SILVER" : "BRONZE";
  return {
    concept_id: node.id,
    slug: node.slug,
    title: node.title,
    concept_type: node.concept_type,
    p_mastery: node.p_mastery,
    attack_power: Math.round(14 + 22 * node.p_mastery),
    is_sealed: node.status === "MASTERED",
    ovr,
    rarity,
    stats: {
      ovr,
      rarity,
      logic: ovr,
      memory: ovr,
      syntax: ovr,
      debug: ovr,
      tracing: ovr,
      power: ovr,
    },
  };
}

export function SkillTreeCanvas({ tree, deck = [] }: SkillTreeCanvasProps) {
  const router = useRouter();
  const [testOutNode, setTestOutNode] = useState<SkillTreeNode | null>(null);
  const [direction, setDirection] = useState<"TB" | "LR">("TB");
  const [tierFilter, setTierFilter] = useState<number | "ALL">("ALL");
  const [selectedNode, setSelectedNode] = useState<SkillTreeNode | null>(null);

  const availableTiers = useMemo(
    () =>
      Array.from(new Set(tree.nodes.map((n) => n.difficulty_tier))).sort(
        (a, b) => a - b,
      ),
    [tree.nodes],
  );

  const { nodes, edges } = useMemo(() => {
    const visibleNodes =
      tierFilter === "ALL"
        ? tree.nodes
        : tree.nodes.filter((n) => n.difficulty_tier === tierFilter);
    const visibleIds = new Set(visibleNodes.map((n) => n.id));
    const visibleEdges = tree.edges.filter(
      (e) => visibleIds.has(e.source) && visibleIds.has(e.target),
    );
    return layoutSkillTree(visibleNodes, visibleEdges, direction);
  }, [tree.nodes, tree.edges, direction, tierFilter]);

  const nodeById = useMemo(
    () => new Map(tree.nodes.map((n) => [n.id, n])),
    [tree.nodes],
  );

  const cardBySlug = useMemo(
    () => new Map(deck.map((c) => [c.slug, c])),
    [deck],
  );

  const handleNodeClick = (
    _: React.MouseEvent,
    flowNode: Node<ConceptSkillNodeData>,
  ) => {
    setSelectedNode(flowNode.data.node);
  };

  const prereqNodes = useMemo(() => {
    if (!selectedNode) return [];
    return selectedNode.prerequisite_ids
      .map((pid) => nodeById.get(pid))
      .filter((p): p is SkillTreeNode => p !== undefined);
  }, [selectedNode, nodeById]);

  useEffect(() => {
    if (!selectedNode) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSelectedNode(null);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectedNode]);

  const selectedCard = selectedNode
    ? (cardBySlug.get(selectedNode.slug) ?? buildFallbackCard(selectedNode))
    : null;

  return (
    <div
      className="relative h-[calc(100vh-56px)] w-full overflow-hidden bg-[#F7F6F2] text-[#141518]"
      style={{
        backgroundColor: "#F7F6F2",
        ["--xy-background-color" as string]: "#F7F6F2",
        ["--xy-minimap-background-color" as string]: "#FFFFFF",
        ["--xy-controls-button-background-color" as string]: "#FFFFFF",
        ["--xy-controls-button-border-color" as string]: "#E2DFD7",
      }}
    >
      {/* Floating Architectural HUD */}
      <div className="absolute left-5 top-5 z-20 flex flex-wrap items-center gap-4 rounded-xl border border-[#E2DFD7] border-b-2 border-b-[#D4CFC4] bg-white/95 px-4 py-2.5 text-xs shadow-xs backdrop-blur-sm">
        <span className="font-bold text-[#141518]">
          Constellation Skill Tree
        </span>

        <span className="h-4 w-[1px] bg-[#E2DFD7]" />

        <div className="flex items-center gap-3 font-mono tabular-nums">
          <span className="font-bold text-[#15803D]">
            Mastered {tree.summary.mastered_count}/{tree.summary.total_nodes}
          </span>
          <span className="font-bold text-[#E04F33]">
            Unlocked {tree.summary.unlocked_count}
          </span>
          <span className="font-medium text-[#52555E]">
            Locked {tree.summary.locked_count}
          </span>
        </div>

        <span className="h-4 w-[1px] bg-[#E2DFD7]" />

        <div className="flex items-center gap-1 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] p-0.5">
          <button
            type="button"
            onClick={() => setDirection("TB")}
            className={`inline-flex cursor-pointer items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
              direction === "TB"
                ? "bg-[#141518] font-semibold text-white"
                : "text-[#52555E] hover:text-[#141518]"
            }`}
          >
            <Rows3 className="h-3.5 w-3.5" />
            Vertical
          </button>
          <button
            type="button"
            onClick={() => setDirection("LR")}
            className={`inline-flex cursor-pointer items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
              direction === "LR"
                ? "bg-[#141518] font-semibold text-white"
                : "text-[#52555E] hover:text-[#141518]"
            }`}
          >
            <Columns3 className="h-3.5 w-3.5" />
            Horizontal
          </button>
        </div>

        <span className="h-4 w-[1px] bg-[#E2DFD7]" />

        <div className="flex items-center gap-1 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] p-0.5">
          <button
            type="button"
            onClick={() => setTierFilter("ALL")}
            className={`cursor-pointer rounded-md px-2 py-1 text-xs font-medium transition-colors ${
              tierFilter === "ALL"
                ? "bg-[#141518] font-semibold text-white"
                : "text-[#52555E] hover:text-[#141518]"
            }`}
          >
            All ({tree.nodes.length})
          </button>
          {availableTiers.map((tier) => (
            <button
              key={tier}
              type="button"
              onClick={() => setTierFilter(tier)}
              className={`cursor-pointer rounded-md px-2 py-1 font-mono text-xs font-medium transition-colors ${
                tierFilter === tier
                  ? "bg-[#4F46E5] font-semibold text-white"
                  : "text-[#52555E] hover:text-[#141518]"
              }`}
            >
              T{tier}
            </button>
          ))}
        </div>
      </div>

      {/* React Flow Canvas */}
      <ReactFlow
        style={{
          backgroundColor: "#F7F6F2",
          ["--xy-background-color" as string]: "#F7F6F2",
          ["--xy-minimap-background-color" as string]: "#FFFFFF",
          ["--xy-controls-button-background-color" as string]: "#FFFFFF",
          ["--xy-controls-button-border-color" as string]: "#E2DFD7",
        }}
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodeClick={handleNodeClick}
        fitView
        fitViewOptions={{ padding: 0.22 }}
        proOptions={{ hideAttribution: true }}
      >
        <Background color="#D4CFC4" gap={24} size={1.5} />
        <Controls className="!rounded-lg !border !border-[#E2DFD7] !bg-white !shadow-xs" />
        <MiniMap
          className="!rounded-xl !border !border-[#E2DFD7] !bg-white !shadow-xs"
          nodeColor={(n) => {
            const data = n.data as ConceptSkillNodeData | undefined;
            const status = data?.node?.status;
            return status === "MASTERED"
              ? "#15803D"
              : status === "UNLOCKED"
                ? "#E04F33"
                : "#D4CFC4";
          }}
          maskColor="rgba(247, 246, 242, 0.78)"
        />
      </ReactFlow>

      {/* Spring-Animated Slide-Over Concept Dossier Drawer */}
      <AnimatePresence>
        {selectedNode && selectedCard && (
          <motion.aside
            role="dialog"
            aria-modal="false"
            aria-label={`Concept Dossier: ${selectedNode.title}`}
            initial={{ x: "100%", opacity: 0.4 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: "100%", opacity: 0 }}
            transition={{ type: "spring", stiffness: 360, damping: 34 }}
            className="absolute right-0 top-0 z-30 flex h-full w-full max-w-[400px] flex-col border-l border-[#E2DFD7] bg-white shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[#E2DFD7] px-5 py-4">
              <div>
                <div className="font-mono text-[10px] font-bold uppercase tracking-widest text-[#E04F33]">
                  Concept Dossier · Tier {selectedNode.difficulty_tier}
                </div>
                <h2 className="mt-0.5 text-base font-extrabold text-[#141518]">
                  {selectedNode.title}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setSelectedNode(null)}
                aria-label="Close Concept Dossier"
                className="cursor-pointer rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] p-1.5 text-[#52555E] transition-colors hover:bg-[#F1EFEA] hover:text-[#141518]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex-1 space-y-5 overflow-y-auto p-5">
              {/* Live FIFA Concept Card */}
              <FifaConceptCard card={selectedCard} compact />

              <div>
                <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F626B]">
                  Chapter Brief
                </div>
                <p className="mt-1.5 text-sm leading-relaxed text-[#52555E]">
                  {selectedNode.description}
                </p>
              </div>

              {/* Prerequisites */}
              <div className="rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] p-4">
                <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F626B]">
                  Prerequisites
                </div>
                {prereqNodes.length === 0 ? (
                  <p className="mt-2 text-xs text-[#52555E]">
                    Foundational chapter — no prerequisites required.
                  </p>
                ) : (
                  <div className="mt-2.5 space-y-2">
                    {prereqNodes.map((prereq) => {
                      const done = prereq.status === "MASTERED";
                      return (
                        <button
                          key={prereq.id}
                          type="button"
                          onClick={() => setSelectedNode(prereq)}
                          className="flex w-full cursor-pointer items-center justify-between rounded-lg border border-[#E2DFD7] bg-white px-3 py-2 text-left text-xs transition-colors hover:bg-[#F1EFEA]"
                        >
                          <span className="flex items-center gap-2 font-semibold text-[#141518]">
                            {done ? (
                              <CheckCircle2 className="h-3.5 w-3.5 text-[#15803D]" />
                            ) : (
                              <Lock className="h-3.5 w-3.5 text-[#E04F33]" />
                            )}
                            {prereq.title}
                          </span>
                          <span className="font-mono text-[10px] font-semibold text-[#52555E]">
                            {Math.round(prereq.p_mastery * 100)}%
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>

            {/* Direct Launch Actions */}
            <div className="space-y-2 border-t border-[#E2DFD7] bg-[#F7F6F2] p-4">
              {selectedNode.needs_calibration && (
                <div className="rounded-xl border border-[#FDE68A] bg-[#FEF7EC] px-3.5 py-2.5 text-xs text-[#B45309]">
                  <strong>Needs Calibration</strong> (
                  {selectedNode.days_since_last_practice ?? 0}d idle): effective
                  mastery decayed to{" "}
                  <span className="font-mono font-semibold">
                    {Math.round(
                      (selectedNode.effective_mastery ??
                        selectedNode.p_mastery) * 100,
                    )}
                    %
                  </span>{" "}
                  (raw{" "}
                  {Math.round(
                    (selectedNode.raw_mastery ?? selectedNode.p_mastery) * 100,
                  )}
                  %). Downstream chapters stay gated until effective mastery
                  reaches <span className="font-mono font-semibold">≥75%</span>.
                </div>
              )}
              {selectedNode.status === "LOCKED" ? (
                <div className="rounded-xl border border-[#F8C9BE] bg-[#FDF1EE] px-3.5 py-2.5 text-xs text-[#A8321B]">
                  Master{" "}
                  <strong>
                    {selectedNode.missing_prerequisite_titles.join(", ")}
                  </strong>{" "}
                  to unlock this chapter.
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      router.push(`/workspace/${selectedNode.slug}?stage=learn`)
                    }
                    className="inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-xl border-b-2 border-[#1E40AF] bg-[#1D4ED8] px-3 py-2.5 text-xs font-bold text-white transition-all hover:bg-[#1E40AF]"
                  >
                    <BookOpen className="h-3.5 w-3.5" />
                    Learn
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      router.push(
                        `/workspace/${selectedNode.slug}?stage=practice`,
                      )
                    }
                    className="inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-xl border-b-2 border-[#0E5A2B] bg-[#15803D] px-3 py-2.5 text-xs font-bold text-white transition-all hover:bg-[#116932]"
                  >
                    <Code2 className="h-3.5 w-3.5" />
                    Practice
                  </button>
                </div>
              )}

              {selectedNode.status !== "MASTERED" && (
                <button
                  type="button"
                  onClick={() => setTestOutNode(selectedNode)}
                  className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-[#E04F33] px-4 py-2.5 text-xs font-bold text-white transition-colors hover:bg-[#C94126]"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  Diagnostic Test-Out (180s)
                </button>
              )}

              <Link
                href="/arena"
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-[#272E42] bg-[#141822] px-4 py-2.5 text-xs font-bold text-white transition-colors hover:bg-[#1B2130]"
              >
                <Swords className="h-3.5 w-3.5 text-[#F59E0B]" />
                Challenge in Boss Arena
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </motion.aside>
        )}
      </AnimatePresence>

      {testOutNode && (
        <DiagnosticTestOutModal
          slug={testOutNode.slug}
          chapterTitle={testOutNode.title}
          onClose={() => setTestOutNode(null)}
          onPassed={() => {
            setTestOutNode(null);
            window.location.reload();
          }}
        />
      )}
    </div>
  );
}
