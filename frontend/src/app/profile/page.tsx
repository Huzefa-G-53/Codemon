"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import {
  ArrowUpRight,
  BookOpen,
  Brain,
  ChevronDown,
  ChevronUp,
  Clock,
  Code2,
  Flame,
  Loader2,
  LockOpen,
  LogOut,
  RefreshCw,
  Search,
  Sparkles,
  Swords,
  Trophy,
  Upload,
  UserRoundCheck,
  X,
} from "lucide-react";
import { MemoryImporterModal } from "@/components/profile/MemoryImporterModal";
import { AppNavbar } from "@/components/ui/AppNavbar";
import {
  deleteProfileMemoryItem,
  fetchProfileMe,
  logoutUser,
  refreshProfileMemory,
} from "@/lib/api";
import { useAuthStore } from "@/store/useAuthStore";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import type { ProfileMeResponse } from "@/types/workspace";

const CATEGORY_META: Record<
  string,
  { label: string; badgeClass: string }
> = {
  learning_style: {
    label: "Learning Style",
    badgeClass: "bg-[#EEF3FE] text-[#1D4ED8] border-[#C7D7FE]",
  },
  strengths: {
    label: "Strengths",
    badgeClass: "bg-[#ECFDF5] text-[#047857] border-[#A7F3D0]",
  },
  focus_areas: {
    label: "Focus Areas",
    badgeClass: "bg-[#FFFBEB] text-[#B45309] border-[#FDE68A]",
  },
  coding_habits: {
    label: "Coding Habits",
    badgeClass: "bg-[#FDF1EE] text-[#C2410C] border-[#FED7AA]",
  },
};

const LANG_DISPLAY: Record<string, string> = {
  cpp: "C++17",
  c: "C17",
  python: "Python",
  java: "Java",
};

function formatMemorySourceBadge(source?: string): { label: string; className: string } {
  const s = (source || "").toLowerCase();
  if (s === "imported:chatgpt") {
    return {
      label: "ChatGPT",
      className: "bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]",
    };
  }
  if (s === "imported:gemini") {
    return {
      label: "Gemini",
      className: "bg-[#EEF3FE] text-[#1D4ED8] border-[#C7D7FE]",
    };
  }
  if (s === "imported:claude") {
    return {
      label: "Claude",
      className: "bg-[#FFFBEB] text-[#B45309] border-[#FDE68A]",
    };
  }
  if (s.startsWith("imported:")) {
    return {
      label: "Imported AI",
      className: "bg-[#F3F4F6] text-[#374151] border-[#D1D5DB]",
    };
  }
  return {
    label: "CodeMon Telemetry",
    className: "bg-[#F7F6F2] text-[#52555E] border-[#E2DFD7]",
  };
}

