"use client";

import { motion } from "motion/react";

interface BorderBeamProps {
  colorFrom?: string;
  colorTo?: string;
  durationSec?: number;
  className?: string;
}

export function BorderBeam({
  colorFrom = "#E04F33",
  colorTo = "#1D4ED8",
  durationSec = 4,
  className = "",
}: BorderBeamProps) {
  return (
    <div
      aria-hidden="true"
      className={`pointer-events-none absolute inset-0 overflow-hidden rounded-[inherit] ${className}`}
    >
      <motion.div
        animate={{ rotate: 360 }}
        transition={{
          duration: durationSec,
          repeat: Infinity,
          ease: "linear",
        }}
        style={{
          background: `conic-gradient(from 0deg, transparent 0deg, ${colorFrom} 45deg, ${colorTo} 90deg, transparent 130deg)`,
        }}
        className="absolute -inset-[120%] opacity-40"
      />
      <div className="absolute inset-[1.5px] rounded-[inherit] bg-white" />
    </div>
  );
}
