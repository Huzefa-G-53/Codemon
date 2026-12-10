"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Label } from "@/components/ui/Label";
import { Meter } from "@/components/ui/Meter";
import { Panel } from "@/components/ui/Panel";
import { DiagnosticTestOutModal } from "@/components/skill-tree/DiagnosticTestOutModal";
import { useMotionPreferences } from "@/components/motion/MotionProvider";
import { fetchSkillTree } from "@/lib/api";
import { MOTION_DURATIONS_MS, MOTION_EASINGS } from "@/components/motion/tokens";
import type { SkillTreeNode, SkillTreeResponse } from "@/types/skillTree";

type FilterState = "all" | "available" | "in_progress" | "mastered" | "locked";

function getNodeState(node: SkillTreeNode): Exclude<FilterState, "all"> {
  if (node.status === "MASTERED") return "mastered";
  if (node.status === "LOCKED") return "locked";
  if (node.p_mastery > 0.05 || node.valid_attempts_count > 0) return "in_progress";
  return "available";
}

interface PositionedNode {
  node: SkillTreeNode;
  x: number;
  y: number;
  state: Exclude<FilterState, "all">;
}

function layoutNodes(nodes: SkillTreeNode[]): {
  positioned: PositionedNode[];
  width: number;
  height: number;
} {
  const byTier = new Map<number, SkillTreeNode[]>();
  for (const n of nodes) {
    const tier = Math.max(1, n.difficulty_tier || 1);
    const list = byTier.get(tier) ?? [];
    list.push(n);
    byTier.set(tier, list);
  }

  const tiers = Array.from(byTier.keys()).sort((a, b) => a - b);
  const colSpacing = 240;
  const rowSpacing = 112;
  const padX = 130;
  const padY = 96;

  let maxRows = 1;
  for (const t of tiers) {
    maxRows = Math.max(maxRows, (byTier.get(t) ?? []).length);
  }

  const totalHeight = Math.max(560, padY * 2 + (maxRows - 1) * rowSpacing);
  const totalWidth = Math.max(1080, padX * 2 + Math.max(0, tiers.length - 1) * colSpacing);

  const positioned: PositionedNode[] = [];
  tiers.forEach((tier, colIdx) => {
    const group = byTier.get(tier) ?? [];
    const x = padX + colIdx * colSpacing;
    const span = (group.length - 1) * rowSpacing;
    const startY = (totalHeight - span) / 2;
    group.forEach((node, rowIdx) => {
      positioned.push({
        node,
        x,
        y: startY + rowIdx * rowSpacing,
        state: getNodeState(node),
      });
    });
  });

  return { positioned, width: totalWidth, height: totalHeight };
}

