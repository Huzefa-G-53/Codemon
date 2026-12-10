"use client";

import { useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { Layers, Play, RotateCw } from "lucide-react";
import { useMotionPreferences } from "@/components/motion/MotionProvider";
import type {
  CodeStreamSpec,
  ScrollStateRef,
} from "@/components/studio/LaptopCanvas3D";

const LaptopCanvas3D = dynamic(
  () =>
    import("@/components/studio/LaptopCanvas3D").then((mod) => mod.LaptopCanvas3D),
  { ssr: false }
);

gsap.registerPlugin(ScrollTrigger);

const CODE_STREAMS: CodeStreamSpec[] = [
  {
    id: "variables",
    label: "Control Flow",
    file: "main.cpp",
    lines: [
      "int accumulate_even(const vector<int>& nums) {",
      "  int total = 0;",
      "  for (int v : nums) {",
      "    if ((v & 1) == 0) total += v;",
      "  }",
      "  return total;",
      "}",
    ],
    stdout: "PASS 4/4 · 11ms · BKT 87% -> 92%",
  },
  {
    id: "stack",
    label: "Call Stack",
    file: "frames.py",
    lines: [
      "def unwind(frames, depth=0):",
      "    if depth >= len(frames):",
      "        return []",
      "    head = frames[-1 - depth]",
      "    return [head.fn] + unwind(frames, depth + 1)",
    ],
    stdout: "PASS 4/4 · 9ms · Gate Cleared",
  },
  {
    id: "search",
    label: "Binary Search",
    file: "search.cpp",
    lines: [
      "int lower_bound_idx(vector<int>& a, int target) {",
      "  int lo = 0, hi = (int)a.size();",
      "  while (lo < hi) {",
      "    int mid = lo + (hi - lo) / 2;",
      "    a[mid] < target ? lo = mid + 1 : hi = mid;",
      "  }",
      "  return lo;",
      "}",
    ],
    stdout: "PASS 4/4 · 7ms · O(log n) verified",
  },
];

const FLOW_TRACKS = [
  "0x04F2  frame::push(main)  ·  bkt::posterior(0.87)  ·  sandbox::exec(--net=none)  ·  stdout::verified  ·  elo::1420  ·  gate::open  ·  ",
  "int mid = lo + (hi - lo) / 2;  ·  trace::stack_depth(4)  ·  memory::0_leaks  ·  pass_matrix(4/4)  ·  latency::11ms  ·  ",
  "ptr -> *head  ·  invariant::lo <= hi  ·  transfer::verified  ·  calibration::active  ·  delta::+18 Elo  ·  ",
  "0x7FFE  return total;  ·  bkt::threshold(0.80)  ·  container::isolated  ·  audit::clean_compile  ·  streak::14d  ·  ",
  "while (idx >= 0) stack.pop();  ·  stdout_match(true)  ·  bkt_delta(+0.14)  ·  sandbox_exit(0)  ·  ",
];

function pickInitialStreamIndex(chapterSlug?: string): number {
  if (!chapterSlug) return 0;
  if (
    chapterSlug.includes("function") ||
    chapterSlug.includes("recursion") ||
    chapterSlug.includes("stack")
  ) {
    return 1;
  }
  if (
    chapterSlug.includes("search") ||
    chapterSlug.includes("sort") ||
    chapterSlug.includes("array")
  ) {
    return 2;
  }
  return 0;
}

/**
 * Ambient flowing code & telemetry streams placed behind hero sections.
 * Low contrast and edge-masked so foreground typography keeps high legibility.
 */
export function FlowingCodeBackdrop({
  activeLabel,
}: {
  activeLabel?: string;
}) {
  const { prefersReducedMotion } = useMotionPreferences();
  const backdropRef = useRef<HTMLDivElement | null>(null);
  const trackRefs = useRef<Array<HTMLDivElement | null>>([]);
  const safeTag = activeLabel
    ? `active::${activeLabel.toLowerCase()}  ·  `
    : "live::instrument  ·  ";

  // Scrub horizontal scroll-parallax across tracks so scrolling up/down flows code rows visibly
  useEffect(() => {
    if (prefersReducedMotion || !backdropRef.current) return;
    const hostSection = backdropRef.current.closest("section") ?? backdropRef.current;

    const ctx = gsap.context(() => {
      trackRefs.current.forEach((el, idx) => {
        if (!el) return;
        const dir = idx % 2 === 0 ? -1 : 1;
        gsap.fromTo(
          el,
          { x: dir * -28 },
          {
            x: dir * 56,
            ease: "none",
            force3D: true,
            scrollTrigger: {
              trigger: hostSection,
              start: "top bottom",
              end: "bottom top",
              scrub: 0.6,
            },
          },
        );
      });
    }, backdropRef);

    return () => ctx.revert();
  }, [prefersReducedMotion]);

  return (
    <div
      ref={backdropRef}
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 overflow-hidden select-none"
    >
      <div
        className="flex h-full flex-col justify-between py-10 opacity-[0.20]"
        style={{
          maskImage:
            "radial-gradient(ellipse 95% 84% at 58% 48%, rgba(0,0,0,1) 20%, rgba(0,0,0,0.22) 72%, transparent 100%)",
          WebkitMaskImage:
            "radial-gradient(ellipse 95% 84% at 58% 48%, rgba(0,0,0,1) 20%, rgba(0,0,0,0.22) 72%, transparent 100%)",
        }}
      >
        {FLOW_TRACKS.map((line, rowIdx) => {
          const reverse = rowIdx % 2 === 1;
          const duration = 36 + rowIdx * 9;
          return (
            <div
              key={rowIdx}
              ref={(el) => {
                trackRefs.current[rowIdx] = el;
              }}
              className="w-full overflow-hidden whitespace-nowrap will-change-transform"
            >
              <div
                className="inline-flex font-mono text-sm tracking-[0.05em] text-[var(--fg-secondary)] will-change-transform"
                style={{
                  animation: prefersReducedMotion
                    ? undefined
                    : `${reverse ? "codemon-flow-right" : "codemon-flow-left"} ${duration}s linear infinite`,
                }}
              >
                <span className="pr-12">
                  {line}
                  <span className="text-[var(--accent)]">{safeTag}</span>
                </span>
                <span className="pr-12" aria-hidden="true">
                  {line}
                  <span className="text-[var(--accent)]">{safeTag}</span>
                </span>
              </div>
            </div>
          );
        })}
      </div>

      {/* Subtle directional readability scrim under left editorial column */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "linear-gradient(96deg, var(--bg-canvas) 0%, color-mix(in srgb, var(--bg-canvas) 0%, transparent) 66%)",
        }}
      />
    </div>
  );
}

