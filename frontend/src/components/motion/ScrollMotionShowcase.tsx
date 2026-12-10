"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { ArrowRight } from "lucide-react";
import { useMotionPreferences } from "@/components/motion/MotionProvider";

gsap.registerPlugin(ScrollTrigger);

export interface ShowcaseStage {
  code: string;
  label: string;
  headline: string;
  summary: string;
  metricLabel: string;
  metricValue: string;
}

const SHOWCASE_STAGES: ShowcaseStage[] = [
  {
    code: "01",
    label: "Memory & Stack",
    headline: "Inspect frames before writing syntax.",
    summary:
      "Every lesson beat traces live stack depth, pointer bindings, and state transitions so you understand execution order first.",
    metricLabel: "TRACE_DEPTH",
    metricValue: "4 FRAMES · 0x04",
  },
  {
    code: "02",
    label: "Ephemeral Sandbox",
    headline: "Compile inside isolated containers.",
    summary:
      "Submissions run inside short-lived Docker sandboxes with zero network access, deterministic timeouts, and memory caps.",
    metricLabel: "CONTAINER",
    metricValue: "DOCKER · --net=none",
  },
  {
    code: "03",
    label: "Mastery Gate",
    headline: "Clear Bayesian probability + 4 solves.",
    summary:
      "Advancing requires at least 80% BKT posterior mastery paired with four distinct verified problem passes.",
    metricLabel: "GATE_RULE",
    metricValue: "BKT ≥ 80% + 4/4",
  },
  {
    code: "04",
    label: "Daily Calibration",
    headline: "Predict exact stdout before decay.",
    summary:
      "Three daily mental-execution drills resurface at spaced intervals to keep syntax and invariants sharp.",
    metricLabel: "RETENTION",
    metricValue: "D+1 · D+3 · D+7",
  },
];

const STAGE_SCRUB_POINTS = [0.14, 0.4, 0.66, 0.92] as const;

interface ScrollMotionShowcaseProps {
  eyebrow?: string;
  title?: string;
  className?: string;
}

/**
 * Sticky scroll-scrubbed motion graphics storyboard pairing 4 kinetic editorial
 * text stages with a multi-scene vector execution instrument driven by GSAP ScrollTrigger.
 */
