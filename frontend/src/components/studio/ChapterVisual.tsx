"use client";

import { useEffect, useState } from "react";
import { useMotionPreferences } from "@/components/motion/MotionProvider";
import type { ConceptType } from "@/types/workspace";

interface ChapterVisualProps {
  slug?: string;
  conceptType?: ConceptType;
}

/**
 * Quiet, monochrome generative SVG schematic per chapter.
 * Animates subtly on a slow loop and pauses under prefers-reduced-motion.
 */
export function ChapterVisual({
  slug = "",
  conceptType = "foundational_logic",
}: ChapterVisualProps) {
  const { prefersReducedMotion } = useMotionPreferences();
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (prefersReducedMotion) return;
    const id = window.setInterval(() => {
      setTick((t) => (t + 1) % 6);
    }, 1500);
    return () => window.clearInterval(id);
  }, [prefersReducedMotion]);

  const activeTick = prefersReducedMotion ? 1 : tick;

  // Call Stack Frames diagram (functions / recursion)
  if (
    slug.includes("function") ||
    slug.includes("stack") ||
    conceptType === "recursive_abstraction"
  ) {
    const frames = [
      { label: "0x04  main()", w: 280 },
      { label: "0x03  solve(n=4)", w: 256 },
      { label: "0x02  solve(n=3)", w: 232 },
      { label: "0x01  base(n=1)", w: 208 },
    ];
    const visibleCount = activeTick < 4 ? activeTick + 1 : 6 - activeTick;
    return (
      <svg
        viewBox="0 0 360 240"
        className="h-full w-full max-w-[380px] select-none"
        aria-hidden="true"
      >
        {/* Architectural axis */}
        <line
          x1="28"
          y1="20"
          x2="28"
          y2="220"
          stroke="var(--border-strong)"
          strokeWidth="1"
          strokeDasharray="3 4"
        />
        <text
          x="36"
          y="28"
          fill="var(--fg-secondary)"
          fontSize="12.5"
          fontFamily="var(--font-sans)"
        >
          STACK TOP ↓
        </text>
        {frames.map((f, i) => {
          const shown = i < Math.max(1, visibleCount);
          const isHead = i === Math.max(1, visibleCount) - 1;
          const y = 176 - i * 40;
          return (
            <g
              key={f.label}
              style={{
                opacity: shown ? 1 : 0.14,
                transform: shown ? "translateY(0px)" : "translateY(-10px)",
                transition: "opacity 480ms cubic-bezier(0.16, 1, 0.3, 1), transform 480ms cubic-bezier(0.16, 1, 0.3, 1)",
              }}
            >
              <rect
                x="40"
                y={y}
                width={f.w}
                height="30"
                fill={isHead ? "var(--accent-soft)" : "transparent"}
                stroke={isHead ? "var(--accent)" : "var(--border-strong)"}
                strokeWidth={isHead ? "1.25" : "1"}
              />
              <circle
                cx="54"
                cy={y + 15}
                r="2.5"
                fill={isHead ? "var(--accent)" : "var(--fg-muted)"}
              />
              <text
                x="68"
                y={y + 19}
                fill={isHead ? "var(--fg-primary)" : "var(--fg-secondary)"}
                fontSize="13"
                fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
              >
                {f.label}
              </text>
            </g>
          );
        })}
      </svg>
    );
  }

  // Contiguous Memory / Pointers schematic
  if (
    slug.includes("array") ||
    slug.includes("pointer") ||
    conceptType === "memory_and_pointers"
  ) {
    const cells = ["0x00", "0x04", "0x08", "0x0C", "0x10"];
    const activeCell = activeTick % cells.length;
    return (
      <svg
        viewBox="0 0 360 220"
        className="h-full w-full max-w-[380px] select-none"
        aria-hidden="true"
      >
        <text
          x="20"
          y="36"
          fill="var(--fg-secondary)"
          fontSize="12.5"
          fontFamily="var(--font-sans)"
        >
          CONTIGUOUS ADDRESS SPACE
        </text>
        {cells.map((addr, idx) => {
          const x = 20 + idx * 64;
          const active = idx === activeCell;
          return (
            <g key={addr}>
              <rect
                x={x}
                y="94"
                width="56"
                height="56"
                fill={active ? "var(--accent-soft)" : "transparent"}
                stroke={active ? "var(--accent)" : "var(--border-strong)"}
                strokeWidth={active ? "1.25" : "1"}
              />
              <text
                x={x + 28}
                y="126"
                textAnchor="middle"
                fill={active ? "var(--fg-primary)" : "var(--fg-secondary)"}
                fontSize="13.5"
                fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
              >
                [{idx}]
              </text>
              <text
                x={x + 28}
                y="168"
                textAnchor="middle"
                fill={active ? "var(--accent)" : "var(--fg-secondary)"}
                fontSize="12.5"
                fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
              >
                {addr}
              </text>
            </g>
          );
        })}
        {/* Pointer arc */}
        <path
          d={`M 48 92 C 48 50, ${48 + activeCell * 64} 50, ${48 + activeCell * 64} 90`}
          fill="none"
          stroke="var(--accent)"
          strokeWidth="1.25"
          style={{ transition: "d 420ms cubic-bezier(0.16, 1, 0.3, 1)" }}
        />
        <circle
          cx={48 + activeCell * 64}
          cy="90"
          r="2.5"
          fill="var(--accent)"
        />
      </svg>
    );
  }

  // Linked list / pointer data structures
  if (slug.includes("list") || conceptType === "pointer_data_structures") {
    const activeNode = activeTick % 3;
    return (
      <svg
        viewBox="0 0 360 220"
        className="h-full w-full max-w-[380px] select-none"
        aria-hidden="true"
      >
        {[0, 1, 2].map((i) => {
          const x = 22 + i * 108;
          const active = i === activeNode;
          return (
            <g key={i}>
              <rect
                x={x}
                y="92"
                width="74"
                height="40"
                fill={active ? "var(--accent-soft)" : "transparent"}
                stroke={active ? "var(--accent)" : "var(--border-strong)"}
                strokeWidth={active ? "1.25" : "1"}
              />
              <line
                x1={x + 48}
                y1="92"
                x2={x + 48}
                y2="132"
                stroke={active ? "var(--accent)" : "var(--border)"}
                strokeWidth="1"
              />
              <circle
                cx={x + 61}
                cy="112"
                r="2.5"
                fill={active ? "var(--accent)" : "var(--fg-muted)"}
              />
              <text
                x={x + 24}
                y="116"
                textAnchor="middle"
                fill="var(--fg-primary)"
                fontSize="13"
                fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
              >
                n{i}
              </text>
              {i < 2 && (
                <line
                  x1={x + 74}
                  y1="112"
                  x2={x + 108}
                  y2="112"
                  stroke={active ? "var(--accent)" : "var(--border-strong)"}
                  strokeWidth="1"
                />
              )}
            </g>
          );
        })}
        <text
          x="342"
          y="116"
          textAnchor="end"
          fill="var(--fg-secondary)"
          fontSize="13"
          fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
        >
          NULL
        </text>
      </svg>
    );
  }

  // Foundational logic / default lattice
  const activeGate = activeTick % 4;
  return (
    <svg
      viewBox="0 0 360 220"
      className="h-full w-full max-w-[380px] select-none"
      aria-hidden="true"
    >
      <line
        x1="40"
        y1="110"
        x2="320"
        y2="110"
        stroke="var(--border)"
        strokeWidth="1"
      />
      {[0, 1, 2, 3].map((idx) => {
        const cx = 64 + idx * 78;
        const active = idx === activeGate;
        return (
          <g key={idx}>
            <rect
              x={cx - 18}
              y="92"
              width="36"
              height="36"
              fill={active ? "var(--accent-soft)" : "var(--bg-canvas)"}
              stroke={active ? "var(--accent)" : "var(--border-strong)"}
              strokeWidth={active ? "1.25" : "1"}
            />
            <text
              x={cx}
              y="114"
              textAnchor="middle"
              fill={active ? "var(--fg-primary)" : "var(--fg-secondary)"}
              fontSize="13"
              fontFamily="var(--font-sans)"
            >
              0{idx}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
