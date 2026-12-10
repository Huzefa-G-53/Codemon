"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { motion } from "motion/react";
import {
  ArrowLeft,
  ChevronDown,
  GitBranch,
  Maximize2,
  Minimize2,
  Moon,
  Play,
  PlaySquare,
  RotateCcw,
  Send,
  Sun,
  Swords,
} from "lucide-react";
import { AnimatedNumber } from "@/components/ui/AnimatedNumber";
import { Button, Chip, MasteryGateMeter } from "@/components/ui/ds";
import { useThemeStore } from "@/store/useThemeStore";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import {
  MOTION_DURATIONS,
  MOTION_EASINGS,
  MOTION_SPRINGS,
} from "@/components/motion/tokens";
import type {
  Language,
  PedagogyStrategy,
  WorkspaceStage,
} from "@/types/workspace";

const PEDAGOGY_LABELS: Record<PedagogyStrategy, string> = {
  analogy_first: "Analogy First",
  step_trace: "Step Trace",
  socratic_hint: "Socratic Hint",
};

const LANGUAGE_LABELS: Record<Language, string> = {
  c: "C17",
  cpp: "C++20",
  java: "Java",
  python: "Python",
};

function StrokedCheck() {
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden="true">
      <motion.path
        d="M2.5 7.5L5.5 10.5L11.5 3.5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="square"
        initial={{ pathLength: 0 }}
        animate={{ pathLength: 1 }}
        transition={{ duration: 0.32, ease: MOTION_EASINGS.expoOut }}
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
  const [confirmReset, setConfirmReset] = useState(false);
  const telemetryRef = useRef<HTMLDivElement | null>(null);

  const theme = useThemeStore((s) => s.theme);
  const toggleTheme = useThemeStore((s) => s.toggleTheme);

  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const conceptData = useWorkspaceStore((s) => s.conceptData);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const solvedQuestionIds = useWorkspaceStore((s) => s.solvedQuestionIds);
  const language = useWorkspaceStore((s) => s.language);
  const cognitiveState = useWorkspaceStore((s) => s.cognitiveState);
  const isVideoPipOpen = useWorkspaceStore((s) => s.isVideoPipOpen);
  const isRunning = useWorkspaceStore((s) => s.isRunning);
  const isSubmitting = useWorkspaceStore((s) => s.isSubmitting);
  const lastExecution = useWorkspaceStore((s) => s.lastExecution);

  const setStage = useWorkspaceStore((s) => s.setStage);
  const setLanguage = useWorkspaceStore((s) => s.setLanguage);
  const toggleVideoPip = useWorkspaceStore((s) => s.toggleVideoPip);
  const resetStarterCode = useWorkspaceStore((s) => s.resetStarterCode);
  const runScratchpad = useWorkspaceStore((s) => s.runScratchpad);
  const submitSolution = useWorkspaceStore((s) => s.submitSolution);

  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
  const activeQuestion = conceptData?.questions.find(
    (q) => q.id === activeQuestionId,
  );
  const supportedLanguages = activeQuestion?.supported_languages ?? [
    "cpp",
    "c",
    "python",
    "java",
  ];
  const effectiveMastery =
    cognitiveState?.effective_mastery ?? cognitiveState?.p_mastery ?? 0.25;
  const masteryPct = Math.round(effectiveMastery * 100);
  const pedagogy = cognitiveState?.preferred_pedagogy ?? "analogy_first";
  const validAttempts = cognitiveState?.valid_attempts_count ?? 0;
  const transferPasses = cognitiveState?.transfer_passes_count ?? 0;
  const needsCalibration = Boolean(cognitiveState?.needs_calibration);

  useEffect(() => {
    if (!showTelemetry) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowTelemetry(false);
    };
    const onMouseDown = (e: MouseEvent) => {
      if (
        telemetryRef.current &&
        !telemetryRef.current.contains(e.target as Node)
      ) {
        setShowTelemetry(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("mousedown", onMouseDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("mousedown", onMouseDown);
    };
  }, [showTelemetry]);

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
  };

  const runBusy = isRunning || isSubmitting;
  const runFailed = Boolean(!runBusy && lastExecution && !lastExecution.passed);
  const runPassed = Boolean(!runBusy && lastExecution?.passed);

  return (
    <header className="relative flex h-13 shrink-0 items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--bg-canvas)] px-3 sm:px-5">
      {/* Left: Studio + Skill Tree + Concept Title + Tier */}
      <div className="flex min-w-0 items-center gap-3">
        <Link
          href="/studio"
          className="inline-flex shrink-0 items-center gap-1.5 text-xs font-medium text-[var(--fg-secondary)] transition-colors hover:text-[var(--fg-primary)]"
        >
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.5} />
          <span className="hidden sm:inline">Studio</span>
        </Link>

        <Link
          href="/skill-tree"
          title="Skill Tree"
          className="hidden shrink-0 items-center gap-1.5 text-xs font-medium text-[var(--fg-secondary)] transition-colors hover:text-[var(--fg-primary)] xl:inline-flex"
        >
          <GitBranch className="h-3.5 w-3.5" strokeWidth={1.5} />
          Tree
        </Link>

        <span className="h-4 w-[1px] shrink-0 bg-[var(--border)]" />

        <h1 className="max-w-[140px] truncate text-sm font-medium tracking-[-0.02em] text-[var(--fg-primary)] sm:max-w-[240px]">
          {conceptData?.title ?? "Loading chapter..."}
        </h1>

        {conceptData && (
          <span className="hidden shrink-0 border border-[var(--border)] px-1.5 py-0.5 text-xs font-medium text-[var(--fg-secondary)] sm:inline">
            T{conceptData.difficulty_tier}
          </span>
        )}
      </div>

      {/* Center: Stage Switcher with sliding hairline indicator */}
      <div
        role="tablist"
        aria-label="Workspace stage"
        className="flex items-center border border-[var(--border)] bg-[var(--bg-surface)]"
      >
        {(
          [
            { id: "learn" as const, label: "01 Learn" },
            { id: "practice" as const, label: "02 Practice" },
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
              className={`relative cursor-pointer px-3.5 py-1.5 text-xs font-medium transition-colors ${
                active
                  ? "text-[var(--fg-primary)]"
                  : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
              }`}
            >
              <span>{tab.label}</span>
              {active && (
                <motion.span
                  layoutId="workspace-stage-line"
                  transition={MOTION_SPRINGS.interactive}
                  className="absolute inset-x-0 bottom-0 h-[2px] bg-[var(--accent)]"
                />
              )}
            </button>
          );
        })}
      </div>

      {/* Right: Telemetry Popover + Language + Theme + Video + Action State Machine */}
      <div className="flex shrink-0 items-center gap-2">
        <div ref={telemetryRef} className="relative hidden md:block">
          <button
            type="button"
            aria-expanded={showTelemetry}
            onClick={() => setShowTelemetry((prev) => !prev)}
            className="flex h-8 cursor-pointer items-center gap-2 border border-[var(--border)] bg-[var(--bg-surface)] px-2.5 text-xs font-medium tabular-nums text-[var(--fg-primary)] transition-colors hover:border-[var(--border-strong)]"
          >
            <div className="h-[2px] w-10 bg-[var(--border)]">
              <div
                className="h-full bg-[var(--accent)] transition-all duration-300"
                style={{ width: `${Math.max(4, masteryPct)}%` }}
              />
            </div>
            <AnimatedNumber value={masteryPct} suffix="%" triggerOnView={false} />
            <ChevronDown className="h-3 w-3 text-[var(--fg-secondary)]" strokeWidth={1.5} />
          </button>

          {showTelemetry && (
            <div className="absolute top-full right-0 z-40 mt-2 w-72 border border-[var(--border-strong)] bg-[var(--bg-canvas)] p-4 text-xs text-[var(--fg-primary)]">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-[var(--fg-secondary)]">
                  Chapter Telemetry
                </span>
                {needsCalibration && <Chip tone="accent">Needs Calibration</Chip>}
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
                  <span className="text-xs font-medium text-[var(--fg-primary)]">
                    {PEDAGOGY_LABELS[pedagogy]}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span>Last Fault</span>
                  <span className="text-xs font-medium text-[var(--danger)]">
                    {cognitiveState?.last_error_tag ?? "none"}
                  </span>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Language Switcher */}
        <div className="hidden border border-[var(--border)] bg-[var(--bg-surface)] lg:flex">
          {(["cpp", "c", "python", "java"] as Language[]).map((lang) => {
            const supported =
              stage === "learn" || supportedLanguages.includes(lang);
            const isSelected = language === lang;
            return (
              <button
                key={lang}
                type="button"
                disabled={!supported}
                onClick={() => setLanguage(lang)}
                className={
                  isSelected
                    ? "bg-[var(--fg-primary)] px-2.5 py-1 text-xs font-medium text-[var(--bg-canvas)]"
                    : supported
                      ? "cursor-pointer px-2.5 py-1 text-xs font-medium text-[var(--fg-secondary)] transition-colors hover:text-[var(--fg-primary)]"
                      : "cursor-not-allowed px-2.5 py-1 text-xs text-[var(--fg-muted)] line-through opacity-65"
                }
              >
                {LANGUAGE_LABELS[lang]}
              </button>
            );
          })}
        </div>

        <Link
          href="/arena"
          className="hidden h-8 items-center gap-1.5 border border-[var(--border)] bg-[var(--bg-surface)] px-2.5 text-xs font-medium text-[var(--fg-secondary)] transition-colors hover:border-[var(--border-strong)] hover:text-[var(--fg-primary)] xl:inline-flex"
        >
          <Swords className="h-3.5 w-3.5 text-[var(--accent)]" strokeWidth={1.5} />
          Arena
        </Link>

        <button
          type="button"
          onClick={toggleVideoPip}
          className={`inline-flex h-8 cursor-pointer items-center gap-1.5 border px-2.5 text-xs font-medium transition-colors ${
            isVideoPipOpen
              ? "border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)]"
              : "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
          }`}
        >
          <PlaySquare className="h-3.5 w-3.5" strokeWidth={1.5} />
          <span className="hidden sm:inline">Video</span>
        </button>

        {onToggleFocusMode && (
          <button
            type="button"
            onClick={onToggleFocusMode}
            aria-pressed={isFocusMode}
            title={isFocusMode ? "Exit Focus Mode" : "Focus Mode (Editor only)"}
            className={`inline-flex h-8 cursor-pointer items-center gap-1.5 border px-2.5 text-xs font-medium transition-colors ${
              isFocusMode
                ? "border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)]"
                : "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
            }`}
          >
            {isFocusMode ? (
              <Minimize2 className="h-3.5 w-3.5" strokeWidth={1.5} />
            ) : (
              <Maximize2 className="h-3.5 w-3.5" strokeWidth={1.5} />
            )}
            <span className="hidden md:inline">
              {isFocusMode ? "Exit" : "Focus"}
            </span>
          </button>
        )}

        <button
          type="button"
          onClick={(e) => toggleTheme({ clientX: e.clientX, clientY: e.clientY })}
          aria-label="Toggle theme"
          className="inline-flex h-8 w-8 cursor-pointer items-center justify-center border border-[var(--border)] bg-[var(--bg-surface)] text-[var(--fg-secondary)] transition-colors hover:text-[var(--fg-primary)]"
        >
          {theme === "dark" ? (
            <Sun className="h-3.5 w-3.5" strokeWidth={1.5} />
          ) : (
            <Moon className="h-3.5 w-3.5" strokeWidth={1.5} />
          )}
        </button>

        {/* Compact Run / Submit State Machine */}
        {stage === "learn" ? (
          <motion.button
            type="button"
            disabled={isRunning}
            onClick={() => void runScratchpad()}
            animate={runFailed ? { x: [0, -3, 3, -2, 0] } : { x: 0 }}
            transition={{ duration: 0.24 }}
            title="Run scratchpad (⌘↵)"
            className={`relative inline-flex h-8 cursor-pointer items-center gap-1.5 overflow-hidden border px-3.5 text-xs font-medium transition-colors disabled:opacity-55 ${
              runPassed
                ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--fg-primary)]"
                : runFailed
                  ? "border-[var(--danger-border)] bg-[var(--danger-soft)] text-[var(--danger)]"
                  : "border-[var(--fg-primary)] bg-[var(--fg-primary)] text-[var(--bg-canvas)] hover:border-[var(--accent)] hover:bg-[var(--accent)] hover:text-[var(--accent-fg)]"
            }`}
          >
            {isRunning ? (
              <span>Running</span>
            ) : runPassed ? (
              <>
                <StrokedCheck />
                <span>Passed</span>
              </>
            ) : runFailed ? (
              <span>Failed · Run</span>
            ) : (
              <>
                <Play className="h-3 w-3" strokeWidth={1.5} />
                <span>Run</span>
              </>
            )}
            {isRunning && (
              <motion.span
                aria-hidden="true"
                className="absolute inset-x-0 bottom-0 h-[2px] bg-[var(--accent)]"
                initial={{ x: "-100%" }}
                animate={{ x: "100%" }}
                transition={{ duration: 0.9, repeat: Infinity, ease: "linear" }}
              />
            )}
          </motion.button>
        ) : (
          <>
            <Button
              variant={confirmReset ? "danger" : "ghost"}
              size="sm"
              onClick={handleResetClick}
              className="h-8"
              title="Reset starter code"
              iconLeft={<RotateCcw className="h-3.5 w-3.5" strokeWidth={1.5} />}
            >
              {confirmReset ? "Confirm" : "Reset"}
            </Button>

            <Button
              variant="secondary"
              size="sm"
              className="h-8"
              disabled={isRunning || isSubmitting}
              onClick={() => void runScratchpad()}
              title="Run code (⌘↵)"
              iconLeft={<Play className="h-3 w-3" strokeWidth={1.5} />}
            >
              {isRunning ? "Running" : "Run"}
            </Button>

            <motion.button
              type="button"
              disabled={isRunning || isSubmitting}
              onClick={() => void submitSolution()}
              animate={runFailed ? { x: [0, -3, 3, -2, 0] } : { x: 0 }}
              transition={{ duration: 0.24 }}
              title="Submit solution (⌘⇧↵)"
              className={`relative inline-flex h-8 cursor-pointer items-center gap-1.5 overflow-hidden border px-3.5 text-xs font-medium transition-colors disabled:opacity-55 ${
                runPassed
                  ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--fg-primary)]"
                  : runFailed
                    ? "border-[var(--danger-border)] bg-[var(--danger-soft)] text-[var(--danger)]"
                    : "border-[var(--accent)] bg-[var(--accent)] text-[var(--accent-fg)] hover:bg-[var(--accent-hover)]"
              }`}
            >
              {isSubmitting ? (
                <span>Grading</span>
              ) : runPassed ? (
                <>
                  <StrokedCheck />
                  <span>Passed</span>
                </>
              ) : runFailed ? (
                <span>Retry</span>
              ) : (
                <>
                  <Send className="h-3 w-3" strokeWidth={1.5} />
                  <span>Submit</span>
                </>
              )}
              {(isRunning || isSubmitting) && (
                <motion.span
                  aria-hidden="true"
                  className="absolute inset-x-0 bottom-0 h-[2px] bg-[var(--fg-primary)]"
                  initial={{ x: "-100%" }}
                  animate={{ x: "100%" }}
                  transition={{ duration: 0.9, repeat: Infinity, ease: "linear" }}
                />
              )}
            </motion.button>
          </>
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
                      ? "var(--fg-primary)"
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
