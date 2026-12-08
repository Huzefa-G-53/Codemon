"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Code2,
  Flame,
  GitBranch,
  Lock,
  MessageSquareText,
  RefreshCw,
  Swords,
  Trophy,
} from "lucide-react";
import { LeagueBadge } from "@/components/cards/CardLeagueFrame";
import { TeacherPrescriptionCard } from "@/components/cognitive/TeacherPrescriptionCard";
import { InViewReveal } from "@/components/primitives/InViewReveal";
import { NumberTicker } from "@/components/primitives/NumberTicker";
import { DailyReviewDeck } from "@/components/review/DailyReviewDeck";
import { AppNavbar } from "@/components/ui/AppNavbar";
import { ConceptArtwork } from "@/components/ui/ConceptArtwork";
import {
  checkHealth,
  fetchCognitiveOverview,
  fetchDemoUser,
  fetchSkillTree,
} from "@/lib/api";
import type { SkillTreeNode } from "@/types/skillTree";
import type { CognitiveOverviewResponse } from "@/types/workspace";

export default function CognitiveStudioPage() {
  const router = useRouter();
  const [sandboxReady, setSandboxReady] = useState<boolean | null>(null);
  const [overview, setOverview] = useState<CognitiveOverviewResponse | null>(
    null,
  );
  const [nodes, setNodes] = useState<SkillTreeNode[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const fetchLaunchpad = useCallback(async () => {
    const [healthRes, demoUser] = await Promise.all([
      checkHealth().catch(() => null),
      fetchDemoUser(),
    ]);
    const [overviewRes, treeRes] = await Promise.all([
      fetchCognitiveOverview(demoUser.id),
      fetchSkillTree(demoUser.id),
    ]);
    return {
      sandbox: healthRes
        ? healthRes.status === "ok" &&
            healthRes.postgres === "connected" &&
            healthRes.redis === "connected"
        : false,
      overview: overviewRes,
      nodes: treeRes.nodes,
    };
  }, []);

  const handleRetry = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const data = await fetchLaunchpad();
      setSandboxReady(data.sandbox);
      setOverview(data.overview);
      setNodes(data.nodes);
    } catch (err) {
      setLoadError(
        err instanceof Error
          ? err.message
          : "Unable to connect to Codemon backend on localhost:8000.",
      );
    } finally {
      setLoading(false);
    }
  }, [fetchLaunchpad]);

  useEffect(() => {
    let active = true;
    fetchLaunchpad()
      .then((data) => {
        if (!active) return;
        setSandboxReady(data.sandbox);
        setOverview(data.overview);
        setNodes(data.nodes);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setLoadError(
          err instanceof Error
            ? err.message
            : "Unable to connect to Codemon backend on localhost:8000.",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [fetchLaunchpad]);

  const sortedNodes = useMemo(
    () =>
      [...nodes].sort(
        (a, b) =>
          a.difficulty_tier - b.difficulty_tier ||
          a.title.localeCompare(b.title),
      ),
    [nodes],
  );

  const recommendedSlug =
    overview?.recommended_concept_slug ||
    sortedNodes.find((n) => n.status === "UNLOCKED")?.slug ||
    sortedNodes[0]?.slug ||
    "variables-control-flow";
  const recommendedTitle =
    overview?.recommended_concept_title ||
    sortedNodes.find((n) => n.slug === recommendedSlug)?.title ||
    "Variables, Types & Control Flow";
  const recommendedDesc =
    sortedNodes.find((n) => n.slug === recommendedSlug)?.description ||
    "Build intuition in Learn Mode with live memory traces, then solve Q1–Q4 in Practice Mode to earn verified BKT mastery.";
  const avgMasteryPct = overview
    ? Math.round(overview.average_mastery * 100)
    : 0;

  return (
    <div className="min-h-screen bg-[#F7F6F2] text-[#141518]">
      <AppNavbar
        sandboxReady={sandboxReady}
        username={overview?.username ?? null}
        eloRating={overview?.elo_rating ?? null}
        concepts={nodes.length > 0 ? nodes : null}
      />

      <main className="mx-auto max-w-[1220px] px-4 py-10 sm:px-6">
        {loadError && (
          <div
            role="alert"
            className="mb-8 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#FECDD3] bg-[#FFF1F2] px-4 py-3 text-xs text-[#BE123C]"
          >
            <div className="flex items-center gap-2 font-medium">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{loadError}</span>
            </div>
            <button
              type="button"
              onClick={() => void handleRetry()}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#FECDD3] bg-white px-3 py-1.5 font-semibold text-[#BE123C] transition-colors hover:bg-[#FECDD3]/30"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </button>
          </div>
        )}

        {/* ================================================================
            0. TEACHER'S PLAN PRESCRIPTION BANNER
            ================================================================ */}
        <TeacherPrescriptionCard className="mb-6" />

        {/* ================================================================
            1. COGNITIVE STUDIO LAUNCHPAD HERO + LIVE TELEMETRY
            ================================================================ */}
        <section className="grid grid-cols-1 items-stretch gap-6 lg:grid-cols-12">
          {/* Next Recommended Chapter Hero */}
          <InViewReveal className="lg:col-span-8">
            <div className="flex h-full flex-col justify-between rounded-3xl border border-[#E2DFD7] border-b-[3px] border-b-[#D4CFC4] bg-white p-7 sm:p-9">
              <div>
                <div className="inline-flex items-center gap-2 rounded-full border border-[#E2DFD7] bg-[#F7F6F2] px-3 py-1 font-mono text-[11px] font-bold uppercase tracking-wider text-[#E04F33]">
                  <span className="h-2 w-2 rounded-full bg-[#E04F33]" />
                  Next Recommended Chapter
                </div>

                {loading ? (
                  <div className="mt-4 space-y-3">
                    <div className="h-11 w-3/4 animate-pulse rounded-xl bg-[#E2DFD7]" />
                    <div className="h-5 w-2/3 animate-pulse rounded-lg bg-[#F1EFEA]" />
                  </div>
                ) : (
                  <>
                    <h1 className="mt-4 text-3xl font-extrabold tracking-tight leading-[1.08] text-[#141518] sm:text-4xl lg:text-5xl">
                      {recommendedTitle}
                    </h1>
                    <p className="mt-3 max-w-2xl text-sm leading-relaxed text-[#52555E] sm:text-base">
                      {recommendedDesc}
                    </p>
                  </>
                )}
              </div>

              <div className="mt-7 flex flex-wrap items-center gap-3">
                <Link
                  href={`/workspace/${recommendedSlug}?stage=learn`}
                  className="inline-flex items-center gap-2 rounded-xl border-b-2 border-[#A8321B] bg-[#E04F33] px-5 py-3 text-sm font-bold text-white transition-all hover:bg-[#C94126] active:translate-y-[1px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E04F33]"
                >
                  <BookOpen className="h-4 w-4" />
                  Resume Learn Mode
                  <ArrowRight className="h-4 w-4" />
                </Link>

                <Link
                  href={`/workspace/${recommendedSlug}?stage=practice`}
                  className="inline-flex items-center gap-2 rounded-xl border-b-2 border-[#0E5A2B] bg-[#15803D] px-5 py-3 text-sm font-bold text-white transition-all hover:bg-[#116932] active:translate-y-[1px]"
                >
                  <Code2 className="h-4 w-4" />
                  Practice Q1–Q4
                </Link>

                <Link
                  href="/skill-tree"
                  className="inline-flex items-center gap-2 rounded-xl border border-[#E2DFD7] border-b-2 border-b-[#D4CFC4] bg-[#F7F6F2] px-4 py-3 text-sm font-semibold text-[#141518] transition-all hover:bg-[#F1EFEA]"
                >
                  <GitBranch className="h-4 w-4 text-[#1D4ED8]" />
                  Skill Tree
                </Link>

                <Link
                  href="/arena"
                  className="inline-flex items-center gap-2 rounded-xl border border-[#272E42] bg-[#141822] px-4 py-3 text-sm font-semibold text-white transition-all hover:bg-[#1B2130]"
                >
                  <Swords className="h-4 w-4 text-[#F59E0B]" />
                  Boss Arena
                </Link>
              </div>
            </div>
          </InViewReveal>

          {/* Live BKT Telemetry Bento */}
          <InViewReveal delay={0.06} className="lg:col-span-4">
            <div className="flex h-full flex-col justify-between rounded-3xl border border-[#E2DFD7] border-b-[3px] border-b-[#D4CFC4] bg-white p-6">
              <div>
                <div className="flex items-center justify-between">
                  <span className="text-sm font-extrabold text-[#141518]">
                    Cognitive Telemetry
                  </span>
                  <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F626B]">
                    BKT Live
                  </span>
                </div>

                <div className="mt-4 grid grid-cols-2 gap-3">
                  <div className="rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] p-3.5">
                    <div className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[#5F626B]">
                      Avg Mastery
                    </div>
                    <div className="mt-1">
                      {overview ? (
                        <NumberTicker
                          value={avgMasteryPct}
                          suffix="%"
                          className="text-2xl font-extrabold text-[#15803D]"
                        />
                      ) : (
                        <div className="h-7 w-12 animate-pulse rounded bg-[#E2DFD7]" />
                      )}
                    </div>
                  </div>

                  <div className="rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] p-3.5">
                    <div className="flex items-center gap-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#5F626B]">
                      <Flame className="h-3 w-3 text-[#E04F33]" />
                      Streak
                    </div>
                    <div className="mt-1">
                      {overview ? (
                        <NumberTicker
                          value={overview.streak_days}
                          suffix="d"
                          className="text-2xl font-extrabold text-[#141518]"
                        />
                      ) : (
                        <div className="h-7 w-10 animate-pulse rounded bg-[#E2DFD7]" />
                      )}
                    </div>
                  </div>

                  <div className="rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] p-3.5">
                    <div className="flex items-center gap-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#5F626B]">
                      <Trophy className="h-3 w-3 text-[#B45309]" />
                      Elo Rating
                    </div>
                    <div className="mt-1">
                      {overview ? (
                        <NumberTicker
                          value={overview.elo_rating}
                          className="text-2xl font-extrabold text-[#141518]"
                        />
                      ) : (
                        <div className="h-7 w-14 animate-pulse rounded bg-[#E2DFD7]" />
                      )}
                    </div>
                  </div>

                  <div className="rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] p-3.5">
                    <div className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[#5F626B]">
                      Mastered
                    </div>
                    <div className="mt-1 font-mono text-2xl font-extrabold tabular-nums text-[#141518]">
                      {overview ? (
                        `${overview.mastered_count}/${overview.total_concepts}`
                      ) : (
                        <div className="h-7 w-12 animate-pulse rounded bg-[#E2DFD7]" />
                      )}
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#E2DFD7] pt-3">
                <p className="font-mono text-[11px] text-[#5F626B]">
                  Mastery gate: ≥80% BKT + 4 distinct solved problems.
                </p>
                <Link
                  href="/analytics"
                  className="font-mono text-[11px] font-bold text-[#1D4ED8] hover:underline"
                >
                  Learning Telemetry &amp; Retention Proof →
                </Link>
              </div>
            </div>
          </InViewReveal>
        </section>

        {/* Daily 3-Question Memory Calibration Deck */}
        <DailyReviewDeck />

        {/* ================================================================
            2. OPEN CONCEPTUAL DOUBTS & COMPILER FRICTION LEDGER
            ================================================================ */}
        <section className="mt-8 grid grid-cols-1 gap-6 lg:grid-cols-2">
          <InViewReveal delay={0.08}>
            <div className="h-full rounded-2xl border border-[#E2DFD7] border-b-2 border-b-[#D4CFC4] bg-white p-6">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-sm font-bold text-[#141518]">
                  <MessageSquareText className="h-4 w-4 text-[#1D4ED8]" />
                  Open Conceptual Doubts
                </div>
                <span className="rounded-full bg-[#EEF3FE] px-2.5 py-0.5 font-mono text-xs font-bold text-[#1D4ED8]">
                  {overview ? overview.open_doubts_count : "—"}
                </span>
              </div>
              {overview && overview.recent_doubts.length > 0 ? (
                <div className="mt-4 space-y-2.5">
                  {overview.recent_doubts.slice(0, 3).map((doubt, idx) => {
                    const categoryLabel =
                      doubt.category === "pointer_mental_model"
                        ? "Pointer Mental Model"
                        : doubt.category === "memory_safety"
                          ? "Memory Safety"
                          : doubt.category === "control_flow_logic"
                            ? "Control Flow"
                            : doubt.category === "complexity_design"
                              ? "Complexity"
                              : "Conceptual Gap";
                    return (
                      <Link
                        key={doubt.doubt_id || `${doubt.concept_slug}-${idx}`}
                        href={`/workspace/${doubt.concept_slug}?doubtId=${encodeURIComponent(doubt.doubt_id)}&doubt=${encodeURIComponent(doubt.doubt_summary || doubt.summary)}`}
                        className="flex items-center justify-between gap-3 rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] px-3.5 py-2.5 text-xs transition-colors hover:border-[#C7D7FE] hover:bg-[#EEF3FE]/50"
                      >
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-bold text-[#141518]">
                              {doubt.concept_title}
                            </span>
                            <span className="rounded-full border border-[#C7D7FE] bg-[#EEF3FE] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#1D4ED8]">
                              {categoryLabel}
                            </span>
                            {doubt.linked_error_tag && (
                              <span className="rounded-full border border-[#FECDD3] bg-[#FFF1F2] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#BE123C]">
                                {doubt.linked_error_tag}
                              </span>
                            )}
                          </div>
                          <div className="truncate text-[#52555E]">
                            {doubt.doubt_summary || doubt.summary}
                          </div>
                        </div>
                        <span className="inline-flex shrink-0 items-center gap-1 font-semibold text-[#1D4ED8]">
                          Resolve in Studio
                          <ArrowRight className="h-3.5 w-3.5" />
                        </span>
                      </Link>
                    );
                  })}
                </div>
              ) : (
                <p className="mt-3 text-sm text-[#52555E]">
                  No open conceptual doubts logged yet. Ask a conceptual
                  question in the Workspace Mentor to track and resolve it here.
                </p>
              )}
            </div>
          </InViewReveal>

          <InViewReveal delay={0.12}>
            <div className="h-full rounded-2xl border border-[#E2DFD7] border-b-2 border-b-[#D4CFC4] bg-white p-6">
              <div className="flex items-center gap-2 text-sm font-bold text-[#141518]">
                <AlertCircle className="h-4 w-4 text-[#BE123C]" />
                Recurring Compiler Friction
              </div>
              {overview && overview.top_error_patterns.length > 0 ? (
                <div className="mt-4 flex flex-wrap gap-2">
                  {overview.top_error_patterns.map((err) => (
                    <span
                      key={err.tag}
                      className="inline-flex items-center gap-1.5 rounded-full border border-[#FECDD3] bg-[#FFF1F2] px-3 py-1 font-mono text-xs font-semibold tabular-nums text-[#BE123C]"
                    >
                      {err.tag} · {err.count}x
                    </span>
                  ))}
                </div>
              ) : (
                <p className="mt-3 text-sm text-[#52555E]">
                  No recurring compiler faults recorded yet. Submit C17 or
                  Python solutions in Practice Mode to surface patterns.
                </p>
              )}
            </div>
          </InViewReveal>
        </section>

        {/* ================================================================
            3. CONCEPT CURRICULUM GRID (6 CHAPTERS)
            ================================================================ */}
        <section className="mt-12 border-t border-[#E2DFD7] pt-10 pb-8">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <div className="font-mono text-[11px] font-bold uppercase tracking-widest text-[#1D4ED8]">
                Prerequisite Curriculum
              </div>
              <h2 className="mt-1 text-2xl font-extrabold tracking-tight text-[#141518]">
                C17 &amp; Python Mastery Chapters
              </h2>
            </div>
            <Link
              href="/skill-tree"
              className="inline-flex items-center gap-1.5 text-xs font-bold text-[#1D4ED8] hover:underline"
            >
              Inspect Dependency Graph
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          {loading ? (
            <div className="mt-6 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {Array.from({ length: 6 }).map((_, idx) => (
                <div
                  key={idx}
                  className="h-[268px] animate-pulse rounded-2xl border border-[#E2DFD7] bg-white"
                />
              ))}
            </div>
          ) : (
            <div className="mt-6 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {sortedNodes.map((node, idx) => {
                const isMastered = node.status === "MASTERED";
                const isUnlocked = node.status === "UNLOCKED";
                const isLocked = node.status === "LOCKED";
                const effective = node.effective_mastery ?? node.p_mastery;
                const pct = Math.round(effective * 100);
                const rawPct = Math.round(
                  (node.raw_mastery ?? node.p_mastery) * 100,
                );
                const needsCalibration = Boolean(node.needs_calibration);

                return (
                  <InViewReveal key={node.id} delay={idx * 0.04}>
                    <div
                      className={`flex h-full flex-col justify-between rounded-2xl border border-[#E2DFD7] border-b-2 border-b-[#D4CFC4] bg-white p-5 transition-all ${
                        isLocked ? "opacity-85" : "hover:border-[#CFCBC0]"
                      }`}
                    >
                      <div>
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[11px] font-bold text-[#5F626B]">
                            {String(idx + 1).padStart(2, "0")} {"//"} TIER{" "}
                            {node.difficulty_tier}
                          </span>
                          <div className="flex items-center gap-1.5">
                            {!isLocked && node.card_league && (
                              <LeagueBadge league={node.card_league} compact />
                            )}
                            {needsCalibration ? (
                              <span className="rounded-full border border-[#FDE68A] bg-[#FEF7EC] px-2.5 py-0.5 font-mono text-[10px] font-bold text-[#B45309]">
                                Needs Calibration
                              </span>
                            ) : isMastered ? (
                              <span className="inline-flex items-center gap-1 rounded-full border border-[#BBF7D0] bg-[#ECFDF3] px-2.5 py-0.5 font-mono text-[10px] font-bold text-[#15803D]">
                                <CheckCircle2 className="h-3 w-3" />
                                MASTERED
                              </span>
                            ) : isUnlocked ? (
                              <span className="rounded-full bg-[#FDF1EE] px-2.5 py-0.5 font-mono text-[10px] font-bold text-[#E04F33]">
                                READY
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 rounded-full bg-[#F1EFEA] px-2.5 py-0.5 font-mono text-[10px] font-semibold text-[#52555E]">
                                <Lock className="h-3 w-3" />
                                LOCKED
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="my-3 flex items-center justify-center rounded-xl border border-[#ECE9E1] bg-[#F7F6F2] p-3">
                          <ConceptArtwork
                            conceptType={node.concept_type}
                            accent={
                              isMastered
                                ? "forest"
                                : isUnlocked
                                  ? "vermilion"
                                  : "muted"
                            }
                            className="h-[54px] w-[120px]"
                          />
                        </div>

                        <h3 className="text-base font-extrabold text-[#141518]">
                          {node.title}
                        </h3>
                        <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-[#52555E]">
                          {node.description}
                        </p>
                      </div>

                      <div className="mt-4 space-y-3 border-t border-[#ECE9E1] pt-3.5">
                        <div className="flex items-center justify-between font-mono text-[11px] tabular-nums text-[#52555E]">
                          <span>
                            Mastery {pct}%
                            {needsCalibration && (
                              <span className="ml-1 text-[10px] text-[#B45309]">
                                (raw {rawPct}% ·{" "}
                                {node.days_since_last_practice ?? 0}d idle)
                              </span>
                            )}
                          </span>
                          <span>Passes {node.valid_attempts_count}/4</span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#F1EFEA]">
                          <div
                            className={`h-full rounded-full ${
                              isMastered
                                ? "bg-[#15803D]"
                                : isUnlocked
                                  ? "bg-[#E04F33]"
                                  : "bg-[#94A3B8]"
                            }`}
                            style={{ width: `${Math.max(4, pct)}%` }}
                          />
                        </div>

                        {isLocked ? (
                          <button
                            type="button"
                            onClick={() => router.push("/skill-tree")}
                            className="w-full cursor-pointer rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] px-3 py-2 text-center text-xs font-semibold text-[#52555E] transition-colors hover:bg-[#F1EFEA]"
                          >
                            Requires{" "}
                            {node.missing_prerequisite_titles[0] ??
                              "prerequisite"}
                          </button>
                        ) : (
                          <div className="grid grid-cols-2 gap-2">
                            <Link
                              href={`/workspace/${node.slug}?stage=learn`}
                              className="inline-flex items-center justify-center gap-1 rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] px-3 py-2 text-xs font-bold text-[#141518] transition-colors hover:bg-[#F1EFEA]"
                            >
                              Learn
                            </Link>
                            <Link
                              href={`/workspace/${node.slug}?stage=practice`}
                              className="inline-flex items-center justify-center gap-1 rounded-xl border-b-2 border-[#0E5A2B] bg-[#15803D] px-3 py-2 text-xs font-bold text-white transition-colors hover:bg-[#116932]"
                            >
                              {needsCalibration ? "Recalibrate →" : "Practice"}
                            </Link>
                          </div>
                        )}
                      </div>
                    </div>
                  </InViewReveal>
                );
              })}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
