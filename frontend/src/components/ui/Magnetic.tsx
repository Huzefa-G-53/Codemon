"use client";

import { useRef, useState } from "react";
import { useMotionPreferences } from "@/components/motion/MotionProvider";
import { MOTION_EASINGS } from "@/components/motion/tokens";

interface MagneticProps {
  children: React.ReactNode;
  radiusPx?: number;
  className?: string;
}

/**
 * Subtle magnetic follow within ~12px on desktop fine pointers.
 * Disabled automatically on touch devices and prefers-reduced-motion.
 */
export function Magnetic({
  children,
  radiusPx = 12,
  className = "",
}: MagneticProps) {
  const { prefersReducedMotion, isTouchDevice } = useMotionPreferences();
  const ref = useRef<HTMLDivElement | null>(null);
  const [offset, setOffset] = useState({ x: 0, y: 0 });

  if (prefersReducedMotion || isTouchDevice) {
    return <div className={`inline-block ${className}`}>{children}</div>;
  }

  const onMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const el = ref.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const relX = (e.clientX - (rect.left + rect.width / 2)) / (rect.width / 2);
    const relY = (e.clientY - (rect.top + rect.height / 2)) / (rect.height / 2);
    setOffset({
      x: Math.max(-radiusPx, Math.min(radiusPx, relX * radiusPx)),
      y: Math.max(-radiusPx, Math.min(radiusPx, relY * radiusPx)),
    });
  };

  const onMouseLeave = () => {
    setOffset({ x: 0, y: 0 });
  };

  return (
    <div
      ref={ref}
      onMouseMove={onMouseMove}
      onMouseLeave={onMouseLeave}
      className={`inline-block ${className}`}
      style={{
        transform: `translate3d(${offset.x.toFixed(1)}px, ${offset.y.toFixed(1)}px, 0)`,
        transition:
          offset.x === 0 && offset.y === 0
            ? `transform 320ms ${MOTION_EASINGS.expoOutCss}`
            : "transform 80ms linear",
      }}
    >
      {children}
    </div>
  );
}
