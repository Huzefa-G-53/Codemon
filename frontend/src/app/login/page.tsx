"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  Flame,
  Loader2,
  LockOpen,
  ShieldCheck,
  Sparkles,
  Trophy,
  UserCheck,
} from "lucide-react";
import { demoLogin, fetchDemoUsers } from "@/lib/api";
import { useAuthStore } from "@/store/useAuthStore";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import type { DemoUserCard } from "@/types/workspace";

export default function LoginPage() {
  const router = useRouter();
  const setActiveUser = useAuthStore((s) => s.setActiveUser);
  const resetWorkspace = useWorkspaceStore((s) => s.resetForUserSwitch);

  const [demoUsers, setDemoUsers] = useState<DemoUserCard[]>([]);
  const [loadingCards, setLoadingCards] = useState(true);
  const [usernameInput, setUsernameInput] = useState("");
  const [submittingUser, setSubmittingUser] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchDemoUsers()
      .then((cards) => {
        if (active) {
          setDemoUsers(cards);
          setLoadingCards(false);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setErrorMsg(err instanceof Error ? err.message : "Failed to load demo accounts");
          setLoadingCards(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const handleEnter = async (username: string) => {
    const clean = username.trim();
    if (!clean || submittingUser) return;
    setSubmittingUser(clean);
    setErrorMsg(null);
    try {
      const resp = await demoLogin(clean);
      resetWorkspace();
      setActiveUser({
        id: resp.user.id,
        username: resp.user.username,
        display_name: resp.user.display_name || resp.user.username,
        tagline: resp.user.tagline || "",
        unlock_all: Boolean(resp.user.unlock_all),
        default_language: resp.user.default_language || "cpp",
        elo_rating: resp.user.elo_rating,
        xp: resp.user.xp ?? 0,
        is_guest: resp.user.is_guest,
      });
      router.replace("/");
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Unable to enter with that username");
      setSubmittingUser(null);
    }
  };

  const onFormSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void handleEnter(usernameInput);
  };

  return (
    <div className="min-h-screen bg-[#F7F6F2] text-[#141518]">
      <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14">
        {/* Header */}
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-[#E2DFD7] bg-white px-3 py-1 font-mono text-[11px] font-semibold text-[#52555E]">
              <span className="h-2 w-2 rounded-full bg-[#E04F33]" />
              Codemon Computational Atelier · C++17 Default
            </div>
            <h1 className="mt-3 text-3xl font-extrabold tracking-tight text-[#141518] sm:text-4xl">
              Enter CodeMon
            </h1>
            <p className="mt-1.5 max-w-2xl text-sm text-[#52555E]">
              Pick any of the 6 pre-seeded learner personas below—or sign in with a
              demo username directly. Choose <span className="font-bold text-[#141518]">Huzaifa</span> for
              instant full-curriculum unlock across Skill Tree, Studio, and Arena.
            </p>
          </div>
        </div>

        {/* Direct Username Form */}
        <form
          onSubmit={onFormSubmit}
          className="mt-7 flex flex-col gap-3 rounded-2xl border border-[#E2DFD7] bg-white p-4 shadow-xs sm:flex-row sm:items-center"
        >
          <div className="flex-1">
            <label
              htmlFor="codemon-username-input"
              className="block font-mono text-[11px] font-bold uppercase tracking-wider text-[#52555E]"
            >
              Demo Username
            </label>
            <input
              id="codemon-username-input"
              type="text"
              value={usernameInput}
              onChange={(e) => setUsernameInput(e.target.value)}
              placeholder="Enter username (e.g. huzaifa, aarav, meera, rohan, ananya, kabir)"
              className="mt-1 w-full rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] px-3.5 py-2.5 text-sm font-medium text-[#141518] placeholder:text-[#7A7E87] focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={!usernameInput.trim() || submittingUser !== null}
            className="inline-flex cursor-pointer items-center justify-center gap-2 rounded-xl bg-[#141518] px-5 py-3 text-sm font-bold text-white transition-colors hover:bg-[#272A34] disabled:cursor-not-allowed disabled:opacity-50 sm:mt-5"
          >
            {submittingUser && submittingUser.toLowerCase() === usernameInput.trim().toLowerCase() ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <ArrowRight className="h-4 w-4" />
            )}
            Enter CodeMon
          </button>
        </form>

        {errorMsg && (
          <div className="mt-4 rounded-xl border border-[#FECDD3] bg-[#FFF1F2] px-4 py-3 text-xs font-semibold text-[#BE123C]">
            {errorMsg}
          </div>
        )}

        {/* 6 Demo User Cards */}
        <div className="mt-8">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-mono text-xs font-bold uppercase tracking-wider text-[#52555E]">
              Pre-Seeded Demo Accounts ({demoUsers.length || 6})
            </h2>
            <span className="font-mono text-[11px] text-[#5F626B]">
              One click · Instant telemetry & AI Memory isolation
            </span>
          </div>

          {loadingCards ? (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {Array.from({ length: 6 }).map((_, idx) => (
                <div
                  key={idx}
                  className="h-48 animate-pulse rounded-2xl border border-[#E2DFD7] bg-white/70 p-5"
                />
              ))}
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {demoUsers.map((card) => {
                const isHuzaifa = card.unlock_all;
                const isBusy =
                  submittingUser !== null &&
                  submittingUser.toLowerCase() === card.username.toLowerCase();

                return (
                  <button
                    key={card.id}
                    type="button"
                    disabled={submittingUser !== null}
                    onClick={() => void handleEnter(card.username)}
                    className={`group flex cursor-pointer flex-col justify-between rounded-2xl border p-5 text-left transition-all disabled:cursor-not-allowed disabled:opacity-60 ${
                      isHuzaifa
                        ? "border-[#E04F33] bg-gradient-to-br from-[#FFFDF9] via-white to-[#FDF1EE] shadow-md ring-1 ring-[#E04F33]/20 hover:shadow-lg"
                        : "border-[#E2DFD7] bg-white shadow-xs hover:border-[#CFCBC0] hover:shadow-md"
                    }`}
                  >
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="text-base font-extrabold text-[#141518]">
                              {card.display_name}
                            </span>
                            {isHuzaifa && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-[#E04F33] px-2 py-0.5 font-mono text-[10px] font-bold tracking-wide text-white">
                                <LockOpen className="h-2.5 w-2.5" />
                                ALL UNLOCKED · TESTER
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 font-mono text-xs text-[#5F626B]">
                            @{card.username} · C++17
                          </div>
                        </div>

                        {isBusy ? (
                          <Loader2 className="h-4 w-4 shrink-0 animate-spin text-[#E04F33]" />
                        ) : isHuzaifa ? (
                          <ShieldCheck className="h-5 w-5 shrink-0 text-[#E04F33]" />
                        ) : (
                          <UserCheck className="h-4 w-4 shrink-0 text-[#9CA3AF] group-hover:text-[#141518]" />
                        )}
                      </div>

                      <p className="mt-3 text-xs leading-relaxed text-[#52555E]">
                        {card.tagline}
                      </p>
                    </div>

                    <div className="mt-4 border-t border-[#ECE9E1] pt-3">
                      <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px]">
                        <span className="inline-flex items-center gap-1 font-semibold text-[#141518]">
                          <Trophy className="h-3.5 w-3.5 text-[#D97706]" />
                          Elo {card.elo}
                        </span>
                        <span className="inline-flex items-center gap-1 font-semibold text-[#1D4ED8]">
                          <Sparkles className="h-3.5 w-3.5" />
                          {card.xp} XP
                        </span>
                        <span className="inline-flex items-center gap-1 font-semibold text-[#047857]">
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          {card.unlocked_concepts_count} / {card.total_concepts_count} Concepts
                        </span>
                      </div>
                      <div className="mt-2.5 flex items-center justify-between text-[11px] font-bold text-[#141518]">
                        <span className="inline-flex items-center gap-1 text-[#5F626B]">
                          <Flame className="h-3.5 w-3.5 text-[#E04F33]" />
                          {card.streak_days}d streak
                        </span>
                        <span className="inline-flex items-center gap-1 text-[#E04F33] group-hover:translate-x-0.5 transition-transform">
                          Sign in as {card.display_name}
                          <ArrowRight className="h-3.5 w-3.5" />
                        </span>
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
