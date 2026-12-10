"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  Check,
  GitBranch,
  Maximize2,
  Minimize2,
  Moon,
  MoreHorizontal,
  Play,
  PlaySquare,
  RotateCcw,
  Send,
  Sun,
  Swords,
} from "lucide-react";
import { Chip, MasteryGateMeter } from "@/components/ui/ds";
import { useThemeStore } from "@/store/useThemeStore";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import { MOTION_DURATIONS, MOTION_EASINGS } from "@/components/motion/tokens";
import type { PedagogyStrategy, WorkspaceStage } from "@/types/workspace";

const PEDAGOGY_LABELS: Record<PedagogyStrategy, string> = {
  analogy_first: "Analogy First",
  step_trace: "Step Trace",
  socratic_hint: "Socratic Hint",
};

function ProgressRing({ percent }: { percent: number }) {
  const clamped = Math.max(0, Math.min(100, percent));
  const radius = 9;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (clamped / 100) * circumference;

  return (
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true" className="-rotate-90">
      <circle
        cx="11"
        cy="11"
        r={radius}
        fill="none"
        stroke="var(--bg-elevated)"
        strokeWidth="2.25"
      />
      <circle
        cx="11"
        cy="11"
        r={radius}
        fill="none"
        stroke="var(--accent)"
        strokeWidth="2.25"
        strokeLinecap="round"
        strokeDasharray={circumference}
        strokeDashoffset={offset}
        style={{ transition: "stroke-dashoffset 300ms ease" }}
      />
    </svg>
  );
}

