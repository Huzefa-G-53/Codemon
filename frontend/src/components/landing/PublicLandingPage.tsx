"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight, Menu, Minus, Plus, X } from "lucide-react";
import { Button } from "@/components/ui/ds";
import { Modal } from "@/components/ui/Modal";
import { ScrollFlow } from "@/components/motion/ScrollFlow";
import { ScrollProgressRail } from "@/components/motion/ScrollProgressRail";
import { KineticScrollMarquee } from "@/components/motion/KineticScrollMarquee";
import { ScrollMotionShowcase } from "@/components/motion/ScrollMotionShowcase";
import { ScrollTextSweep } from "@/components/motion/ScrollTextSweep";
import { SplitText } from "@/components/ui/SplitText";
import { EditorialFooter } from "@/components/ui/EditorialFooter";
import {
  FlowingCodeBackdrop,
  InteractiveCodeLaptop,
} from "@/components/studio/InteractiveCodeLaptop";

const ENGINE_STEPS = [
  {
    code: "00",
    keyword: "Diagnose",
    metric: "P(L0) = 0.20",
    summary: "Baseline your grasp or jump straight into the recommended chapter.",
  },
  {
    code: "01",
    keyword: "Teach",
    metric: "Beats 01–05",
    summary: "Step through short lesson beats paired with live stack and memory traces.",
  },
  {
    code: "02",
    keyword: "Practice",
    metric: "Q1 → Q4",
    summary: "Solve four distinct problems inside an isolated Python 3.12 container.",
  },
  {
    code: "03",
    keyword: "Prove",
    metric: "≥80% + 4/4",
    summary: "Clear the two-part gate: 80% BKT probability and four verified solves.",
  },
  {
    code: "04",
    keyword: "Resurface",
    metric: "3 / day",
    summary: "Predict exact stdout on fresh inputs before retention decays.",
  },
];

const INTERACTIVE_MODES = [
  {
    id: "learn",
    label: "Learn Mode",
    tag: "01",
    headline: "Inspect memory before writing syntax.",
    windowTitle: "workspace / arrays-memory-layout",
    lines: [
      "01  def shift_left(arr):",
      "02      first = arr[0]",
      "03      for i in range(len(arr) - 1):",
      "04          arr[i] = arr[i + 1]",
      "05      arr[-1] = first",
      "06      return arr",
    ],
    footerLeft: "Beat 02 / 04",
    footerRight: "Mastery 64%",
  },
  {
    id: "practice",
    label: "Practice Q1–Q4",
    tag: "02",
    headline: "Four problems. Isolated container.",
    windowTitle: "sandbox / python 3.12",
    lines: [
      "$ run test_suite.py --isolated",
      "PASS  case_01_empty_slice       11 ms",
      "PASS  case_02_single_element    12 ms",
      "PASS  case_03_boundary_overflow 14 ms",
      "PASS  case_04_large_contiguous  19 ms",
      "VERDICT: 4/4 passed · BKT +18%",
    ],
    footerLeft: "Sandbox ready",
    footerRight: "3 / 4 solved",
  },
  {
    id: "calibration",
    label: "Daily Calibration",
    tag: "03",
    headline: "Predict the exact stdout.",
    windowTitle: "calibration / 02 of 03",
    lines: [
      "x = [1, 2, 3]",
      "y = x",
      "y.append(4)",
      "print(len(x), x[-1])",
      "",
      "> Prediction: 4 4",
    ],
    footerLeft: "0 Elo risk",
    footerRight: "Retention +14%",
  },
  {
    id: "tree",
    label: "Skill Graph",
    tag: "04",
    headline: "Twenty-two chapters by prerequisite.",
    windowTitle: "skill-tree / 22 nodes",
    lines: [
      "●  Variables & Control Flow       94%  MASTERED",
      "●  Arrays & Contiguous Memory     86%  MASTERED",
      "◐  Functions & Call Stack         62%  ACTIVE",
      "○  Recursion & Base Cases          0%  AVAILABLE",
      "○  Hash Tables                     0%  LOCKED",
      "○  Graph Traversal (BFS / DFS)     0%  LOCKED",
    ],
    footerLeft: "Prerequisites enforced",
    footerRight: "2 / 22 mastered",
  },
];

