"use client";

import { useEffect, useRef, useState } from "react";
import { useMotionPreferences } from "@/components/motion/MotionProvider";
import { MOTION_DURATIONS_MS, MOTION_EASINGS } from "@/components/motion/tokens";

export function Divider({
  animate = true,
  className = "",
}: {
  animate?: boolean;
  className?: string;
}) {
  const { prefersReducedMotion } = useMotionPreferences();
  const ref = useRef<HTMLDivElement | null>(null);
  const [drawn, setDrawn] = useState(!animate);

  const isDrawn = !animate || prefersReducedMotion || drawn;

  useEffect(() => {
    if (!animate || prefersReducedMotion) return;
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setDrawn(true);
          io.disconnect();
        }
      },
      { threshold: 0.1, rootMargin: "0px 0px -10% 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [animate, prefersReducedMotion]);

  return (
    <div
      ref={ref}
      aria-hidden="true"
      className={`h-[1px] w-full bg-[var(--border)] ${className}`}
      style={{
        transform: isDrawn ? "scaleX(1)" : "scaleX(0)",
        transformOrigin: "left center",
        transition: prefersReducedMotion
          ? "none"
          : `transform ${MOTION_DURATIONS_MS.slow}ms ${MOTION_EASINGS.expoOutCss}`,
      }}
    />
  );
}