export function WorkspaceHeader({
  isFocusMode = false,
  onToggleFocusMode,
}: {
  isFocusMode?: boolean;
  onToggleFocusMode?: () => void;
} = {}) {
  const [showTelemetry, setShowTelemetry] = useState(false);
  const [showMoreMenu, setShowMoreMenu] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const telemetryRef = useRef<HTMLDivElement | null>(null);
  const moreRef = useRef<HTMLDivElement | null>(null);

  const theme = useThemeStore((s) => s.theme);
  const toggleTheme = useThemeStore((s) => s.toggleTheme);

  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const conceptData = useWorkspaceStore((s) => s.conceptData);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const solvedQuestionIds = useWorkspaceStore((s) => s.solvedQuestionIds);
  const cognitiveState = useWorkspaceStore((s) => s.cognitiveState);
  const isVideoPipOpen = useWorkspaceStore((s) => s.isVideoPipOpen);
  const isRunning = useWorkspaceStore((s) => s.isRunning);
  const isSubmitting = useWorkspaceStore((s) => s.isSubmitting);

  const setStage = useWorkspaceStore((s) => s.setStage);
  const toggleVideoPip = useWorkspaceStore((s) => s.toggleVideoPip);
  const resetStarterCode = useWorkspaceStore((s) => s.resetStarterCode);
  const runScratchpad = useWorkspaceStore((s) => s.runScratchpad);
  const submitSolution = useWorkspaceStore((s) => s.submitSolution);

  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
  const effectiveMastery =
    cognitiveState?.effective_mastery ?? cognitiveState?.p_mastery ?? 0.25;
  const masteryPct = Math.round(effectiveMastery * 100);
  const pedagogy = cognitiveState?.preferred_pedagogy ?? "analogy_first";
  const validAttempts = cognitiveState?.valid_attempts_count ?? 0;
  const transferPasses = cognitiveState?.transfer_passes_count ?? 0;
  const needsCalibration = Boolean(cognitiveState?.needs_calibration);

  useEffect(() => {
    if (!showTelemetry && !showMoreMenu) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setShowTelemetry(false);
        setShowMoreMenu(false);
      }
    };
    const onMouseDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (telemetryRef.current && !telemetryRef.current.contains(target)) {
        setShowTelemetry(false);
      }
      if (moreRef.current && !moreRef.current.contains(target)) {
        setShowMoreMenu(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("mousedown", onMouseDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("mousedown", onMouseDown);
    };
  }, [showTelemetry, showMoreMenu]);

  useEffect(() => {
    if (!confirmReset) return;
    const timer = window.setTimeout(() => setConfirmReset(false), 3000);
    return () => window.clearTimeout(timer);
  }, [confirmReset]);

  const handleResetClick = () => {
    if (!confirmReset) {
      setConfirmReset(true);
      return;
    }
    resetStarterCode();
    setConfirmReset(false);
    setShowMoreMenu(false);
  };

  return (
    <header className="relative flex h-14 shrink-0 items-center justify-between gap-4 border-b border-[var(--border)] bg-[var(--bg-canvas)] px-4 sm:px-6">
      {/* Left Zone: Back + Breadcrumb Title */}
      <div className="flex min-w-0 items-center gap-2.5">
        <Link
          href="/studio"
          className="inline-flex shrink-0 items-center gap-1.5 rounded-[6px] px-2 py-1 text-[14px] text-[var(--fg-secondary)] transition-colors hover:bg-[var(--bg-surface)] hover:text-[var(--fg-primary)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
        >
          <ArrowLeft className="h-4 w-4" strokeWidth={1.6} />
          <span className="hidden sm:inline">Studio</span>
        </Link>

        <span aria-hidden="true" className="text-[var(--fg-muted)]">
          /
        </span>

        <h1 className="max-w-[160px] truncate text-[14px] font-medium text-[var(--fg-primary)] sm:max-w-[280px]">
          {conceptData?.title ?? "Loading chapter…"}
        </h1>
      </div>

      {/* Center Zone: Learn / Practice Segmented Control */}
      <div
        role="tablist"
        aria-label="Workspace mode"
        className="flex items-center rounded-[8px] bg-[var(--bg-surface)] p-1"
      >
        {(
          [
            { id: "learn" as const, label: "Learn" },
            { id: "practice" as const, label: "Practice" },
          ] as const
        ).map((tab) => {
          const active = stage === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setStage(tab.id)}
              className={`cursor-pointer rounded-[6px] px-3.5 py-1 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] ${
                active
                  ? "bg-[var(--bg-elevated)] text-[var(--fg-primary)]"
                  : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Right Zone: Progress Ring + More Overflow Menu + ONE Action/Status Pill */}
      <div className="flex shrink-0 items-center gap-2.5">
        {/* Progress Ring (72%) */}
        <div ref={telemetryRef} className="relative">
          <button
            type="button"
            aria-expanded={showTelemetry}
            aria-label={`Chapter mastery ${masteryPct}%`}
            onClick={() => setShowTelemetry((prev) => !prev)}
            className="inline-flex h-8 cursor-pointer items-center gap-2 rounded-full bg-[var(--bg-surface)] px-2.5 text-[12px] font-medium text-[var(--fg-primary)] transition-colors hover:bg-[var(--bg-elevated)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
          >
            <ProgressRing percent={masteryPct} />
            <span className="font-mono tabular-nums">{masteryPct}%</span>
          </button>

          {showTelemetry && (
            <div className="absolute top-full right-0 z-40 mt-2 w-72 rounded-[8px] bg-[var(--bg-surface)] p-4 text-[12px] text-[var(--fg-primary)] shadow-2xl ring-1 ring-[var(--border-strong)]">
              <div className="flex items-center justify-between">
                <span className="font-medium text-[var(--fg-secondary)]">
                  Chapter progress
                </span>
                {needsCalibration && <Chip tone="accent">Needs calibration</Chip>}
              </div>

              <div className="mt-3">
                <MasteryGateMeter
                  bktPct={masteryPct}
                  solvedCount={validAttempts}
                  transferPasses={transferPasses}
                  compact
                />
              </div>

              <div className="mt-3 space-y-2 border-t border-[var(--border)] pt-3 text-[var(--fg-secondary)]">
                <div className="flex items-center justify-between">
                  <span>Pedagogy</span>
                  <span className="font-medium text-[var(--fg-primary)]">
                    {PEDAGOGY_LABELS[pedagogy]}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span>Last fault</span>
                  <span className="font-mono text-[var(--danger)]">
                    {cognitiveState?.last_error_tag ?? "none"}
                  </span>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* More Overflow Menu (Video, Focus, Theme, Tree) */}
        <div ref={moreRef} className="relative">
          <button
            type="button"
            aria-expanded={showMoreMenu}
            aria-haspopup="menu"
            aria-label="More workspace options"
            onClick={() => setShowMoreMenu((prev) => !prev)}
            className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-[6px] bg-[var(--bg-surface)] px-2.5 text-[13px] font-medium text-[var(--fg-secondary)] transition-colors hover:bg-[var(--bg-elevated)] hover:text-[var(--fg-primary)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
          >
            <MoreHorizontal className="h-4 w-4" strokeWidth={1.6} />
            <span className="hidden sm:inline">More</span>
          </button>

          {showMoreMenu && (
            <div
              role="menu"
              className="absolute top-full right-0 z-40 mt-2 w-52 rounded-[8px] bg-[var(--bg-surface)] p-1.5 text-[13px] text-[var(--fg-primary)] shadow-2xl ring-1 ring-[var(--border-strong)]"
            >
              {Boolean(conceptData?.youtube_video_id || conceptData?.local_video_url) && (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    toggleVideoPip();
                    setShowMoreMenu(false);
                  }}
                  className="flex w-full cursor-pointer items-center justify-between rounded-[6px] px-3 py-2 text-left transition-colors hover:bg-[var(--bg-elevated)]"
                >
                  <span className="inline-flex items-center gap-2.5">
                    <PlaySquare className="h-4 w-4 text-[var(--fg-secondary)]" strokeWidth={1.6} />
                    Video
                  </span>
                  {isVideoPipOpen && <Check className="h-3.5 w-3.5 text-[var(--accent)]" />}
                </button>
              )}

              {onToggleFocusMode && (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    onToggleFocusMode();
                    setShowMoreMenu(false);
                  }}
                  className="flex w-full cursor-pointer items-center justify-between rounded-[6px] px-3 py-2 text-left transition-colors hover:bg-[var(--bg-elevated)]"
                >
                  <span className="inline-flex items-center gap-2.5">
                    {isFocusMode ? (
                      <Minimize2 className="h-4 w-4 text-[var(--fg-secondary)]" strokeWidth={1.6} />
                    ) : (
                      <Maximize2 className="h-4 w-4 text-[var(--fg-secondary)]" strokeWidth={1.6} />
                    )}
                    {isFocusMode ? "Exit focus" : "Focus mode"}
                  </span>
                  {isFocusMode && <Check className="h-3.5 w-3.5 text-[var(--accent)]" />}
                </button>
              )}

              <button
                type="button"
                role="menuitem"
                onClick={(e) => {
                  toggleTheme({ clientX: e.clientX, clientY: e.clientY });
                  setShowMoreMenu(false);
                }}
                className="flex w-full cursor-pointer items-center justify-between rounded-[6px] px-3 py-2 text-left transition-colors hover:bg-[var(--bg-elevated)]"
              >
                <span className="inline-flex items-center gap-2.5">
                  {theme === "dark" ? (
                    <Sun className="h-4 w-4 text-[var(--fg-secondary)]" strokeWidth={1.6} />
                  ) : (
                    <Moon className="h-4 w-4 text-[var(--fg-secondary)]" strokeWidth={1.6} />
                  )}
                  {theme === "dark" ? "Light theme" : "Dark theme"}
                </span>
              </button>

              <Link
                href="/skill-tree"
                role="menuitem"
                onClick={() => setShowMoreMenu(false)}
                className="flex w-full items-center gap-2.5 rounded-[6px] px-3 py-2 transition-colors hover:bg-[var(--bg-elevated)]"
              >
                <GitBranch className="h-4 w-4 text-[var(--fg-secondary)]" strokeWidth={1.6} />
                Skill tree
              </Link>

              <Link
                href="/arena"
                role="menuitem"
                onClick={() => setShowMoreMenu(false)}
                className="flex w-full items-center gap-2.5 rounded-[6px] px-3 py-2 transition-colors hover:bg-[var(--bg-elevated)]"
              >
                <Swords className="h-4 w-4 text-[var(--fg-secondary)]" strokeWidth={1.6} />
                Arena
              </Link>

              {stage === "practice" && (
                <>
                  <div className="my-1 border-t border-[var(--border)]" />
                  <button
                    type="button"
                    role="menuitem"
                    onClick={handleResetClick}
                    className={`flex w-full cursor-pointer items-center gap-2.5 rounded-[6px] px-3 py-2 text-left transition-colors hover:bg-[var(--bg-elevated)] ${
                      confirmReset ? "text-[var(--danger)]" : "text-[var(--fg-secondary)]"
                    }`}
                  >
                    <RotateCcw className="h-4 w-4" strokeWidth={1.6} />
                    {confirmReset ? "Confirm reset" : "Reset code"}
                  </button>
                </>
              )}
            </div>
          )}
        </div>

        {/* ONE primary action pill */}
        {stage === "learn" ? (
          <button
            type="button"
            disabled={isRunning}
            onClick={() => void runScratchpad()}
            title="Run code (⌘↵)"
            className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-full bg-[var(--accent)] px-3.5 text-[13px] font-medium text-[var(--accent-fg)] transition-colors hover:bg-[var(--accent-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-55"
          >
            <Play className="h-3.5 w-3.5 fill-current" strokeWidth={1.6} />
            <span>{isRunning ? "Running…" : "Run"}</span>
          </button>
        ) : (
          <button
            type="button"
            disabled={isRunning || isSubmitting}
            onClick={() => void submitSolution()}
            title="Submit solution (⌘⇧↵)"
            className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-full bg-[var(--accent)] px-3.5 text-[13px] font-medium text-[var(--accent-fg)] transition-colors hover:bg-[var(--accent-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-55"
          >
            <Send className="h-3.5 w-3.5" strokeWidth={1.6} />
            <span>{isSubmitting ? "Grading…" : "Submit"}</span>
          </button>
        )}
      </div>

      {/* Practice Q1–Q4 4-segment thin progress bar along header bottom edge */}
      {stage === "practice" && conceptData && conceptData.questions.length > 0 && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 bottom-0 grid h-[2px] grid-cols-4 gap-px bg-[var(--border-subtle)]"
        >
          {conceptData.questions.slice(0, 4).map((q) => {
            const solved = Boolean(solvedQuestionIds[q.id]);
            const active = q.id === activeQuestionId;
            return (
              <div key={q.id} className="h-full bg-transparent">
                <div
                  className="h-full transition-all"
                  style={{
                    width: solved || active ? "100%" : "0%",
                    backgroundColor: solved
                      ? "var(--success)"
                      : active
                        ? "var(--accent)"
                        : "transparent",
                    transitionDuration: `${MOTION_DURATIONS.base * 1000}ms`,
                    transitionTimingFunction: MOTION_EASINGS.expoOutCss,
                  }}
                />
              </div>
            );
          })}
        </div>
      )}
    </header>
  );
}
