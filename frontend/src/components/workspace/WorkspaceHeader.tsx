"use client";

import Link from "next/link";
import {
  ArrowLeft,
  Code2,
  Loader2,
  Play,
  RotateCcw,
  Send,
} from "lucide-react";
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
  python: "Python",
  c: "C17",
};

export function WorkspaceHeader() {
  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const conceptData = useWorkspaceStore((s) => s.conceptData);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const language = useWorkspaceStore((s) => s.language);
  const cognitiveState = useWorkspaceStore((s) => s.cognitiveState);
  const isScratchpadOpen = useWorkspaceStore((s) => s.isScratchpadOpen);
  const isRunning = useWorkspaceStore((s) => s.isRunning);
  const isSubmitting = useWorkspaceStore((s) => s.isSubmitting);

  const setStage = useWorkspaceStore((s) => s.setStage);
  const setLanguage = useWorkspaceStore((s) => s.setLanguage);
  const toggleScratchpad = useWorkspaceStore((s) => s.toggleScratchpad);
  const resetStarterCode = useWorkspaceStore((s) => s.resetStarterCode);
  const runScratchpad = useWorkspaceStore((s) => s.runScratchpad);
  const submitSolution = useWorkspaceStore((s) => s.submitSolution);

  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
  const activeQuestion = conceptData?.questions.find(
    (q) => q.id === activeQuestionId,
  );
  const supportedLanguages = activeQuestion?.supported_languages ?? [
    "python",
    "c",
  ];
  const masteryPct = Math.round((cognitiveState?.p_mastery ?? 0.25) * 100);
  const pedagogy = cognitiveState?.preferred_pedagogy ?? "analogy_first";
  const validAttempts = cognitiveState?.valid_attempts_count ?? 0;

  return (
    <header className="flex h-[52px] shrink-0 items-center justify-between gap-3 border-b-[1.5px] border-[#E4E1D8] bg-[#FFFFFF] px-4">
      {/* Left: Back + Concept Title + Tier Stamp */}
      <div className="flex min-w-0 items-center gap-3">
        <Link
          href="/skill-tree"
          className="inline-flex shrink-0 items-center gap-1.5 text-sm font-medium text-[#52555E] transition-colors hover:text-[#141518]"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Skill Tree
        </Link>

        <span className="h-4 w-[1px] shrink-0 bg-[#E4E1D8]" />

        <h1 className="max-w-[220px] truncate text-sm font-bold text-[#141518]">
          {conceptData?.title ?? "Loading chapter..."}
        </h1>

        {conceptData && (
          <span className="shrink-0 rounded border border-[#E4E1D8] bg-[#F1EFEA] px-1.5 py-0.5 font-mono text-[11px] font-medium text-[#52555E]">
            T{conceptData.difficulty_tier}
          </span>
        )}
      </div>

      {/* Center: Tactile Stage Switcher */}
      <div className="flex shrink-0 items-center gap-1 rounded-lg border border-[#E4E1D8] bg-[#F1EFEA] p-1">
        <button
          type="button"
          onClick={() => setStage("learn")}
          className={`rounded-md px-3 py-1 text-xs transition-all ${
            stage === "learn"
              ? "border border-[#E4E1D8] bg-[#FFFFFF] font-semibold text-[#1D4ED8] shadow-2xs"
              : "font-medium text-[#52555E] hover:text-[#141518]"
          }`}
        >
          1. Learn Topic
        </button>
        <button
          type="button"
          onClick={() => setStage("practice")}
          className={`rounded-md px-3 py-1 text-xs transition-all ${
            stage === "practice"
              ? "border border-[#E4E1D8] bg-[#FFFFFF] font-semibold text-[#15803D] shadow-2xs"
              : "font-medium text-[#52555E] hover:text-[#141518]"
          }`}
        >
          2. Practice Problems
        </button>
      </div>

      {/* Right: BKT Mastery Pill + Language + Stage Actions */}
      <div className="flex shrink-0 items-center gap-2.5">
        {/* Compact BKT Mastery Pill with Hover Popover */}
        <div className="group relative hidden md:block">
          <div className="flex cursor-default items-center gap-2 rounded-md border border-[#E4E1D8] bg-[#F1EFEA] px-2.5 py-1">
            <div className="h-1.5 w-14 overflow-hidden rounded-full bg-[#E4E1D8]">
              <div
                className="h-full rounded-full bg-[#15803D] transition-all"
                style={{ width: `${Math.max(4, masteryPct)}%` }}
              />
            </div>
            <span className="tabular-metrics text-xs font-semibold text-[#141518]">
              {masteryPct}%
            </span>
          </div>

          <div className="pointer-events-none absolute right-0 top-full z-40 mt-2 hidden w-60 rounded-xl border-[1.5px] border-[#E4E1D8] bg-[#FFFFFF] p-3 text-xs group-hover:block">
            <div className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[#8A8D96]">
              Cognitive Telemetry
            </div>
            <div className="mt-2 space-y-1.5 text-[#52555E]">
              <div className="flex items-center justify-between">
                <span>Preferred Strategy</span>
                <span className="font-semibold text-[#141518]">
                  {PEDAGOGY_LABELS[pedagogy]}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span>Valid Attempts</span>
                <span className="tabular-metrics font-semibold text-[#141518]">
                  {validAttempts}/4
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span>Last Error Tag</span>
                <span className="font-mono text-[11px] text-[#BE123C]">
                  {cognitiveState?.last_error_tag ?? "none"}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Language Segmented Pill */}
        <div className="flex items-center rounded-lg border border-[#E4E1D8] bg-[#F1EFEA] p-0.5">
          {(["python", "c"] as Language[]).map((lang) => {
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
                className={`rounded-md px-2.5 py-1 text-xs font-medium transition-all ${
                  isSelected
                    ? "bg-[#FFFFFF] font-semibold text-[#141518] shadow-2xs"
                    : supported
                      ? "text-[#52555E] hover:text-[#141518]"
                      : "cursor-not-allowed text-[#8A8D96] line-through opacity-60"
                }`}
              >
                {LANGUAGE_LABELS[lang]}
              </button>
            );
          })}
        </div>

        {/* Stage-specific Actions */}
        {stage === "learn" ? (
          <>
            <button
              type="button"
              onClick={toggleScratchpad}
              className={`atelier-btn-secondary inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs ${
                isScratchpadOpen ? "!border-[#E04F33] !text-[#E04F33]" : ""
              }`}
            >
              <Code2 className="h-3.5 w-3.5" />
              Scratchpad
            </button>
            {isScratchpadOpen && (
              <button
                type="button"
                disabled={isRunning}
                onClick={() => void runScratchpad()}
                className="atelier-btn-primary inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs disabled:opacity-60"
              >
                {isRunning ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Play className="h-3.5 w-3.5" />
                )}
                Run
              </button>
            )}
          </>
        ) : (
          <>
            <button
              type="button"
              onClick={resetStarterCode}
              title="Reset starter code"
              className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium text-[#52555E] transition-colors hover:bg-[#F1EFEA] hover:text-[#141518]"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset
            </button>
            <button
              type="button"
              disabled={isRunning || isSubmitting}
              onClick={() => void runScratchpad()}
              className="atelier-btn-secondary inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs disabled:opacity-60"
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
              className="atelier-btn-forest inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs disabled:opacity-60"
            >
              {isSubmitting ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Send className="h-3.5 w-3.5" />
              )}
              Submit Solution
            </button>
          </>
        )}
      </div>
    </header>
  );
}
