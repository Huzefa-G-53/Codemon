"use client";

import type { ReactNode } from "react";
import { motion, useMotionValue, useSpring, useTransform } from "motion/react";

interface TiltCardProps {
  children: ReactNode;
  className?: string;
  rotationFactor?: number;
  disabled?: boolean;
}

export function TiltCard({
  children,
  className = "",
  rotationFactor = 10,
  disabled = false,
}: TiltCardProps) {
  const x = useMotionValue(0);
  const y = useMotionValue(0);

  const springX = useSpring(x, { stiffness: 260, damping: 22 });
  const springY = useSpring(y, { stiffness: 260, damping: 22 });

  const rotateX = useTransform(
    springY,
    [-0.5, 0.5],
    [rotationFactor, -rotationFactor],
  );
  const rotateY = useTransform(
    springX,
    [-0.5, 0.5],
    [-rotationFactor, rotationFactor],
  );

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (disabled) return;
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    x.set((e.clientX - rect.left) / rect.width - 0.5);
    y.set((e.clientY - rect.top) / rect.height - 0.5);
  };

  const handleMouseLeave = () => {
    x.set(0);
    y.set(0);
  };

  return (
    <motion.div
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      style={{
        rotateX: disabled ? 0 : rotateX,
        rotateY: disabled ? 0 : rotateY,
        transformPerspective: 900,
        transformStyle: "preserve-3d",
      }}
      whileHover={disabled ? undefined : { y: -4 }}
      transition={{ duration: 0.16 }}
      className={className}
    >
      {children}
    </motion.div>
  );
}