export function ScrollMotionShowcase({
  eyebrow = "01 / Architecture in Motion",
  title = "Four stages, scrubbed from trace to retention.",
  className = "",
}: ScrollMotionShowcaseProps) {
  const { prefersReducedMotion } = useMotionPreferences();
  const sectionRef = useRef<HTMLElement | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const railFillRef = useRef<HTMLDivElement | null>(null);
  const topBarRef = useRef<HTMLDivElement | null>(null);
  const scrubPctRef = useRef<HTMLSpanElement | null>(null);
  const tlRef = useRef<gsap.core.Timeline | null>(null);
  const isDesktopRef = useRef(false);

  const [activeStage, setActiveStage] = useState(0);

  // Scene & element refs for GSAP timeline choreography
  const ambientRingRef = useRef<SVGGElement | null>(null);
  const ambientInnerRef = useRef<SVGGElement | null>(null);
  const sweepLineRef = useRef<SVGLineElement | null>(null);

  const scene1Ref = useRef<SVGGElement | null>(null);
  const scene1FramesRef = useRef<Array<SVGGElement | null>>([]);
  const scene1ConnectorRef = useRef<SVGPathElement | null>(null);

  const scene2Ref = useRef<SVGGElement | null>(null);
  const scene2BoxRef = useRef<SVGRectElement | null>(null);
  const scene2BarsRef = useRef<Array<SVGRectElement | null>>([]);
  const scene2BadgeRef = useRef<SVGGElement | null>(null);

  const scene3Ref = useRef<SVGGElement | null>(null);
  const scene3CurveRef = useRef<SVGPathElement | null>(null);
  const scene3ThresholdRef = useRef<SVGLineElement | null>(null);
  const scene3NodesRef = useRef<Array<SVGCircleElement | null>>([]);

  const scene4Ref = useRef<SVGGElement | null>(null);
  const scene4DecayRef = useRef<SVGPathElement | null>(null);
  const scene4BoostRef = useRef<SVGPathElement | null>(null);
  const scene4PulseRef = useRef<Array<SVGCircleElement | null>>([]);
  const scene4StampRef = useRef<SVGGElement | null>(null);

  useEffect(() => {
    if (prefersReducedMotion || !sectionRef.current || !svgRef.current) return;

    const mm = gsap.matchMedia();
    const ctx = gsap.context(() => {
      // Prepare stroke lengths cleanly
      const prepPath = (el: SVGGeometryElement | null) => {
        if (!el) return 0;
        const len = el.getTotalLength();
        gsap.set(el, { strokeDasharray: len, strokeDashoffset: len });
        return len;
      };

      const s1ConnLen = prepPath(scene1ConnectorRef.current);
      const s2BoxLen = prepPath(scene2BoxRef.current);
      const s3CurveLen = prepPath(scene3CurveRef.current);
      const s4DecayLen = prepPath(scene4DecayRef.current);
      const s4BoostLen = prepPath(scene4BoostRef.current);

      // Initial scene states
      gsap.set(scene1Ref.current, { autoAlpha: 1 });
      gsap.set([scene2Ref.current, scene3Ref.current, scene4Ref.current], {
        autoAlpha: 0,
      });

      const tl = gsap.timeline({ paused: true });
      tlRef.current = tl;

      // Ambient continuous geometry across full 0 -> 1 progress
      if (ambientRingRef.current) {
        tl.fromTo(
          ambientRingRef.current,
          { rotation: 0, transformOrigin: "320px 210px" },
          {
            rotation: 180,
            transformOrigin: "320px 210px",
            duration: 1,
            ease: "none",
          },
          0,
        );
      }
      if (ambientInnerRef.current) {
        tl.fromTo(
          ambientInnerRef.current,
          { rotation: 0, transformOrigin: "320px 210px" },
          {
            rotation: -140,
            transformOrigin: "320px 210px",
            duration: 1,
            ease: "none",
          },
          0,
        );
      }
      if (sweepLineRef.current) {
        tl.fromTo(
          sweepLineRef.current,
          { attr: { x1: 60, x2: 60 } },
          { attr: { x1: 580, x2: 580 }, duration: 1, ease: "none" },
          0,
        );
      }

      // SCENE 1 (0.00 -> 0.25): Stack Frame Cascade
      const validFrames = scene1FramesRef.current.filter(
        (el): el is SVGGElement => el !== null,
      );
      if (validFrames.length > 0) {
        tl.fromTo(
          validFrames,
          { y: 24, opacity: 0.15 },
          {
            y: 0,
            opacity: 1,
            stagger: 0.035,
            duration: 0.16,
            ease: "power2.out",
          },
          0.02,
        );
      }
      if (scene1ConnectorRef.current && s1ConnLen > 0) {
        tl.to(
          scene1ConnectorRef.current,
          { strokeDashoffset: 0, duration: 0.16, ease: "none" },
          0.06,
        );
      }
      // Transition Scene 1 -> Scene 2
      tl.to(
        scene1Ref.current,
        { autoAlpha: 0, y: -14, duration: 0.06, ease: "power1.inOut" },
        0.23,
      );

      // SCENE 2 (0.25 -> 0.50): Sandbox Isolation
      tl.fromTo(
        scene2Ref.current,
        { autoAlpha: 0, y: 14 },
        { autoAlpha: 1, y: 0, duration: 0.06, ease: "power2.out" },
        0.25,
      );
      if (scene2BoxRef.current && s2BoxLen > 0) {
        tl.to(
          scene2BoxRef.current,
          { strokeDashoffset: 0, duration: 0.12, ease: "none" },
          0.27,
        );
      }
      const validBars = scene2BarsRef.current.filter(
        (el): el is SVGRectElement => el !== null,
      );
      if (validBars.length > 0) {
        tl.fromTo(
          validBars,
          { scaleX: 0, transformOrigin: "left center" },
          {
            scaleX: 1,
            transformOrigin: "left center",
            stagger: 0.025,
            duration: 0.12,
            ease: "power2.out",
          },
          0.31,
        );
      }
      if (scene2BadgeRef.current) {
        tl.fromTo(
          scene2BadgeRef.current,
          { opacity: 0, y: 8 },
          { opacity: 1, y: 0, duration: 0.08, ease: "power2.out" },
          0.39,
        );
      }
      // Transition Scene 2 -> Scene 3
      tl.to(
        scene2Ref.current,
        { autoAlpha: 0, y: -14, duration: 0.06, ease: "power1.inOut" },
        0.48,
      );

      // SCENE 3 (0.50 -> 0.75): Bayesian Mastery Curve & 80% Gate
      tl.fromTo(
        scene3Ref.current,
        { autoAlpha: 0, y: 14 },
        { autoAlpha: 1, y: 0, duration: 0.06, ease: "power2.out" },
        0.5,
      );
      if (scene3ThresholdRef.current) {
        tl.fromTo(
          scene3ThresholdRef.current,
          { scaleX: 0, transformOrigin: "left center" },
          { scaleX: 1, duration: 0.1, ease: "none" },
          0.52,
        );
      }
      if (scene3CurveRef.current && s3CurveLen > 0) {
        tl.to(
          scene3CurveRef.current,
          { strokeDashoffset: 0, duration: 0.16, ease: "none" },
          0.54,
        );
      }
      const validNodes = scene3NodesRef.current.filter(
        (el): el is SVGCircleElement => el !== null,
      );
      if (validNodes.length > 0) {
        tl.fromTo(
          validNodes,
          { scale: 0, transformOrigin: "center center" },
          {
            scale: 1,
            transformOrigin: "center center",
            stagger: 0.028,
            duration: 0.09,
            ease: "back.out(1.8)",
          },
          0.59,
        );
      }
      // Transition Scene 3 -> Scene 4
      tl.to(
        scene3Ref.current,
        { autoAlpha: 0, y: -14, duration: 0.06, ease: "power1.inOut" },
        0.73,
      );

      // SCENE 4 (0.75 -> 1.00): Retention Wave & Stdout Stamp
      tl.fromTo(
        scene4Ref.current,
        { autoAlpha: 0, y: 14 },
        { autoAlpha: 1, y: 0, duration: 0.06, ease: "power2.out" },
        0.75,
      );
      if (scene4DecayRef.current && s4DecayLen > 0) {
        tl.to(
          scene4DecayRef.current,
          { strokeDashoffset: 0, duration: 0.11, ease: "none" },
          0.77,
        );
      }
      if (scene4BoostRef.current && s4BoostLen > 0) {
        tl.to(
          scene4BoostRef.current,
          { strokeDashoffset: 0, duration: 0.15, ease: "none" },
          0.79,
        );
      }
      const validPulses = scene4PulseRef.current.filter(
        (el): el is SVGCircleElement => el !== null,
      );
      if (validPulses.length > 0) {
        tl.fromTo(
          validPulses,
          { scale: 0.2, opacity: 0, transformOrigin: "center center" },
          {
            scale: 1,
            opacity: 1,
            stagger: 0.03,
            duration: 0.09,
            ease: "power2.out",
          },
          0.83,
        );
      }
      if (scene4StampRef.current) {
        tl.fromTo(
          scene4StampRef.current,
          { opacity: 0, y: 8 },
          { opacity: 1, y: 0, duration: 0.08, ease: "power2.out" },
          0.89,
        );
      }

      // Desktop pinned scroll scrub
      mm.add("(min-width: 1024px)", () => {
        isDesktopRef.current = true;
        ScrollTrigger.create({
          trigger: sectionRef.current,
          start: "top top+=64",
          end: "bottom bottom",
          scrub: 0.45,
          onUpdate: (self) => {
            const p = self.progress;
            tl.progress(p);
            if (railFillRef.current) {
              railFillRef.current.style.transform = `scaleY(${Math.max(0.06, p)})`;
            }
            if (topBarRef.current) {
              topBarRef.current.style.transform = `scaleX(${Math.max(0.04, p)})`;
            }
            if (scrubPctRef.current) {
              scrubPctRef.current.textContent = `${String(Math.round(p * 100)).padStart(2, "0")}%`;
            }
            const stageIdx = Math.min(3, Math.floor(p * 4));
            setActiveStage((prev) => (prev === stageIdx ? prev : stageIdx));
          },
        });
        return () => {
          isDesktopRef.current = false;
        };
      });

      // Mobile / Tablet initial entrance to Stage 1 peak
      mm.add("(max-width: 1023px)", () => {
        isDesktopRef.current = false;
        tl.progress(STAGE_SCRUB_POINTS[0]);
      });
    }, sectionRef);

    return () => {
      mm.revert();
      ctx.revert();
    };
  }, [prefersReducedMotion]);

  const handleStageSelect = useCallback(
    (idx: number) => {
      setActiveStage(idx);
      const targetProgress = STAGE_SCRUB_POINTS[idx] ?? 0.14;

      if (prefersReducedMotion) return;

      if (isDesktopRef.current && sectionRef.current) {
        const rect = sectionRef.current.getBoundingClientRect();
        const sectionTop = window.scrollY + rect.top - 64;
        const scrollable = Math.max(
          1,
          sectionRef.current.offsetHeight - window.innerHeight + 64,
        );
        const destY = sectionTop + scrollable * targetProgress;
        window.scrollTo({ top: destY, behavior: "smooth" });
        return;
      }

      if (tlRef.current) {
        gsap.to(tlRef.current, {
          progress: targetProgress,
          duration: 0.65,
          ease: "power2.out",
        });
      }
      if (topBarRef.current) {
        topBarRef.current.style.transform = `scaleX(${targetProgress})`;
      }
      if (scrubPctRef.current) {
        scrubPctRef.current.textContent = `${String(Math.round(targetProgress * 100)).padStart(2, "0")}%`;
      }
    },
    [prefersReducedMotion],
  );

  const currentStage = SHOWCASE_STAGES[activeStage] ?? SHOWCASE_STAGES[0];

  return (
    <section
      ref={sectionRef}
      aria-label="Scroll-choreographed training pipeline"
      className={`relative border-b border-[var(--border)] bg-[var(--bg-surface)] lg:h-[260vh] ${className}`}
    >
      <div className="editorial-shell py-16 sm:py-24 lg:sticky lg:top-16 lg:flex lg:h-[calc(100svh-4rem)] lg:flex-col lg:justify-center lg:py-8">
        {/* Top Section Header + Scrubbed Telemetry Meter */}
        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[var(--border)] pb-5">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.14em] text-[var(--fg-secondary)]">
              <span className="mr-2 text-[var(--accent)]">●</span>
              {eyebrow}
            </p>
            <h2
              className="mt-2 font-normal leading-[1.06] tracking-[-0.032em] text-[var(--fg-primary)]"
              style={{ fontSize: "clamp(1.6rem, 3.1vw, 2.55rem)" }}
            >
              {title}
            </h2>
          </div>

          <div className="flex items-center gap-4">
            <div className="w-28 sm:w-36">
              <div className="mb-1.5 flex items-center justify-between font-mono text-[11px] uppercase tracking-[0.12em] text-[var(--fg-muted)]">
                <span>SEQ {currentStage.code}/04</span>
                <span ref={scrubPctRef} className="tabular-nums text-[var(--fg-primary)]">
                  {prefersReducedMotion ? "STATIC" : "14%"}
                </span>
              </div>
              <div className="h-[2px] w-full bg-[var(--border)]">
                <div
                  ref={topBarRef}
                  className="h-full w-full origin-left bg-[var(--accent)] will-change-transform"
                  style={{
                    transform: prefersReducedMotion
                      ? `scaleX(${(activeStage + 1) / 4})`
                      : "scaleX(0.14)",
                  }}
                />
              </div>
            </div>
          </div>
        </div>

        {/* 12-Col Split: Left Choreographed Text Steps / Right Live SVG Motion Instrument */}
        <div className="mt-8 grid grid-cols-1 items-center gap-8 lg:grid-cols-12 lg:gap-10">
          {/* Left 5 cols: Vertical Progress Rail + Interactive / Scrubbed Stage Texts */}
          <div className="relative lg:col-span-5">
            <div
              aria-hidden="true"
              className="absolute top-2 bottom-2 left-0 hidden w-[1px] bg-[var(--border)] sm:block"
            >
              <div
                ref={railFillRef}
                className="h-full w-full origin-top bg-[var(--accent)] will-change-transform"
                style={{
                  transform: prefersReducedMotion
                    ? `scaleY(${(activeStage + 1) / 4})`
                    : "scaleY(0.14)",
                }}
              />
            </div>

            <div className="space-y-1 sm:pl-6">
              {SHOWCASE_STAGES.map((stage, idx) => {
                const isActive = idx === activeStage;
                return (
                  <button
                    key={stage.code}
                    type="button"
                    onClick={() => handleStageSelect(idx)}
                    aria-current={isActive ? "step" : undefined}
                    className={`group block w-full cursor-pointer border-l-2 py-3.5 pl-4 text-left transition-all duration-300 sm:border-l-0 sm:pl-3 ${
                      isActive
                        ? "border-[var(--accent)] bg-[var(--bg-canvas)]/70 opacity-100"
                        : "border-transparent opacity-50 hover:opacity-85"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-2.5">
                        <span
                          className={`font-mono text-xs font-medium tabular-nums ${
                            isActive
                              ? "text-[var(--accent)]"
                              : "text-[var(--fg-muted)]"
                          }`}
                        >
                          {stage.code}
                        </span>
                        <span className="font-mono text-xs uppercase tracking-[0.12em] text-[var(--fg-secondary)]">
                          {stage.label}
                        </span>
                      </span>
                      <ArrowRight
                        className={`h-3.5 w-3.5 transition-transform duration-300 ${
                          isActive
                            ? "translate-x-0 text-[var(--accent)]"
                            : "-translate-x-1 text-transparent"
                        }`}
                      />
                    </div>

                    <h3 className="mt-1.5 text-lg font-medium tracking-[-0.02em] text-[var(--fg-primary)] sm:text-xl">
                      {stage.headline}
                    </h3>

                    <div
                      className={`grid transition-all duration-300 ${
                        isActive
                          ? "mt-2 grid-rows-[1fr] opacity-100"
                          : "grid-rows-[0fr] opacity-0"
                      }`}
                    >
                      <p className="overflow-hidden text-sm leading-relaxed text-[var(--fg-secondary)]">
                        {stage.summary}
                      </p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right 7 cols: Live Scroll-Scrubbed SVG Motion Graphics Stage */}
          <div className="lg:col-span-7">
            <div className="relative border border-[var(--border-strong)] bg-[var(--bg-canvas)]">
              {/* Top Instrument Chrome */}
              <div className="flex items-center justify-between border-b border-[var(--border)] px-4 py-2.5 font-mono text-xs text-[var(--fg-secondary)]">
                <span className="flex items-center gap-2">
                  <span className="inline-block h-2 w-2 rounded-full bg-[var(--accent)]" />
                  <span>
                    STAGE {currentStage.code} {"//"} {currentStage.label.toUpperCase()}
                  </span>
                </span>
                <span className="tabular-nums text-[var(--fg-primary)]">
                  {currentStage.metricValue}
                </span>
              </div>

              {/* SVG Motion Graphic Canvas */}
              <div className="relative aspect-[16/10.5] w-full overflow-hidden">
                <svg
                  ref={svgRef}
                  viewBox="0 0 640 420"
                  className="h-full w-full select-none"
                  aria-hidden="true"
                >
                  {/* Subtle coordinate grid */}
                  <defs>
                    <pattern
                      id="codemon-motion-grid"
                      width="32"
                      height="32"
                      patternUnits="userSpaceOnUse"
                    >
                      <path
                        d="M 32 0 L 0 0 0 32"
                        fill="none"
                        stroke="var(--border-subtle)"
                        strokeWidth="1"
                      />
                    </pattern>
                  </defs>
                  <rect
                    width="640"
                    height="420"
                    fill="url(#codemon-motion-grid)"
                  />

                  {/* Scroll-scrubbed vertical scan line */}
                  <line
                    ref={sweepLineRef}
                    x1="60"
                    y1="24"
                    x2="60"
                    y2="396"
                    stroke="var(--accent)"
                    strokeOpacity="0.22"
                    strokeWidth="1"
                    strokeDasharray="4 4"
                  />

                  {/* Ambient rotating telemetry rings */}
                  <g ref={ambientRingRef} opacity="0.45">
                    <circle
                      cx="320"
                      cy="210"
                      r="176"
                      fill="none"
                      stroke="var(--border)"
                      strokeWidth="1"
                      strokeDasharray="3 9"
                    />
                    <circle cx="320" cy="34" r="2.5" fill="var(--accent)" />
                    <circle cx="320" cy="386" r="2.5" fill="var(--fg-muted)" />
                  </g>

                  <g ref={ambientInnerRef} opacity="0.35">
                    <circle
                      cx="320"
                      cy="210"
                      r="134"
                      fill="none"
                      stroke="var(--border-strong)"
                      strokeWidth="1"
                      strokeDasharray="10 14"
                    />
                  </g>

                  {/* SCENE 1: STACK FRAME CASCADE */}
                  <g
                    ref={scene1Ref}
                    style={
                      prefersReducedMotion
                        ? { opacity: activeStage === 0 ? 1 : 0 }
                        : undefined
                    }
                  >
                    <text
                      x="54"
                      y="54"
                      fill="var(--fg-muted)"
                      fontSize="11"
                      fontFamily="var(--font-mono)"
                      letterSpacing="1.6"
                    >
                      CALL_STACK :: RECURSIVE_TRACE
                    </text>

                    {/* Vertical pointer path */}
                    <path
                      ref={scene1ConnectorRef}
                      d="M 116 108 L 116 332"
                      fill="none"
                      stroke="var(--accent)"
                      strokeWidth="1.5"
                      strokeDasharray="4 4"
                    />

                    {[
                      { addr: "0x04", fn: "main()", val: "ret -> 24", y: 92, active: true },
                      { addr: "0x03", fn: "solve(n=4)", val: "4 * solve(3)", y: 162, active: false },
                      { addr: "0x02", fn: "solve(n=3)", val: "3 * solve(2)", y: 232, active: false },
                      { addr: "0x01", fn: "base(n=1)", val: "return 1", y: 302, active: false },
                    ].map((frame, i) => (
                      <g
                        key={frame.addr}
                        ref={(el) => {
                          scene1FramesRef.current[i] = el;
                        }}
                      >
                        <circle
                          cx="116"
                          cy={frame.y + 24}
                          r="4.5"
                          fill={frame.active ? "var(--accent)" : "var(--bg-canvas)"}
                          stroke={frame.active ? "var(--accent)" : "var(--border-strong)"}
                          strokeWidth="1.5"
                        />
                        <rect
                          x="146"
                          y={frame.y}
                          width="420"
                          height="48"
                          fill={frame.active ? "var(--accent-soft)" : "var(--bg-surface)"}
                          stroke={frame.active ? "var(--accent)" : "var(--border-strong)"}
                          strokeWidth={frame.active ? "1.5" : "1"}
                        />
                        <text
                          x="166"
                          y={frame.y + 29}
                          fill={frame.active ? "var(--accent)" : "var(--fg-muted)"}
                          fontSize="12"
                          fontFamily="var(--font-mono)"
                        >
                          {frame.addr}
                        </text>
                        <text
                          x="224"
                          y={frame.y + 29}
                          fill="var(--fg-primary)"
                          fontSize="14"
                          fontWeight="600"
                          fontFamily="var(--font-mono)"
                        >
                          {frame.fn}
                        </text>
                        <text
                          x="546"
                          y={frame.y + 29}
                          textAnchor="end"
                          fill="var(--fg-secondary)"
                          fontSize="12"
                          fontFamily="var(--font-mono)"
                        >
                          {frame.val}
                        </text>
                      </g>
                    ))}
                  </g>

                  {/* SCENE 2: EPHEMERAL SANDBOX ISOLATION */}
                  <g
                    ref={scene2Ref}
                    style={
                      prefersReducedMotion
                        ? { opacity: activeStage === 1 ? 1 : 0 }
                        : undefined
                    }
                  >
                    <text
                      x="54"
                      y="54"
                      fill="var(--fg-muted)"
                      fontSize="11"
                      fontFamily="var(--font-mono)"
                      letterSpacing="1.6"
                    >
                      SANDBOX :: DOCKER_ISOLATION (--net=none)
                    </text>

                    {/* Drawn isolation perimeter */}
                    <rect
                      ref={scene2BoxRef}
                      x="78"
                      y="82"
                      width="484"
                      height="268"
                      fill="var(--bg-surface)"
                      fillOpacity="0.85"
                      stroke="var(--accent)"
                      strokeWidth="1.5"
                    />

                    {/* 4 isolated test suite progress bars */}
                    {[
                      { label: "CASE_01  empty_input", ms: "09 ms", y: 122, w: 360 },
                      { label: "CASE_02  single_node", ms: "11 ms", y: 172, w: 360 },
                      { label: "CASE_03  boundary_max", ms: "13 ms", y: 222, w: 360 },
                      { label: "CASE_04  stress_100k", ms: "18 ms", y: 272, w: 360 },
                    ].map((tc, i) => (
                      <g key={tc.label}>
                        <text
                          x="108"
                          y={tc.y}
                          fill="var(--fg-primary)"
                          fontSize="12"
                          fontFamily="var(--font-mono)"
                        >
                          {tc.label}
                        </text>
                        <text
                          x="532"
                          y={tc.y}
                          textAnchor="end"
                          fill="var(--accent)"
                          fontSize="12"
                          fontFamily="var(--font-mono)"
                        >
                          PASS · {tc.ms}
                        </text>
                        <rect
                          x="108"
                          y={tc.y + 10}
                          width="424"
                          height="5"
                          fill="var(--border)"
                        />
                        <rect
                          ref={(el) => {
                            scene2BarsRef.current[i] = el;
                          }}
                          x="108"
                          y={tc.y + 10}
                          width={tc.w + i * 16}
                          height="5"
                          fill={i === 3 ? "var(--accent)" : "var(--fg-primary)"}
                        />
                      </g>
                    ))}

                    <g ref={scene2BadgeRef}>
                      <rect
                        x="78"
                        y="364"
                        width="484"
                        height="32"
                        fill="var(--accent-soft)"
                        stroke="var(--accent-border)"
                        strokeWidth="1"
                      />
                      <text
                        x="320"
                        y="384"
                        textAnchor="middle"
                        fill="var(--fg-primary)"
                        fontSize="12"
                        fontFamily="var(--font-mono)"
                        letterSpacing="1.4"
                      >
                        EXIT 0 · 0 LEAKS · MEMORY 9.4 MB / 128 MB CAP
                      </text>
                    </g>
                  </g>

                  {/* SCENE 3: BAYESIAN MASTERY CURVE & GATE */}
                  <g
                    ref={scene3Ref}
                    style={
                      prefersReducedMotion
                        ? { opacity: activeStage === 2 ? 1 : 0 }
                        : undefined
                    }
                  >
                    <text
                      x="54"
                      y="54"
                      fill="var(--fg-muted)"
                      fontSize="11"
                      fontFamily="var(--font-mono)"
                      letterSpacing="1.6"
                    >
                      BKT_ENGINE :: POSTERIOR_GATE
                    </text>

                    {/* Axis box */}
                    <line
                      x1="82"
                      y1="88"
                      x2="82"
                      y2="346"
                      stroke="var(--border-strong)"
                      strokeWidth="1"
                    />
                    <line
                      x1="82"
                      y1="346"
                      x2="568"
                      y2="346"
                      stroke="var(--border-strong)"
                      strokeWidth="1"
                    />

                    {/* 80% threshold line */}
                    <line
                      ref={scene3ThresholdRef}
                      x1="82"
                      y1="142"
                      x2="568"
                      y2="142"
                      stroke="var(--accent)"
                      strokeWidth="1.25"
                      strokeDasharray="6 6"
                    />
                    <text
                      x="564"
                      y="132"
                      textAnchor="end"
                      fill="var(--accent)"
                      fontSize="11"
                      fontFamily="var(--font-mono)"
                    >
                      GATE THRESHOLD · 80%
                    </text>

                    {/* Posterior progression curve */}
                    <path
                      ref={scene3CurveRef}
                      d="M 82 312 C 165 304, 195 258, 250 232 C 308 204, 345 178, 405 148 C 460 122, 512 108, 560 102"
                      fill="none"
                      stroke="var(--fg-primary)"
                      strokeWidth="2.5"
                    />

                    {/* 4 solve milestone nodes */}
                    {[
                      { cx: 195, cy: 266, label: "Q1", pct: "42%" },
                      { cx: 298, cy: 208, label: "Q2", pct: "64%" },
                      { cx: 410, cy: 146, label: "Q3", pct: "79%" },
                      { cx: 540, cy: 105, label: "Q4", pct: "91%" },
                    ].map((pt, i) => (
                      <g key={pt.label}>
                        <circle
                          ref={(el) => {
                            scene3NodesRef.current[i] = el;
                          }}
                          cx={pt.cx}
                          cy={pt.cy}
                          r={i === 3 ? 7 : 5.5}
                          fill={i === 3 ? "var(--accent)" : "var(--bg-canvas)"}
                          stroke={i === 3 ? "var(--accent)" : "var(--fg-primary)"}
                          strokeWidth="2"
                        />
                        <text
                          x={pt.cx}
                          y={pt.cy - 14}
                          textAnchor="middle"
                          fill="var(--fg-secondary)"
                          fontSize="11"
                          fontFamily="var(--font-mono)"
                        >
                          {pt.label} · {pt.pct}
                        </text>
                      </g>
                    ))}

                    <text
                      x="325"
                      y="380"
                      textAnchor="middle"
                      fill="var(--fg-secondary)"
                      fontSize="12"
                      fontFamily="var(--font-mono)"
                    >
                      CHAPTER_STATUS :: 4/4 VERIFIED SOLVES → GATE OPEN
                    </text>
                  </g>

                  {/* SCENE 4: SPACED CALIBRATION RETENTION WAVE */}
                  <g
                    ref={scene4Ref}
                    style={
                      prefersReducedMotion
                        ? { opacity: activeStage === 3 ? 1 : 0 }
                        : undefined
                    }
                  >
                    <text
                      x="54"
                      y="54"
                      fill="var(--fg-muted)"
                      fontSize="11"
                      fontFamily="var(--font-mono)"
                      letterSpacing="1.6"
                    >
                      CALIBRATION :: RETENTION_RESURFACING
                    </text>

                    {/* Baseline grid */}
                    <line
                      x1="82"
                      y1="322"
                      x2="568"
                      y2="322"
                      stroke="var(--border-strong)"
                      strokeWidth="1"
                    />

                    {/* Unreviewed decay curve */}
                    <path
                      ref={scene4DecayRef}
                      d="M 94 128 Q 250 220, 558 308"
                      fill="none"
                      stroke="var(--fg-muted)"
                      strokeWidth="1.5"
                      strokeDasharray="5 5"
                    />

                    {/* Spaced calibration boost curve */}
                    <path
                      ref={scene4BoostRef}
                      d="M 94 128 Q 160 176, 206 184 L 214 118 Q 290 154, 356 160 L 364 108 Q 445 128, 506 132 L 514 98 L 560 104"
                      fill="none"
                      stroke="var(--accent)"
                      strokeWidth="2.5"
                    />

                    {[
                      { cx: 214, cy: 118, day: "D+1" },
                      { cx: 364, cy: 108, day: "D+3" },
                      { cx: 514, cy: 98, day: "D+7" },
                    ].map((node, i) => (
                      <g key={node.day}>
                        <circle
                          ref={(el) => {
                            scene4PulseRef.current[i] = el;
                          }}
                          cx={node.cx}
                          cy={node.cy}
                          r="14"
                          fill="var(--accent-soft)"
                          stroke="var(--accent)"
                          strokeWidth="1"
                        />
                        <circle
                          cx={node.cx}
                          cy={node.cy}
                          r="4"
                          fill="var(--accent)"
                        />
                        <text
                          x={node.cx}
                          y="344"
                          textAnchor="middle"
                          fill="var(--fg-secondary)"
                          fontSize="11"
                          fontFamily="var(--font-mono)"
                        >
                          {node.day}
                        </text>
                      </g>
                    ))}

                    <g ref={scene4StampRef}>
                      <rect
                        x="130"
                        y="362"
                        width="380"
                        height="34"
                        fill="var(--bg-surface)"
                        stroke="var(--accent)"
                        strokeWidth="1.25"
                      />
                      <text
                        x="320"
                        y="383"
                        textAnchor="middle"
                        fill="var(--fg-primary)"
                        fontSize="12"
                        fontFamily="var(--font-mono)"
                        letterSpacing="1.3"
                      >
                        STDOUT == EXPECTED · RETENTION LOCKED 96%
                      </text>
                    </g>
                  </g>
                </svg>
              </div>

              {/* Bottom Telemetry Strip */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] px-4 py-2.5 font-mono text-xs text-[var(--fg-secondary)]">
                <span>{currentStage.metricLabel}</span>
                <span className="text-[var(--fg-muted)]">
                  Scroll or select a stage (01–04)
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
