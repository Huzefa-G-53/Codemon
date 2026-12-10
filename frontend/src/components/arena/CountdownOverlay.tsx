"use client";

import { useEffect, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { MOTION_EASINGS } from "@/components/motion/tokens";

interface CountdownOverlayProps {
  /** Change this non-null key whenever a dramatic 3-2-1 cue should fire. */
  triggerKey: string | number | null;
  subtitle?: string;
}

const STEPS = ["03", "02", "01"] as const;

export function CountdownOverlay({
  triggerKey,
  subtitle = "Encounter Initialized",
}: CountdownOverlayProps) {
  const prefersReducedMotion = useReducedMotion();
  const [activeTrigger, setActiveTrigger] = useState<string | number | null>(
    null,
  );
  const [stepIndex, setStepIndex] = useState(0);

  useEffect(() => {
    if (triggerKey === null || triggerKey === "" || prefersReducedMotion) {
      return;
    }

    let cancelled = false;
    const raf = window.requestAnimationFrame(() => {
      if (cancelled) return;
      setActiveTrigger(triggerKey);
      setStepIndex(0);
    });

    const t1 = window.setTimeout(() => {
      if (!cancelled) setStepIndex(1);
    }, 360);
    const t2 = window.setTimeout(() => {
      if (!cancelled) setStepIndex(2);
    }, 720);
    const tEnd = window.setTimeout(() => {
      if (!cancelled) setActiveTrigger(null);
    }, 1150);

    return () => {
      cancelled = true;
      window.cancelAnimationFrame(raf);
      window.clearTimeout(t1);
      window.clearTimeout(t2);
      window.clearTimeout(tEnd);
    };
  }, [triggerKey, prefersReducedMotion]);

  const visible = activeTrigger !== null && activeTrigger === triggerKey;

  return (
    <AnimatePresence>
      {visible && (
        <motion.div
          key={`cd-${String(triggerKey)}`}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.22, ease: MOTION_EASINGS.expoOut }}
          aria-hidden="true"
          className="pointer-events-none fixed inset-0 z-[70] flex flex-col items-center justify-center bg-[var(--bg-canvas)]/92 backdrop-blur-[2px]"
        >
          <div className="mb-3 text-xs font-medium uppercase tracking-[0.16em] text-[var(--accent)]">
            {subtitle}
          </div>
          <div className="overflow-hidden px-4">
            <AnimatePresence mode="wait">
              <motion.div
                key={STEPS[stepIndex]}
                initial={{ y: "105%", opacity: 0 }}
                animate={{ y: "0%", opacity: 1 }}
                exit={{ y: "-85%", opacity: 0 }}
                transition={{ duration: 0.26, ease: MOTION_EASINGS.expoOut }}
                className="font-display text-[clamp(5.5rem,20vw,15rem)] font-medium leading-[0.88] tracking-[-0.06em] tabular-nums text-[var(--fg-primary)]"
              >
                {STEPS[stepIndex]}
              </motion.div>
            </AnimatePresence>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
