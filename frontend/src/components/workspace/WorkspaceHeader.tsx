"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ChevronDown,
  GitBranch,
  Loader2,
  Play,
  PlaySquare,
  RotateCcw,
  Send,
  Swords,
} from "lucide-react";
import { NumberTicker } from "@/components/primitives/NumberTicker";
import { SlidingTabs } from "@/components/primitives/SlidingTabs";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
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

export function WorkspaceHeader() {
  const [showTelemetry, setShowTelemetry] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const telemetryRef = useRef<HTMLDivElement | null>(null);

  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const conceptData = useWorkspaceStore((s) => s.conceptData);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const language = useWorkspaceStore((s) => s.language);
  const cognitiveState = useWorkspaceStore((s) => s.cognitiveState);
  const isVideoPipOpen = useWorkspaceStore((s) => s.isVideoPipOpen);
  const isRunning = useWorkspaceStore((s) => s.isRunning);
  const isSubmitting = useWorkspaceStore((s) => s.isSubmitting);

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

  return (
    <header className="flex h-14 shrink-0 items-center justify-between gap-2 border-b border-[#E2DFD7] bg-white px-3 sm:px-4">
      {/* Left: Studio + Skill Tree + Concept Title + Tier Pill */}
      <div className="flex min-w-0 items-center gap-2">
        <Link
          href="/"
          className="inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-1 text-xs font-semibold text-[#52555E] transition-colors hover:bg-[#F1EFEA] hover:text-[#141518]"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Studio</span>
        </Link>

        <Link
          href="/skill-tree"
          title="Skill Tree"
          className="hidden shrink-0 items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-[#52555E] transition-colors hover:bg-[#F1EFEA] hover:text-[#141518] xl:inline-flex"
        >
          <GitBranch className="h-3.5 w-3.5" />
          Skill Tree
        </Link>

        <span className="h-4 w-[1px] shrink-0 bg-[#E2DFD7]" />

        <h1 className="max-w-[140px] truncate text-sm font-bold text-[#141518] sm:max-w-[220px]">
          {conceptData?.title ?? "Loading chapter..."}
        </h1>

        {conceptData && (
          <span className="hidden shrink-0 rounded border border-[#E2DFD7] bg-[#F7F6F2] px-2 py-0.5 font-mono text-[11px] font-medium text-[#52555E] sm:inline">
            T{conceptData.difficulty_tier}
          </span>
        )}
      </div>

      {/* Center: Shared-Element Sliding Stage Switcher */}
      <SlidingTabs<WorkspaceStage>
        layoutId="workspace-stage-tabs"
        activeId={stage}
        onChange={setStage}
        items={[
          {
            id: "learn",
            label: "1. Learn Topic",
            activeTextClass: "text-[#1D4ED8]",
          },
          {
            id: "practice",
            label: "2. Practice Problems",
            activeTextClass: "text-[#15803D]",
          },
        ]}
      />

      {/* Right: Accessible Mastery Pill + Language Switcher + Boss Arena + Video + Stage Actions */}
      <div className="flex shrink-0 items-center gap-2">
        {/* Accessible Telemetry Button + Popover */}
        <div ref={telemetryRef} className="relative hidden md:block">
          <button
            type="button"
            aria-expanded={showTelemetry}
            onClick={() => setShowTelemetry((prev) => !prev)}
            className="flex cursor-pointer items-center gap-2 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] px-2.5 py-1 text-xs font-semibold text-[#141518] transition-colors hover:bg-[#F1EFEA]"
          >
            <div className="h-1.5 w-10 overflow-hidden rounded-full bg-[#E2DFD7]">
              <div
                className="h-full rounded-full bg-[#15803D] transition-all"
                style={{ width: `${Math.max(4, masteryPct)}%` }}
              />
            </div>
            <NumberTicker value={masteryPct} suffix="%" />
            <ChevronDown className="h-3 w-3 text-[#52555E]" />
          </button>

          {showTelemetry && (
            <div className="absolute right-0 top-full z-40 mt-2 w-64 rounded-xl border border-[#E2DFD7] bg-white p-3.5 text-xs shadow-md">
              <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#5C5F69]">
                Cognitive Telemetry
              </div>
              <div className="mt-2.5 space-y-2 text-[#52555E]">
                <div className="flex items-center justify-between">
                  <span>Effective Mastery</span>
                  <span className="flex items-center gap-1.5 font-mono font-semibold tabular-nums text-[#141518]">
                    {masteryPct}%
                    {needsCalibration && (
                      <span className="rounded border border-[#FDE68A] bg-[#FEF7EC] px-1.5 py-0.5 text-[9px] font-bold text-[#B45309]">
                        Decay
                      </span>
                    )}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span>Transfer Passes (Q3/Q4)</span>
                  <span className="font-mono font-semibold tabular-nums text-[#141518]">
                    {transferPasses}/1
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span>Valid Attempts</span>
                  <span className="font-mono font-semibold tabular-nums text-[#141518]">
                    {validAttempts}/4
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span>Preferred Pedagogy</span>
                  <span className="font-semibold text-[#141518]">
                    {PEDAGOGY_LABELS[pedagogy]}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span>Active Error Tag</span>
                  <span className="font-mono text-[11px] text-[#BE123C]">
                    {cognitiveState?.last_error_tag ?? "none"}
                  </span>
                </div>
                <p className="border-t border-[#E2DFD7] pt-2 text-[11px] leading-snug text-[#5F626B]">
                  {needsCalibration
                    ? "Retention decayed from idle time — pass 1 practice problem to recalibrate."
                    : "Mastery requires ≥80% effective score, 4 passes, and ≥1 Q3/Q4 transfer pass."}
                </p>
              </div>
            </div>
          )}
        </div>

        {/* Language Switcher */}
        <div className="flex rounded-lg border border-[#E2DFD7] bg-[#F1EFEA] p-0.5">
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
                title={
                  supported
                    ? `Switch to ${LANGUAGE_LABELS[lang]}`
                    : `${LANGUAGE_LABELS[lang]} is not enabled for this problem`
                }
                className={
                  isSelected
                    ? "rounded-md bg-[#141518] px-2.5 py-1 text-xs font-semibold text-white"
                    : supported
                      ? "rounded-md px-2.5 py-1 text-xs font-medium text-[#52555E] transition-colors hover:text-[#141518]"
                      : "cursor-not-allowed rounded-md px-2.5 py-1 text-xs text-[#5C5F69] line-through opacity-60"
                }
              >
                {LANGUAGE_LABELS[lang]}
              </button>
            );
          })}
        </div>

        {/* Boss Arena Link */}
        <Link
          href="/arena"
          className="hidden items-center gap-1.5 rounded-lg border border-[#E2DFD7] border-b-2 border-b-[#D4CFC4] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#141518] transition-all hover:bg-[#F1EFEA] xl:inline-flex"
        >
          <Swords className="h-3.5 w-3.5 text-[#E04F33]" />
          Arena
        </Link>

        {/* Canonical Floating Video PiP Toggle */}
        <button
          type="button"
          onClick={toggleVideoPip}
          className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition-all ${
            isVideoPipOpen
              ? "border-[#141518] bg-[#141518] text-white"
              : "border-[#E2DFD7] border-b-2 border-b-[#D4CFC4] bg-white text-[#141518] hover:bg-[#F1EFEA]"
          }`}
        >
          <PlaySquare className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Video</span>
        </button>

        {/* Stage Action Buttons */}
        {stage === "learn" ? (
          <button
            type="button"
            disabled={isRunning}
            onClick={() => void runScratchpad()}
            title="Run scratchpad (Ctrl/Cmd + Enter)"
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border-b-2 border-[#A8321B] bg-[#E04F33] px-3.5 py-1.5 text-xs font-semibold text-white transition-all hover:bg-[#C94126] active:translate-y-[1px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E04F33] disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isRunning ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            Run
          </button>
        ) : (
          <>
            <button
              type="button"
              onClick={handleResetClick}
              title="Reset starter code"
              className={`inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                confirmReset
                  ? "border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]"
                  : "border-[#E2DFD7] bg-white text-[#52555E] hover:bg-[#F1EFEA] hover:text-[#141518]"
              }`}
            >
              <RotateCcw className="h-3.5 w-3.5" />
              {confirmReset ? "Confirm?" : "Reset"}
            </button>
            <button
              type="button"
              disabled={isRunning || isSubmitting}
              onClick={() => void runScratchpad()}
              title="Run code (Ctrl/Cmd + Enter)"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#E2DFD7] border-b-2 border-b-[#D4CFC4] bg-white px-3 py-1.5 text-xs font-semibold text-[#141518] transition-all hover:bg-[#F1EFEA] active:translate-y-[1px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141518] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isRunning ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              Run
            </button>
            <button
              type="button"
              disabled={isRunning || isSubmitting}
              onClick={() => void submitSolution()}
              title="Submit solution (Ctrl/Cmd + Shift + Enter)"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border-b-2 border-[#0E5A2B] bg-[#15803D] px-3.5 py-1.5 text-xs font-semibold text-white transition-all hover:bg-[#116932] active:translate-y-[1px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#15803D] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isSubmitting ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Send className="h-3.5 w-3.5" />
              )}
              Submit
            </button>
          </>
        )}
      </div>
    </header>
  );
}
