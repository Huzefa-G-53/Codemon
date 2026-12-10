"use client";

import { useEffect, useRef, useState } from "react";
import { useMotionPreferences } from "@/components/motion/MotionProvider";

interface AnimatedNumberProps {
  value: number;
  suffix?: string;
  prefix?: string;
  decimals?: number;
  durationMs?: number;
  triggerOnView?: boolean;
  className?: string;
}

export function AnimatedNumber({
  value,
  suffix = "",
  prefix = "",
  decimals = 0,
  durationMs = 700,
  triggerOnView = true,
  className = "",
}: AnimatedNumberProps) {
  const { prefersReducedMotion } = useMotionPreferences();
  const ref = useRef<HTMLSpanElement | null>(null);
  const [inView, setInView] = useState(!triggerOnView);
  const [displayVal, setDisplayVal] = useState(0);
  const displayedRef = useRef(0);

  const effectiveInView = !triggerOnView || prefersReducedMotion || inView;

  useEffect(() => {
    if (!triggerOnView || prefersReducedMotion) return;
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setInView(true);
          io.disconnect();
        }
      },
      { threshold: 0.1 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [triggerOnView, prefersReducedMotion]);

  useEffect(() => {
    if (prefersReducedMotion || !effectiveInView) {
      return;
    }

    const from = displayedRef.current;
    const to = value;
    if (from === to) return;

    const start = performance.now();
    let rafId = 0;

    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs);
      const eased = t === 1 ? 1 : 1 - Math.pow(2, -10 * t);
      const next = from + (to - from) * eased;
      displayedRef.current = next;
      setDisplayVal(next);
      if (t < 1) {
        rafId = window.requestAnimationFrame(tick);
      } else {
        displayedRef.current = to;
      }
    };
    rafId = window.requestAnimationFrame(tick);

    return () => window.cancelAnimationFrame(rafId);
  }, [value, effectiveInView, durationMs, prefersReducedMotion]);

  const renderedVal = prefersReducedMotion ? value : displayVal;
  const formatted =
    decimals > 0
      ? renderedVal.toFixed(decimals)
      : String(Math.round(renderedVal));

  return (
    <span ref={ref} className={`font-mono tabular-nums ${className}`}>
      {prefix}
      {formatted}
      {suffix}
    </span>
  );
}
