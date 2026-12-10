"use client";

import { useEffect, useRef } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useMotionPreferences } from "@/components/motion/MotionProvider";

gsap.registerPlugin(ScrollTrigger);

const DEFAULT_PRIMARY_TOKENS = [
  "LEARN",
  "TRACE",
  "ISOLATE",
  "COMPILE",
  "PROVE",
  "RETAIN",
  "CALIBRATE",
];

const DEFAULT_TELEMETRY_TOKENS = [
  "01 · STACK_FRAME_TRACE",
  "02 · SANDBOX(--net=none)",
  "03 · BKT_POSTERIOR >= 0.80",
  "04 · DISTINCT_SOLVES 4/4",
  "05 · STDOUT_CALIBRATION",
  "06 · GRAPH_22_CHAPTERS",
  "07 · ARENA_ELO_RATED",
];

interface KineticScrollMarqueeProps {
  primaryTokens?: string[];
  telemetryTokens?: string[];
  className?: string;
}

/**
 * Counter-scrolling typographic & telemetry ribbon scrubbed bidirectionally by page scroll.
 * Scrolling down drives the headline ribbon left and the telemetry ribbon right; scrolling up reverses.
 */
export function KineticScrollMarquee({
  primaryTokens = DEFAULT_PRIMARY_TOKENS,
  telemetryTokens = DEFAULT_TELEMETRY_TOKENS,
  className = "",
}: KineticScrollMarqueeProps) {
  const { prefersReducedMotion, isTouchDevice } = useMotionPreferences();
  const rootRef = useRef<HTMLDivElement | null>(null);
  const topTrackRef = useRef<HTMLDivElement | null>(null);
  const bottomTrackRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (prefersReducedMotion || !rootRef.current) return;

    const travel = isTouchDevice ? 140 : 280;

    const ctx = gsap.context(() => {
      if (topTrackRef.current) {
        gsap.fromTo(
          topTrackRef.current,
          { x: 0 },
          {
            x: -travel,
            ease: "none",
            force3D: true,
            scrollTrigger: {
              trigger: rootRef.current,
              start: "top bottom",
              end: "bottom top",
              scrub: 0.5,
            },
          },
        );
      }

      if (bottomTrackRef.current) {
        gsap.fromTo(
          bottomTrackRef.current,
          { x: -travel },
          {
            x: 0,
            ease: "none",
            force3D: true,
            scrollTrigger: {
              trigger: rootRef.current,
              start: "top bottom",
              end: "bottom top",
              scrub: 0.5,
            },
          },
        );
      }
    }, rootRef);

    return () => ctx.revert();
  }, [prefersReducedMotion, isTouchDevice]);

  const repeatedPrimary = [...primaryTokens, ...primaryTokens, ...primaryTokens];
  const repeatedTelemetry = [
    ...telemetryTokens,
    ...telemetryTokens,
    ...telemetryTokens,
  ];

  return (
    <section
      ref={rootRef}
      aria-label="Training workflow highlights"
      className={`relative overflow-hidden border-b border-[var(--border)] bg-[var(--bg-canvas)] py-8 select-none sm:py-11 ${className}`}
    >
      {/* Subtle edge fade masks */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 left-0 z-10 w-12 sm:w-24"
        style={{
          background:
            "linear-gradient(90deg, var(--bg-canvas) 0%, transparent 100%)",
        }}
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 right-0 z-10 w-12 sm:w-24"
        style={{
          background:
            "linear-gradient(270deg, var(--bg-canvas) 0%, transparent 100%)",
        }}
      />

      {/* Top Display Ribbon */}
      <div className="overflow-hidden whitespace-nowrap">
        <div
          ref={topTrackRef}
          className="inline-flex items-baseline gap-6 will-change-transform sm:gap-10"
        >
          {repeatedPrimary.map((word, idx) => {
            const isOutline = idx % 2 === 1;
            return (
              <span
                key={`${word}-${idx}`}
                className="inline-flex items-baseline gap-6 sm:gap-10"
              >
                <span
                  className="font-normal tracking-[-0.04em] leading-none"
                  style={{
                    fontSize: "clamp(2rem, 4.8vw, 4.1rem)",
                    color: isOutline ? "transparent" : "var(--fg-primary)",
                    WebkitTextStroke: isOutline
                      ? "1px var(--border-strong)"
                      : undefined,
                  }}
                >
                  {word}
                </span>
                <span
                  aria-hidden="true"
                  className="inline-block h-2 w-2 rounded-full bg-[var(--accent)] align-middle"
                />
              </span>
            );
          })}
        </div>
      </div>

      {/* Bottom Monospace Telemetry Ribbon */}
      <div className="mt-5 overflow-hidden whitespace-nowrap border-t border-[var(--border)] pt-4">
        <div
          ref={bottomTrackRef}
          className="inline-flex items-center gap-8 font-mono text-xs uppercase tracking-[0.14em] text-[var(--fg-muted)] will-change-transform sm:text-[13px]"
        >
          {repeatedTelemetry.map((item, idx) => (
            <span key={`${item}-${idx}`} className="inline-flex items-center gap-8">
              <span
                className={
                  idx % 3 === 0 ? "text-[var(--fg-primary)]" : undefined
                }
              >
                {item}
              </span>
              <span aria-hidden="true" className="text-[var(--accent)]">
                {"//"}
              </span>
            </span>
          ))}
        </div>
      </div>
    </section>
  );
}
