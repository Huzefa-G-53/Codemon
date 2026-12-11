"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AppNavbar } from "@/components/ui/AppNavbar";
import { ErrorState, Skeleton } from "@/components/ui/ds";
import { FlatSkillTreeView } from "@/components/skill-tree/FlatSkillTreeView";
import { useAuthStore } from "@/store/useAuthStore";
import { fetchSkillTree } from "@/lib/api";
import type { SkillTreeResponse } from "@/types/skillTree";

function SkillTreeContent() {
  const searchParams = useSearchParams();
  const initialFocus = searchParams.get("focus");
  const { activeUser } = useAuthStore();

  const [tree, setTree] = useState<SkillTreeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [focusedSlug, setFocusedSlug] = useState<string | null>(initialFocus);

  const load = useCallback(async () => {
    if (!activeUser?.id) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetchSkillTree(activeUser.id);
      setTree(res);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Could not load skill tree.",
      );
    } finally {
      setLoading(false);
    }
  }, [activeUser]);

  useEffect(() => {
    if (!activeUser?.id) return;
    let active = true;
    void fetchSkillTree(activeUser.id)
      .then((res) => {
        if (active) setTree(res);
      })
      .catch((err) => {
        if (active) {
          setErrorMsg(
            err instanceof Error ? err.message : "Could not load skill tree.",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [activeUser?.id]);

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-[var(--bg-canvas)] text-[var(--fg-primary)]">
      <AppNavbar
        active="skill-tree"
        alwaysVisible
        onFocusConceptSlug={(slug) => setFocusedSlug(slug)}
      />

      {loading ? (
        <div className="editorial-shell flex-1 space-y-4 overflow-y-auto py-12">
          <Skeleton className="h-8 w-56" />
          <Skeleton className="h-[60vh] w-full" />
        </div>
      ) : errorMsg || !tree ? (
        <div className="editorial-shell flex-1 overflow-y-auto py-12">
          <ErrorState
            title="Skill tree unavailable"
            message={errorMsg ?? "Empty curriculum response."}
            onRetry={load}
          />
        </div>
      ) : (
        <FlatSkillTreeView
          initialTree={tree}
          focusedSlug={focusedSlug}
          onClearFocus={() => setFocusedSlug(null)}
        />
      )}
    </div>
  );
}

export default function SkillTreePage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-[var(--bg-canvas)] p-8 font-mono text-xs text-[var(--fg-muted)]">
          — Loading skill tree...
        </div>
      }
    >
      <SkillTreeContent />
    </Suspense>
  );
}
