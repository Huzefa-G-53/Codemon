"use client";

import { useReducedMotion } from "motion/react";

interface ArenaGeometryProps {
  seed?: string;
  active?: boolean;
  variant?: "boss" | "duel" | "radar";
  className?: string;
}

function hashSeed(str: string): number {
  let h = 2166136261;
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h);
}

/** Subtle abstract geometric emblem for Arena opponents and matchmaking radar. */
export function ArenaGeometry({
  seed = "arena",
  active = true,
  variant = "boss",
  className = "",
}: ArenaGeometryProps) {
  const prefersReducedMotion = useReducedMotion();
  const hash = hashSeed(seed);
  const sides = variant === "radar" ? 8 : 5 + (hash % 4);
  const initialAngle = hash % 360;
  const cx = 100;
  const cy = 100;

  const polyPoints = Array.from({ length: sides })
    .map((_, idx) => {
      const a = ((idx / sides) * Math.PI * 2) + (initialAngle * Math.PI) / 180;
      const r = 64 - (idx % 2 === 0 ? 0 : 8);
      return `${(cx + Math.cos(a) * r).toFixed(1)},${(cy + Math.sin(a) * r).toFixed(1)}`;
    })
    .join(" ");

  const innerPoly = Array.from({ length: sides })
    .map((_, idx) => {
      const a =
        ((idx / sides) * Math.PI * 2) +
        ((initialAngle + 30) * Math.PI) / 180;
      const r = 34;
      return `${(cx + Math.cos(a) * r).toFixed(1)},${(cy + Math.sin(a) * r).toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg
      viewBox="0 0 200 200"
      aria-hidden="true"
      className={`pointer-events-none select-none ${className}`}
    >
      {/* Crosshair coordinate axes */}
      <line
        x1="12"
        y1={cy}
        x2="188"
        y2={cy}
        stroke="currentColor"
        strokeOpacity="0.14"
        strokeWidth="0.75"
      />
      <line
        x1={cx}
        y1="12"
        x2={cx}
        y2="188"
        stroke="currentColor"
        strokeOpacity="0.14"
        strokeWidth="0.75"
      />

      {/* Outer calibration circle + ticks */}
      <circle
        cx={cx}
        cy={cy}
        r="84"
        fill="none"
        stroke="currentColor"
        strokeOpacity="0.22"
        strokeWidth="0.75"
        strokeDasharray="2 6"
      />
      <circle
        cx={cx}
        cy={cy}
        r="76"
        fill="none"
        stroke="currentColor"
        strokeOpacity="0.14"
        strokeWidth="0.75"
      />

      {/* Slowly rotating primary polyhedron wireframe */}
      <g
        style={{
          transformOrigin: `${cx}px ${cy}px`,
          animation:
            active && !prefersReducedMotion
              ? "arenaOrbitSlow 28s linear infinite"
              : undefined,
        }}
      >
        <polygon
          points={polyPoints}
          fill="none"
          stroke="currentColor"
          strokeOpacity="0.45"
          strokeWidth="1"
        />
        {Array.from({ length: sides }).map((_, idx) => {
          const a =
            (idx / sides) * Math.PI * 2 + (initialAngle * Math.PI) / 180;
          const x = cx + Math.cos(a) * 84;
          const y = cy + Math.sin(a) * 84;
          return (
            <circle
              key={idx}
              cx={x.toFixed(1)}
              cy={y.toFixed(1)}
              r={idx === 0 ? "2.8" : "1.6"}
              fill={idx === 0 ? "var(--accent)" : "currentColor"}
              fillOpacity={idx === 0 ? "1" : "0.5"}
            />
          );
        })}
      </g>

      {/* Counter-rotating inner wireframe */}
      <g
        style={{
          transformOrigin: `${cx}px ${cy}px`,
          animation:
            active && !prefersReducedMotion
              ? "arenaOrbitSlow 18s linear infinite reverse"
              : undefined,
        }}
      >
        <polygon
          points={innerPoly}
          fill="none"
          stroke="var(--accent)"
          strokeOpacity="0.6"
          strokeWidth="1"
        />
      </g>

      {/* Center focal target */}
      <circle
        cx={cx}
        cy={cy}
        r="4"
        fill="none"
        stroke="var(--accent)"
        strokeWidth="1.25"
      />
      <circle cx={cx} cy={cy} r="1.5" fill="var(--accent)" />
    </svg>
  );
}
