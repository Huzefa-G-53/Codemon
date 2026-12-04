"use client";

import type { ReactNode } from "react";
import { motion, useMotionTemplate, useMotionValue, useSpring } from "motion/react";

interface SpotlightCardProps {
  children: ReactNode;
  className?: string;
  spotlightColor?: string;
  hoverLift?: boolean;
}

export function SpotlightCard({
  children,
  className = "",
  spotlightColor = "rgba(224, 79, 51, 0.08)",
  hoverLift = true,
}: SpotlightCardProps) {
  const mouseX = useMotionValue(0);
  const mouseY = useMotionValue(0);
  const opacity = useSpring(0, { stiffness: 250, damping: 25 });

  const background = useMotionTemplate`radial-gradient(280px circle at ${mouseX}px ${mouseY}px, ${spotlightColor}, transparent 80%)`;

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    mouseX.set(e.clientX - rect.left);
    mouseY.set(e.clientY - rect.top);
  };

  return (
    <motion.div
      onMouseMove={handleMouseMove}
      onMouseEnter={() => opacity.set(1)}
      onMouseLeave={() => opacity.set(0)}
      whileHover={hoverLift ? { y: -2 } : undefined}
      transition={{ type: "spring", stiffness: 360, damping: 26 }}
      className={`relative overflow-hidden ${className}`}
    >
      <motion.div
        aria-hidden="true"
        style={{ background, opacity }}
        className="pointer-events-none absolute inset-0 z-0"
      />
      <div className="relative z-10 h-full">{children}</div>
    </motion.div>
  );
}