interface InteractiveCodeLaptopProps {
  chapterSlug?: string;
  className?: string;
}

/**
 * Interactive 3D CNC Coding Laptop Instrument powered by WebGL + spring damping:
 * - Physical beveled unibody aluminum chassis, recessed keycaps that depress as it types,
 *   machined barrel hinge, Retina CanvasTexture code OLED, and rear CODEMON engraving
 * - Drag to orbit with smooth inertial coasting, or click "Spin 360°"
 * - Click screen or "Slide Lid On/Off" to glide the magnetic anodized shutter cleanly
 * - Scrolls smoothly in sync with Lenis + GSAP ScrollTrigger
 */
export function InteractiveCodeLaptop({
  chapterSlug,
  className = "",
}: InteractiveCodeLaptopProps) {
  const { prefersReducedMotion, isTouchDevice } = useMotionPreferences();
  const rootRef = useRef<HTMLDivElement | null>(null);

  const [streamIdx, setStreamIdx] = useState(() =>
    pickInitialStreamIndex(chapterSlug),
  );
  const [lidShieldOn, setLidShieldOn] = useState(false);
  const [hingeOpen, setHingeOpen] = useState(true);
  const [spinNonce, setSpinNonce] = useState(0);

  const scrollStateRef = useRef<ScrollStateRef>({
    progress: 0,
    slideX: 0,
    rotY: 0,
    hingeDeltaRad: 0,
  });

  const stream = CODE_STREAMS[streamIdx] ?? CODE_STREAMS[0];

  // Scroll-driven 3D translation, rotation, and subtle clamshell hinge articulation
  useEffect(() => {
    if (prefersReducedMotion || !rootRef.current) return;
    const triggerEl = rootRef.current.closest("section") ?? rootRef.current;

    const ctx = gsap.context(() => {
      ScrollTrigger.create({
        trigger: triggerEl,
        start: "top top",
        end: "bottom top",
        scrub: 0.4,
        onUpdate: (self) => {
          const p = self.progress;
          scrollStateRef.current.progress = p;
          scrollStateRef.current.slideX = p * 0.34;
          scrollStateRef.current.rotY = p * 0.62;
          scrollStateRef.current.hingeDeltaRad = p * 0.62;
        },
      });
    }, rootRef);

    return () => ctx.revert();
  }, [prefersReducedMotion]);

  return (
    <div
      ref={rootRef}
      className={`relative flex flex-col items-center ${className}`}
    >
      <LaptopCanvas3D
        stream={stream}
        lidShieldOn={lidShieldOn}
        hingeOpen={hingeOpen}
        spinNonce={spinNonce}
        prefersReducedMotion={prefersReducedMotion}
        isTouchDevice={isTouchDevice}
        scrollStateRef={scrollStateRef}
        onToggleShield={() => setLidShieldOn((prev) => !prev)}
      />

      {/* Tactile Interactive Laptop Control Bar */}
      <div className="relative z-10 mt-1.5 flex max-w-full flex-wrap items-center justify-center gap-x-2 gap-y-1 border border-[var(--border)] bg-[var(--bg-canvas)]/92 px-3 py-1.5 backdrop-blur-sm sm:gap-x-1.5">
        <button
          type="button"
          onClick={() => setLidShieldOn((prev) => !prev)}
          className="inline-flex cursor-pointer items-center gap-1.5 px-2.5 py-1.5 text-[13px] font-medium text-[var(--fg-primary)] transition-colors hover:text-[var(--accent)] sm:text-sm"
        >
          <Layers className="h-3.5 w-3.5" />
          {lidShieldOn ? "Slide Lid Off" : "Slide Lid On"}
        </button>
        <span className="hidden h-4 w-[1px] bg-[var(--border)] sm:inline" />
        <button
          type="button"
          onClick={() => setHingeOpen((prev) => !prev)}
          className="cursor-pointer px-2.5 py-1.5 text-[13px] font-medium text-[var(--fg-secondary)] transition-colors hover:text-[var(--fg-primary)] sm:text-sm"
        >
          {hingeOpen ? "Close Hinge" : "Open Hinge"}
        </button>
        <span className="hidden h-4 w-[1px] bg-[var(--border)] sm:inline" />
        <button
          type="button"
          onClick={() => setSpinNonce((n) => n + 1)}
          className="inline-flex cursor-pointer items-center gap-1 px-2.5 py-1.5 text-[13px] font-medium text-[var(--fg-secondary)] transition-colors hover:text-[var(--fg-primary)] sm:text-sm"
        >
          <RotateCw className="h-3.5 w-3.5" />
          Spin 360°
        </button>
        <span className="hidden h-4 w-[1px] bg-[var(--border)] sm:inline" />
        <button
          type="button"
          onClick={() =>
            setStreamIdx((prev) => (prev + 1) % CODE_STREAMS.length)
          }
          className="inline-flex cursor-pointer items-center gap-1 px-2.5 py-1.5 text-[13px] font-medium text-[var(--accent)] transition-opacity hover:opacity-80 sm:text-sm"
        >
          <Play className="h-3.5 w-3.5" />
          {stream.label}
        </button>
      </div>
    </div>
  );
}
