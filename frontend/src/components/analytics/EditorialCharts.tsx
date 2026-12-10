"use client";

import { useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { MOTION_EASINGS } from "@/components/motion/tokens";

export interface RetentionPoint {
  day: number;
  codemon: number;
  baseline: number;
}

export function RetentionLineChart({ points }: { points: RetentionPoint[] }) {
  const prefersReducedMotion = useReducedMotion();
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const data =
    points.length > 0
      ? points
      : [
          { day: 0, codemon: 100, baseline: 100 },
          { day: 3, codemon: 92, baseline: 58 },
          { day: 7, codemon: 88, baseline: 40 },
          { day: 14, codemon: 85, baseline: 28 },
          { day: 30, codemon: 83, baseline: 19 },
        ];

  const W = 680;
  const H = 228;
  const padL = 40;
  const padR = 104;
  const padT = 22;
  const padB = 32;
  const innerW = W - padL - padR;
  const innerH = H - padT - padB;

  const toX = (i: number) =>
    padL + (data.length <= 1 ? 0 : (i / (data.length - 1)) * innerW);
  const toY = (val: number) =>
    padT + innerH - (Math.max(0, Math.min(100, val)) / 100) * innerH;

  const codemonPath = data
    .map(
      (p, i) =>
        `${i === 0 ? "M" : "L"} ${toX(i).toFixed(1)} ${toY(p.codemon).toFixed(1)}`,
    )
    .join(" ");
  const baselinePath = data
    .map(
      (p, i) =>
        `${i === 0 ? "M" : "L"} ${toX(i).toFixed(1)} ${toY(p.baseline).toFixed(1)}`,
    )
    .join(" ");

  const last = data[data.length - 1];
  const hovered = hoverIdx !== null ? data[hoverIdx] : null;
  const retentionAdvantage = Math.round(last.codemon - last.baseline);

  return (
    <div className="border border-[var(--border)] bg-[var(--bg-surface)] p-6">
      <div className="mb-5 flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <p className="text-xs font-medium text-[var(--fg-secondary)]">
            01 · 30-Day Retention Curve
          </p>
          <p className="mt-1.5 text-lg font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
            Active calibration retains {Math.round(last.codemon)}% recall vs.{" "}
            {Math.round(last.baseline)}% unreviewed baseline (+{retentionAdvantage} pts).
          </p>
        </div>

        <div className="min-h-[24px] text-xs font-medium tabular-nums">
          {hovered ? (
            <span className="border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 py-1 text-[var(--fg-primary)]">
              DAY {hovered.day} ·{" "}
              <span className="text-[var(--accent)]">
                {Math.round(hovered.codemon)}%
              </span>{" "}
              / BASE {Math.round(hovered.baseline)}%
            </span>
          ) : (
            <span className="text-[var(--fg-secondary)]">
              Hover curve for readout
            </span>
          )}
        </div>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full overflow-visible"
        role="img"
        aria-label="Retention curve comparing Codemon calibration against unreviewed baseline"
      >
        {[0, 50, 100].map((tick) => {
          const y = toY(tick);
          return (
            <g key={tick}>
              <line
                x1={padL}
                y1={y}
                x2={W - padR}
                y2={y}
                stroke="var(--border)"
                strokeWidth="1"
              />
              <text
                x={padL - 10}
                y={y + 4}
                textAnchor="end"
                fill="var(--fg-secondary)"
                fontSize="13"
                fontFamily="var(--font-sans)"
              >
                {tick}%
              </text>
            </g>
          );
        })}

        {/* Vertical Crosshair Guide on Hover */}
        {hoverIdx !== null && (
          <line
            x1={toX(hoverIdx)}
            y1={padT}
            x2={toX(hoverIdx)}
            y2={padT + innerH}
            stroke="var(--border-strong)"
            strokeWidth="1"
          />
        )}

        {/* Baseline forgetting curve (low-opacity reference) */}
        <motion.path
          d={baselinePath}
          fill="none"
          stroke="var(--fg-secondary)"
          strokeOpacity={0.55}
          strokeWidth="1.25"
          strokeDasharray="3 4"
          initial={prefersReducedMotion ? false : { opacity: 0 }}
          whileInView={{ opacity: 1 }}
          viewport={{ once: true, amount: 0.25 }}
          transition={{ duration: 0.6, ease: MOTION_EASINGS.expoOut }}
        />

        {/* Codemon Signal Vermilion retention curve (draws in on scroll) */}
        <motion.path
          d={codemonPath}
          fill="none"
          stroke="var(--accent)"
          strokeWidth="1.75"
          initial={prefersReducedMotion ? false : { pathLength: 0, opacity: 0.2 }}
          whileInView={{ pathLength: 1, opacity: 1 }}
          viewport={{ once: true, amount: 0.25 }}
          transition={{ duration: 0.95, ease: MOTION_EASINGS.expoOut }}
        />

        {/* Endpoint labels */}
        <text
          x={W - padR + 10}
          y={toY(last.codemon) + 4}
          fill="var(--accent)"
          fontSize="13"
          fontWeight="500"
          fontFamily="var(--font-sans)"
        >
          {Math.round(last.codemon)}% Codemon
        </text>
        <text
          x={W - padR + 10}
          y={toY(last.baseline) + 4}
          fill="var(--fg-secondary)"
          fontSize="13"
          fontFamily="var(--font-sans)"
        >
          {Math.round(last.baseline)}% Baseline
        </text>

        {/* Interactive columns + dots */}
        {data.map((p, i) => {
          const isHover = hoverIdx === i;
          return (
            <g
              key={p.day}
              onMouseEnter={() => setHoverIdx(i)}
              onMouseLeave={() => setHoverIdx(null)}
              style={{ cursor: "crosshair" }}
            >
              <rect
                x={toX(i) - 24}
                y={padT}
                width={48}
                height={innerH + 20}
                fill="transparent"
              />
              <circle
                cx={toX(i)}
                cy={toY(p.baseline)}
                r={isHover ? 3 : 1.75}
                fill="var(--text-muted)"
              />
              <circle
                cx={toX(i)}
                cy={toY(p.codemon)}
                r={isHover ? 4.5 : 2.5}
                fill="var(--accent)"
              />
              <text
                x={toX(i)}
                y={H - 8}
                textAnchor="middle"
                fill={isHover ? "var(--fg-primary)" : "var(--fg-secondary)"}
                fontSize="13"
                fontFamily="var(--font-sans)"
              >
                D{p.day}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function EloLineChart({
  points,
}: {
  points: Array<{ label: string; elo: number }>;
}) {
  const prefersReducedMotion = useReducedMotion();
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const data =
    points.length >= 2
      ? points
      : [
          { label: "Start", elo: 1000 },
          { label: "Now", elo: points[0]?.elo ?? 1000 },
        ];

  const minElo = Math.min(...data.map((d) => d.elo)) - 40;
  const maxElo = Math.max(...data.map((d) => d.elo)) + 40;
  const span = Math.max(1, maxElo - minElo);

  const W = 520;
  const H = 186;
  const padL = 44;
  const padR = 54;
  const padT = 20;
  const padB = 28;
  const innerW = W - padL - padR;
  const innerH = H - padT - padB;

  const toX = (i: number) => padL + (i / (data.length - 1)) * innerW;
  const toY = (v: number) => padT + innerH - ((v - minElo) / span) * innerH;

  const path = data
    .map(
      (d, i) =>
        `${i === 0 ? "M" : "L"} ${toX(i).toFixed(1)} ${toY(d.elo).toFixed(1)}`,
    )
    .join(" ");

  const first = data[0];
  const last = data[data.length - 1];
  const delta = last.elo - first.elo;
  const hovered = hoverIdx !== null ? data[hoverIdx] : null;

  return (
    <div className="flex h-full flex-col justify-between border border-[var(--border)] bg-[var(--bg-surface)] p-6">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="text-xs font-medium text-[var(--fg-secondary)]">
            02 · Elo Trajectory
          </p>
          <p className="mt-1 text-base font-medium tracking-[-0.015em] text-[var(--fg-primary)]">
            {delta >= 0
              ? `Rating stands at ${last.elo} (${delta === 0 ? "baseline" : `+${delta} net gain`}).`
              : `Rating adjusted to ${last.elo} (${delta} net).`}
          </p>
        </div>
        <span className="text-xs font-medium tabular-nums text-[var(--accent)]">
          {hovered ? `${hovered.label}: ${hovered.elo}` : `${last.elo} (${delta >= 0 ? `+${delta}` : delta})`}
        </span>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full overflow-visible"
        role="img"
        aria-label="Elo rating history chart"
      >
        <line
          x1={padL}
          y1={padT + innerH}
          x2={W - padR}
          y2={padT + innerH}
          stroke="var(--border-strong)"
          strokeWidth="1"
        />
        <line
          x1={padL}
          y1={padT}
          x2={padL}
          y2={padT + innerH}
          stroke="var(--border)"
          strokeWidth="1"
        />

        {hoverIdx !== null && (
          <line
            x1={toX(hoverIdx)}
            y1={padT}
            x2={toX(hoverIdx)}
            y2={padT + innerH}
            stroke="var(--border-strong)"
            strokeWidth="1"
          />
        )}

        <motion.path
          d={path}
          fill="none"
          stroke="var(--accent)"
          strokeWidth="1.75"
          initial={prefersReducedMotion ? false : { pathLength: 0 }}
          whileInView={{ pathLength: 1 }}
          viewport={{ once: true, amount: 0.25 }}
          transition={{ duration: 0.9, ease: MOTION_EASINGS.expoOut }}
        />

        {data.map((pt, i) => (
          <g
            key={`${pt.label}-${i}`}
            onMouseEnter={() => setHoverIdx(i)}
            onMouseLeave={() => setHoverIdx(null)}
            style={{ cursor: "crosshair" }}
          >
            <circle cx={toX(i)} cy={toY(pt.elo)} r={12} fill="transparent" />
            <circle
              cx={toX(i)}
              cy={toY(pt.elo)}
              r={i === data.length - 1 || hoverIdx === i ? 3.5 : 2}
              fill={i === data.length - 1 || hoverIdx === i ? "var(--accent)" : "var(--text-primary)"}
            />
          </g>
        ))}

        <text
          x={W - padR + 8}
          y={toY(last.elo) + 4}
          fill="var(--fg-primary)"
          fontSize="13"
          fontWeight="500"
          fontFamily="var(--font-sans)"
        >
          {last.elo}
        </text>
        <text
          x={padL - 8}
          y={toY(first.elo) + 4}
          textAnchor="end"
          fill="var(--fg-secondary)"
          fontSize="13"
          fontFamily="var(--font-sans)"
        >
          {first.elo}
        </text>
      </svg>
    </div>
  );
}

export function ConceptMasteryBars({
  concepts,
}: {
  concepts: Array<{ name: string; mastery: number; slug: string }>;
}) {
  const prefersReducedMotion = useReducedMotion();
  const [hoverSlug, setHoverSlug] = useState<string | null>(null);
  const sorted = [...concepts].sort((a, b) => a.mastery - b.mastery).slice(0, 8);
  const weakest = sorted[0];

  return (
    <div className="border border-[var(--border)] bg-[var(--bg-surface)] p-6">
      <div className="mb-5 flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="text-xs font-medium text-[var(--fg-secondary)]">
            03 · Priority Weak Concepts
          </p>
          <p className="mt-1 text-lg font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
            {weakest
              ? `${weakest.name} sits lowest at ${Math.round(weakest.mastery * 100)}% BKT mastery.`
              : "No priority bottlenecks recorded yet."}
          </p>
        </div>
        <span className="text-xs font-medium text-[var(--fg-secondary)]">
          80% Mastery Gate
        </span>
      </div>

      {sorted.length === 0 ? (
        <p className="py-6 text-xs text-[var(--fg-secondary)]">
          No concept mastery data recorded yet.
        </p>
      ) : (
        <div className="space-y-3.5">
          {sorted.map((c, idx) => {
            const pct = Math.round(c.mastery * 100);
            const isHovered = hoverSlug === c.slug;
            return (
              <div
                key={c.slug}
                onMouseEnter={() => setHoverSlug(c.slug)}
                onMouseLeave={() => setHoverSlug(null)}
                className={`space-y-1.5 transition-opacity ${
                  hoverSlug && !isHovered ? "opacity-55" : "opacity-100"
                }`}
              >
                <div className="flex items-baseline justify-between text-xs">
                  <span className="truncate pr-4 font-medium text-[var(--fg-primary)]">
                    {c.name}
                  </span>
                  <span className="text-xs font-medium tabular-nums text-[var(--fg-secondary)]">
                    {pct}% / 80%
                  </span>
                </div>
                <div className="relative h-[4px] w-full bg-[var(--bg-surface-2)]">
                  {/* 80% threshold hairline tick */}
                  <div
                    aria-hidden="true"
                    className="absolute top-[-3px] bottom-[-3px] left-[80%] z-10 w-[1px] bg-[var(--border-strong)]"
                  />
                  <motion.div
                    initial={prefersReducedMotion ? false : { scaleX: 0 }}
                    whileInView={{ scaleX: 1 }}
                    viewport={{ once: true, amount: 0.25 }}
                    transition={{
                      duration: 0.65,
                      delay: idx * 0.045,
                      ease: MOTION_EASINGS.expoOut,
                    }}
                    className="h-full origin-left"
                    style={{
                      width: `${pct}%`,
                      backgroundColor:
                        pct >= 80
                          ? "var(--fg-primary)"
                          : pct < 40
                            ? "var(--accent)"
                            : "var(--fg-secondary)",
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function StreakMatrix({ streakDays }: { streakDays: number }) {
  const prefersReducedMotion = useReducedMotion();
  const totalDays = 28;
  const activeCount = Math.min(totalDays, Math.max(0, streakDays));

  return (
    <div className="flex h-full flex-col justify-between border border-[var(--border)] bg-[var(--bg-surface)] p-6">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="text-xs font-medium text-[var(--fg-secondary)]">
            04 · 28-Day Cadence
          </p>
          <p className="mt-1 text-base font-medium tracking-[-0.015em] text-[var(--fg-primary)]">
            {streakDays > 0
              ? `${streakDays} consecutive calibrated days.`
              : "No active streak logged yet."}
          </p>
        </div>
        <span className="text-xs font-medium tabular-nums text-[var(--fg-secondary)]">
          {activeCount}/{totalDays}d
        </span>
      </div>

      <div className="grid grid-cols-7 gap-2">
        {Array.from({ length: totalDays }).map((_, i) => {
          const isLit = i >= totalDays - activeCount;
          const isRecent = i >= totalDays - Math.min(7, activeCount);
          return (
            <motion.div
              key={i}
              initial={prefersReducedMotion ? false : { opacity: 0 }}
              whileInView={{ opacity: 1 }}
              viewport={{ once: true, amount: 0.2 }}
              transition={{ duration: 0.35, delay: i * 0.015 }}
              title={isLit ? "Active session" : "Rest day"}
              className="aspect-square border"
              style={{
                borderColor: isRecent
                  ? "var(--accent)"
                  : isLit
                    ? "var(--text-primary)"
                    : "var(--border)",
                backgroundColor: isRecent
                  ? "var(--accent)"
                  : isLit
                    ? "var(--text-primary)"
                    : "transparent",
                opacity: isLit && !isRecent ? 0.65 : 1,
              }}
            />
          );
        })}
      </div>
    </div>
  );
}
