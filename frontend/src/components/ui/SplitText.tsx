"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { motion } from "motion/react";
import { useMotionPreferences } from "@/components/motion/MotionProvider";
import {
  MOTION_DURATIONS,
  MOTION_EASINGS,
  MOTION_STAGGERS,
} from "@/components/motion/tokens";

interface SplitTextProps {
  text: string;
  as?: "h1" | "h2" | "h3" | "p" | "span" | "div";
  mode?: "lines" | "words";
  delay?: number;
  stagger?: number;
  trigger?: "mount" | "inView";
  className?: string;
  style?: React.CSSProperties;
}

export function SplitText({
  text,
  as: Tag = "h1",
  mode = "lines",
  delay = 0,
  stagger = MOTION_STAGGERS.line,
  trigger = "mount",
  className = "",
  style,
}: SplitTextProps) {
  const { prefersReducedMotion } = useMotionPreferences();
  const containerRef = useRef<HTMLElement | null>(null);
  const [inView, setInView] = useState(trigger === "mount");

  const isVisible = trigger === "mount" || prefersReducedMotion || inView;

  useEffect(() => {
    if (trigger !== "inView" || prefersReducedMotion) return;
    const el = containerRef.current;
    if (!el) return;

    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setInView(true);
          io.disconnect();
        }
      },
      { threshold: 0.15, rootMargin: "0px 0px -12% 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [trigger, prefersReducedMotion]);

  const chunks = useMemo(() => {
    if (mode === "words") {
      return text.split(/\s+/).filter(Boolean);
    }
    const explicitLines = text.split("\n");
    if (explicitLines.length > 1) return explicitLines;

    const words = text.split(/\s+/).filter(Boolean);
    if (words.length <= 2) return [text];
    const lines: string[] = [];
    const targetPerLine = words.length >= 6 ? 3 : 2;
    for (let i = 0; i < words.length; i += targetPerLine) {
      lines.push(words.slice(i, i + targetPerLine).join(" "));
    }
    return lines;
  }, [text, mode]);

  if (prefersReducedMotion) {
    return (
      <Tag className={className} style={style}>
        {text}
      </Tag>
    );
  }

  return (
    <Tag
      ref={containerRef as React.Ref<never>}
      aria-label={text}
      className={className}
      style={style}
    >
      {chunks.map((chunk, idx) => (
        <span
          key={`${idx}-${chunk}`}
          aria-hidden="true"
          className={
            mode === "words"
              ? "mr-[0.26em] inline-block overflow-hidden pb-[0.06em] align-bottom"
              : "block overflow-hidden pb-[0.06em]"
          }
        >
          <motion.span
            className="inline-block will-change-transform"
            initial={{ y: "112%", opacity: 0.001 }}
            animate={
              isVisible
                ? { y: "0%", opacity: 1 }
                : { y: "112%", opacity: 0.001 }
            }
            transition={{
              duration: MOTION_DURATIONS.dramatic,
              delay: delay + idx * stagger,
              ease: MOTION_EASINGS.expoOut,
            }}
          >
            {chunk}
          </motion.span>
        </span>
      ))}
    </Tag>
  );
}
