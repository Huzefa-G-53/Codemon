"use client";

import { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { useMotionPreferences } from "@/components/motion/MotionProvider";
import { MOTION_DURATIONS, MOTION_EASINGS } from "@/components/motion/tokens";

export function RouteTransition({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { prefersReducedMotion } = useMotionPreferences();
  const prevPathRef = useRef<string | null>(null);
  const [wiping, setWiping] = useState(false);

  useEffect(() => {
    if (prevPathRef.current === null) {
      prevPathRef.current = pathname;
      return;
    }
    if (prevPathRef.current === pathname) return;
    prevPathRef.current = pathname;

    if (typeof window !== "undefined") {
      window.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
    }

    if (prefersReducedMotion) return;
    const startRaf = window.requestAnimationFrame(() => setWiping(true));
    const endTimer = window.setTimeout(() => setWiping(false), 480);
    return () => {
      window.cancelAnimationFrame(startRaf);
      window.clearTimeout(endTimer);
    };
  }, [pathname, prefersReducedMotion]);

  return (
    <>
      <AnimatePresence>
        {wiping && (
          <motion.div
            key={`wipe-${pathname}`}
            aria-hidden="true"
            initial={{ scaleX: 0, opacity: 1 }}
            animate={{ scaleX: 1, opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{
              scaleX: {
                duration: MOTION_DURATIONS.base,
                ease: MOTION_EASINGS.expoOut,
              },
              opacity: {
                duration: MOTION_DURATIONS.fast,
                ease: MOTION_EASINGS.expoOut,
              },
            }}
            style={{ transformOrigin: "left center" }}
            className="pointer-events-none fixed inset-x-0 top-0 z-[95] h-[2px] bg-[var(--accent)]"
          />
        )}
      </AnimatePresence>

      <motion.div
        key={pathname}
        initial={
          prefersReducedMotion ? { opacity: 1 } : { opacity: 0.985, y: 10 }
        }
        animate={{ opacity: 1, y: 0 }}
        transition={{
          duration: prefersReducedMotion ? 0.16 : 0.52,
          ease: MOTION_EASINGS.expoOut,
        }}
      >
        {children}
      </motion.div>
    </>
  );
}
