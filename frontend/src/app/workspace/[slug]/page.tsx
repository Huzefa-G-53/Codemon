import { Suspense } from "react";
import { WorkspaceShell } from "@/components/workspace/WorkspaceShell";

export default function ConceptWorkspacePage() {
  return (
    <Suspense
      fallback={
        <div className="flex h-screen items-center justify-center bg-[#F8F7F4] text-sm font-medium text-[#52555E]">
          Loading editorial workspace...
        </div>
      }
    >
      <WorkspaceShell />
    </Suspense>
  );
}
