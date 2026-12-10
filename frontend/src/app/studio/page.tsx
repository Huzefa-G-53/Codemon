import { Suspense } from "react";
import { StudioHome } from "@/components/studio/StudioHome";

export default function StudioPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-[var(--bg-canvas)] p-8 font-mono text-xs uppercase tracking-[0.14em] text-[var(--fg-muted)]">
          — Loading Studio...
        </div>
      }
    >
      <StudioHome />
    </Suspense>
  );
}
