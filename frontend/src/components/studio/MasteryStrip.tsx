"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useMotionPreferences } from "@/components/motion/MotionProvider";
import { Tooltip } from "@/components/ui/Tooltip";
import { MOTION_DURATIONS_MS, MOTION_EASINGS, MOTION_STAGGERS } from "@/components/motion/tokens";
import type { SkillTreeNode } from "@/types/skillTree";

interface MasteryStripProps {
  nodes: SkillTreeNode[];
  totalSlots?: number;
}

export function MasteryStrip({ nodes, totalSlots = 22 }: MasteryStripProps) {
  const { prefersReducedMotion } = useMotionPreferences();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [entered, setEntered] = useState(false);
  const [hovered, setHovered] = useState<{
    title: string;
    detail: string;
    x: number;
    y: number;
  } | null>(null);

  const visibleEntered = prefersReducedMotion || entered;

  useEffect(() => {
    if (prefersReducedMotion) return;
    const el = containerRef.current;
    if (!el) return;
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setEntered(true);
          io.disconnect();
        }
      },
      { threshold: 0.15 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [prefersReducedMotion]);

  const count = Math.max(totalSlots, nodes.length);
  const items = Array.from({ length: count }).map((_, idx) => nodes[idx] ?? null);

  return (
    <div ref={containerRef} className="mt-12">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-[13px] font-medium text-[var(--fg-secondary)] sm:text-sm">
        <span>
          Chapter Mastery Strip (01 → {String(count).padStart(2, "0")})
        </span>
        <span className="text-[var(--fg-secondary)]">80% Gate Threshold · Hover cell for BKT</span>
      </div>

      <div className="relative border border-[var(--border)] bg-[var(--bg-canvas)] px-4 pt-6 pb-4 sm:px-6">
        {/* 80% gate threshold hairline */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-4 border-t border-dashed border-[var(--border-strong)] sm:inset-x-6"
          style={{ top: "calc(24px + (1 - 0.80) * 112px)" }}
        >
          <span className="absolute right-0 -top-6 text-[13px] font-medium tabular-nums text-[var(--fg-secondary)]">
            80%
          </span>
        </div>

        <div
          className="grid items-end gap-1.5 sm:gap-2"
          style={{
            gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))`,
            height: "112px",
          }}
        >
          {items.map((node, idx) => {
            const pct = node ? Math.round(node.p_mastery * 100) : 0;
            const barHeight = node ? Math.max(8, pct) : 4;
            const isMastered = node?.status === "MASTERED";
            const isLocked = !node || node.status === "LOCKED";
            const fillColor = isMastered
              ? "var(--accent)"
              : isLocked
                ? "var(--border)"
                : "var(--fg-primary)";

            const handleInspect = (el: HTMLElement) => {
              if (!node) return;
              const rect = el.getBoundingClientRect();
              setHovered({
                title: `${String(idx + 1).padStart(2, "0")} · ${node.title}`,
                detail: `BKT ${pct}% · ${node.valid_attempts_count}/4 solved · ${node.status}`,
                x: rect.left + rect.width / 2,
                y: rect.top,
              });
            };

            const cellInner = (
              <div className="group flex h-full w-full flex-col justify-end">
                <div
                  className="mx-auto w-[48%] origin-bottom"
                  style={{
                    height: `${barHeight}%`,
                    backgroundColor: fillColor,
                    opacity: isLocked ? 0.65 : 1,
                    transform: visibleEntered ? "scaleY(1)" : "scaleY(0)",
                    transition: prefersReducedMotion
                      ? "none"
                      : `transform ${MOTION_DURATIONS_MS.slow}ms ${MOTION_EASINGS.expoOutCss} ${idx * MOTION_STAGGERS.bar * 1000}ms, background-color 160ms ease`,
                  }}
                />
              </div>
            );

            if (!node) {
              return (
                <div
                  key={`empty-${idx}`}
                  className="h-full"
                  aria-hidden="true"
                >
                  {cellInner}
                </div>
              );
            }

            return (
              <Link
                key={node.slug}
                href={`/workspace/${node.slug}`}
                aria-label={`${node.title}: ${pct}% BKT mastery`}
                data-cursor="Open"
                onMouseEnter={(e) => handleInspect(e.currentTarget)}
                onFocus={(e) => handleInspect(e.currentTarget)}
                onMouseLeave={() => setHovered(null)}
                onBlur={() => setHovered(null)}
                className="block h-full cursor-pointer focus-visible:outline-1 focus-visible:outline-[var(--accent)]"
              >
                {cellInner}
              </Link>
            );
          })}
        </div>

        {/* Baseline index ticks */}
        <div
          className="mt-2.5 grid gap-1.5 text-[13px] tabular-nums text-[var(--fg-secondary)] sm:gap-2"
          style={{ gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))` }}
        >
          {items.map((_, idx) => (
            <span key={idx} className="hidden text-center md:block">
              {idx === 0 || idx === count - 1 || (idx + 1) % 5 === 0
                ? String(idx + 1).padStart(2, "0")
                : ""}
            </span>
          ))}
        </div>
      </div>

      <Tooltip
        visible={Boolean(hovered)}
        title={hovered?.title ?? ""}
        detail={hovered?.detail}
        x={hovered?.x ?? 0}
        y={hovered?.y ?? 0}
      />
    </div>
  );
}
