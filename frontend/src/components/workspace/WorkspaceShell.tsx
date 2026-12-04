"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { AlertTriangle, Loader2, X } from "lucide-react";
import { SlidingTabs } from "@/components/primitives/SlidingTabs";
import { EditorConsolePane } from "@/components/workspace/EditorConsolePane";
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
  const isVideoPipOpen = useWorkspaceStore((s) => s.isVideoPipOpen);
  const isProblemSidebarCollapsed = useWorkspaceStore(
    (s) => s.isProblemSidebarCollapsed,
  );
  const isLoadingConcept = useWorkspaceStore((s) => s.isLoadingConcept);
  const errorBanner = useWorkspaceStore((s) => s.errorBanner);
  const clearErrorBanner = useWorkspaceStore((s) => s.clearErrorBanner);

  const [isCoachCollapsed, setIsCoachCollapsed] = useState(false);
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
      ) : stage === "learn" ? (
        <main className="flex flex-1 overflow-hidden bg-[#F7F6F2]">
          {/* Left Half (52% on lg+): Full-Height Scratchpad IDE */}
          <div
            className={`h-full overflow-hidden border-r border-[#2A2D36] lg:block lg:w-[52%] lg:shrink-0 ${
              mobileLearnPane === "code" ? "w-full" : "hidden"
            }`}
          >
            <EditorConsolePane />
          </div>
          {/* Right Half (48% on lg+): Adaptive AI Mentor + Inline Memory Trace */}
          <div
            className={`h-full min-w-0 flex-1 overflow-hidden lg:block ${
              mobileLearnPane === "mentor" ? "w-full" : "hidden"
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
              mobilePracticePane === "code" ? "w-full" : "hidden"
            }`}
          >
            <EditorConsolePane />
          </div>
          {/* Right Column: Collapsible Socratic AI Coach */}
          <div
            className={`h-full overflow-hidden transition-all duration-200 lg:block lg:shrink-0 ${
              isCoachCollapsed ? "lg:w-[44px]" : "lg:w-[25%] lg:min-w-[270px]"
            } ${mobilePracticePane === "coach" ? "w-full" : "hidden"}`}
          >
            <MentorChatPane
              isCollapsed={isCoachCollapsed}
              onToggleCollapse={() => setIsCoachCollapsed((prev) => !prev)}
            />
          </div>
        </main>
      )}

      {isVideoPipOpen && <FloatingVideoPlayer />}
    </div>
  );
}
