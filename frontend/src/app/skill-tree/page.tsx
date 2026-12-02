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
      <main className="flex min-h-screen flex-col items-center justify-center bg-[#F8F7F4] px-6 text-[#141518]">
        <div className="atelier-card w-full max-w-md border-[#FECDD3] p-6 text-center">
          <AlertTriangle className="mx-auto h-7 w-7 text-[#BE123C]" />
          <h1 className="mt-3 text-base font-bold text-[#141518]">
            Could not load Skill Tree
          </h1>
          <p className="mt-1 text-xs text-[#BE123C]">{error}</p>
          <Link
            href="/"
            className="atelier-btn-secondary mt-5 inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Studio
          </Link>
        </div>
      </main>
    );
  }

  if (!tree) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-[#F8F7F4] text-[#52555E]">
        <div className="flex items-center gap-2.5 text-sm font-medium">
          <Loader2 className="h-5 w-5 animate-spin text-[#E04F33]" />
          Loading Concept Dependency Skill Tree...
        </div>
      </main>
    );
  }

  return <SkillTreeCanvas tree={tree} />;
}
