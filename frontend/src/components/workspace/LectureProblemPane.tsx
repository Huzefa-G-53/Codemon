"use client";

import { Fragment, useState } from "react";
import Link from "next/link";
import { motion } from "motion/react";
import {
  Check,
  CheckCircle2,
  ChevronsLeft,
  ChevronsRight,
  Copy,
  ShieldCheck,
} from "lucide-react";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";

function renderInlineCode(text: string) {
  const parts = text.split(/(`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return (
        <code
          key={idx}
          className="rounded bg-[#F1EFEA] px-1.5 py-0.5 font-mono text-[13px] text-[#E04F33]"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

function renderPromptMarkdown(markdown: string) {
  const lines = markdown.split("\n");
  return lines.map((line, idx) => {
    const trimmed = line.trim();
    if (!trimmed) {
      return <div key={idx} className="h-2.5" />;
    }
    if (trimmed.startsWith("## ")) {
      return (
        <h3
          key={idx}
          className="mt-4 mb-1.5 font-mono text-[11px] font-bold uppercase tracking-wider text-[#52555E]"
        >
          {trimmed.slice(3)}
        </h3>
      );
    }
    if (trimmed.startsWith("### ")) {
      return (
        <h4 key={idx} className="mt-3 mb-1 text-sm font-bold text-[#141518]">
          {trimmed.slice(4)}
        </h4>
      );
    }
    return (
      <p key={idx} className="text-[14px] leading-relaxed text-[#27272A]">
        {renderInlineCode(trimmed)}
      </p>
    );
  });
}

export function LectureProblemPane() {
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  const conceptData = useWorkspaceStore((s) => s.conceptData);
  const cognitiveState = useWorkspaceStore((s) => s.cognitiveState);
  const solvedQuestionIds = useWorkspaceStore((s) => s.solvedQuestionIds);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const isProblemSidebarCollapsed = useWorkspaceStore(
    (s) => s.isProblemSidebarCollapsed,
  );
  const selectQuestion = useWorkspaceStore((s) => s.selectQuestion);
  const toggleProblemSidebar = useWorkspaceStore((s) => s.toggleProblemSidebar);

  const handleCopySample = async (idx: number, stdin: string) => {
    try {
      await navigator.clipboard.writeText(stdin);
      setCopiedIdx(idx);
      window.setTimeout(() => setCopiedIdx(null), 1500);
    } catch {
      // Ignore clipboard failures
    }
  };

  const effectiveMastery =
    cognitiveState?.effective_mastery ?? cognitiveState?.p_mastery ?? 0.25;
  const masteryPct = Math.round(effectiveMastery * 100);
  const validAttempts = cognitiveState?.valid_attempts_count ?? 0;
  const transferPasses = cognitiveState?.transfer_passes_count ?? 0;
  const needsCalibration = Boolean(cognitiveState?.needs_calibration);
  const waitingForTransfer =
    validAttempts >= 4 && effectiveMastery >= 0.8 && transferPasses === 0;
  const isMastered = Boolean(cognitiveState?.is_mastered);

  // Collapsed 44px Problem Spec Rail
  if (isProblemSidebarCollapsed) {
    return (
      <section className="flex h-full w-[44px] shrink-0 flex-col items-center gap-3 border-r border-[#E2DFD7] bg-white py-3">
        <button
          type="button"
          onClick={toggleProblemSidebar}
          title="Expand Problem Statement"
          aria-label="Expand Problem Statement"
          className="cursor-pointer rounded-md bg-[#F1EFEA] p-1.5 text-[#141518] transition-colors hover:bg-[#E4E1D8]"
        >
          <ChevronsRight className="h-4 w-4" />
        </button>

        <div className="flex flex-col gap-1.5">
          {conceptData?.questions.map((q, idx) => {
            const isActive = q.id === activeQuestionId;
            const isSolved = Boolean(solvedQuestionIds[q.id]);
            return (
              <button
                key={q.id}
                type="button"
                onClick={() => selectQuestion(q.id)}
                title={`${q.title}${isSolved ? " (Solved)" : ""}`}
                className={`relative flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg text-xs font-bold transition-colors ${
                  isActive
                    ? "bg-[#15803D] text-white"
                    : isSolved
                      ? "border border-[#BBF7D0] bg-[#ECFDF3] text-[#15803D]"
                      : "bg-[#F1EFEA] text-[#52555E] hover:text-[#141518]"
                }`}
              >
                Q{idx + 1}
              </button>
            );
          })}
        </div>

        <span className="mt-2 rotate-180 font-mono text-[11px] uppercase tracking-wider text-[#52555E] [writing-mode:vertical-rl]">
          Problem Spec
        </span>
      </section>
    );
  }

  const activeQuestionIndex =
    conceptData?.questions.findIndex((q) => q.id === activeQuestionId) ?? -1;
  const activeQuestion =
    activeQuestionIndex >= 0
      ? conceptData?.questions[activeQuestionIndex]
      : undefined;
  const difficultyLabel = !activeQuestion
    ? ""
    : activeQuestion.difficulty <= 1
      ? "Foundation"
      : activeQuestion.difficulty === 2
        ? "Core"
        : activeQuestion.difficulty === 3
          ? "Transfer"
          : "Edge-Case";

  return (
    <section className="flex h-full flex-col overflow-hidden border-r border-[#E2DFD7] bg-white">
      {/* Top Header Bar: Q1–Q4 Tabs + Collapse Button */}
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-[#E2DFD7] px-3">
        <div className="flex items-center gap-0.5 overflow-x-auto">
          {conceptData?.questions.map((q, idx) => {
            const isActive = q.id === activeQuestionId;
            const isSolved = Boolean(solvedQuestionIds[q.id]);
            const qType = q.question_type ?? "code";
            const badgeLabel =
              qType === "mcq"
                ? "MCQ"
                : qType === "predict"
                  ? "PREDICT"
                  : "CODE";
            return (
              <button
                key={q.id}
                type="button"
                onClick={() => selectQuestion(q.id)}
                title={q.title}
                className={`relative inline-flex shrink-0 cursor-pointer items-center gap-1 px-2.5 py-2.5 text-xs font-bold transition-colors ${
                  isActive
                    ? "text-[#15803D]"
                    : "text-[#52555E] hover:text-[#141518]"
                }`}
              >
                <span>Q{idx + 1}</span>
                <span
                  className={`rounded px-1 py-0.5 font-mono text-[9px] font-bold tracking-wider ${
                    qType === "mcq"
                      ? "bg-[#EEF2FF] text-[#4F46E5]"
                      : qType === "predict"
                        ? "bg-[#FEF7EC] text-[#B45309]"
                        : "bg-[#F1EFEA] text-[#52555E]"
                  }`}
                >
                  {badgeLabel}
                </span>
                {isSolved && (
                  <CheckCircle2
                    className="h-3.5 w-3.5 text-[#15803D]"
                    aria-label="Solved"
                  />
                )}
                {isActive && (
                  <motion.span
                    layoutId="practice-question-tab"
                    transition={{ type: "spring", stiffness: 420, damping: 32 }}
                    className="absolute inset-x-0 bottom-0 h-0.5 bg-[#15803D]"
                  />
                )}
              </button>
            );
          })}
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          {activeQuestion && (
            <span
              className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold ${
                activeQuestion.difficulty <= 2
                  ? "border-[#BBF7D0] bg-[#ECFDF3] text-[#15803D]"
                  : "border-[#FDE68A] bg-[#FEF7EC] text-[#B45309]"
              }`}
            >
              Q{activeQuestionIndex + 1} · D{activeQuestion.difficulty}{" "}
              {difficultyLabel}
            </span>
          )}
          <button
            type="button"
            onClick={toggleProblemSidebar}
            title="Collapse Problem Statement"
            aria-label="Collapse Problem Statement"
            className="cursor-pointer rounded-md bg-[#F1EFEA] p-1 text-[#141518] transition-colors hover:bg-[#E4E1D8]"
          >
            <ChevronsLeft className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* BKT Mastery Gate Progress Strip */}
      <div className="shrink-0 border-b border-[#E2DFD7] bg-[#F7F6F2] px-4 py-2 font-mono text-[11px] tabular-nums">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2 text-[#52555E]">
            <span>
              Passes:{" "}
              <strong className="text-[#141518]">{validAttempts}/4</strong>
            </span>
            <span>·</span>
            <span>
              Transfer (Q3/Q4):{" "}
              <strong className="text-[#141518]">{transferPasses}/1</strong>
            </span>
            <span>·</span>
            <span>
              Effective Mastery:{" "}
              <strong className="text-[#141518]">{masteryPct}%</strong> / 80%
            </span>
          </div>
          {needsCalibration ? (
            <span className="rounded-full border border-[#FDE68A] bg-[#FEF7EC] px-2 py-0.5 text-[10px] font-bold text-[#B45309]">
              Needs Calibration
            </span>
          ) : isMastered ? (
            <span className="inline-flex items-center gap-1 rounded-full border border-[#BBF7D0] bg-[#ECFDF3] px-2 py-0.5 text-[10px] font-bold text-[#15803D]">
              <ShieldCheck className="h-3 w-3" />
              MASTERED
            </span>
          ) : (
            <span className="text-[10px] font-semibold text-[#5F626B]">
              Gate: 4 passes + 1 transfer + ≥80%
            </span>
          )}
        </div>
        {waitingForTransfer && (
          <div className="mt-1.5 rounded-md border border-[#FDE68A] bg-[#FEF7EC] px-2.5 py-1 font-sans text-[11px] font-medium text-[#B45309]">
            4 passes and ≥80% reached — pass 1 transfer problem (Q3 or Q4) to
            unlock Mastery.
          </div>
        )}
      </div>

      {/* Upstream Prerequisite Remediation Advisory */}
      {(conceptData?.remediation_targets?.length ?? 0) > 0 && (
        <div className="shrink-0 space-y-1 border-b border-[#C7D7FE] bg-[#EEF3FE] px-4 py-2 text-xs text-[#1D4ED8]">
          {conceptData?.remediation_targets?.map((target) => (
            <div
              key={target.concept_slug}
              className="flex flex-wrap items-center justify-between gap-2"
            >
              <span className="font-medium">
                Repeated friction traced to{" "}
                <strong>{target.concept_title}</strong> — review prerequisite
                fundamentals
              </span>
              <Link
                href={`/workspace/${target.concept_slug}?stage=practice`}
                className="font-bold text-[#1D4ED8] hover:underline"
              >
                Review {target.concept_title} →
              </Link>
            </div>
          ))}
        </div>
      )}

      {/* Scrollable Problem Spec */}
      <div className="flex-1 overflow-y-auto px-5 py-5">
        {!activeQuestion ? (
          <div className="text-sm text-[#52555E]">
            No practice problems available for this concept.
          </div>
        ) : (
          <div className="space-y-6">
            <div>
              <h2 className="text-lg font-extrabold tracking-tight text-[#141518]">
                {activeQuestion.title}
              </h2>
              <div className="mt-1 flex items-center gap-2 font-mono text-[11px] text-[#5F626B]">
                <span>Time limit: {activeQuestion.time_limit_ms}ms</span>
                <span>·</span>
                <span>Memory: {activeQuestion.memory_limit_mb}MB</span>
              </div>
            </div>

            <div className="space-y-1">
              {renderPromptMarkdown(activeQuestion.prompt_markdown)}
            </div>

            {/* Sample Test Cases */}
            {activeQuestion.sample_test_cases.length > 0 && (
              <div className="space-y-3 border-t border-[#E2DFD7] pt-5">
                <div className="font-mono text-[11px] font-bold uppercase tracking-wider text-[#52555E]">
                  Sample Test Cases
                </div>

                {activeQuestion.sample_test_cases.map((tc) => (
                  <div
                    key={tc.index}
                    className="rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] p-3.5"
                  >
                    <div className="mb-2 flex items-center justify-between">
                      <span className="font-mono text-[11px] font-semibold text-[#52555E]">
                        Example #{tc.index + 1}
                      </span>
                      <button
                        type="button"
                        onClick={() => void handleCopySample(tc.index, tc.stdin)}
                        className="inline-flex items-center gap-1 rounded-md border border-[#E2DFD7] bg-white px-2 py-0.5 text-[11px] font-semibold text-[#141518] transition-colors hover:bg-[#F1EFEA]"
                      >
                        {copiedIdx === tc.index ? (
                          <>
                            <Check className="h-3 w-3 text-[#15803D]" />
                            Copied
                          </>
                        ) : (
                          <>
                            <Copy className="h-3 w-3" />
                            Copy stdin
                          </>
                        )}
                      </button>
                    </div>

                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      <div>
                        <div className="mb-1 font-mono text-[10px] uppercase text-[#5F626B]">
                          Input (stdin)
                        </div>
                        <pre className="overflow-x-auto rounded-lg border border-[#E2DFD7] bg-white p-2 font-mono text-xs text-[#141518]">
                          {tc.stdin || "(empty)"}
                        </pre>
                      </div>
                      <div>
                        <div className="mb-1 font-mono text-[10px] uppercase text-[#5F626B]">
                          Expected Output
                        </div>
                        <pre className="overflow-x-auto rounded-lg border border-[#E2DFD7] bg-white p-2 font-mono text-xs text-[#15803D]">
                          {tc.expected_stdout || "(empty)"}
                        </pre>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