const ARCHITECTURE_LAYERS = [
  { code: "L01", name: "Editor & Trace Client", spec: "Next.js · Monaco" },
  { code: "L02", name: "Adaptive Orchestrator", spec: "FastAPI · REST + SSE" },
  { code: "L03", name: "Ephemeral Sandbox", spec: "Docker · --net=none" },
  { code: "L04", name: "BKT & Elo Ledger", spec: "PostgreSQL" },
];

const FAQ_TABS: Record<string, Array<{ q: string; a: string }>> = {
  Engine: [
    {
      q: "How is mastery calculated?",
      a: "Codemon uses Bayesian Knowledge Tracing (BKT) based on verified runs, hints used, and calibration answers. Mastering a chapter requires at least 80% BKT and 4 distinct solved problems.",
    },
    {
      q: "Why does daily calibration ask for exact stdout?",
      a: "Predicting stdout on fresh inputs checks whether you can mentally trace variables, references, and control flow without guessing.",
    },
    {
      q: "Can I test out of chapters I already know?",
      a: "Yes. Any available node in the Skill Tree offers a Diagnostic Test-Out.",
    },
  ],
  Sandbox: [
    {
      q: "How is my code executed?",
      a: "Every run executes inside an isolated, short-lived Docker container with strict memory, CPU, and timeout limits and zero network access.",
    },
    {
      q: "What if the sandbox is temporarily offline?",
      a: "The top bar shows live sandbox health. You can still read lessons, inspect traces, and review analytics while execution is paused.",
    },
  ],
  Curriculum: [
    {
      q: "How many chapters are included?",
      a: "Twenty-two structured chapters from Variables & Control Flow through Graphs, plus 250 DSA practice problems in the Arena.",
    },
    {
      q: "Does AI Mentor give away answers?",
      a: "No. It uses a three-step Socratic hint ladder and tracks recurring fault patterns.",
    },
  ],
};

