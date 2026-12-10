"use client";

import { useEffect, useMemo, useRef } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useMotionPreferences } from "@/components/motion/MotionProvider";

gsap.registerPlugin(ScrollTrigger);

interface ScrollTextSweepProps {
  eyebrow?: string;
  statement: string;
  accentWords?: string[];
  caption?: string;
  className?: string;
}

/**
 * Editorial scroll-scrubbed typographic statement paired with a counter-rotating
 * geometric execution reticle. Each word illuminates sequentially from muted ink
 * into full contrast as the user scrolls through the section.
 */
export function ScrollTextSweep({
  eyebrow = "Philosophy · Active Verification",
  statement,
  accentWords = [],
  caption = "Every mental model is tested against isolated execution and scheduled recall.",
  className = "",
}: ScrollTextSweepProps) {
  const { prefersReducedMotion } = useMotionPreferences();
  const sectionRef = useRef<HTMLElement | null>(null);
  const wordRefs = useRef<Array<HTMLSpanElement | null>>([]);
  const outerRingRef = useRef<SVGGElement | null>(null);
  const innerRingRef = useRef<SVGGElement | null>(null);
  const arcPathRef = useRef<SVGCircleElement | null>(null);
  const crossLineRef = useRef<SVGLineElement | null>(null);
  const captionRef = useRef<HTMLDivElement | null>(null);

  const accentSet = useMemo(
    () => new Set(accentWords.map((w) => w.toLowerCase())),
    [accentWords],
  );

  const words = useMemo(
    () => statement.split(/\s+/).filter(Boolean),
    [statement],
  );

  useEffect(() => {
    if (prefersReducedMotion || !sectionRef.current) return;

    const ctx = gsap.context(() => {
      const validWords = wordRefs.current.filter(
        (el): el is HTMLSpanElement => el !== null,
      );

      if (validWords.length > 0) {
        gsap.fromTo(
          validWords,
          { opacity: 0.16, y: 10 },
          {
            opacity: 1,
            y: 0,
            stagger: 0.04,
            ease: "none",
            force3D: true,
            scrollTrigger: {
              trigger: sectionRef.current,
              start: "top 78%",
              end: "bottom 52%",
              scrub: 0.55,
            },
          },
        );
      }

      if (captionRef.current) {
        gsap.fromTo(
          captionRef.current,
          { opacity: 0.2, y: 14 },
          {
            opacity: 1,
            y: 0,
            ease: "none",
            force3D: true,
            scrollTrigger: {
              trigger: sectionRef.current,
              start: "top 68%",
              end: "bottom 50%",
              scrub: 0.55,
            },
          },
        );
      }

      if (outerRingRef.current) {
        gsap.fromTo(
          outerRingRef.current,
          { rotation: -24, transformOrigin: "140px 140px" },
          {
            rotation: 96,
            transformOrigin: "140px 140px",
            ease: "none",
            scrollTrigger: {
              trigger: sectionRef.current,
              start: "top bottom",
              end: "bottom top",
              scrub: 0.5,
            },
          },
        );
      }

      if (innerRingRef.current) {
        gsap.fromTo(
          innerRingRef.current,
          { rotation: 36, transformOrigin: "140px 140px" },
          {
            rotation: -108,
            transformOrigin: "140px 140px",
            ease: "none",
            scrollTrigger: {
              trigger: sectionRef.current,
              start: "top bottom",
              end: "bottom top",
              scrub: 0.5,
            },
          },
        );
      }

      if (arcPathRef.current) {
        const len = arcPathRef.current.getTotalLength();
        gsap.fromTo(
          arcPathRef.current,
          { strokeDasharray: len, strokeDashoffset: len * 0.88 },
          {
            strokeDashoffset: 0,
            ease: "none",
            scrollTrigger: {
              trigger: sectionRef.current,
              start: "top 82%",
              end: "bottom 42%",
              scrub: 0.55,
            },
          },
        );
      }

      if (crossLineRef.current) {
        gsap.fromTo(
          crossLineRef.current,
          { scaleX: 0.25, opacity: 0.35, transformOrigin: "left center" },
          {
            scaleX: 1,
            opacity: 1,
            ease: "none",
            scrollTrigger: {
              trigger: sectionRef.current,
              start: "top 75%",
              end: "bottom 50%",
              scrub: 0.5,
            },
          },
        );
      }
    }, sectionRef);

    return () => ctx.revert();
  }, [prefersReducedMotion, words.length]);

  return (
    <section
      ref={sectionRef}
      className={`relative overflow-hidden border-b border-[var(--border)] bg-[var(--bg-canvas)] py-20 sm:py-28 lg:py-36 ${className}`}
    >
      <div className="editorial-shell relative grid grid-cols-1 items-center gap-12 lg:grid-cols-12 lg:gap-10">
        {/* Left 8 cols: Scrubbed Word-by-Word Kinetic Statement */}
        <div className="lg:col-span-8">
          <p className="font-mono text-xs uppercase tracking-[0.14em] text-[var(--fg-secondary)]">
            <span className="mr-2 text-[var(--accent)]">●</span>
            {eyebrow}
          </p>

          <h2
            className="mt-6 font-normal leading-[1.08] tracking-[-0.036em] text-[var(--fg-primary)]"
            style={{ fontSize: "clamp(1.9rem, 4.1vw, 3.6rem)" }}
          >
            {words.map((word, idx) => {
              const normalized = word.replace(/[^a-zA-Z0-9-]/g, "").toLowerCase();
              const isAccent = accentSet.has(normalized);
              return (
                <span
                  key={`${idx}-${word}`}
                  ref={(el) => {
                    wordRefs.current[idx] = el;
                  }}
                  className={`mr-[0.26em] inline-block will-change-transform ${
                    isAccent ? "text-[var(--accent)]" : "text-[var(--fg-primary)]"
                  }`}
                >
                  {word}
                </span>
              );
            })}
          </h2>

          <div
            ref={captionRef}
            className="mt-8 flex flex-col gap-4 border-t border-[var(--border)] pt-6 sm:flex-row sm:items-center sm:justify-between"
          >
            <p className="max-w-lg text-[15px] leading-relaxed text-[var(--fg-secondary)]">
              {caption}
            </p>
            <span className="font-mono text-xs uppercase tracking-[0.12em] text-[var(--fg-muted)]">
              SCROLL · SCRUBBED
            </span>
          </div>
        </div>

        {/* Right 4 cols: Architectural Scroll-Driven Execution Reticle SVG */}
        <div className="flex items-center justify-center lg:col-span-4 lg:justify-end">
          <div className="relative flex h-[260px] w-[260px] items-center justify-center sm:h-[290px] sm:w-[290px]">
            <svg
              viewBox="0 0 280 280"
              className="h-full w-full select-none"
              aria-hidden="true"
            >
              {/* Faint static architectural frame */}
              <rect
                x="14"
                y="14"
                width="252"
                height="252"
                fill="none"
                stroke="var(--border)"
                strokeWidth="1"
              />
              <line
                x1="140"
                y1="14"
                x2="140"
                y2="266"
                stroke="var(--border-subtle)"
                strokeWidth="1"
              />
              <line
                ref={crossLineRef}
                x1="14"
                y1="140"
                x2="266"
                y2="140"
                stroke="var(--border-strong)"
                strokeWidth="1"
              />

              {/* Outer rotating degree dial */}
              <g ref={outerRingRef}>
                <circle
                  cx="140"
                  cy="140"
                  r="106"
                  fill="none"
                  stroke="var(--border-strong)"
                  strokeWidth="1"
                  strokeDasharray="3 7"
                />
                {[0, 45, 90, 135, 180, 225, 270, 315].map((deg) => {
                  const rad = (deg * Math.PI) / 180;
                  const x1 = 140 + Math.cos(rad) * 98;
                  const y1 = 140 + Math.sin(rad) * 98;
                  const x2 = 140 + Math.cos(rad) * 112;
                  const y2 = 140 + Math.sin(rad) * 112;
                  return (
                    <line
                      key={deg}
                      x1={x1}
                      y1={y1}
                      x2={x2}
                      y2={y2}
                      stroke={deg % 90 === 0 ? "var(--accent)" : "var(--fg-muted)"}
                      strokeWidth={deg % 90 === 0 ? "1.5" : "1"}
                    />
                  );
                })}
              </g>

              {/* Inner counter-rotating octagon & node markers */}
              <g ref={innerRingRef}>
                <polygon
                  points="140,68 191,89 212,140 191,191 140,212 89,191 68,140 89,89"
                  fill="none"
                  stroke="var(--border-strong)"
                  strokeWidth="1"
                />
                <circle cx="140" cy="68" r="3" fill="var(--fg-primary)" />
                <circle cx="212" cy="140" r="3" fill="var(--accent)" />
                <circle cx="140" cy="212" r="3" fill="var(--fg-primary)" />
                <circle cx="68" cy="140" r="3" fill="var(--fg-muted)" />
              </g>

              {/* Scroll-drawn vermilion progress arc */}
              <circle
                ref={arcPathRef}
                cx="140"
                cy="140"
                r="88"
                fill="none"
                stroke="var(--accent)"
                strokeWidth="2"
                transform="rotate(-90 140 140)"
              />

              {/* Center telemetry readout */}
              <circle
                cx="140"
                cy="140"
                r="40"
                fill="var(--bg-surface)"
                stroke="var(--border-strong)"
                strokeWidth="1"
              />
              <text
                x="140"
                y="135"
                textAnchor="middle"
                fill="var(--fg-secondary)"
                fontSize="12"
                fontFamily="var(--font-mono)"
                letterSpacing="0.8"
              >
                BKT GATE
              </text>
              <text
                x="140"
                y="153"
                textAnchor="middle"
                fill="var(--fg-primary)"
                fontSize="14"
                fontWeight="600"
                fontFamily="var(--font-mono)"
              >
                ≥ 0.80
              </text>
            </svg>
          </div>
        </div>
      </div>
    </section>
  );
}
