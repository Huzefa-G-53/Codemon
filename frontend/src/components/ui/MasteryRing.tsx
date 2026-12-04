"use client";

import { motion } from "motion/react";

interface MasteryRingProps {
  size?: number;
  strokeWidth?: number;
  percentage: number;
  label?: string;
  sublabel?: string;
}

export function MasteryRing({
  size = 92,
  strokeWidth = 7,
  percentage,
  label = "Overall Mastery",
  sublabel,
}: MasteryRingProps) {
  const clamped = Math.max(0, Math.min(100, Math.round(percentage)));
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const targetOffset = circumference - (clamped / 100) * circumference;

  return (
    <div className="flex flex-col items-center md:items-end">
      <div className="relative" style={{ width: size, height: size }}>
        <svg className="h-full w-full -rotate-90" viewBox={`0 0 ${size} ${size}`}>
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke="#E2DFD7"
            strokeWidth={strokeWidth}
          />
          <motion.circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke="#15803D"
            strokeWidth={strokeWidth}
            strokeLinecap="round"
            strokeDasharray={circumference}
            initial={{ strokeDashoffset: circumference }}
            animate={{ strokeDashoffset: targetOffset }}
            transition={{ duration: 0.7, ease: "easeOut" }}
          />
        </svg>
        <div className="absolute inset-0 flex items-center justify-center">
          <span className="font-mono text-lg font-bold tabular-nums text-[#141518]">
            {clamped}%
          </span>
        </div>
      </div>

      {label && (
        <div className="mt-2 text-center md:text-right">
          <div className="text-xs font-semibold text-[#141518]">{label}</div>
          {sublabel && (
            <div className="font-mono text-[11px] tabular-nums text-[#52555E]">
              {sublabel}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
