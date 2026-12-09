"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AlertTriangle, ArrowRight, Loader2, Lock, Sparkles, Swords, X } from "lucide-react";
import { FifaConceptCard } from "@/components/arena/FifaConceptCard";
import { NumberTicker } from "@/components/primitives/NumberTicker";
import { SlidingTabs } from "@/components/primitives/SlidingTabs";
import { DiagnosticTestOutModal } from "@/components/skill-tree/DiagnosticTestOutModal";
import { EditorConsolePane } from "@/components/workspace/EditorConsolePane";
import { FloatingMentorOrb } from "@/components/workspace/FloatingMentorOrb";
import { FloatingVideoPlayer } from "@/components/workspace/FloatingVideoPlayer";
import { LectureProblemPane } from "@/components/workspace/LectureProblemPane";
import { MentorChatPane } from "@/components/workspace/MentorChatPane";
import { WorkspaceHeader } from "@/components/workspace/WorkspaceHeader";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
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
  const clearErrorBanner = useWorkspaceStore((s) => s.clearErrorBanner);
  const dismissCardEvolution = useWorkspaceStore((s) => s.dismissCardEvolution);

  const [isCoachCollapsed, setIsCoachCollapsed] = useState(false);
  const [testOutOpen, setTestOutOpen] = useState(false);
  const [mobileLearnPane, setMobileLearnPane] =
    useState<MobileLearnPane>("mentor");
  const [mobilePracticePane, setMobilePracticePane] =
    useState<MobilePracticePane>("code");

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

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[#F7F6F2] text-[#141518]">
      <WorkspaceHeader />

      {errorBanner && (
        <div
          role="alert"
          className="flex shrink-0 items-center justify-between gap-3 border-b border-[#FECDD3] bg-[#FFF1F2] px-4 py-2 text-xs text-[#BE123C]"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{errorBanner}</span>
          </div>
          <button
            type="button"
            onClick={clearErrorBanner}
            className="rounded border border-[#FECDD3] bg-white px-2 py-0.5 text-[11px] font-semibold text-[#BE123C] transition-colors hover:bg-[#FECDD3]/30"
            aria-label="Dismiss error"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Responsive Mobile/Split-Screen Tab Switcher (<1024px) */}
      {!isLoadingConcept && (
        <div className="flex shrink-0 items-center justify-center border-b border-[#E2DFD7] bg-white px-4 py-2 lg:hidden">
          {stage === "learn" ? (
            <SlidingTabs<MobileLearnPane>
              layoutId="mobile-learn-pane-tabs"
              activeId={mobileLearnPane}
              onChange={setMobileLearnPane}
              items={[
                { id: "mentor", label: "AI Mentor & Brief" },
                { id: "code", label: "Scratchpad IDE" },
              ]}
            />
          ) : (
            <SlidingTabs<MobilePracticePane>
              layoutId="mobile-practice-pane-tabs"
              activeId={mobilePracticePane}
              onChange={setMobilePracticePane}
              items={[
                { id: "problem", label: "Problem" },
                { id: "code", label: "Code IDE" },
                { id: "coach", label: "Coach" },
              ]}
            />
          )}
        </div>
      )}

      {isLoadingConcept ? (
        <main className="flex flex-1 items-center justify-center bg-[#F7F6F2]">
          <div className="flex items-center gap-2.5 text-sm font-medium text-[#52555E]">
            <Loader2 className="h-5 w-5 animate-spin text-[#E04F33]" />
            Loading editorial workspace...
          </div>
        </main>
      ) : lockedConceptDetail ? (
        <main className="flex flex-1 items-center justify-center bg-[#F7F6F2] p-6">
          <div className="w-full max-w-lg rounded-2xl border border-[#E2DFD7] bg-white p-6 shadow-sm">
            <div className="inline-flex items-center gap-1.5 rounded-full border border-[#FDE68A] bg-[#FEF7EC] px-2.5 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wider text-[#B45309]">
              <Lock className="h-3 w-3" />
              Prerequisite Gate
            </div>
            <h1 className="mt-3 text-xl font-extrabold tracking-tight text-[#141518]">
              Chapter Locked: {lockedConceptDetail.concept_slug}
            </h1>
            <p className="mt-1.5 text-sm leading-relaxed text-[#52555E]">
              {lockedConceptDetail.message}
            </p>

            {lockedConceptDetail.missing_prerequisites.length > 0 && (
              <div className="mt-4 space-y-2">
                <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F626B]">
                  Missing Prerequisites
                </div>
                {lockedConceptDetail.missing_prerequisites.map((p) => (
                  <Link
                    key={p.slug}
                    href={`/workspace/${p.slug}?stage=practice`}
                    className="flex items-center justify-between rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] px-3.5 py-2.5 text-xs font-semibold text-[#141518] transition-colors hover:border-[#C7D7FE] hover:bg-[#EEF3FE]/60"
                  >
                    <span>
                      {p.title}{" "}
                      <span className="font-mono text-[11px] text-[#52555E]">
                        ({Math.round(p.effective_mastery * 100)}% effective)
                      </span>
                    </span>
                    <ArrowRight className="h-3.5 w-3.5 text-[#1D4ED8]" />
                  </Link>
                ))}
              </div>
            )}

            <div className="mt-5 flex flex-wrap items-center gap-2.5 border-t border-[#ECE9E1] pt-4">
              <button
                type="button"
                onClick={() => setTestOutOpen(true)}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-[#E04F33] px-4 py-2 text-xs font-bold text-white hover:bg-[#C94126]"
              >
                <Sparkles className="h-3.5 w-3.5" />
                Take Diagnostic Test-Out →
              </button>
              <Link
                href="/skill-tree"
                className="inline-flex items-center gap-1.5 rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] px-4 py-2 text-xs font-semibold text-[#141518] hover:bg-[#ECE9E1]"
              >
                Back to Skill Tree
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
      ) : stage === "learn" ? (
        <main className="flex flex-1 overflow-hidden bg-[#F7F6F2]">
          {/* Left Half (52% on lg+, expands to 100% when Mentor is minimized to Orb) */}
          <div
            className={`h-full overflow-hidden border-r border-[#2A2D36] transition-all duration-200 lg:block ${
              isMentorMinimized
                ? "w-full border-r-0"
                : mobileLearnPane === "code"
                  ? "w-full lg:w-[52%] lg:shrink-0"
                  : "hidden lg:w-[52%] lg:shrink-0"
            }`}
          >
            <EditorConsolePane />
          </div>
          {/* Right Half (kept mounted when minimized so speech & streaming never interrupt) */}
          <div
            className={`h-full min-w-0 flex-1 overflow-hidden transition-all duration-200 ${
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
        <main className="flex flex-1 overflow-hidden bg-[#F7F6F2]">
          {/* Left Column: Collapsible Problem Statement */}
          <div
            className={`h-full overflow-hidden transition-all duration-200 lg:block lg:shrink-0 ${
              isProblemSidebarCollapsed ? "lg:w-[44px]" : "lg:w-[34%]"
            } ${mobilePracticePane === "problem" ? "w-full" : "hidden"}`}
          >
            <LectureProblemPane />
          </div>
          {/* Center Column: Full-Height Monaco IDE + Test Console */}
          <div
            className={`h-full min-w-0 flex-1 overflow-hidden lg:block ${
              isMentorMinimized || mobilePracticePane === "code"
                ? "w-full"
                : "hidden"
            }`}
          >
            <EditorConsolePane />
          </div>
          {/* Right Column: Socratic AI Coach (kept mounted when minimized to Orb) */}
          <div
            className={`h-full overflow-hidden transition-all duration-200 lg:shrink-0 ${
              isMentorMinimized
                ? "hidden"
                : isCoachCollapsed
                  ? "hidden lg:block lg:w-[44px]"
                  : mobilePracticePane === "coach"
                    ? "w-full lg:block lg:w-[25%] lg:min-w-[270px]"
                    : "hidden lg:block lg:w-[25%] lg:min-w-[270px]"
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
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs"
        >
          <div className="relative w-full max-w-md rounded-3xl border border-[#272E42] bg-[#141822] p-6 text-white shadow-2xl">
            <button
              type="button"
              onClick={dismissCardEvolution}
              aria-label="Close card evolution modal"
              className="absolute top-4 right-4 cursor-pointer rounded-lg border border-[#272E42] bg-[#0C0E14] p-1.5 text-[#94A3B8] hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>

            <div className="inline-flex items-center gap-1.5 rounded-full border border-[#F59E0B]/40 bg-[#F59E0B]/15 px-3 py-1 font-mono text-[10px] font-bold uppercase tracking-wider text-[#FCD34D]">
              <Sparkles className="h-3 w-3" />
              Card Tier-Up · {cardEvolution.previousRarity} →{" "}
              {cardEvolution.newRarity}
            </div>

            <div className="mt-3 flex items-baseline gap-2">
              <span className="font-mono text-sm text-[#94A3B8]">OVR</span>
              <span className="font-mono text-lg font-bold text-[#64748B] line-through">
                {cardEvolution.previousOvr}
              </span>
              <span className="text-sm text-[#94A3B8]">→</span>
              <NumberTicker
                value={cardEvolution.newOvr}
                className="font-mono text-3xl font-black text-[#4ADE80]"
              />
            </div>

            <div className="mx-auto mt-4 max-w-[270px]">
              <FifaConceptCard card={cardEvolution.card} />
            </div>

            <div className="mt-4 rounded-xl border border-[#15803D]/40 bg-[#052E16]/50 px-3.5 py-2.5 text-xs text-[#BBF7D0]">
              <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#4ADE80]">
                Arena Passive Unlocked
              </span>
              <p className="mt-0.5 font-semibold">
                {cardEvolution.unlockedPassive}
              </p>
            </div>

            <div className="mt-5 flex items-center justify-end gap-2.5">
              <Link
                href="/arena"
                onClick={dismissCardEvolution}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#E04F33] px-4 py-2 text-xs font-bold text-white hover:bg-[#C94126]"
              >
                <Swords className="h-3.5 w-3.5" />
                Deploy in Arena
              </Link>
              <button
                type="button"
                onClick={dismissCardEvolution}
                className="cursor-pointer rounded-xl border border-[#272E42] bg-[#0C0E14] px-4 py-2 text-xs font-semibold text-[#CBD5E1] hover:text-white"
              >
                Continue
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
