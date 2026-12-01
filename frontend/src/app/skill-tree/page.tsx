"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowLeft, Loader2 } from "lucide-react";
import { SkillTreeCanvas } from "@/components/skill-tree/SkillTreeCanvas";
import { fetchDemoUser, fetchSkillTree } from "@/lib/api";
import type { SkillTreeResponse } from "@/types/skillTree";

export default function SkillTreePage() {
  const [tree, setTree] = useState<SkillTreeResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const user = await fetchDemoUser();
        const data = await fetchSkillTree(user.id);
        if (!active) return;
        setTree(data);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof Error ? err.message : "Failed to load skill tree",
        );
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  if (error) {
    return (
      <main className="flex min-h-screen flex-col items-center justify-center bg-slate-950 px-6 text-slate-100">
        <div className="w-full max-w-md rounded-2xl border border-rose-500/30 bg-slate-900/80 p-6 text-center">
          <AlertTriangle className="mx-auto h-7 w-7 text-rose-400" />
          <h1 className="mt-3 text-base font-semibold text-white">
            Could not load Skill Tree
          </h1>
          <p className="mt-1 text-xs text-rose-300">{error}</p>
          <Link
            href="/"
            className="mt-5 inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-4 py-2 text-xs font-medium text-slate-200 hover:bg-slate-700"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Home
          </Link>
        </div>
      </main>
    );
  }

  if (!tree) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-950 text-slate-300">
        <div className="flex items-center gap-2.5 text-sm">
          <Loader2 className="h-5 w-5 animate-spin text-indigo-400" />
          Loading Concept Dependency Skill Tree...
        </div>
      </main>
    );
  }

  return <SkillTreeCanvas tree={tree} />;
}
