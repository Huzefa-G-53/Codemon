"use client";

import { useEffect, useRef, useState } from "react";
import { motion } from "motion/react";
import { useMotionPreferences } from "@/components/motion/MotionProvider";
import { MOTION_EASINGS } from "@/components/motion/tokens";

interface RevealProps {
  children: React.ReactNode;
  delay?: number;
  y?: number;
  className?: string;
}

/**
 * Scroll-triggered fade + 24px rise (triggers once at ~85% viewport).
 * Degrades to simple opacity fade on prefers-reduced-motion.
 */
export function Reveal({
  children,
  delay = 0,
  y = 18,
  className = "",
}: RevealProps) {
  const { prefersReducedMotion } = useMotionPreferences();
  const ref = useRef<HTMLDivElement | null>(null);
  const [shown, setShown] = useState(false);

  const isShown = prefersReducedMotion || shown;

  useEffect(() => {
    if (prefersReducedMotion) return;
    const el = ref.current;
    if (!el) return;

    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setShown(true);
          io.disconnect();
        }
      },
      { threshold: 0.06, rootMargin: "0px 0px -8% 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [prefersReducedMotion]);

  if (prefersReducedMotion) {
    return <div className={className}>{children}</div>;
  }

  return (
    <motion.div
      ref={ref}
      initial={{ opacity: 0, y }}
      animate={isShown ? { opacity: 1, y: 0 } : { opacity: 0, y }}
      transition={{
        duration: 0.72,
        delay,
        ease: MOTION_EASINGS.expoOut,
      }}
      className={className}
    >
      {children}
    </motion.div>
  );
}
