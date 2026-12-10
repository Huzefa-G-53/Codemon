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
  durationMs = 520,
  triggerOnView = true,
  className = "",
}: AnimatedNumberProps) {
  const { prefersReducedMotion } = useMotionPreferences();
  const ref = useRef<HTMLSpanElement | null>(null);
  const [inView, setInView] = useState(!triggerOnView);
  const [displayVal, setDisplayVal] = useState(value);
  const displayedRef = useRef(value);
  const hasAnimatedRef = useRef(false);

  const effectiveInView = !triggerOnView || prefersReducedMotion || inView;

  useEffect(() => {
    if (!triggerOnView || prefersReducedMotion) return;
    const el = ref.current;
    if (!el) return;

    const checkRect = () => {
      const rect = el.getBoundingClientRect();
      if (rect.top <= window.innerHeight + 140) {
        setInView(true);
        return true;
      }
      return false;
    };

    if (checkRect()) return;

    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting) || checkRect()) {
          setInView(true);
          io.disconnect();
        }
      },
      { threshold: 0, rootMargin: "140px 0px 140px 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [triggerOnView, prefersReducedMotion]);

  useEffect(() => {
    if (prefersReducedMotion || !effectiveInView) {
      return;
    }

    const to = value;
    const from = hasAnimatedRef.current
      ? displayedRef.current
      : Math.round(to * 0.65 * Math.pow(10, decimals)) / Math.pow(10, decimals);
    hasAnimatedRef.current = true;
    if (from === to) {
      displayedRef.current = to;
      return;
    }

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
  }, [value, effectiveInView, durationMs, prefersReducedMotion, decimals]);

  const renderedVal = prefersReducedMotion || !effectiveInView ? value : displayVal;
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

export const NumberTicker = AnimatedNumber;