export function FlatSkillTreeView({
  initialTree,
  focusedSlug,
}: {
  initialTree: SkillTreeResponse;
  focusedSlug?: string | null;
}) {
  const { prefersReducedMotion } = useMotionPreferences();
  const [refreshedTree, setRefreshedTree] = useState<SkillTreeResponse | null>(null);
  const tree = refreshedTree ?? initialTree;

  const [filter, setFilter] = useState<FilterState>("all");
  const [viewMode, setViewMode] = useState<"graph" | "list">("graph");
  const [hoveredSlug, setHoveredSlug] = useState<string | null>(null);
  const [selectedSlug, setSelectedSlug] = useState<string | null>(
    focusedSlug ?? null,
  );
  const [testOutSlug, setTestOutSlug] = useState<string | null>(null);
  const [edgesDrawn, setEdgesDrawn] = useState(prefersReducedMotion);

  // Pan, zoom & inertial glide state
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);

  const canvasWrapRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{
    startX: number;
    startY: number;
    origX: number;
    origY: number;
    lastX: number;
    lastY: number;
    lastTs: number;
    vx: number;
    vy: number;
  } | null>(null);
  const inertiaRafRef = useRef<number>(0);

  useEffect(() => {
    if (prefersReducedMotion) return;
    const raf = window.requestAnimationFrame(() => setEdgesDrawn(true));
    return () => window.cancelAnimationFrame(raf);
  }, [prefersReducedMotion]);

  useEffect(() => {
    return () => {
      if (inertiaRafRef.current) window.cancelAnimationFrame(inertiaRafRef.current);
    };
  }, []);

  const { positioned, width, height } = useMemo(
    () => layoutNodes(tree.nodes),
    [tree.nodes],
  );

  const posMap = useMemo(() => {
    const map = new Map<string, PositionedNode>();
    for (const p of positioned) map.set(p.node.slug, p);
    return map;
  }, [positioned]);

  const idMap = useMemo(() => {
    const map = new Map<string, PositionedNode>();
    for (const p of positioned) {
      map.set(p.node.id, p);
      map.set(p.node.slug, p);
    }
    return map;
  }, [positioned]);

  const activeSlug = focusedSlug ?? selectedSlug;
  const selectedNode = activeSlug ? posMap.get(activeSlug)?.node ?? null : null;

  // Current recommended unlocked node (for frontier glow-trace)
  const currentFrontierNode = useMemo(
    () =>
      tree.nodes.find((n) => n.status === "UNLOCKED") ??
      tree.nodes[0] ??
      null,
    [tree.nodes],
  );

  // Adjacency lookup for hover neighbor highlighting (dim unrelated to 25%)
  const neighborIds = useMemo(() => {
    const targetSlug = hoveredSlug;
    if (!targetSlug) return null;
    const target = posMap.get(targetSlug)?.node;
    if (!target) return null;
    const set = new Set<string>([target.id]);
    for (const edge of tree.edges) {
      if (edge.source === target.id) set.add(edge.target);
      if (edge.target === target.id) set.add(edge.source);
    }
    return set;
  }, [hoveredSlug, posMap, tree.edges]);

  // Keyboard navigation across nodes
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setSelectedSlug(null);
        return;
      }
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      if (
        document.activeElement instanceof HTMLInputElement ||
        document.activeElement instanceof HTMLTextAreaElement
      ) {
        return;
      }
      if (tree.nodes.length === 0) return;
      const curIdx = tree.nodes.findIndex((n) => n.slug === selectedSlug);
      const nextIdx =
        e.key === "ArrowRight"
          ? (curIdx + 1) % tree.nodes.length
          : (curIdx - 1 + tree.nodes.length) % tree.nodes.length;
      setSelectedSlug(tree.nodes[nextIdx].slug);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectedSlug, tree.nodes]);

  const visibleNodes = useMemo(() => {
    if (filter === "all") return positioned;
    return positioned.filter((p) => p.state === filter);
  }, [filter, positioned]);

  const masteredCount = tree.summary.mastered_count;

  const refreshTree = async () => {
    try {
      const next = await fetchSkillTree(tree.user_id);
      setRefreshedTree(next);
    } catch {}
  };

  const stopInertia = useCallback(() => {
    if (inertiaRafRef.current) {
      window.cancelAnimationFrame(inertiaRafRef.current);
      inertiaRafRef.current = 0;
    }
  }, []);

  const startInertia = useCallback(
    (vx0: number, vy0: number) => {
      if (prefersReducedMotion) return;
      stopInertia();
      let vx = vx0;
      let vy = vy0;
      const step = () => {
        vx *= 0.92;
        vy *= 0.92;
        if (Math.hypot(vx, vy) < 0.25) {
          inertiaRafRef.current = 0;
          return;
        }
        setPan((prev) => ({ x: prev.x + vx, y: prev.y + vy }));
        inertiaRafRef.current = window.requestAnimationFrame(step);
      };
      inertiaRafRef.current = window.requestAnimationFrame(step);
    },
    [prefersReducedMotion, stopInertia],
  );

  // Minimap click recenter
  const handleMinimapClick = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const rx = (e.clientX - rect.left) / rect.width;
    const ry = (e.clientY - rect.top) / rect.height;
    const targetSvgX = rx * width;
    const targetSvgY = ry * height;
    setPan({
      x: width / 2 - targetSvgX * zoom,
      y: height / 2 - targetSvgY * zoom,
    });
  };

  return (
    <div className="flex flex-col">
      {/* Top precision control bar */}
      <div className="border-b border-[var(--border)] bg-[var(--bg-canvas)] py-5">
        <div className="editorial-shell flex flex-wrap items-end justify-between gap-4">
          <div>
            <Label>Curriculum Graph</Label>
            <h1 className="mt-2 text-2xl font-medium tracking-[-0.035em] sm:text-3xl">
              Skill Tree{" "}
              <span className="ml-2 text-sm font-normal tabular-nums text-[var(--fg-secondary)]">
                {masteredCount}/{tree.nodes.length} mastered
              </span>
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-6">
            <div className="flex flex-wrap items-center gap-4 text-sm font-medium">
              {(
                [
                  { id: "all", label: "All" },
                  { id: "available", label: "Available" },
                  { id: "in_progress", label: "Active" },
                  { id: "mastered", label: "Mastered" },
                  { id: "locked", label: "Locked" },
                ] as const
              ).map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setFilter(f.id)}
                  className={`cursor-pointer py-1 transition-colors ${
                    filter === f.id
                      ? "border-b border-[var(--accent)] font-medium text-[var(--fg-primary)]"
                      : "text-[var(--fg-muted)] hover:text-[var(--fg-primary)]"
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>

            <div className="flex items-center border border-[var(--border)] text-sm font-medium">
              <button
                type="button"
                onClick={() => setViewMode("graph")}
                className={`cursor-pointer px-3.5 py-1.5 transition-colors ${
                  viewMode === "graph"
                    ? "bg-[var(--fg-primary)] text-[var(--bg-canvas)]"
                    : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                }`}
              >
                Graph
              </button>
              <button
                type="button"
                onClick={() => setViewMode("list")}
                className={`cursor-pointer px-3.5 py-1.5 transition-colors ${
                  viewMode === "list"
                    ? "bg-[var(--fg-primary)] text-[var(--bg-canvas)]"
                    : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                }`}
              >
                List
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Main area: Full-bleed Graph + Side Clip-Path Panel OR Accessible List */}
      {viewMode === "list" ? (
        <div className="editorial-shell py-10">
          <div className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
            {visibleNodes.map((p, idx) => {
              const pct = Math.round(p.node.p_mastery * 100);
              return (
                <div
                  key={p.node.slug}
                  className="editorial-row grid grid-cols-12 items-center gap-3 py-5 text-sm"
                >
                  <span className="col-span-1 text-sm font-medium tabular-nums text-[var(--fg-secondary)]">
                    {String(idx + 1).padStart(2, "0")}
                  </span>
                  <div className="col-span-6 sm:col-span-5">
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedSlug(p.node.slug);
                        setViewMode("graph");
                      }}
                      className="cursor-pointer text-left text-base font-medium text-[var(--fg-primary)] hover:text-[var(--accent)]"
                    >
                      {p.node.title}
                    </button>
                  </div>
                  <div className="col-span-2 text-sm font-medium tabular-nums text-[var(--fg-secondary)]">
                    {pct}%
                  </div>
                  <div className="col-span-3 text-right text-sm font-medium text-[var(--fg-secondary)] sm:col-span-4">
                    {p.node.status !== "LOCKED" ? (
                      <Link
                        href={`/workspace/${p.node.slug}`}
                        className="editorial-link text-[var(--fg-primary)]"
                      >
                        Open →
                      </Link>
                    ) : (
                      <span>Locked</span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="relative flex min-h-[calc(100vh-146px)] flex-1 flex-col lg:flex-row">
          {/* Full-Bleed Hairline SVG Canvas */}
          <div
            ref={canvasWrapRef}
            data-cursor="Drag"
            className="relative flex-1 overflow-hidden bg-[var(--bg-canvas)] select-none touch-none"
            style={{ minHeight: "66vh", cursor: dragging ? "grabbing" : "grab" }}
            onPointerDown={(e) => {
              if ((e.target as HTMLElement).closest("g[data-node], button")) return;
              stopInertia();
              setDragging(true);
              dragRef.current = {
                startX: e.clientX,
                startY: e.clientY,
                origX: pan.x,
                origY: pan.y,
                lastX: e.clientX,
                lastY: e.clientY,
                lastTs: performance.now(),
                vx: 0,
                vy: 0,
              };
            }}
            onPointerMove={(e) => {
              if (!dragRef.current) return;
              const now = performance.now();
              const dt = Math.max(8, now - dragRef.current.lastTs);
              const dx = e.clientX - dragRef.current.lastX;
              const dy = e.clientY - dragRef.current.lastY;
              dragRef.current.vx = (dx / dt) * 16;
              dragRef.current.vy = (dy / dt) * 16;
              dragRef.current.lastX = e.clientX;
              dragRef.current.lastY = e.clientY;
              dragRef.current.lastTs = now;

              setPan({
                x: dragRef.current.origX + (e.clientX - dragRef.current.startX),
                y: dragRef.current.origY + (e.clientY - dragRef.current.startY),
              });
            }}
            onPointerUp={() => {
              if (dragRef.current) {
                const { vx, vy } = dragRef.current;
                dragRef.current = null;
                setDragging(false);
                if (Math.hypot(vx, vy) > 1.2) {
                  startInertia(vx, vy);
                }
              }
            }}
            onPointerLeave={() => {
              if (dragRef.current) {
                dragRef.current = null;
                setDragging(false);
              }
            }}
            onWheel={(e) => {
              e.preventDefault();
              stopInertia();
              setZoom((z) =>
                Math.min(2.1, Math.max(0.45, +(z - e.deltaY * 0.0009).toFixed(2))),
              );
            }}
          >
            {/* Precision state legend */}
            <div className="pointer-events-none absolute top-4 left-5 z-10 flex items-center gap-5 border border-[var(--border)] bg-[var(--bg-canvas)]/92 px-3.5 py-2 text-[13px] font-medium text-[var(--fg-secondary)]">
              <span className="inline-flex items-center gap-1.5">
                <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
                  <circle cx="5" cy="5" r="3.8" fill="none" stroke="currentColor" strokeWidth="1" />
                </svg>
                Locked
              </span>
              <span className="inline-flex items-center gap-1.5">
                <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
                  <circle cx="5" cy="5" r="3.8" fill="none" stroke="currentColor" strokeWidth="1" opacity="0.3" />
                  <circle
                    cx="5"
                    cy="5"
                    r="3.8"
                    fill="none"
                    stroke="var(--fg-primary)"
                    strokeWidth="1.5"
                    strokeDasharray="12 12"
                  />
                </svg>
                In Progress
              </span>
              <span className="inline-flex items-center gap-1.5">
                <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
                  <circle cx="5" cy="5" r="3.8" fill="var(--accent)" />
                </svg>
                Mastered
              </span>
            </div>

            {/* Mono text zoom controls + Minimap bottom-right */}
            <div
              data-cursor=""
              className="absolute right-5 bottom-5 z-10 flex flex-col items-end gap-2.5"
            >
              {/* Minimap */}
              <div className="hidden border border-[var(--border)] bg-[var(--bg-canvas)]/92 p-2 sm:block">
                <svg
                  width="144"
                  height="80"
                  viewBox={`0 0 ${width} ${height}`}
                  onClick={handleMinimapClick}
                  className="cursor-crosshair"
                  aria-label="Skill tree minimap — click to recenter"
                >
                  {tree.edges.map((edge) => {
                    const src = idMap.get(edge.source);
                    const tgt = idMap.get(edge.target);
                    if (!src || !tgt) return null;
                    return (
                      <line
                        key={`mm-${edge.id}`}
                        x1={src.x}
                        y1={src.y}
                        x2={tgt.x}
                        y2={tgt.y}
                        stroke="var(--border-strong)"
                        strokeWidth="6"
                      />
                    );
                  })}
                  {positioned.map((p) => (
                    <circle
                      key={`mm-${p.node.slug}`}
                      cx={p.x}
                      cy={p.y}
                      r="14"
                      fill={
                        p.state === "mastered"
                          ? "var(--accent)"
                          : p.node.slug === currentFrontierNode?.slug
                            ? "var(--fg-primary)"
                            : "var(--fg-muted)"
                      }
                    />
                  ))}
                  {/* Viewport frame */}
                  <rect
                    x={Math.max(0, -pan.x / zoom)}
                    y={Math.max(0, -pan.y / zoom)}
                    width={width / zoom}
                    height={height / zoom}
                    fill="none"
                    stroke="var(--accent)"
                    strokeWidth="12"
                  />
                </svg>
              </div>

              {/* Clean text zoom buttons */}
              <div className="flex items-center border border-[var(--border)] bg-[var(--bg-canvas)]/92 text-xs font-medium">
                <button
                  type="button"
                  aria-label="Zoom out"
                  onClick={() => setZoom((z) => Math.max(0.45, +(z - 0.15).toFixed(2)))}
                  className="min-h-[36px] min-w-[36px] cursor-pointer px-2.5 text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                >
                  −
                </button>
                <span className="border-x border-[var(--border)] px-3 tabular-nums text-[var(--fg-secondary)]">
                  {Math.round(zoom * 100)}%
                </span>
                <button
                  type="button"
                  aria-label="Zoom in"
                  onClick={() => setZoom((z) => Math.min(2.1, +(z + 0.15).toFixed(2)))}
                  className="min-h-[36px] min-w-[36px] cursor-pointer px-2.5 text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                >
                  +
                </button>
                <button
                  type="button"
                  onClick={() => {
                    stopInertia();
                    setZoom(1);
                    setPan({ x: 0, y: 0 });
                  }}
                  className="min-h-[36px] cursor-pointer border-l border-[var(--border)] px-3 text-xs text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                >
                  Reset
                </button>
              </div>
            </div>

            <svg
              viewBox={`0 0 ${width} ${height}`}
              className="h-full w-full"
              aria-label="Interactive prerequisite skill tree graph"
            >
              <g
                style={{
                  transform: `translate3d(${pan.x}px, ${pan.y}px, 0) scale(${zoom})`,
                  transformOrigin: "0 0",
                }}
              >
                {/* Prerequisite hairline edges */}
                {tree.edges.map((edge, idx) => {
                  const src = idMap.get(edge.source);
                  const tgt = idMap.get(edge.target);
                  if (!src || !tgt) return null;

                  const hoveredConnected =
                    hoveredSlug !== null &&
                    (src.node.slug === hoveredSlug || tgt.node.slug === hoveredSlug);
                  const selectedConnected =
                    selectedNode?.id === edge.source ||
                    selectedNode?.id === edge.target;
                  const frontierTrace =
                    currentFrontierNode !== null &&
                    (edge.target === currentFrontierNode.id ||
                      edge.source === currentFrontierNode.id);

                  const dimmedByHover = hoveredSlug !== null && !hoveredConnected;
                  const midX = (src.x + tgt.x) / 2;
                  const pathD = `M ${src.x} ${src.y} C ${midX} ${src.y}, ${midX} ${tgt.y}, ${tgt.x} ${tgt.y}`;

                  return (
                    <g
                      key={edge.id}
                      style={{
                        opacity: dimmedByHover ? 0.25 : 1,
                        transition: `opacity ${MOTION_DURATIONS_MS.fast}ms ${MOTION_EASINGS.expoOutCss}`,
                      }}
                    >
                      <path
                        d={pathD}
                        fill="none"
                        stroke={
                          hoveredConnected || selectedConnected
                            ? "var(--accent)"
                            : edge.is_satisfied
                              ? "var(--border-strong)"
                              : "var(--border)"
                        }
                        strokeWidth={
                          hoveredConnected || selectedConnected ? 1.5 : 1
                        }
                        strokeDasharray="600"
                        strokeDashoffset={edgesDrawn ? 0 : 600}
                        style={{
                          transition: prefersReducedMotion
                            ? "none"
                            : `stroke-dashoffset ${MOTION_DURATIONS_MS.dramatic}ms ${MOTION_EASINGS.expoOutCss} ${idx * 25}ms, stroke 200ms ease`,
                        }}
                      />

                      {/* Subtle glow-trace along path from/to current node */}
                      {!prefersReducedMotion && frontierTrace && (
                        <path
                          d={pathD}
                          fill="none"
                          stroke="var(--accent)"
                          strokeWidth="1.5"
                          strokeDasharray="6 24"
                          opacity="0.65"
                        >
                          <animate
                            attributeName="stroke-dashoffset"
                            from="30"
                            to="0"
                            dur="2.4s"
                            repeatCount="indefinite"
                          />
                        </path>
                      )}
                    </g>
                  );
                })}

                {/* Precise minimalist marks: hollow = locked, partial ring = BKT, solid = mastered */}
                {positioned.map((p) => {
                  const dimmedByFilter = filter !== "all" && p.state !== filter;
                  const dimmedByHover =
                    neighborIds !== null && !neighborIds.has(p.node.id);
                  const isSelected = selectedNode?.slug === p.node.slug;
                  const isHovered = hoveredSlug === p.node.slug;
                  const isCurrentFrontier =
                    currentFrontierNode?.slug === p.node.slug;

                  const r = isSelected || isHovered ? 13 : 10;
                  const circ = 2 * Math.PI * r;
                  const bktFrac = Math.max(0.06, Math.min(1, p.node.p_mastery));
                  const dashLen = circ * bktFrac;

                  const nodeOpacity = dimmedByFilter
                    ? 0.25
                    : dimmedByHover
                      ? 0.45
                      : p.state === "locked"
                        ? 0.78
                        : 1;

                  return (
                    <g
                      key={p.node.slug}
                      data-node={p.node.slug}
                      data-cursor="Inspect"
                      role="button"
                      tabIndex={0}
                      aria-label={`${p.node.title}, ${Math.round(p.node.p_mastery * 100)}% mastery, ${p.node.status}`}
                      transform={`translate(${p.x} ${p.y})`}
                      onClick={() => setSelectedSlug(p.node.slug)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setSelectedSlug(p.node.slug);
                        }
                      }}
                      onMouseEnter={() => setHoveredSlug(p.node.slug)}
                      onMouseLeave={() => setHoveredSlug(null)}
                      style={{
                        cursor: "pointer",
                        opacity: nodeOpacity,
                        transition: `opacity ${MOTION_DURATIONS_MS.fast}ms ${MOTION_EASINGS.expoOutCss}`,
                      }}
                    >
                      {/* Invisible hit target >= 44px */}
                      <circle r="22" fill="transparent" />

                      {/* Outer selection / active frontier crosshair ring */}
                      {(isSelected || isCurrentFrontier) && (
                        <circle
                          r={r + 6}
                          fill="none"
                          stroke={isSelected ? "var(--accent)" : "var(--border-strong)"}
                          strokeWidth="1"
                          strokeDasharray={isSelected ? undefined : "2 3"}
                        />
                      )}

                      {/* Base hollow mark */}
                      <circle
                        r={r}
                        fill="var(--bg-canvas)"
                        stroke={
                          p.state === "locked"
                            ? "var(--fg-muted)"
                            : "var(--border-strong)"
                        }
                        strokeWidth="1"
                      />

                      {/* Partial ring proportional to BKT for in-progress / available */}
                      {(p.state === "in_progress" || p.state === "available") && (
                        <circle
                          r={r}
                          fill="none"
                          stroke={isHovered || isSelected ? "var(--accent)" : "var(--fg-primary)"}
                          strokeWidth="2"
                          strokeDasharray={`${dashLen} ${circ}`}
                          transform="rotate(-90)"
                        />
                      )}

                      {/* Solid accent mark for mastered */}
                      {p.state === "mastered" && (
                        <circle r={r} fill="var(--accent)" />
                      )}

                      {/* Crisp label */}
                      <text
                        y={r + 19}
                        textAnchor="middle"
                        fill={
                          isSelected || isHovered
                            ? "var(--fg-primary)"
                            : "var(--fg-secondary)"
                        }
                        fontSize="13.5"
                        fontFamily="var(--font-sans)"
                        fontWeight={isSelected || isHovered ? 600 : 500}
                      >
                        {p.node.title.length > 26
                          ? `${p.node.title.slice(0, 24)}…`
                          : p.node.title}
                      </text>
                      <text
                        y={r + 36}
                        textAnchor="middle"
                        fill="var(--fg-secondary)"
                        fontSize="13.5"
                        fontFamily="var(--font-sans)"
                      >
                        {Math.round(p.node.p_mastery * 100)}%
                      </text>
                    </g>
                  );
                })}
              </g>
            </svg>
          </div>

          {/* Clip-path slide-in Detail Panel */}
          <Panel
            open={Boolean(selectedNode)}
            onClose={() => setSelectedSlug(null)}
            eyebrow={
              selectedNode
                ? `Tier 0${selectedNode.difficulty_tier} · ${selectedNode.status}`
                : undefined
            }
            title={selectedNode?.title ?? ""}
          >
            {selectedNode && (
              <div className="space-y-6">
                {selectedNode.description && (
                  <p className="text-[15px] leading-relaxed text-[var(--fg-secondary)]">
                    {selectedNode.description}
                  </p>
                )}

                <div className="space-y-4 border-t border-[var(--border)] pt-5">
                  <Meter
                    label="BKT Probability"
                    valueText={`${Math.round(selectedNode.p_mastery * 100)}% / 80%`}
                    percent={Math.round(selectedNode.p_mastery * 100)}
                    thresholdPercent={80}
                    tone={selectedNode.p_mastery >= 0.8 ? "success" : "accent"}
                  />

                  <div className="flex items-baseline justify-between text-xs font-medium">
                    <span className="text-[var(--fg-secondary)]">
                      Distinct Problems
                    </span>
                    <span className="tabular-nums text-[var(--fg-primary)]">
                      {Math.min(selectedNode.valid_attempts_count, 4)} / 4
                    </span>
                  </div>
                </div>

                {selectedNode.missing_prerequisite_titles?.length > 0 && (
                  <div className="border-t border-[var(--border)] pt-4">
                    <p className="text-xs font-medium text-[var(--fg-secondary)]">
                      Prerequisites Required
                    </p>
                    <ul className="mt-2 space-y-1 text-sm text-[var(--fg-secondary)]">
                      {selectedNode.missing_prerequisite_titles.map((t) => (
                        <li key={t}>— {t}</li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="space-y-3 border-t border-[var(--border)] pt-5">
                  {selectedNode.status !== "LOCKED" ? (
                    <Link href={`/workspace/${selectedNode.slug}`} className="block">
                      <Button
                        variant="primary"
                        size="lg"
                        className="w-full"
                        iconRight={<ArrowRight className="arrow-nudge h-4 w-4" strokeWidth={1.5} />}
                      >
                        Open Chapter
                      </Button>
                    </Link>
                  ) : (
                    <p className="border border-[var(--border)] px-4 py-3 text-sm text-[var(--fg-secondary)]">
                      Clear prerequisite chapters to unlock this node.
                    </p>
                  )}

                  {selectedNode.status === "UNLOCKED" && (
                    <Button
                      type="button"
                      variant="secondary"
                      size="md"
                      className="w-full"
                      onClick={() => setTestOutSlug(selectedNode.slug)}
                    >
                      Run Diagnostic Test-Out
                    </Button>
                  )}
                </div>
              </div>
            )}
          </Panel>
        </div>
      )}

      {/* Diagnostic Test-Out Modal */}
      {testOutSlug && (
        <DiagnosticTestOutModal
          slug={testOutSlug}
          chapterTitle={
            tree.nodes.find((n) => n.slug === testOutSlug)?.title ?? testOutSlug
          }
          onClose={() => setTestOutSlug(null)}
          onPassed={() => {
            setTestOutSlug(null);
            void refreshTree();
          }}
        />
      )}
    </div>
  );
}