export function PublicLandingPage() {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [activeModeId, setActiveModeId] = useState(INTERACTIVE_MODES[0].id);
  const [infoModal, setInfoModal] = useState<null | "engine" | "architecture" | "faq">(null);
  const [faqTab, setFaqTab] = useState<string>("Engine");
  const [openFaqIdx, setOpenFaqIdx] = useState<number>(0);

  const currentMode =
    INTERACTIVE_MODES.find((m) => m.id === activeModeId) ?? INTERACTIVE_MODES[0];
  const currentFaqs = FAQ_TABS[faqTab] ?? [];

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--fg-primary)]">
      <ScrollProgressRail />
      {/* Minimal Fixed Header */}
      <header className="sticky top-0 z-40 border-b border-[var(--border)] bg-[var(--bg-canvas)]/95 backdrop-blur-md">
        <div className="editorial-shell flex h-16 items-center justify-between gap-4">
          <Link
            href="/"
            className="text-[15px] font-semibold tracking-[-0.03em] text-[var(--fg-primary)]"
          >
            CODEMON
          </Link>

          <nav aria-label="Landing navigation" className="hidden items-center gap-7 md:flex">
            <button
              type="button"
              onClick={() => setInfoModal("engine")}
              className="editorial-link cursor-pointer text-sm text-[var(--fg-secondary)]"
            >
              How it works
            </button>
            <button
              type="button"
              onClick={() => setInfoModal("architecture")}
              className="editorial-link cursor-pointer text-sm text-[var(--fg-secondary)]"
            >
              Architecture
            </button>
            <button
              type="button"
              onClick={() => setInfoModal("faq")}
              className="editorial-link cursor-pointer text-sm text-[var(--fg-secondary)]"
            >
              FAQ
            </button>
          </nav>

          <div className="hidden items-center gap-5 md:flex">
            <Link
              href="/login"
              className="editorial-link text-sm text-[var(--fg-secondary)]"
            >
              Sign in
            </Link>
            <Link href="/login">
              <Button variant="primary" size="sm">
                Start training
              </Button>
            </Link>
          </div>

          <button
            type="button"
            aria-label={mobileMenuOpen ? "Close menu" : "Open menu"}
            onClick={() => setMobileMenuOpen((v) => !v)}
            className="cursor-pointer p-1 text-[var(--fg-primary)] md:hidden"
          >
            {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>
      </header>

      {/* Mobile menu */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-30 flex flex-col justify-between bg-[var(--bg-canvas)] px-6 pt-24 pb-10 text-[var(--fg-primary)] md:hidden">
          <nav className="flex flex-col gap-5 text-2xl font-medium tracking-[-0.02em]">
            <button
              type="button"
              onClick={() => {
                setMobileMenuOpen(false);
                setInfoModal("engine");
              }}
              className="border-b border-[var(--border)] pb-4 text-left"
            >
              How it works
            </button>
            <button
              type="button"
              onClick={() => {
                setMobileMenuOpen(false);
                setInfoModal("architecture");
              }}
              className="border-b border-[var(--border)] pb-4 text-left"
            >
              Architecture
            </button>
            <button
              type="button"
              onClick={() => {
                setMobileMenuOpen(false);
                setInfoModal("faq");
              }}
              className="border-b border-[var(--border)] pb-4 text-left"
            >
              FAQ
            </button>
          </nav>
          <Link href="/login" onClick={() => setMobileMenuOpen(false)}>
            <Button variant="primary" size="lg" className="w-full">
              Start training
            </Button>
          </Link>
        </div>
      )}

      <main>
        {/* 1. HERO WITH FLOWING CODE BACKDROP & INTERACTIVE 3D LAPTOP */}
        <section className="relative overflow-hidden border-b border-[var(--border)] py-16 sm:py-24">
          <FlowingCodeBackdrop activeLabel="variables · stack · search" />

          <div className="editorial-shell relative z-10 space-y-14">
            <div className="grid grid-cols-1 gap-14 lg:grid-cols-12 lg:items-center lg:gap-10">
              <ScrollFlow variant="column-up" intensity={0.8} className="lg:col-span-6">
                <p className="text-sm font-medium text-[var(--fg-secondary)]">
                  22 Chapters · 250 DSA Drills
                </p>
                <SplitText
                  as="h1"
                  text="Code until it stays."
                  className="mt-4 font-normal leading-[0.98] tracking-[-0.04em] text-[var(--fg-primary)]"
                  style={{ fontSize: "clamp(2.8rem, 6.2vw, 5.4rem)" }}
                />
                <p className="mt-5 max-w-md text-base leading-[1.65] text-[var(--fg-secondary)] sm:text-[17px]">
                  Adaptive CS practice with isolated sandboxes and daily stdout verification.
                </p>
                <div className="mt-8 flex flex-wrap items-center gap-4">
                  <Link href="/login">
                    <Button
                      variant="primary"
                      size="lg"
                      iconRight={<ArrowRight className="arrow-nudge h-4 w-4" />}
                    >
                      Start training
                    </Button>
                  </Link>
                  <Button
                    variant="secondary"
                    size="lg"
                    onClick={() => setInfoModal("engine")}
                  >
                    How it works
                  </Button>
                </div>
              </ScrollFlow>

              <ScrollFlow variant="column-down" intensity={0.75} className="lg:col-span-6">
                <InteractiveCodeLaptop />
              </ScrollFlow>
            </div>

            {/* Clean monochrome sandbox preview */}
            <ScrollFlow variant="card" intensity={0.75} className="grid grid-cols-1 divide-y divide-[var(--border)] border border-[var(--border)] bg-[var(--bg-surface)] md:grid-cols-12 md:divide-x md:divide-y-0">
              <div className="flex flex-col justify-between p-6 md:col-span-4">
                <div>
                  <p className="text-sm font-medium text-[var(--fg-secondary)]">
                    Chapter 03 · Q2 of 4
                  </p>
                  <h2 className="mt-2 text-xl font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
                    Trace Call Stack Frames
                  </h2>
                  <p className="mt-2 text-[15px] leading-relaxed text-[var(--fg-secondary)]">
                    Unwind frames iteratively without mutating the caller buffer.
                  </p>
                </div>
                <div className="mt-6 flex items-center justify-between border-t border-[var(--border)] pt-3 text-sm text-[var(--fg-secondary)]">
                  <span>BKT 74% → 84%</span>
                  <span className="text-[var(--fg-primary)]">● Sandbox ready</span>
                </div>
              </div>

              <div className="flex flex-col justify-between bg-[var(--bg-code)] p-6 font-mono text-[13.5px] leading-7 text-[#f5f4f0] md:col-span-5">
                <pre className="overflow-x-auto">
{`def unwind_frames(stack, limit):
    result = []
    idx = len(stack) - 1
    while idx >= 0 and len(result) < limit:
        result.append(stack[idx]["fn"])
        idx -= 1
    return result`}
                </pre>
                <div className="mt-4 flex items-center justify-between border-t border-white/15 pt-3 text-[13px] text-[#d4d2ca]">
                  <span>solution.py</span>
                  <span>14 ms · 9.2 MB</span>
                </div>
              </div>

              <div className="flex flex-col justify-between p-6 font-mono text-[13.5px] md:col-span-3">
                <div className="space-y-2.5">
                  <p className="font-sans text-sm font-medium text-[var(--fg-secondary)]">
                    Test Output
                  </p>
                  {[
                    "01 empty_stack",
                    "02 single_frame",
                    "03 depth_cap",
                    "04 immutability",
                  ].map((tc) => (
                    <div key={tc} className="flex justify-between text-[var(--fg-primary)]">
                      <span>{tc}</span>
                      <span>PASS</span>
                    </div>
                  ))}
                </div>
                <div className="mt-4 border-t border-[var(--border)] pt-3 font-sans text-sm font-medium text-[var(--accent)]">
                  Gate cleared · 4/4 solved
                </div>
              </div>
            </ScrollFlow>
          </div>
        </section>

        {/* 1B. COUNTER-SCROLLING KINETIC TYPOGRAPHY & TELEMETRY RIBBON */}
        <KineticScrollMarquee />

        {/* 1C. PINNED SCROLL-SCRUBBED MOTION GRAPHICS STORYBOARD */}
        <ScrollMotionShowcase />

        {/* 2. METHOD TRIPTYCH */}
        <section className="band-light border-b border-[var(--border)] bg-[var(--bg-canvas)] py-20 text-[var(--fg-primary)] sm:py-28">
          <div className="editorial-shell">
            <ScrollFlow variant="headline" intensity={0.8}>
              <div className="flex flex-wrap items-end justify-between gap-4">
                <SplitText
                  as="h2"
                  trigger="inView"
                  text="Learn. Prove. Retain."
                  className="font-normal leading-[1.06] tracking-[-0.03em]"
                  style={{ fontSize: "clamp(1.75rem, 3.6vw, 3rem)" }}
                />
                <button
                  type="button"
                  onClick={() => setInfoModal("engine")}
                  className="editorial-link cursor-pointer text-sm font-medium text-[var(--accent)]"
                >
                  See 5-step engine →
                </button>
              </div>
            </ScrollFlow>

            <div className="mt-12 divide-y divide-[var(--border)] border-y border-[var(--border)]">
              {[
                {
                  num: "01",
                  verb: "Learn",
                  claim: "Short lesson beats and live memory traces replace passive video queues.",
                },
                {
                  num: "02",
                  verb: "Prove",
                  claim: "Four distinct problems per chapter executed in an isolated container.",
                },
                {
                  num: "03",
                  verb: "Retain",
                  claim: "Three daily stdout predictions scheduled before memory decays.",
                },
              ].map((item, idx) => (
                <ScrollFlow
                  key={item.num}
                  variant={idx % 2 === 0 ? "drift-left" : "drift-right"}
                  intensity={0.45}
                >
                  <div
                    className="editorial-row grid grid-cols-1 gap-3 py-8 sm:grid-cols-12 sm:items-baseline sm:py-10"
                  >
                    <span className="text-sm font-medium text-[var(--fg-secondary)] sm:col-span-2">
                      {item.num}
                    </span>
                    <h3 className="text-2xl font-normal tracking-[-0.025em] sm:col-span-4">
                      {item.verb}
                    </h3>
                    <p className="max-w-md text-[15px] leading-relaxed text-[var(--fg-secondary)] sm:col-span-6 sm:text-[17px]">
                      {item.claim}
                    </p>
                  </div>
                </ScrollFlow>
              ))}
            </div>
          </div>
        </section>

        {/* 3. INTERACTIVE MODES */}
        <section className="border-b border-[var(--border)] bg-[var(--bg-canvas)] py-20 sm:py-28">
          <div className="editorial-shell">
            <div className="grid grid-cols-1 gap-10 lg:grid-cols-12">
              <ScrollFlow variant="column-up" intensity={0.75} className="lg:col-span-5">
                <p className="text-sm font-medium text-[var(--fg-secondary)]">
                  Surfaces
                </p>
                <h2
                  className="mt-3 font-normal leading-[1.06] tracking-[-0.03em]"
                  style={{ fontSize: "clamp(1.75rem, 3.4vw, 2.8rem)" }}
                >
                  Four focused modes.
                </h2>

                <div className="mt-8 divide-y divide-[var(--border)] border-y border-[var(--border)]">
                  {INTERACTIVE_MODES.map((mode) => {
                    const selected = mode.id === currentMode.id;
                    return (
                      <button
                        key={mode.id}
                        type="button"
                        onClick={() => setActiveModeId(mode.id)}
                        className="editorial-row flex w-full cursor-pointer items-baseline justify-between py-4 text-left"
                      >
                        <span className="flex items-baseline gap-4">
                          <span
                            className={`text-sm font-medium tabular-nums ${
                              selected ? "text-[var(--accent)]" : "text-[var(--fg-secondary)]"
                            }`}
                          >
                            {mode.tag}
                          </span>
                          <span
                            className={`text-[17px] ${
                              selected
                                ? "font-medium text-[var(--fg-primary)]"
                                : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                            }`}
                          >
                            {mode.label}
                          </span>
                        </span>
                        <ArrowRight
                          className={`h-4 w-4 transition-transform ${
                            selected
                              ? "translate-x-0 text-[var(--accent)]"
                              : "-translate-x-1 text-transparent"
                          }`}
                        />
                      </button>
                    );
                  })}
                </div>
              </ScrollFlow>

              <ScrollFlow variant="column-down" intensity={0.75} className="lg:col-span-7">
                <div className="border border-[var(--border-strong)] bg-[var(--bg-surface)]">
                  <div className="flex items-center justify-between gap-4 border-b border-[var(--border)] px-5 py-3.5 text-sm text-[var(--fg-secondary)]">
                    <span className="truncate font-mono">{currentMode.windowTitle}</span>
                    <span className="shrink-0 tabular-nums">{currentMode.tag} / 04</span>
                  </div>
                  <div className="p-6 sm:p-8">
                    <h3 className="text-xl font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
                      {currentMode.headline}
                    </h3>
                    <pre className="mt-5 overflow-x-auto border border-[var(--border)] bg-[var(--bg-code)] p-5 font-mono text-[13.5px] leading-7 text-[#f5f4f0]">
                      {currentMode.lines.join("\n")}
                    </pre>
                  </div>
                  <div className="flex items-center justify-between gap-4 border-t border-[var(--border)] px-5 py-3.5 text-sm text-[var(--fg-secondary)]">
                    <span className="truncate">{currentMode.footerLeft}</span>
                    <span className="shrink-0 font-medium text-[var(--fg-primary)]">
                      {currentMode.footerRight}
                    </span>
                  </div>
                </div>
              </ScrollFlow>
            </div>
          </div>
        </section>

        {/* 3B. SCROLL-SCRUBBED EDITORIAL TEXT SWEEP + VECTOR RETICLE */}
        <ScrollTextSweep
          eyebrow="Retention Architecture"
          statement="Passive tutorials fade in days. Active memory traces, isolated container runs, and daily stdout calibration stay for good."
          accentWords={["isolated", "daily", "stay"]}
          caption="Built around Bayesian Knowledge Tracing and deterministic sandbox execution across 22 progressive chapters."
        />

        {/* 4. FINAL CTA */}
        <section className="py-20 sm:py-28">
          <div className="editorial-shell flex flex-col items-start justify-between gap-8 lg:flex-row lg:items-end">
            <ScrollFlow variant="column-up" intensity={0.65}>
              <p className="text-sm font-medium text-[var(--fg-secondary)]">
                Boss Arena · Skill Tree · Analytics
              </p>
              <h2
                className="mt-3 font-normal leading-[1.02] tracking-[-0.035em]"
                style={{ fontSize: "clamp(2rem, 4.6vw, 3.8rem)" }}
              >
                Start your first chapter.
              </h2>
            </ScrollFlow>
            <ScrollFlow variant="column-down" intensity={0.65} className="flex flex-wrap items-center gap-4">
              <Button
                variant="secondary"
                size="lg"
                onClick={() => setInfoModal("faq")}
              >
                Read FAQ
              </Button>
              <Link href="/login">
                <Button
                  variant="primary"
                  size="lg"
                  iconRight={<ArrowRight className="arrow-nudge h-4 w-4" />}
                >
                  Start training
                </Button>
              </Link>
            </ScrollFlow>
          </div>
        </section>
      </main>

      {/* POPUP: ADAPTIVE ENGINE */}
      <Modal
        open={infoModal === "engine"}
        onClose={() => setInfoModal(null)}
        title="How Codemon Works"
        subtitle="Five stages from baseline diagnosis to daily retention."
        maxWidthClass="max-w-3xl"
      >
        <div className="divide-y divide-[var(--border)]">
          {ENGINE_STEPS.map((step) => (
            <div key={step.code} className="grid grid-cols-1 gap-2 py-4 sm:grid-cols-12 sm:items-baseline">
              <span className="text-sm font-medium tabular-nums text-[var(--accent)] sm:col-span-2">
                {step.code}
              </span>
              <div className="sm:col-span-3">
                <p className="text-[15px] font-medium text-[var(--fg-primary)]">{step.keyword}</p>
                <p className="text-sm text-[var(--fg-secondary)]">{step.metric}</p>
              </div>
              <p className="text-[15px] leading-relaxed text-[var(--fg-secondary)] sm:col-span-7">
                {step.summary}
              </p>
            </div>
          ))}
        </div>
      </Modal>

      {/* POPUP: ARCHITECTURE */}
      <Modal
        open={infoModal === "architecture"}
        onClose={() => setInfoModal(null)}
        title="System Architecture"
        subtitle="Isolated execution pipeline and knowledge ledger."
        maxWidthClass="max-w-2xl"
      >
        <div className="space-y-3">
          {ARCHITECTURE_LAYERS.map((layer) => (
            <div
              key={layer.code}
              className="flex items-center justify-between border border-[var(--border)] bg-[var(--bg-canvas)] px-4 py-3.5"
            >
              <div className="flex items-center gap-3">
                <span className="text-sm font-medium tabular-nums text-[var(--accent)]">
                  {layer.code}
                </span>
                <span className="text-[15px] font-medium text-[var(--fg-primary)]">
                  {layer.name}
                </span>
              </div>
              <span className="text-sm text-[var(--fg-secondary)]">{layer.spec}</span>
            </div>
          ))}
        </div>
      </Modal>

      {/* POPUP: FAQ */}
      <Modal
        open={infoModal === "faq"}
        onClose={() => setInfoModal(null)}
        title="Frequently Asked Questions"
        maxWidthClass="max-w-3xl"
      >
        <div className="space-y-6">
          <div role="tablist" aria-label="FAQ categories" className="flex flex-wrap gap-2">
            {Object.keys(FAQ_TABS).map((tab) => {
              const active = tab === faqTab;
              return (
                <button
                  key={tab}
                  role="tab"
                  aria-selected={active}
                  type="button"
                  onClick={() => {
                    setFaqTab(tab);
                    setOpenFaqIdx(0);
                  }}
                  className={`cursor-pointer border px-3.5 py-2 text-sm font-medium transition-colors ${
                    active
                      ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                      : "border-[var(--border)] text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                  }`}
                >
                  {tab}
                </button>
              );
            })}
          </div>

          <div className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
            {currentFaqs.map((item, idx) => {
              const open = openFaqIdx === idx;
              return (
                <div key={item.q} className="py-4">
                  <button
                    type="button"
                    aria-expanded={open}
                    onClick={() => setOpenFaqIdx(open ? -1 : idx)}
                    className="flex w-full cursor-pointer items-center justify-between gap-4 text-left"
                  >
                    <span className="text-sm font-medium text-[var(--fg-primary)]">
                      {item.q}
                    </span>
                    {open ? (
                      <Minus className="h-4 w-4 shrink-0 text-[var(--fg-secondary)]" />
                    ) : (
                      <Plus className="h-4 w-4 shrink-0 text-[var(--fg-secondary)]" />
                    )}
                  </button>
                  {open && (
                    <p className="mt-3 text-sm leading-relaxed text-[var(--fg-secondary)]">
                      {item.a}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </Modal>

      <EditorialFooter showPublicLinks />
    </div>
  );
}
