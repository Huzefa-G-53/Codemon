"use client";

import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Columns2,
  Columns3,
  Loader2,
  Play,
  RotateCcw,
  Send,
  Sparkles,
} from "lucide-react";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import type { Language, PedagogyStrategy, WorkspaceStage } from "@/types/workspace";

export type LayoutPreset = "three-pane" | "focus";

interface WorkspaceHeaderProps {
  layoutPreset: LayoutPreset;
  onChangeLayoutPreset: (preset: LayoutPreset) => void;
}

const PEDAGOGY_LABELS: Record<PedagogyStrategy, string> = {
  analogy_first: "Analogy First",
  step_trace: "Step Trace",
  socratic_hint: "Socratic Hint",
};

const LANGUAGE_LABELS: Record<Language, string> = {
  python: "Python",
  c: "C17",
};

export function WorkspaceHeader({
  layoutPreset,
  onChangeLayoutPreset,
}: WorkspaceHeaderProps) {
  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const conceptData = useWorkspaceStore((s) => s.conceptData);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const language = useWorkspaceStore((s) => s.language);
  const cognitiveState = useWorkspaceStore((s) => s.cognitiveState);
  const isRunning = useWorkspaceStore((s) => s.isRunning);
  const isSubmitting = useWorkspaceStore((s) => s.isSubmitting);

  const setStage = useWorkspaceStore((s) => s.setStage);
  const selectQuestion = useWorkspaceStore((s) => s.selectQuestion);
  const setLanguage = useWorkspaceStore((s) => s.setLanguage);
  const resetStarterCode = useWorkspaceStore((s) => s.resetStarterCode);
  const runScratchpad = useWorkspaceStore((s) => s.runScratchpad);
  const submitSolution = useWorkspaceStore((s) => s.submitSolution);

  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
  const activeQuestion = conceptData?.questions.find(
    (q) => q.id === activeQuestionId,
  );
  const supportedLanguages = activeQuestion?.supported_languages ?? ["python", "c"];
  const masteryPct = Math.round((cognitiveState?.p_mastery ?? 0.25) * 100);
  const pedagogy = cognitiveState?.preferred_pedagogy ?? "analogy_first";

  return (
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/95 px-4 py-2.5">
      {/* Left: Back + Concept + Stage/Questions + Language */}
      <div className="flex flex-wrap items-center gap-3">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-800/80 px-2.5 py-1.5 text-xs font-medium text-slate-300 transition hover:bg-slate-700 hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Home
        </Link>

        <div className="flex items-center gap-2">
          <h1 className="text-sm font-semibold tracking-tight text-white">
            {conceptData?.title ?? "Loading concept..."}
          </h1>
          {conceptData && (
            <span className="rounded-md border border-slate-700 bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-300">
              Tier {conceptData.difficulty_tier}
            </span>
          )}
        </div>

        {/* Question Selector Tabs (Practice) or Scratchpad Badge (Learn) */}
        {stage === "learn" ? (
          <span className="rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-2.5 py-1 text-xs font-medium text-indigo-300">
            Scratchpad Mode
          </span>
        ) : (
          conceptData &&
          conceptData.questions.length > 0 && (
            <div className="flex items-center rounded-lg border border-slate-800 bg-slate-950 p-0.5">
              {conceptData.questions.map((q, idx) => {
                const isActive = q.id === activeQuestionId;
                return (
                  <button
                    key={q.id}
                    type="button"
                    onClick={() => selectQuestion(q.id)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                      isActive
                        ? "bg-emerald-600 text-white shadow-sm"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    Q{idx + 1}
                  </button>
                );
              })}
            </div>
          )
        )}

        {/* Language Selector Pills */}
        <div className="flex items-center rounded-lg border border-slate-800 bg-slate-950 p-0.5">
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
                className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                  isSelected
                    ? "bg-slate-700 text-white"
                    : supported
                      ? "text-slate-400 hover:text-slate-200"
                      : "cursor-not-allowed text-slate-600 line-through"
                }`}
              >
                {LANGUAGE_LABELS[lang]}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          onClick={resetStarterCode}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1.5 text-xs font-medium text-slate-300 transition hover:border-slate-700 hover:text-white"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          Reset Code
        </button>
      </div>

      {/* Center/Right: BKT Mastery Meter + Layout Switcher + Run / Submit */}
      <div className="flex flex-wrap items-center gap-3">
        {/* BKT Mastery Meter */}
        <div className="flex items-center gap-2.5 rounded-lg border border-slate-800 bg-slate-950/90 px-3 py-1.5">
          <div className="flex flex-col gap-1">
            <div className="flex items-center justify-between gap-3 text-[11px]">
              <span className="font-medium text-slate-400">BKT Mastery</span>
              <span className="font-mono font-semibold text-slate-200">
                {masteryPct}%
              </span>
            </div>
            <div className="h-1.5 w-28 overflow-hidden rounded-full bg-slate-800">
              <div
                className={`h-full transition-all duration-300 ${
                  cognitiveState?.is_mastered
                    ? "bg-emerald-500"
                    : "bg-indigo-500"
                }`}
                style={{ width: `${Math.min(100, Math.max(2, masteryPct))}%` }}
              />
            </div>
          </div>

          {cognitiveState?.is_mastered && (
            <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
              <CheckCircle2 className="h-3 w-3" />
              Mastered
            </span>
          )}

          <span className="inline-flex items-center gap-1 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-2 py-0.5 text-[11px] font-medium text-indigo-300">
            <Sparkles className="h-3 w-3" />
            {PEDAGOGY_LABELS[pedagogy]}
          </span>

          {cognitiveState?.last_error_tag && (
            <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 font-mono text-[11px] text-amber-300">
              <AlertTriangle className="h-3 w-3" />
              {cognitiveState.last_error_tag}
            </span>
          )}
        </div>

        {/* Layout Preset Switcher */}
        <div className="flex items-center rounded-lg border border-slate-800 bg-slate-950 p-0.5">
          <button
            type="button"
            onClick={() => onChangeLayoutPreset("three-pane")}
            title="3-Pane Layout"
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition ${
              layoutPreset === "three-pane"
                ? "bg-slate-800 text-white"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Columns3 className="h-3.5 w-3.5" />
            3-Pane
          </button>
          <button
            type="button"
            onClick={() => onChangeLayoutPreset("focus")}
            title="Focus: Code + Mentor"
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition ${
              layoutPreset === "focus"
                ? "bg-slate-800 text-white"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Columns2 className="h-3.5 w-3.5" />
            Focus
          </button>
        </div>

        {/* Run & Submit / Go to Practice */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={isRunning || isSubmitting || !conceptData}
            onClick={() => void runScratchpad()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/30 bg-sky-500/15 px-3 py-1.5 text-xs font-semibold text-sky-200 transition hover:bg-sky-500/25 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isRunning ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            Run
          </button>

          {stage === "learn" ? (
            <button
              type="button"
              disabled={!conceptData}
              onClick={() => setStage("practice")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-xs font-semibold text-emerald-300 transition hover:bg-emerald-500/20 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Go to Practice to Submit
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          ) : (
            <button
              type="button"
              disabled={isRunning || isSubmitting || !activeQuestion}
              onClick={() => void submitSolution()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isSubmitting ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Send className="h-3.5 w-3.5" />
              )}
              Submit
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
