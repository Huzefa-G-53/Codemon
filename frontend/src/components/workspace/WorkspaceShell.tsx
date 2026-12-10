"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { AlertTriangle, ArrowRight, Loader2, Lock, RotateCcw, X } from "lucide-react";
import { FifaConceptCard } from "@/components/arena/FifaConceptCard";
import { AnimatedNumber } from "@/components/ui/AnimatedNumber";
import { Button } from "@/components/ui/Button";
import { DiagnosticTestOutModal } from "@/components/skill-tree/DiagnosticTestOutModal";
import { EditorConsolePane } from "@/components/workspace/EditorConsolePane";
import { FloatingMentorOrb } from "@/components/workspace/FloatingMentorOrb";
import { FloatingVideoPlayer } from "@/components/workspace/FloatingVideoPlayer";
import { LectureProblemPane } from "@/components/workspace/LectureProblemPane";
import { MentorChatPane } from "@/components/workspace/MentorChatPane";
import { WorkspaceHeader } from "@/components/workspace/WorkspaceHeader";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import { MOTION_DURATIONS, MOTION_EASINGS } from "@/components/motion/tokens";
import type { WorkspaceStage } from "@/types/workspace";

type MobileLearnPane = "code" | "mentor";
type MobilePracticePane = "problem" | "code" | "coach";

interface WorkspaceShellProps {
  initialStage?: WorkspaceStage;
  initialQuestionId?: string;
}

