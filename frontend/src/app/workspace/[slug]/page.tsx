import { Suspense } from "react";
import { WorkspaceShell } from "@/components/workspace/WorkspaceShell";

export default function ConceptWorkspacePage() {
  return (
    <Suspense
      fallback={
        <div className="flex h-screen items-center justify-center bg-slate-950 text-sm text-slate-400">
          Loading cognitive workspace...
        </div>
      }
    >
      <WorkspaceShell />
    </Suspense>
  );
}