export default function ProfilePage() {
  const router = useRouter();
  const clearActiveUser = useAuthStore((s) => s.clearActiveUser);
  const resetWorkspace = useWorkspaceStore((s) => s.resetForUserSwitch);

  const [profile, setProfile] = useState<ProfileMeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [conceptsOpen, setConceptsOpen] = useState(true);
  const [conceptQuery, setConceptQuery] = useState("");
  const [refreshingMemory, setRefreshingMemory] = useState(false);
  const [deletingMemoryId, setDeletingMemoryId] = useState<string | null>(null);
  const [importerOpen, setImporterOpen] = useState(false);
  const [importNotice, setImportNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchProfileMe()
      .then((data) => {
        if (active) {
          setProfile(data);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setErrorMsg(err instanceof Error ? err.message : "Failed to load profile");
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const filteredConcepts = useMemo(() => {
    const items = profile?.unlocked_concepts ?? [];
    const q = conceptQuery.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (c) =>
        c.title.toLowerCase().includes(q) ||
        c.slug.toLowerCase().includes(q) ||
        c.category.toLowerCase().includes(q),
    );
  }, [conceptQuery, profile]);

  const handleRefreshMemory = async () => {
    if (refreshingMemory) return;
    setRefreshingMemory(true);
    try {
      const updated = await refreshProfileMemory();
      setProfile((prev) => (prev ? { ...prev, ai_memory: updated } : prev));
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to refresh AI memory");
    } finally {
      setRefreshingMemory(false);
    }
  };

  const handleDeleteMemory = async (itemId: string) => {
    if (deletingMemoryId) return;
    setDeletingMemoryId(itemId);
    try {
      const res = await deleteProfileMemoryItem(itemId);
      setProfile((prev) => (prev ? { ...prev, ai_memory: res.ai_memory } : prev));
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to remove memory item");
    } finally {
      setDeletingMemoryId(null);
    }
  };

  const handleLogout = async () => {
    await logoutUser();
    clearActiveUser();
    resetWorkspace();
    router.replace("/login");
  };

  return (
    <div className="min-h-screen bg-[#F7F6F2] text-[#141518]">
      <AppNavbar
        username={profile?.user.username}
        eloRating={profile?.user.elo}
      />

      <main className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
        {loading ? (
          <div className="space-y-4">
            <div className="h-36 animate-pulse rounded-2xl border border-[#E2DFD7] bg-white" />
            <div className="grid gap-4 sm:grid-cols-4">
              {Array.from({ length: 4 }).map((_, i) => (
                <div
                  key={i}
                  className="h-24 animate-pulse rounded-2xl border border-[#E2DFD7] bg-white"
                />
              ))}
            </div>
            <div className="h-64 animate-pulse rounded-2xl border border-[#E2DFD7] bg-white" />
          </div>
        ) : errorMsg && !profile ? (
          <div className="rounded-2xl border border-[#FECDD3] bg-[#FFF1F2] p-6 text-sm font-semibold text-[#BE123C]">
            {errorMsg}
          </div>
        ) : profile ? (
          <div className="space-y-6">
            {errorMsg && (
              <div className="rounded-xl border border-[#FECDD3] bg-[#FFF1F2] px-4 py-2.5 text-xs font-semibold text-[#BE123C]">
                {errorMsg}
              </div>
            )}

            {/* Identity Header */}
            <section className="rounded-2xl border border-[#E2DFD7] bg-white p-6 shadow-xs">
              <div className="flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h1 className="text-2xl font-extrabold tracking-tight text-[#141518] sm:text-3xl">
                      {profile.user.display_name}
                    </h1>
                    {profile.user.unlock_all && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-[#E04F33] px-2.5 py-0.5 font-mono text-[11px] font-bold text-white">
                        <LockOpen className="h-3 w-3" />
                        ALL UNLOCKED
                      </span>
                    )}
                    <span className="inline-flex items-center gap-1 rounded-full border border-[#E2DFD7] bg-[#F7F6F2] px-2.5 py-0.5 font-mono text-[11px] font-semibold text-[#141518]">
                      <Code2 className="h-3 w-3 text-[#1D4ED8]" />
                      {LANG_DISPLAY[profile.user.default_language] ?? "C++17"}
                    </span>
                  </div>

                  <p className="mt-1 font-mono text-xs text-[#5F626B]">
                    @{profile.user.username} · {profile.user.league} League · Level{" "}
                    {profile.user.level}
                  </p>
                  {profile.user.tagline && (
                    <p className="mt-2.5 max-w-2xl text-sm text-[#52555E]">
                      {profile.user.tagline}
                    </p>
                  )}

                  <div className="mt-4 flex flex-wrap items-center gap-3 font-mono text-xs">
                    <span className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] px-3 py-1.5 font-bold text-[#141518]">
                      <Sparkles className="h-3.5 w-3.5 text-[#1D4ED8]" />
                      {profile.user.xp.toLocaleString()} XP · Lv.{profile.user.level}
                    </span>
                    <span className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] px-3 py-1.5 font-bold text-[#141518]">
                      <Trophy className="h-3.5 w-3.5 text-[#D97706]" />
                      Elo {profile.user.elo} ({profile.user.league})
                    </span>
                    <span className="inline-flex items-center gap-1.5 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] px-3 py-1.5 font-bold text-[#141518]">
                      <Flame className="h-3.5 w-3.5 text-[#E04F33]" />
                      {profile.user.streak_days} Day Streak
                    </span>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    href="/login"
                    className="inline-flex items-center gap-1.5 rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] px-3.5 py-2 text-xs font-bold text-[#141518] transition-colors hover:bg-[#ECE9E1]"
                  >
                    <UserRoundCheck className="h-3.5 w-3.5 text-[#1D4ED8]" />
                    Switch Account
                  </Link>
                  <button
                    type="button"
                    onClick={() => void handleLogout()}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-[#FECDD3] bg-[#FFF1F2] px-3.5 py-2 text-xs font-bold text-[#BE123C] transition-colors hover:bg-[#FFE4E6]"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                    Log Out
                  </button>
                </div>
              </div>
            </section>

            {/* Core Performance Strip */}
            <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-2xl border border-[#E2DFD7] bg-white p-4 shadow-xs">
                <div className="flex items-center justify-between text-xs font-semibold text-[#5F626B]">
                  <span>Concepts Unlocked</span>
                  <BookOpen className="h-4 w-4 text-[#047857]" />
                </div>
                <div className="mt-2 text-2xl font-extrabold tabular-nums">
                  {profile.stats.concepts_unlocked} / {profile.stats.concepts_total}
                </div>
                <div className="mt-1 text-[11px] text-[#5F626B]">
                  {profile.user.unlock_all
                    ? "All curriculum nodes accessible"
                    : "Earned via Skill Tree DAG"}
                </div>
              </div>

              <div className="rounded-2xl border border-[#E2DFD7] bg-white p-4 shadow-xs">
                <div className="flex items-center justify-between text-xs font-semibold text-[#5F626B]">
                  <span>Practice Pass Rate</span>
                  <Sparkles className="h-4 w-4 text-[#1D4ED8]" />
                </div>
                <div className="mt-2 text-2xl font-extrabold tabular-nums">
                  {profile.stats.pass_rate}%
                </div>
                <div className="mt-1 text-[11px] text-[#5F626B]">
                  {profile.stats.passed_attempts} / {profile.stats.total_attempts} passed submissions
                </div>
              </div>

              <div className="rounded-2xl border border-[#E2DFD7] bg-white p-4 shadow-xs">
                <div className="flex items-center justify-between text-xs font-semibold text-[#5F626B]">
                  <span>Arena DSA Solved</span>
                  <Code2 className="h-4 w-4 text-[#E04F33]" />
                </div>
                <div className="mt-2 text-2xl font-extrabold tabular-nums">
                  {profile.stats.dsa_solved.total}
                </div>
                <div className="mt-1 font-mono text-[11px] text-[#5F626B]">
                  E:{profile.stats.dsa_solved.easy} · M:{profile.stats.dsa_solved.medium} · H:
                  {profile.stats.dsa_solved.hard}
                </div>
              </div>

              <div className="rounded-2xl border border-[#E2DFD7] bg-white p-4 shadow-xs">
                <div className="flex items-center justify-between text-xs font-semibold text-[#5F626B]">
                  <span>Arena Battles</span>
                  <Swords className="h-4 w-4 text-[#D97706]" />
                </div>
                <div className="mt-2 text-2xl font-extrabold tabular-nums">
                  {profile.stats.arena_wins} W / {profile.stats.arena_matches} Matches
                </div>
                <div className="mt-1 text-[11px] text-[#5F626B]">
                  Boss Raids & Ranked 1v1 Duels
                </div>
              </div>
            </section>

            {/* Collapsible Concepts Unlocked + Mastery Dropdown */}
            <section className="overflow-hidden rounded-2xl border border-[#E2DFD7] bg-white shadow-xs">
              <button
                type="button"
                aria-expanded={conceptsOpen}
                onClick={() => setConceptsOpen((prev) => !prev)}
                className="flex w-full cursor-pointer items-center justify-between px-6 py-4 text-left transition-colors hover:bg-[#FAF9F6]"
              >
                <div>
                  <h2 className="text-base font-extrabold text-[#141518]">
                    Concepts Unlocked ({profile.stats.concepts_unlocked} /{" "}
                    {profile.stats.concepts_total})
                  </h2>
                  <p className="mt-0.5 text-xs text-[#52555E]">
                    Expand to inspect mastery %, card Elo, review status, or jump straight
                    into Practice/Studio.
                  </p>
                </div>
                <span className="inline-flex items-center gap-1 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] px-2.5 py-1.5 text-xs font-bold text-[#141518]">
                  {conceptsOpen ? "Collapse" : "Expand"}
                  {conceptsOpen ? (
                    <ChevronUp className="h-4 w-4" />
                  ) : (
                    <ChevronDown className="h-4 w-4" />
                  )}
                </span>
              </button>

              {conceptsOpen && (
                <div className="border-t border-[#ECE9E1] px-6 py-4">
                  <div className="relative mb-4">
                    <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#7A7E87]" />
                    <input
                      type="text"
                      value={conceptQuery}
                      onChange={(e) => setConceptQuery(e.target.value)}
                      placeholder="Filter unlocked concepts by title or category..."
                      className="w-full rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] py-2 pl-9 pr-3 text-xs font-medium text-[#141518] placeholder:text-[#7A7E87] focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
                    />
                  </div>

                  {filteredConcepts.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-[#E2DFD7] px-4 py-6 text-center text-xs text-[#5F626B]">
                      No unlocked concepts match &ldquo;{conceptQuery}&rdquo;.
                    </div>
                  ) : (
                    <div className="divide-y divide-[#F1EFEA]">
                      {filteredConcepts.map((c) => (
                        <div
                          key={c.slug}
                          className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between"
                        >
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <Link
                                href={`/workspace/${c.slug}`}
                                className="inline-flex items-center gap-1 text-sm font-bold text-[#141518] hover:text-[#E04F33]"
                              >
                                {c.title}
                                <ArrowUpRight className="h-3.5 w-3.5" />
                              </Link>
                              <span className="rounded border border-[#E2DFD7] bg-[#F7F6F2] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#52555E]">
                                {c.category}
                              </span>
                              {c.is_due_review && (
                                <span className="inline-flex items-center gap-1 rounded border border-[#FDE68A] bg-[#FFFBEB] px-2 py-0.5 font-mono text-[10px] font-bold text-[#B45309]">
                                  <Clock className="h-2.5 w-2.5" />
                                  Due Review
                                </span>
                              )}
                            </div>
                          </div>

                          <div className="flex items-center gap-4 sm:w-72 sm:justify-end">
                            <div className="flex-1 sm:max-w-[140px]">
                              <div className="h-2 overflow-hidden rounded-full bg-[#ECE9E1]">
                                <div
                                  className={`h-full rounded-full transition-all ${
                                    c.mastery_pct >= 85
                                      ? "bg-[#047857]"
                                      : c.mastery_pct >= 60
                                        ? "bg-[#1D4ED8]"
                                        : "bg-[#E04F33]"
                                  }`}
                                  style={{ width: `${c.mastery_pct}%` }}
                                />
                              </div>
                            </div>
                            <span className="w-12 text-right font-mono text-xs font-bold tabular-nums text-[#141518]">
                              {c.mastery_pct}%
                            </span>
                            <span className="w-16 text-right font-mono text-[11px] font-semibold tabular-nums text-[#5F626B]">
                              Elo {c.elo}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </section>

            {/* AI Memory Section */}
            <section className="rounded-2xl border border-[#E2DFD7] bg-white p-6 shadow-xs">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <div className="flex items-center gap-2">
                    <Brain className="h-4 w-4 text-[#E04F33]" />
                    <h2 className="text-base font-extrabold text-[#141518]">
                      AI Mentor Memory
                    </h2>
                  </div>
                  <p className="mt-0.5 text-xs text-[#52555E]">
                    Concise personal takeaways synthesized from your mastery, code errors,
                    FSRS review state, and Arena solves. Your AI Mentor adapts from these
                    memories directly.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setImportNotice(null);
                      setImporterOpen(true);
                    }}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-[#E04F33] bg-[#FDF1EE] px-3.5 py-2 text-xs font-bold text-[#C2410C] transition-colors hover:bg-[#FDE2DB]"
                  >
                    <Upload className="h-3.5 w-3.5" />
                    Import from ChatGPT / Gemini
                  </button>
                  <button
                    type="button"
                    disabled={refreshingMemory}
                    onClick={() => void handleRefreshMemory()}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-[#141518] px-3.5 py-2 text-xs font-bold text-white transition-colors hover:bg-[#272A34] disabled:opacity-50"
                  >
                    {refreshingMemory ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <RefreshCw className="h-3.5 w-3.5" />
                    )}
                    Refresh Memory
                  </button>
                </div>
              </div>

              {importNotice && (
                <div className="mt-3 rounded-xl border border-[#A7F3D0] bg-[#ECFDF5] px-4 py-2 text-xs font-semibold text-[#047857]">
                  {importNotice}
                </div>
              )}

              <div className="mt-4 rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] px-4 py-3 text-xs leading-relaxed text-[#374151]">
                <span className="font-bold text-[#141518]">Mentor Summary: </span>
                {profile.ai_memory.summary_blurb}
              </div>

              {profile.ai_memory.items.length === 0 ? (
                <div className="mt-4 rounded-xl border border-dashed border-[#E2DFD7] px-4 py-6 text-center text-xs text-[#5F626B]">
                  No AI memory takeaways saved yet. Click &ldquo;Refresh Memory&rdquo; to
                  distill takeaways from your latest activity.
                </div>
              ) : (
                <ul className="mt-4 space-y-2.5">
                  {profile.ai_memory.items.map((item) => {
                    const meta = CATEGORY_META[item.category] ?? {
                      label: item.category.replace("_", " "),
                      badgeClass: "bg-[#F7F6F2] text-[#52555E] border-[#E2DFD7]",
                    };
                    const srcMeta = formatMemorySourceBadge(item.source);
                    return (
                      <li
                        key={item.id}
                        className="flex items-start justify-between gap-3 rounded-xl border border-[#ECE9E1] bg-[#FAF9F6] px-4 py-3"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span
                              className={`inline-block rounded-md border px-2 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wider ${meta.badgeClass}`}
                            >
                              {meta.label}
                            </span>
                            <span
                              className={`inline-block rounded-md border px-2 py-0.5 font-mono text-[10px] font-semibold ${srcMeta.className}`}
                            >
                              {srcMeta.label}
                            </span>
                          </div>
                          <p className="mt-1.5 text-sm leading-snug text-[#141518]">
                            {item.content}
                          </p>
                        </div>
                        <button
                          type="button"
                          aria-label={`Remove memory item: ${item.content}`}
                          disabled={deletingMemoryId === item.id}
                          onClick={() => void handleDeleteMemory(item.id)}
                          className="shrink-0 cursor-pointer rounded-lg p-1.5 text-[#7A7E87] transition-colors hover:bg-[#FFF1F2] hover:text-[#BE123C] disabled:opacity-50"
                        >
                          {deletingMemoryId === item.id ? (
                            <Loader2 className="h-4 w-4 animate-spin" />
                          ) : (
                            <X className="h-4 w-4" />
                          )}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          </div>
        ) : null}
      </main>

      {importerOpen && (
        <MemoryImporterModal
          onClose={() => setImporterOpen(false)}
          onCommitted={(res) => {
            setProfile((prev) => (prev ? { ...prev, ai_memory: res.ai_memory } : prev));
            setImportNotice(
              `Saved ${res.imported_count} new memory item(s)${
                res.merged_count > 0
                  ? ` (${res.merged_count} near-duplicate skipped)`
                  : ""
              }.`,
            );
          }}
        />
      )}
    </div>
  );
}
