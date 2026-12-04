"use client";

import type { ReactNode } from "react";
import { motion, useMotionTemplate, useMotionValue, useSpring } from "motion/react";

export type GlareRarity = "BRONZE" | "SILVER" | "GOLD" | "FOIL";

const GLARE_COLORS: Record<GlareRarity, string> = {
  BRONZE: "rgba(180, 83, 9, 0.16)",
  SILVER: "rgba(148, 163, 184, 0.24)",
  GOLD: "rgba(217, 119, 6, 0.26)",
  FOIL: "rgba(29, 78, 216, 0.22)",
};

interface GlareCardProps {
  children: ReactNode;
  rarity?: GlareRarity;
  className?: string;
}

export function GlareCard({
  children,
  rarity = "BRONZE",
  className = "",
}: GlareCardProps) {
  const mouseX = useMotionValue(50);
  const mouseY = useMotionValue(50);
  const opacity = useSpring(0, { stiffness: 240, damping: 24 });

  const glareColor = GLARE_COLORS[rarity];
  const background = useMotionTemplate`radial-gradient(240px circle at ${mouseX}% ${mouseY}%, ${glareColor}, transparent 75%)`;

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    mouseX.set(((e.clientX - rect.left) / rect.width) * 100);
    mouseY.set(((e.clientY - rect.top) / rect.height) * 100);
  };

  return (
    <div
      onMouseMove={handleMouseMove}
      onMouseEnter={() => opacity.set(1)}
      onMouseLeave={() => opacity.set(0)}
      className={`relative overflow-hidden ${className}`}
    >
      <motion.div
        aria-hidden="true"
        style={{ background, opacity }}
        className="pointer-events-none absolute inset-0 z-10"
      />
      {rarity === "FOIL" && (
        <>
          <motion.div
            aria-hidden="true"
            style={{ opacity }}
            className="pointer-events-none absolute inset-0 z-10 bg-gradient-to-tr from-[#E04F33]/10 via-transparent to-[#15803D]/14"
          />
          <motion.div
            aria-hidden="true"
            style={{ opacity }}
            animate={{ x: ["-120%", "140%"] }}
            transition={{ duration: 2.2, repeat: Infinity, ease: "easeInOut" }}
            className="pointer-events-none absolute inset-y-0 left-0 z-10 w-1/2 -skew-x-12 bg-gradient-to-r from-transparent via-white/35 to-transparent"
          />
        </>
      )}
      <div className="relative z-0 h-full">{children}</div>
    </div>
  );
}
