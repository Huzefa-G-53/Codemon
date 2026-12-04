"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowLeft, Loader2 } from "lucide-react";
import { SkillTreeCanvas } from "@/components/skill-tree/SkillTreeCanvas";
import { AppNavbar } from "@/components/ui/AppNavbar";
import {
  checkHealth,
  fetchBattleLobby,
  fetchDemoUser,
  fetchSkillTree,
} from "@/lib/api";
import type { BattleCard } from "@/types/battle";
import type { SkillTreeResponse } from "@/types/skillTree";
import type { DemoUser } from "@/types/workspace";

export default function SkillTreePage() {
  const [tree, setTree] = useState<SkillTreeResponse | null>(null);
  const [deck, setDeck] = useState<BattleCard[]>([]);
  const [user, setUser] = useState<DemoUser | null>(null);
  const [sandboxReady, setSandboxReady] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [healthRes, demoUser] = await Promise.all([
          checkHealth().catch(() => null),
          fetchDemoUser(),
        ]);
        if (!active) return;
        setUser(demoUser);
        setSandboxReady(
          healthRes
            ? healthRes.status === "ok" &&
                healthRes.postgres === "connected" &&
                healthRes.redis === "connected"
            : false,
        );
        const [data, lobby] = await Promise.all([
          fetchSkillTree(demoUser.id),
          fetchBattleLobby(demoUser.id).catch(() => null),
        ]);
        if (!active) return;
        setTree(data);
        if (lobby) setDeck(lobby.deck);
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
      <div className="min-h-screen bg-[#F7F6F2] text-[#141518]">
        <AppNavbar
          sandboxReady={sandboxReady}
          username={user?.username}
          eloRating={user?.elo_rating}
        />
        <main className="flex h-[calc(100vh-56px)] flex-col items-center justify-center px-6">
          <div className="w-full max-w-md rounded-xl border border-[#FECDD3] bg-white p-6 text-center">
            <AlertTriangle className="mx-auto h-7 w-7 text-[#BE123C]" />
            <h1 className="mt-3 text-base font-bold text-[#141518]">
              Could not load Skill Tree
            </h1>
            <p className="mt-1 text-xs text-[#BE123C]">{error}</p>
            <Link
              href="/"
              className="mt-5 inline-flex items-center gap-1.5 rounded-lg border border-[#E2DFD7] border-b-2 border-b-[#D4CFC4] bg-white px-4 py-2 text-xs font-semibold text-[#141518] hover:bg-[#F1EFEA]"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Studio
            </Link>
          </div>
        </main>
      </div>
    );
  }

  if (!tree) {
    return (
      <div className="min-h-screen bg-[#F7F6F2] text-[#141518]">
        <AppNavbar
          sandboxReady={sandboxReady}
          username={user?.username}
          eloRating={user?.elo_rating}
        />
        <main className="flex h-[calc(100vh-56px)] items-center justify-center text-[#52555E]">
          <div className="flex items-center gap-2.5 text-sm font-medium">
            <Loader2 className="h-5 w-5 animate-spin text-[#E04F33]" />
            Loading Concept Dependency Skill Tree...
          </div>
        </main>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#F7F6F2] text-[#141518]">
      <AppNavbar
        sandboxReady={sandboxReady}
        username={user?.username}
        eloRating={user?.elo_rating}
        concepts={tree.nodes}
      />
      <SkillTreeCanvas tree={tree} deck={deck} />
    </div>
  );
}
