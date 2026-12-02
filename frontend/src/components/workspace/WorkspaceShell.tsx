"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { AlertTriangle, Loader2, X } from "lucide-react";
import { EditorConsolePane } from "@/components/workspace/EditorConsolePane";
import { LectureProblemPane } from "@/components/workspace/LectureProblemPane";
import { MentorChatPane } from "@/components/workspace/MentorChatPane";
import { WorkspaceHeader } from "@/components/workspace/WorkspaceHeader";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import type { WorkspaceStage } from "@/types/workspace";

export function WorkspaceShell() {
  const params = useParams<{ slug: string }>();
  const slug = typeof params?.slug === "string" ? params.slug : "";

  const initWorkspace = useWorkspaceStore((s) => s.initWorkspace);
  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const isLoadingConcept = useWorkspaceStore((s) => s.isLoadingConcept);
  const errorBanner = useWorkspaceStore((s) => s.errorBanner);
  const clearErrorBanner = useWorkspaceStore((s) => s.clearErrorBanner);

  const [isCoachCollapsed, setIsCoachCollapsed] = useState(false);

  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";

  useEffect(() => {
    if (slug) {
      void initWorkspace(slug);
    }
  }, [slug, initWorkspace]);

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[#F8F7F4] text-[#141518]">
      <WorkspaceHeader />

      {errorBanner && (
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-[#FECDD3] bg-[#FFF1F2] px-4 py-2 text-xs text-[#BE123C]">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{errorBanner}</span>
          </div>
          <button
            type="button"
            onClick={clearErrorBanner}
            className="rounded p-1 transition-colors hover:bg-[#FECDD3]/50"
            aria-label="Dismiss error"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {isLoadingConcept ? (
        <main className="flex flex-1 items-center justify-center bg-[#F8F7F4]">
          <div className="flex items-center gap-2.5 text-sm font-medium text-[#52555E]">
            <Loader2 className="h-5 w-5 animate-spin text-[#E04F33]" />
            Loading editorial workspace...
          </div>
        </main>
      ) : stage === "learn" ? (
        <main className="grid h-[calc(100vh-52px)] flex-1 grid-cols-1 overflow-hidden bg-[#F8F7F4] lg:grid-cols-12">
          <div className="h-full overflow-hidden lg:col-span-5">
            <LectureProblemPane />
          </div>
          <div className="h-full overflow-hidden lg:col-span-7">
            <MentorChatPane />
          </div>
        </main>
      ) : (
        <main className="flex h-[calc(100vh-52px)] flex-1 overflow-hidden bg-[#F8F7F4]">
          <div className="h-full w-[34%] shrink-0 overflow-hidden">
            <LectureProblemPane />
          </div>
          <div className="h-full min-w-0 flex-1 overflow-hidden">
            <EditorConsolePane />
          </div>
          <div
            className={`h-full shrink-0 overflow-hidden transition-all duration-200 ${
              isCoachCollapsed ? "w-[44px]" : "w-[24%] min-w-[270px]"
            }`}
          >
            <MentorChatPane
              isCollapsed={isCoachCollapsed}
              onToggleCollapse={() => setIsCoachCollapsed((prev) => !prev)}
            />
          </div>
        </main>
      )}
    </div>
  );
}
