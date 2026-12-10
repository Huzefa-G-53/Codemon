"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { WorkspaceShell } from "@/components/workspace/WorkspaceShell";
import type { WorkspaceStage } from "@/types/workspace";

function WorkspaceRouteReader() {
  const searchParams = useSearchParams();
  const rawStage = searchParams.get("stage");
  const initialStage: WorkspaceStage | undefined =
    rawStage === "practice" || rawStage === "learn" ? rawStage : undefined;
  const initialQuestionId = searchParams.get("question")?.trim() || undefined;

  return (
    <WorkspaceShell
      initialStage={initialStage}
      initialQuestionId={initialQuestionId}
    />
  );
}

export default function ConceptWorkspacePage() {
  return (
    <Suspense
      fallback={
        <div className="flex h-screen items-center justify-center bg-[var(--bg-canvas)] text-xs font-medium text-[var(--text-secondary)]">
          Loading workspace...
        </div>
      }
    >
      <WorkspaceRouteReader />
    </Suspense>
  );
}
