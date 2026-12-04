"use client";

import { useEffect, useRef } from "react";
import { useMotionValue, useSpring } from "motion/react";

interface NumberTickerProps {
  value: number;
  suffix?: string;
  prefix?: string;
  decimals?: number;
  className?: string;
}

export function NumberTicker({
  value,
  suffix = "",
  prefix = "",
  decimals = 0,
  className = "",
}: NumberTickerProps) {
  const ref = useRef<HTMLSpanElement | null>(null);
  const motionVal = useMotionValue(0);
  const springVal = useSpring(motionVal, { stiffness: 120, damping: 20 });

  useEffect(() => {
    motionVal.set(value);
  }, [value, motionVal]);

  useEffect(() => {
    const unsubscribe = springVal.on("change", (latest) => {
      if (!ref.current) return;
      const formatted =
        decimals > 0 ? latest.toFixed(decimals) : String(Math.round(latest));
      ref.current.textContent = `${prefix}${formatted}${suffix}`;
    });
    return () => unsubscribe();
  }, [springVal, prefix, suffix, decimals]);

  const initialText =
    decimals > 0 ? value.toFixed(decimals) : String(Math.round(value));

  return (
    <span ref={ref} className={`font-mono tabular-nums ${className}`}>
      {prefix}
      {initialText}
      {suffix}
    </span>
  );
}
