"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import {
  ArrowUpRight,
  Loader2,
  LogOut,
  RefreshCw,
  Search,
  Upload,
  UserRoundCheck,
  X,
} from "lucide-react";
import { MemoryImporterModal } from "@/components/profile/MemoryImporterModal";
import { AppNavbar } from "@/components/ui/AppNavbar";
import { EditorialFooter } from "@/components/ui/EditorialFooter";
import { Divider } from "@/components/ui/Divider";
import { Label } from "@/components/ui/Label";
import { Modal } from "@/components/ui/Modal";
import { ScrollFlow } from "@/components/motion/ScrollFlow";
import { Stat } from "@/components/ui/Stat";
import { Button, Chip, EmptyState, ErrorState, ProgressBar, Skeleton } from "@/components/ui/ds";
import {
  deleteProfileMemoryItem,
  fetchProfileMe,
  logoutUser,
  refreshProfileMemory,
} from "@/lib/api";
import { useAuthStore } from "@/store/useAuthStore";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import type { ProfileMeResponse } from "@/types/workspace";

const LANG_DISPLAY: Record<string, string> = {
  cpp: "C++20",
  c: "C17",
  python: "Python",
  java: "Java",
};

export default function ProfilePage() {
  const router = useRouter();
  const clearActiveUser = useAuthStore((s) => s.clearActiveUser);
  const resetWorkspace = useWorkspaceStore((s) => s.resetForUserSwitch);

  const [profile, setProfile] = useState<ProfileMeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [ledgerModalOpen, setLedgerModalOpen] = useState(false);
  const [memoryModalOpen, setMemoryModalOpen] = useState(false);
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
          setErrorMsg(
            err instanceof Error ? err.message : "Failed to load profile",
          );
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
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to refresh AI memory",
      );
    } finally {
      setRefreshingMemory(false);
    }
  };

  const handleDeleteMemory = async (itemId: string) => {
    if (deletingMemoryId) return;
    setDeletingMemoryId(itemId);
    try {
      const res = await deleteProfileMemoryItem(itemId);
      setProfile((prev) =>
        prev ? { ...prev, ai_memory: res.ai_memory } : prev,
      );
    } catch (err: unknown) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to remove memory item",
      );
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
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--fg-primary)]">
      <AppNavbar
        active="profile"
        username={profile?.user.username}
        eloRating={profile?.user.elo}
        streakDays={profile?.user.streak_days}
      />

      <main className="editorial-shell pt-24 pb-16 sm:pt-28 sm:pb-20">
        {loading ? (
          <div className="space-y-8">
            <Skeleton className="h-32 w-full" />
            <div className="grid gap-4 sm:grid-cols-4">
              {Array.from({ length: 4 }).map((_, i) => (
                <Skeleton key={i} className="h-28 w-full" />
              ))}
            </div>
            <Skeleton className="h-64 w-full" />
          </div>
        ) : errorMsg && !profile ? (
          <ErrorState message={errorMsg} />
        ) : profile ? (
          <div className="space-y-16">
            {errorMsg && <ErrorState message={errorMsg} />}

            {/* Identity Header */}
            <ScrollFlow variant="headline" intensity={0.65}>
              <section className="border-b border-[var(--border)] pb-10">
              <div className="flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
                <div>
                  <Label>Profile</Label>
                  <div className="mt-3 flex flex-wrap items-baseline gap-4">
                    <h1
                      className="font-medium leading-[0.96] tracking-[-0.04em]"
                      style={{ fontSize: "clamp(2.2rem, 5vw, 4.2rem)" }}
                    >
                      {profile.user.display_name}
                    </h1>
                    <span className="text-base font-medium text-[var(--fg-secondary)]">
                      @{profile.user.username}
                    </span>
                  </div>

                  <div className="mt-4 flex flex-wrap items-center gap-3 text-sm">
                    <Chip tone="neutral">
                      {LANG_DISPLAY[profile.user.default_language] ?? "C++20"}
                    </Chip>
                    <Chip tone="neutral">
                      {profile.user.league} · Lv.{profile.user.level}
                    </Chip>
                    {profile.user.unlock_all && (
                      <Chip tone="accent">
                        All Unlocked
                      </Chip>
                    )}
                    <span className="tabular-nums text-[var(--fg-secondary)]">
                      {profile.user.xp.toLocaleString()} XP · {profile.user.elo} Elo ·{" "}
                      {profile.user.streak_days}d streak
                    </span>
                  </div>

                  {profile.user.tagline && (
                    <p className="mt-4 max-w-2xl text-base leading-relaxed text-[var(--fg-secondary)]">
                      {profile.user.tagline}
                    </p>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <Link href="/login">
                    <Button
                      size="md"
                      variant="secondary"
                      iconLeft={<UserRoundCheck className="h-3.5 w-3.5" strokeWidth={1.5} />}
                    >
                      Switch Account
                    </Button>
                  </Link>
                  <Button
                    size="md"
                    variant="danger"
                    onClick={() => void handleLogout()}
                    iconLeft={<LogOut className="h-3.5 w-3.5" strokeWidth={1.5} />}
                  >
                    Sign Out
                  </Button>
                </div>
              </div>
            </section>
            </ScrollFlow>

            {/* Core Performance Strip */}
            <ScrollFlow variant="card" intensity={0.6}>
              <section>
                <Label index="01">Telemetry Summary</Label>
                <Divider className="mt-4" />
                <div className="grid grid-cols-2 divide-y divide-[var(--border)] border-b border-[var(--border)] lg:grid-cols-4 lg:divide-x lg:divide-y-0">
                  <Stat
                    label="Unlocked Chapters"
                    value={profile.stats.concepts_unlocked}
                    meta={`/${profile.stats.concepts_total}`}
                    className="py-7 pr-4 lg:pr-8"
                  />
                  <Stat
                    label="Pass Rate"
                    value={profile.stats.pass_rate}
                    suffix="%"
                    className="py-7 pl-4 lg:px-8"
                  />
                  <Stat
                    label="DSA Solved"
                    value={profile.stats.dsa_solved.total}
                    className="py-7 pr-4 lg:px-8"
                  />
                  <Stat
                    label="Arena Wins"
                    value={profile.stats.arena_wins}
                    meta={`/${profile.stats.arena_matches}`}
                    className="py-7 pl-4 lg:pl-8"
                  />
                </div>
              </section>
            </ScrollFlow>

            {/* Curriculum Ledger & Mentor Memory Summary Triggers */}
            <section className="grid grid-cols-1 gap-6 border-t border-[var(--border)] pt-8 lg:grid-cols-2">
              <ScrollFlow variant="column-up" intensity={0.55}>
                <div className="flex h-full flex-col justify-between border border-[var(--border)] bg-[var(--bg-surface)] p-6">
                  <div>
                    <Label index="02">Curriculum Ledger</Label>
                    <h2 className="mt-2 text-xl font-medium tracking-[-0.025em]">
                      Unlocked Chapters ({profile.stats.concepts_unlocked}/
                      {profile.stats.concepts_total})
                    </h2>
                    <p className="mt-2 text-[15px] leading-relaxed text-[var(--fg-secondary)]">
                      Review chapter mastery progress, fading alerts, and direct links into Practice Mode.
                    </p>
                  </div>
                  <div className="mt-6">
                    <Button
                      size="md"
                      variant="secondary"
                      onClick={() => setLedgerModalOpen(true)}
                    >
                      Inspect Chapters ({profile.unlocked_concepts.length})
                    </Button>
                  </div>
                </div>
              </ScrollFlow>

              <ScrollFlow variant="column-down" intensity={0.55}>
                <div className="flex h-full flex-col justify-between border border-[var(--border)] bg-[var(--bg-surface)] p-6">
                  <div>
                    <Label index="03">Mentor Context</Label>
                    <h2 className="mt-2 text-xl font-medium tracking-[-0.025em]">
                      AI Mentor Memory ({profile.ai_memory.items.length})
                    </h2>
                    <p className="mt-2 line-clamp-3 text-[15px] leading-relaxed text-[var(--fg-secondary)]">
                      {profile.ai_memory.summary_blurb}
                    </p>
                    {importNotice && (
                      <div className="mt-3 border border-[var(--accent-border)] bg-[var(--accent-soft)] px-3 py-2 text-sm font-medium text-[var(--fg-primary)]">
                        {importNotice}
                      </div>
                    )}
                  </div>
                  <div className="mt-6 flex flex-wrap items-center gap-2.5">
                    <Button
                      size="md"
                      variant="secondary"
                      onClick={() => setMemoryModalOpen(true)}
                    >
                      Manage Notes ({profile.ai_memory.items.length})
                    </Button>
                    <Button
                      size="md"
                      variant="secondary"
                      onClick={() => {
                        setImportNotice(null);
                        setImporterOpen(true);
                      }}
                      iconLeft={<Upload className="h-3.5 w-3.5" strokeWidth={1.5} />}
                    >
                      Import
                    </Button>
                    <Button
                      size="md"
                      variant="primary"
                      loading={refreshingMemory}
                      onClick={() => void handleRefreshMemory()}
                      iconLeft={<RefreshCw className="h-3.5 w-3.5" strokeWidth={1.5} />}
                    >
                      Refresh
                    </Button>
                  </div>
                </div>
              </ScrollFlow>
            </section>

            {/* Unlocked Concepts Modal */}
            <Modal
              open={ledgerModalOpen}
              onClose={() => setLedgerModalOpen(false)}
              title={`Curriculum Ledger (${profile.stats.concepts_unlocked}/${profile.stats.concepts_total})`}
              subtitle="Filter chapters and jump straight into Practice Mode."
              maxWidthClass="max-w-4xl"
            >
              <div>
                <div className="relative mb-5">
                  <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-[var(--fg-secondary)]" strokeWidth={1.5} />
                  <input
                    id="profile-concept-filter"
                    name="concept_filter"
                    type="text"
                    value={conceptQuery}
                    onChange={(e) => setConceptQuery(e.target.value)}
                    placeholder="Filter chapters..."
                    className="h-10 w-full border border-[var(--border-strong)] bg-[var(--bg-surface)] pr-3 pl-10 text-sm text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
                  />
                </div>

                {filteredConcepts.length === 0 ? (
                  <EmptyState title="No matching chapters" />
                ) : (
                  <div className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
                    {filteredConcepts.map((c) => (
                      <div
                        key={c.slug}
                        className="flex flex-col gap-3 py-3.5 sm:flex-row sm:items-center sm:justify-between"
                      >
                        <div className="flex flex-wrap items-center gap-3">
                          <Link
                            href={`/workspace/${c.slug}`}
                            onClick={() => setLedgerModalOpen(false)}
                            className="editorial-link text-sm font-medium text-[var(--fg-primary)] hover:text-[var(--accent)]"
                          >
                            {c.title}
                            <ArrowUpRight className="arrow-nudge h-3.5 w-3.5" strokeWidth={1.5} />
                          </Link>
                          <Chip tone="neutral">{c.category}</Chip>
                          {c.is_due_review && <Chip tone="accent">Fading</Chip>}
                        </div>
                        <div className="flex items-center gap-4 sm:w-64 sm:justify-end">
                          <div className="w-28">
                            <ProgressBar
                              value={c.mastery_pct}
                              tone={c.mastery_pct >= 80 ? "neutral" : "accent"}
                            />
                          </div>
                          <span className="w-10 text-right text-xs font-medium tabular-nums">
                            {c.mastery_pct}%
                          </span>
                          <span className="w-14 text-right text-xs tabular-nums text-[var(--fg-secondary)]">
                            {c.elo}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </Modal>

            {/* AI Mentor Memory Modal */}
            <Modal
              open={memoryModalOpen}
              onClose={() => setMemoryModalOpen(false)}
              title="AI Mentor Memory"
              subtitle="Saved learning-style takeaways and session notes."
              maxWidthClass="max-w-3xl"
            >
              <div className="space-y-4">
                <div className="border border-[var(--border)] bg-[var(--bg-surface)] px-5 py-4 text-sm leading-relaxed text-[var(--fg-secondary)]">
                  {profile.ai_memory.summary_blurb}
                </div>

                {profile.ai_memory.items.length === 0 ? (
                  <EmptyState
                    title="No saved memory takeaways yet"
                    description="Import your learning style from an external LLM or complete mentor sessions."
                  />
                ) : (
                  <ul className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
                    {profile.ai_memory.items.map((item) => (
                      <li
                        key={item.id}
                        className="flex items-start justify-between gap-4 py-3.5"
                      >
                        <div className="min-w-0 flex-1">
                          <Chip tone="neutral">
                            {item.category.replace("_", " ")}
                          </Chip>
                          <p className="mt-2 text-sm leading-relaxed text-[var(--fg-primary)]">
                            {item.content}
                          </p>
                        </div>
                        <button
                          type="button"
                          aria-label={`Remove memory item: ${item.content}`}
                          disabled={deletingMemoryId === item.id}
                          onClick={() => void handleDeleteMemory(item.id)}
                          className="flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center border border-transparent text-[var(--fg-secondary)] transition-colors hover:border-[var(--border)] hover:text-[var(--danger)] disabled:opacity-50"
                        >
                          {deletingMemoryId === item.id ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.5} />
                          ) : (
                            <X className="h-3.5 w-3.5" strokeWidth={1.5} />
                          )}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </Modal>
          </div>
        ) : null}
      </main>

      <EditorialFooter />

      {importerOpen && (
        <MemoryImporterModal
          onClose={() => setImporterOpen(false)}
          onCommitted={(res) => {
            setProfile((prev) =>
              prev ? { ...prev, ai_memory: res.ai_memory } : prev,
            );
            setImportNotice(`Saved ${res.imported_count} new memory item(s).`);
          }}
        />
      )}
    </div>
  );
}
