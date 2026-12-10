"use client";

import { Fragment, useState } from "react";
import Link from "next/link";
import { AnimatePresence, motion } from "motion/react";
import {
  Check,
  ChevronsLeft,
  ChevronsRight,
  Copy,
} from "lucide-react";
import { MasteryGateMeter } from "@/components/ui/ds";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import {
  MOTION_DURATIONS,
  MOTION_EASINGS,
  MOTION_SPRINGS,
} from "@/components/motion/tokens";

function renderInlineCode(text: string) {
  const parts = text.split(/(`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return (
        <code
          key={idx}
          className="border border-[var(--border)] bg-[var(--bg-surface)] px-1.5 py-0.5 font-mono text-[13.5px] text-[var(--accent)]"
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
          className="mt-4 mb-1.5 font-mono text-[13px] uppercase tracking-[0.12em] text-[var(--fg-muted)]"
        >
          {trimmed.slice(3)}
        </h3>
      );
    }
    if (trimmed.startsWith("### ")) {
      return (
        <h4
          key={idx}
          className="mt-3 mb-1 text-sm font-medium text-[var(--fg-primary)]"
        >
          {trimmed.slice(4)}
        </h4>
      );
    }
    return (
      <p
        key={idx}
        className="text-[15px] leading-[1.7] text-[var(--fg-secondary)]"
      >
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
    } catch {}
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

  if (isProblemSidebarCollapsed) {
    return (
      <section className="flex h-full w-[46px] shrink-0 flex-col items-center gap-3 border-r border-[var(--border)] bg-[var(--bg-surface)] py-3">
        <button
          type="button"
          onClick={toggleProblemSidebar}
          title="Expand Problem Statement"
          aria-label="Expand Problem Statement"
          className="cursor-pointer border border-[var(--border)] bg-[var(--bg-canvas)] p-1.5 text-[var(--fg-primary)] transition-colors hover:border-[var(--border-strong)]"
        >
          <ChevronsRight className="h-4 w-4" strokeWidth={1.5} />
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
                className={`relative flex h-8 w-8 cursor-pointer items-center justify-center border text-xs font-medium tabular-nums transition-colors ${
                  isActive
                    ? "border-[var(--accent)] bg-[var(--accent)] text-[var(--accent-fg)]"
                    : isSolved
                      ? "border-[var(--border-strong)] bg-[var(--bg-elevated)] text-[var(--fg-primary)]"
                      : "border-[var(--border)] bg-[var(--bg-canvas)] text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                }`}
              >
                Q{idx + 1}
              </button>
            );
          })}
        </div>

        <span className="mt-2 rotate-180 text-xs font-medium text-[var(--fg-secondary)] [writing-mode:vertical-rl]">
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
    <section className="flex h-full flex-col overflow-hidden bg-[var(--bg-canvas)]">
      {/* Top Bar: Q1–Q4 Step Selector */}
      <div className="shrink-0 border-b border-[var(--border)] bg-[var(--bg-surface)] px-4 py-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-medium">
            <span className="text-[var(--fg-secondary)]">Sequence</span>
            {activeQuestion && (
              <motion.span
                layoutId="workspace-active-q-badge"
                transition={MOTION_SPRINGS.interactive}
                className="border border-[var(--border-strong)] px-2 py-0.5 text-[var(--fg-primary)]"
              >
                Q{activeQuestionIndex + 1} · {difficultyLabel}
              </motion.span>
            )}
          </div>
          <button
            type="button"
            onClick={toggleProblemSidebar}
            title="Collapse Problem Statement"
            aria-label="Collapse Problem Statement"
            className="cursor-pointer border border-[var(--border)] bg-[var(--bg-canvas)] p-1 text-[var(--fg-secondary)] transition-colors hover:text-[var(--fg-primary)]"
          >
            <ChevronsLeft className="h-4 w-4" strokeWidth={1.5} />
          </button>
        </div>

        {/* Q1–Q4 Step Indicator */}
        <div
          role="tablist"
          aria-label="Practice questions Q1 to Q4"
          className="mt-3 grid grid-cols-4 gap-1.5"
        >
          {conceptData?.questions.map((q, idx) => {
            const isActive = q.id === activeQuestionId;
            const isSolved = Boolean(solvedQuestionIds[q.id]);
            const qType = q.question_type ?? "code";
            const badgeLabel =
              qType === "mcq"
                ? "MCQ"
                : qType === "predict"
                  ? "TRACE"
                  : "CODE";
            return (
              <button
                key={q.id}
                type="button"
                role="tab"
                aria-selected={isActive}
                onClick={() => selectQuestion(q.id)}
                title={q.title}
                className={`relative flex cursor-pointer flex-col items-start border px-2.5 py-2 text-left transition-colors ${
                  isActive
                    ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--fg-primary)]"
                    : isSolved
                      ? "border-[var(--border-strong)] bg-[var(--bg-canvas)] text-[var(--fg-primary)]"
                      : "border-[var(--border)] bg-[var(--bg-canvas)] text-[var(--fg-secondary)] hover:border-[var(--border-strong)]"
                }`}
              >
                <div className="flex w-full items-center justify-between gap-1">
                  <span className="text-xs font-medium tabular-nums">
                    Q{idx + 1}
                  </span>
                  <span
                    className="h-1.5 w-1.5 rounded-full"
                    style={{
                      backgroundColor: isSolved
                        ? "var(--fg-primary)"
                        : isActive
                          ? "var(--accent)"
                          : "var(--border-strong)",
                    }}
                  />
                </div>
                <span className="mt-0.5 text-xs text-[var(--fg-secondary)]">
                  {badgeLabel}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Two-Part Mastery Gate Meter */}
      <div className="shrink-0 border-b border-[var(--border)] bg-[var(--bg-surface)] px-4 py-3">
        <div className="mb-1.5 flex items-center justify-between gap-2 text-xs font-medium">
          <span className="text-[var(--fg-secondary)]">Mastery gate</span>
          <span
            className={
              needsCalibration
                ? "text-[var(--accent)]"
                : isMastered
                  ? "text-[var(--fg-primary)]"
                  : "text-[var(--fg-secondary)]"
            }
          >
            {needsCalibration
              ? "Needs Calibration"
              : isMastered
                ? "Open"
                : "≥80% BKT + 4 solved"}
          </span>
        </div>

        <MasteryGateMeter
          bktPct={masteryPct}
          solvedCount={validAttempts}
          transferPasses={transferPasses}
          compact
        />

        {waitingForTransfer && (
          <div className="mt-2 border border-[var(--accent-border)] bg-[var(--accent-soft)] px-2.5 py-1.5 text-[13px] text-[var(--fg-primary)]">
            4 passes &amp; ≥80% reached — pass 1 transfer problem (Q3 or Q4) to
            seal Mastery.
          </div>
        )}
      </div>

      {/* Upstream Prerequisite Remediation Advisory */}
      {(conceptData?.remediation_targets?.length ?? 0) > 0 && (
        <div className="shrink-0 space-y-1 border-b border-[var(--border)] bg-[var(--bg-elevated)] px-4 py-2 text-[13px] text-[var(--fg-secondary)]">
          {conceptData?.remediation_targets?.map((target) => (
            <div
              key={target.concept_slug}
              className="flex flex-wrap items-center justify-between gap-2"
            >
              <span>
                Friction traced to{" "}
                <strong className="text-[var(--fg-primary)]">
                  {target.concept_title}
                </strong>
              </span>
              <Link
                href={`/workspace/${target.concept_slug}?stage=practice`}
                className="editorial-link text-xs font-medium text-[var(--accent)]"
              >
                Review →
              </Link>
            </div>
          ))}
        </div>
      )}

      {/* Scrollable Problem Spec with horizontal slide + fade transition */}
      <div className="flex-1 overflow-y-auto px-5 py-6">
        {!activeQuestion ? (
          <div className="text-sm text-[var(--fg-secondary)]">
            No practice problems available for this concept.
          </div>
        ) : (
          <AnimatePresence mode="wait">
            <motion.div
              key={activeQuestion.id}
              initial={{ opacity: 0, x: 14 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: -14 }}
              transition={{
                duration: MOTION_DURATIONS.fast,
                ease: MOTION_EASINGS.expoOut,
              }}
              className="space-y-6"
            >
              <div>
                <div className="text-xs font-medium text-[var(--accent)]">
                  Q{activeQuestionIndex + 1} · {difficultyLabel}
                </div>
                <h2 className="mt-1.5 text-xl font-medium tracking-[-0.025em] text-[var(--fg-primary)]">
                  {activeQuestion.title}
                </h2>
                <div className="mt-2 flex items-center gap-3 text-xs tabular-nums text-[var(--fg-secondary)]">
                  <span>Time: {activeQuestion.time_limit_ms}ms</span>
                  <span>·</span>
                  <span>Memory: {activeQuestion.memory_limit_mb}MB</span>
                </div>
              </div>

              <div className="space-y-1">
                {renderPromptMarkdown(activeQuestion.prompt_markdown)}
              </div>

              {activeQuestion.sample_test_cases.length > 0 && (
                <div className="space-y-3 border-t border-[var(--border)] pt-5">
                  <div className="text-xs font-medium text-[var(--fg-secondary)]">
                    Sample Test Cases
                  </div>

                  {activeQuestion.sample_test_cases.map((tc) => (
                    <div
                      key={tc.index}
                      className="border border-[var(--border)] bg-[var(--bg-surface)] p-3.5"
                    >
                      <div className="mb-2 flex items-center justify-between">
                        <span className="text-xs font-medium text-[var(--fg-secondary)]">
                          Example #{tc.index + 1}
                        </span>
                        <button
                          type="button"
                          onClick={() => void handleCopySample(tc.index, tc.stdin)}
                          className="inline-flex cursor-pointer items-center gap-1 border border-[var(--border)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs font-medium text-[var(--fg-primary)] transition-colors hover:border-[var(--border-strong)]"
                        >
                          {copiedIdx === tc.index ? (
                            <>
                              <Check className="h-3 w-3 text-[var(--accent)]" strokeWidth={1.5} />
                              Copied
                            </>
                          ) : (
                            <>
                              <Copy className="h-3 w-3" strokeWidth={1.5} />
                              Copy stdin
                            </>
                          )}
                        </button>
                      </div>

                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <div>
                          <div className="mb-1 text-xs font-medium text-[var(--fg-secondary)]">
                            Input
                          </div>
                          <pre className="overflow-x-auto border border-[var(--border)] bg-[var(--bg-code)] p-2.5 font-mono text-[13.5px] text-[var(--fg-code)]">
                            {tc.stdin || "(empty)"}
                          </pre>
                        </div>
                        <div>
                          <div className="mb-1 text-xs font-medium text-[var(--fg-secondary)]">
                            Expected
                          </div>
                          <pre className="overflow-x-auto border border-[var(--border)] bg-[var(--bg-code)] p-2.5 font-mono text-[13.5px] text-[var(--fg-code)]">
                            {tc.expected_stdout || "(empty)"}
                          </pre>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </motion.div>
          </AnimatePresence>
        )}
      </div>
    </section>
  );
}