export function WorkspaceShell({
  initialStage,
  initialQuestionId,
}: WorkspaceShellProps = {}) {
  const params = useParams<{ slug: string }>();
  const slug = typeof params?.slug === "string" ? params.slug : "";

  const initWorkspace = useWorkspaceStore((s) => s.initWorkspace);
  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const isProblemSidebarCollapsed = useWorkspaceStore(
    (s) => s.isProblemSidebarCollapsed,
  );
  const isLoadingConcept = useWorkspaceStore((s) => s.isLoadingConcept);
  const errorBanner = useWorkspaceStore((s) => s.errorBanner);
  const lockedConceptDetail = useWorkspaceStore((s) => s.lockedConceptDetail);
  const cardEvolution = useWorkspaceStore((s) => s.cardEvolution);
  const isMentorMinimized = useWorkspaceStore((s) => s.isMentorMinimized);
  const lastEvaluation = useWorkspaceStore((s) => s.lastEvaluation);
  const lastExecution = useWorkspaceStore((s) => s.lastExecution);
  const conceptData = useWorkspaceStore((s) => s.conceptData);
  const messages = useWorkspaceStore((s) => s.messages);
  const sendMentorMessage = useWorkspaceStore((s) => s.sendMentorMessage);
  const runScratchpad = useWorkspaceStore((s) => s.runScratchpad);
  const clearErrorBanner = useWorkspaceStore((s) => s.clearErrorBanner);
  const dismissCardEvolution = useWorkspaceStore((s) => s.dismissCardEvolution);

  const handleRetryError = () => {
    const msg = errorBanner ?? "";
    clearErrorBanner();
    if (msg.startsWith("Mentor chat error:")) {
      const lastUserMsg = [...messages].reverse().find((m) => m.role === "user");
      void sendMentorMessage(
        lastUserMsg?.content ?? "Teach me this topic step by step",
      );
      return;
    }
    if (!conceptData && slug) {
      void initWorkspace(slug, {
        stage: initialStage,
        questionId: initialQuestionId,
      });
      return;
    }
    void runScratchpad();
  };

  const [isCoachCollapsed, setIsCoachCollapsed] = useState(false);
  const [isFocusMode, setIsFocusMode] = useState(false);
  const [testOutOpen, setTestOutOpen] = useState(false);
  const [passSweepKey, setPassSweepKey] = useState(0);
  const [mobileLearnPane, setMobileLearnPane] =
    useState<MobileLearnPane>("mentor");
  const [mobilePracticePane, setMobilePracticePane] =
    useState<MobilePracticePane>("code");

  // Resizable split ratios
  const [learnLeftPct, setLearnLeftPct] = useState(52);
  const [problemPct, setProblemPct] = useState(34);
  const [coachPct, setCoachPct] = useState(26);
  const mainRef = useRef<HTMLElement | null>(null);
  const draggingSplitRef = useRef<"learn" | "problem" | "coach" | null>(null);
  const prevAttemptIdRef = useRef<string | null>(null);

  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";

  useEffect(() => {
    if (slug) {
      void initWorkspace(slug, {
        stage: initialStage,
        questionId: initialQuestionId,
      });
    }
  }, [slug, initialStage, initialQuestionId, initWorkspace]);

  useEffect(() => {
    return () => {
      useWorkspaceStore.getState().stopSpeech();
    };
  }, []);

  // Trigger single restrained accent-line sweep when a submission passes
  useEffect(() => {
    if (
      lastEvaluation?.attempt_id &&
      lastEvaluation.attempt_id !== prevAttemptIdRef.current &&
      lastExecution?.passed
    ) {
      prevAttemptIdRef.current = lastEvaluation.attempt_id;
      const raf = window.requestAnimationFrame(() =>
        setPassSweepKey((k) => k + 1),
      );
      return () => window.cancelAnimationFrame(raf);
    }
  }, [lastEvaluation?.attempt_id, lastExecution?.passed]);

  useEffect(() => {
    const onPointerMove = (e: PointerEvent) => {
      const kind = draggingSplitRef.current;
      const container = mainRef.current;
      if (!kind || !container) return;
      const rect = container.getBoundingClientRect();
      if (rect.width <= 0) return;
      const relPct = ((e.clientX - rect.left) / rect.width) * 100;

      if (kind === "learn") {
        setLearnLeftPct(Math.max(30, Math.min(72, relPct)));
      } else if (kind === "problem") {
        setProblemPct(Math.max(22, Math.min(48, relPct)));
      } else if (kind === "coach") {
        const rightPct = 100 - relPct;
        setCoachPct(Math.max(20, Math.min(42, rightPct)));
      }
    };

    const onPointerUp = () => {
      if (draggingSplitRef.current) {
        draggingSplitRef.current = null;
        document.body.style.cursor = "";
        document.body.style.userSelect = "";
      }
    };

    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    return () => {
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
    };
  }, []);

  const beginSplitDrag = (kind: "learn" | "problem" | "coach") => {
    draggingSplitRef.current = kind;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
  };

  return (
    <div className="relative flex h-screen flex-col overflow-hidden bg-[var(--bg-canvas)] text-[var(--fg-primary)]">
      {/* Restrained single accent-line sweep across top on pass */}
      <AnimatePresence>
        {passSweepKey > 0 && (
          <motion.div
            key={passSweepKey}
            aria-hidden="true"
            initial={{ scaleX: 0, opacity: 1 }}
            animate={{ scaleX: 1, opacity: 0 }}
            transition={{
              scaleX: { duration: MOTION_DURATIONS.slow, ease: MOTION_EASINGS.expoOut },
              opacity: { duration: MOTION_DURATIONS.dramatic, delay: 0.25 },
            }}
            style={{ transformOrigin: "left center" }}
            className="pointer-events-none fixed inset-x-0 top-0 z-50 h-[2px] bg-[var(--accent)]"
          />
        )}
      </AnimatePresence>

      <WorkspaceHeader
        isFocusMode={isFocusMode}
        onToggleFocusMode={() => setIsFocusMode((prev) => !prev)}
      />

      {/* Dismissible floating error toast (never pushes layout down) */}
      <AnimatePresence>
        {errorBanner && (
          <motion.div
            role="alert"
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 12 }}
            transition={{ duration: 0.18 }}
            className="fixed right-6 bottom-6 z-50 flex w-[calc(100vw-3rem)] max-w-md items-center justify-between gap-3 rounded-[8px] bg-[var(--bg-elevated)] px-4 py-3 text-[13px] text-[var(--fg-primary)] shadow-2xl ring-1 ring-[var(--border-strong)]"
          >
            <div className="flex min-w-0 items-center gap-2.5">
              <AlertTriangle
                className="h-4 w-4 shrink-0 text-[var(--danger)]"
                strokeWidth={1.6}
              />
              <span className="truncate text-[var(--fg-primary)]">{errorBanner}</span>
            </div>
            <div className="flex shrink-0 items-center gap-1.5">
              <button
                type="button"
                onClick={handleRetryError}
                className="inline-flex cursor-pointer items-center gap-1 rounded-[6px] bg-[var(--bg-surface)] px-2.5 py-1 text-[12px] font-medium text-[var(--fg-primary)] transition-colors hover:bg-[var(--bg-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
              >
                <RotateCcw className="h-3 w-3" strokeWidth={1.6} />
                Retry
              </button>
              <button
                type="button"
                onClick={clearErrorBanner}
                className="inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-[6px] text-[var(--fg-muted)] transition-colors hover:bg-[var(--bg-hover)] hover:text-[var(--fg-primary)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
                aria-label="Dismiss error"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.6} />
              </button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Responsive Mobile/Tablet Tab Switcher (<1024px) */}
      {!isLoadingConcept && (
        <div className="flex shrink-0 items-center justify-center border-b border-[var(--border)] bg-[var(--bg-canvas)] px-4 py-2 lg:hidden">
          {stage === "learn" ? (
            <div className="flex rounded-[8px] bg-[var(--bg-surface)] p-1 text-[13px] font-medium">
              {(
                [
                  { id: "mentor" as const, label: "Mentor" },
                  { id: "code" as const, label: "Code" },
                ] as const
              ).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setMobileLearnPane(t.id)}
                  className={`cursor-pointer rounded-[6px] px-4 py-1 transition-colors ${
                    mobileLearnPane === t.id
                      ? "bg-[var(--bg-elevated)] text-[var(--fg-primary)]"
                      : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>
          ) : (
            <div className="flex rounded-[8px] bg-[var(--bg-surface)] p-1 text-[13px] font-medium">
              {(
                [
                  { id: "problem" as const, label: "Problem" },
                  { id: "code" as const, label: "Editor" },
                  { id: "coach" as const, label: "Coach" },
                ] as const
              ).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setMobilePracticePane(t.id)}
                  className={`cursor-pointer rounded-[6px] px-4 py-1 transition-colors ${
                    mobilePracticePane === t.id
                      ? "bg-[var(--bg-elevated)] text-[var(--fg-primary)]"
                      : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {isLoadingConcept ? (
        <main className="flex flex-1 items-center justify-center bg-[var(--bg-canvas)]">
          <div className="flex items-center gap-2.5 text-sm font-medium text-[var(--fg-secondary)]">
            <Loader2 className="h-4 w-4 animate-spin text-[var(--accent)]" strokeWidth={1.5} />
            Loading workspace telemetry
          </div>
        </main>
      ) : lockedConceptDetail ? (
        <main className="flex flex-1 items-center justify-center bg-[var(--bg-canvas)] p-6">
          <div className="w-full max-w-lg border border-[var(--border-strong)] bg-[var(--bg-surface)] p-7">
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--accent)]">
              <Lock className="h-3.5 w-3.5" strokeWidth={1.5} />
              <span>Prerequisite Gate</span>
            </div>
            <h1 className="mt-3 text-xl font-medium tracking-[-0.025em] text-[var(--fg-primary)]">
              Chapter Locked: {lockedConceptDetail.concept_slug}
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-[var(--fg-secondary)]">
              {lockedConceptDetail.message}
            </p>

            {lockedConceptDetail.missing_prerequisites.length > 0 && (
              <div className="mt-5 space-y-2 border-t border-[var(--border)] pt-4">
                <div className="text-xs font-medium text-[var(--fg-secondary)]">
                  Missing Prerequisites
                </div>
                {lockedConceptDetail.missing_prerequisites.map((p) => (
                  <Link
                    key={p.slug}
                    href={`/workspace/${p.slug}?stage=practice`}
                    className="flex items-center justify-between border border-[var(--border)] bg-[var(--bg-canvas)] px-3.5 py-2.5 text-xs font-medium text-[var(--fg-primary)] transition-colors hover:border-[var(--accent)]"
                  >
                    <span>
                      {p.title}{" "}
                      <span className="tabular-nums text-[var(--fg-secondary)]">
                        ({Math.round(p.effective_mastery * 100)}%)
                      </span>
                    </span>
                    <ArrowRight className="h-3.5 w-3.5 text-[var(--accent)]" strokeWidth={1.5} />
                  </Link>
                ))}
              </div>
            )}

            <div className="mt-6 flex flex-wrap items-center gap-3 border-t border-[var(--border)] pt-5">
              <Button
                variant="primary"
                size="md"
                onClick={() => setTestOutOpen(true)}
              >
                Take Diagnostic Test-Out
              </Button>
              <Link href="/skill-tree">
                <Button variant="secondary" size="md">
                  Back to Skill Tree
                </Button>
              </Link>
            </div>
          </div>

          {testOutOpen && (
            <DiagnosticTestOutModal
              slug={lockedConceptDetail.concept_slug}
              chapterTitle={lockedConceptDetail.concept_slug}
              onClose={() => setTestOutOpen(false)}
              onPassed={() => {
                setTestOutOpen(false);
                void initWorkspace(slug, {
                  stage: initialStage,
                  questionId: initialQuestionId,
                });
              }}
            />
          )}
        </main>
      ) : isFocusMode ? (
        <main className="flex flex-1 overflow-hidden bg-[var(--bg-canvas)]">
          <div className="h-full w-full overflow-hidden">
            <EditorConsolePane />
          </div>
        </main>
      ) : stage === "learn" ? (
        <main
          ref={mainRef}
          className="flex flex-1 overflow-hidden bg-[var(--bg-canvas)]"
        >
          {/* Left: Editor + Output */}
          <div
            style={
              !isMentorMinimized
                ? { ["--split-w" as string]: `${learnLeftPct}%` }
                : undefined
            }
            className={`h-full overflow-hidden lg:block ${
              isMentorMinimized
                ? "w-full"
                : mobileLearnPane === "code"
                  ? "w-full lg:w-[var(--split-w)] lg:shrink-0"
                  : "hidden lg:w-[var(--split-w)] lg:shrink-0"
            }`}
          >
            <EditorConsolePane />
          </div>

          {/* Hairline draggable divider */}
          {!isMentorMinimized && (
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize editor and mentor panes"
              onPointerDown={() => beginSplitDrag("learn")}
              onDoubleClick={() => setLearnLeftPct(52)}
              title="Drag to resize · Double-click to reset"
              className="group relative hidden w-[5px] shrink-0 cursor-col-resize items-center justify-center bg-[var(--bg-canvas)] lg:flex"
            >
              <span className="h-full w-[1px] bg-[var(--border)] transition-colors group-hover:bg-[var(--accent)]" />
            </div>
          )}

          {/* Right: AI Mentor */}
          <div
            className={`h-full min-w-0 flex-1 overflow-hidden ${
              isMentorMinimized
                ? "hidden"
                : mobileLearnPane === "mentor"
                  ? "w-full lg:block"
                  : "hidden lg:block"
            }`}
          >
            <MentorChatPane />
          </div>
        </main>
      ) : (
        <main
          ref={mainRef}
          className="flex flex-1 overflow-hidden bg-[var(--bg-canvas)]"
        >
          {/* Left: Problem Spec */}
          <div
            style={
              !isProblemSidebarCollapsed
                ? { ["--prob-w" as string]: `${problemPct}%` }
                : undefined
            }
            className={`h-full overflow-hidden lg:block lg:shrink-0 ${
              isProblemSidebarCollapsed
                ? "lg:w-[46px]"
                : "lg:w-[var(--prob-w)]"
            } ${mobilePracticePane === "problem" ? "w-full" : "hidden"}`}
          >
            <LectureProblemPane />
          </div>

          {!isProblemSidebarCollapsed && (
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize problem and editor panes"
              onPointerDown={() => beginSplitDrag("problem")}
              onDoubleClick={() => setProblemPct(34)}
              title="Drag to resize · Double-click to reset"
              className="group relative hidden w-[5px] shrink-0 cursor-col-resize items-center justify-center bg-[var(--bg-canvas)] lg:flex"
            >
              <span className="h-full w-[1px] bg-[var(--border)] transition-colors group-hover:bg-[var(--accent)]" />
            </div>
          )}

          {/* Center: Editor + Output */}
          <div
            className={`h-full min-w-0 flex-1 overflow-hidden lg:block ${
              isMentorMinimized || mobilePracticePane === "code"
                ? "w-full"
                : "hidden"
            }`}
          >
            <EditorConsolePane />
          </div>

          {!isMentorMinimized && !isCoachCollapsed && (
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize editor and coach panes"
              onPointerDown={() => beginSplitDrag("coach")}
              onDoubleClick={() => setCoachPct(26)}
              title="Drag to resize · Double-click to reset"
              className="group relative hidden w-[5px] shrink-0 cursor-col-resize items-center justify-center bg-[var(--bg-canvas)] lg:flex"
            >
              <span className="h-full w-[1px] bg-[var(--border)] transition-colors group-hover:bg-[var(--accent)]" />
            </div>
          )}

          {/* Right: Socratic AI Coach */}
          <div
            style={
              !isMentorMinimized && !isCoachCollapsed
                ? { ["--coach-w" as string]: `${coachPct}%` }
                : undefined
            }
            className={`h-full overflow-hidden lg:shrink-0 ${
              isMentorMinimized
                ? "hidden"
                : isCoachCollapsed
                  ? "hidden lg:block lg:w-[46px]"
                  : mobilePracticePane === "coach"
                    ? "w-full lg:block lg:w-[var(--coach-w)] lg:min-w-[260px]"
                    : "hidden lg:block lg:w-[var(--coach-w)] lg:min-w-[260px]"
            }`}
          >
            <MentorChatPane
              isCollapsed={isCoachCollapsed}
              onToggleCollapse={() => setIsCoachCollapsed((prev) => !prev)}
            />
          </div>
        </main>
      )}

      {!isLoadingConcept && !lockedConceptDetail && isMentorMinimized && (
        <FloatingMentorOrb />
      )}

      {!isLoadingConcept && !lockedConceptDetail && (
        <FloatingVideoPlayer key={conceptSlug || "none"} />
      )}

      {cardEvolution && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Concept Card Tier-Up Evolution"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-[2px]"
        >
          <div className="relative w-full max-w-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] p-6 text-[var(--fg-primary)]">
            <button
              type="button"
              onClick={dismissCardEvolution}
              aria-label="Close card evolution modal"
              className="absolute top-4 right-4 flex h-8 w-8 cursor-pointer items-center justify-center border border-[var(--border)] text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
            >
              <X className="h-4 w-4" strokeWidth={1.5} />
            </button>

            <p className="text-xs font-medium text-[var(--accent)]">
              Tier Promotion · {cardEvolution.previousRarity} →{" "}
              {cardEvolution.newRarity}
            </p>

            <div className="mt-3 flex items-baseline gap-2.5">
              <span className="text-xs font-medium text-[var(--fg-secondary)]">OVR</span>
              <span className="text-base tabular-nums text-[var(--fg-muted)] line-through">
                {cardEvolution.previousOvr}
              </span>
              <span className="text-xs text-[var(--fg-muted)]">→</span>
              <AnimatedNumber
                value={cardEvolution.newOvr}
                triggerOnView={false}
                className="text-3xl font-medium text-[var(--accent)]"
              />
            </div>

            <div className="mx-auto mt-4 max-w-[270px]">
              <FifaConceptCard card={cardEvolution.card} />
            </div>

            <div className="mt-4 border border-[var(--border)] bg-[var(--bg-surface)] px-3.5 py-2.5 text-xs">
              <span className="text-xs font-medium text-[var(--accent)]">
                Arena Passive Unlocked
              </span>
              <p className="mt-1 font-medium text-[var(--fg-primary)]">
                {cardEvolution.unlockedPassive}
              </p>
            </div>

            <div className="mt-5 flex items-center justify-end gap-2.5">
              <Link href="/arena" onClick={dismissCardEvolution}>
                <Button variant="primary" size="sm">
                  Deploy in Arena
                </Button>
              </Link>
              <Button variant="secondary" size="sm" onClick={dismissCardEvolution}>
                Continue
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
