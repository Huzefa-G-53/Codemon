"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  Check,
  Flame,
  GitBranch,
  Lock,
  MessageSquareText,
  Trophy,
} from "lucide-react";
import {
  checkHealth,
  fetchCognitiveOverview,
  fetchDemoUser,
  fetchSkillTree,
  type HealthResponse,
} from "@/lib/api";
import type { SkillTreeNode } from "@/types/skillTree";
import type { CognitiveOverviewResponse, ConceptType } from "@/types/workspace";

const CONCEPT_TYPE_LABELS: Record<ConceptType, string> = {
  foundational_logic: "Foundational Logic",
  memory_and_pointers: "Memory & Pointers",
  recursive_abstraction: "Recursive Abstraction",
  pointer_data_structures: "Pointer Data Structures",
};

function MasteryGauge({
  percentage,
  masteredCount,
  totalConcepts,
}: {
  percentage: number;
  masteredCount: number;
  totalConcepts: number;
}) {
  const size = 88;
  const strokeWidth = 7;
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const clamped = Math.max(0, Math.min(100, percentage));
  const offset = circumference - (clamped / 100) * circumference;

  return (
    <div className="flex flex-col items-center md:items-end">
      <div className="relative h-[88px] w-[88px]">
        <svg className="h-full w-full -rotate-90" viewBox={`0 0 ${size} ${size}`}>
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke="#E4E1D8"
            strokeWidth={strokeWidth}
          />
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke="#15803D"
            strokeWidth={strokeWidth}
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={offset}
            className="transition-all duration-500"
          />
        </svg>
        <div className="absolute inset-0 flex items-center justify-center">
          <span className="tabular-metrics text-lg font-bold text-[#141518]">
            {clamped}%
          </span>
        </div>
      </div>
      <div className="mt-2 text-center md:text-right">
        <div className="text-xs font-semibold text-[#141518]">Overall Mastery</div>
        <div className="tabular-metrics text-[11px] text-[#52555E]">
          {masteredCount} of {totalConcepts} Mastered
        </div>
      </div>
    </div>
  );
}

export default function HomeStudioPage() {
  const router = useRouter();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [overview, setOverview] = useState<CognitiveOverviewResponse | null>(null);
  const [nodes, setNodes] = useState<SkillTreeNode[]>([]);
  const [lockedNotice, setLockedNotice] = useState<{
    title: string;
    missing: string[];
  } | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [healthRes, user] = await Promise.all([
          checkHealth().catch(() => ({
            status: "error" as const,
            postgres: "error" as const,
            redis: "error" as const,
          })),
          fetchDemoUser(),
        ]);
        if (!active) return;
        setHealth(healthRes);

        const [ov, tree] = await Promise.all([
          fetchCognitiveOverview(user.id),
          fetchSkillTree(user.id),
        ]);
        if (!active) return;
        setOverview(ov);
        setNodes(tree.nodes);
      } catch {
        // Keep graceful fallback UI if backend is offline
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const sandboxReady =
    health?.status === "ok" &&
    health.postgres === "connected" &&
    health.redis === "connected";

  const avgPct = overview ? Math.round(overview.average_mastery * 100) : 25;
  const recommendedSlug =
    overview?.recommended_concept_slug ||
    nodes.find((n) => n.status === "UNLOCKED")?.slug ||
    "variables-control-flow";
  const recommendedTitle =
    overview?.recommended_concept_title ||
    nodes.find((n) => n.slug === recommendedSlug)?.title ||
    "Variables, Types & Control Flow";

  return (
    <div className="min-h-screen bg-[#F8F7F4] text-[#141518]">
      {/* Top Navigation Bar */}
      <header className="sticky top-0 z-30 h-14 border-b-[1.5px] border-[#E4E1D8] bg-[#F8F7F4]/90 backdrop-blur-sm">
        <div className="mx-auto flex h-full max-w-[1140px] items-center justify-between px-6">
          {/* Brand Mark */}
          <Link href="/" className="flex items-center gap-2.5">
            <svg
              width="28"
              height="28"
              viewBox="0 0 28 28"
              fill="none"
              xmlns="http://www.w3.org/2000/svg"
              aria-hidden="true"
            >
              <rect
                x="1.5"
                y="1.5"
                width="25"
                height="25"
                rx="6"
                fill="#141518"
                stroke="#141518"
                strokeWidth="1.5"
              />
              <path
                d="M10 9.5L6.5 14L10 18.5"
                stroke="#F8F7F4"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <path
                d="M18 9.5L21.5 14L18 18.5"
                stroke="#E04F33"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <circle cx="14" cy="14" r="1.8" fill="#E04F33" />
            </svg>
            <span className="text-lg font-extrabold tracking-tight text-[#141518]">
              Codemon
            </span>
          </Link>

          {/* Center Tabs */}
          <nav className="flex h-full items-center gap-6">
            <Link
              href="/"
              className="flex h-full items-center border-b-2 border-[#E04F33] px-1 text-sm font-semibold text-[#141518]"
            >
              Studio
            </Link>
            <Link
              href="/skill-tree"
              className="flex h-full items-center border-b-2 border-transparent px-1 text-sm font-medium text-[#52555E] transition-colors hover:text-[#141518]"
            >
              Skill Tree
            </Link>
          </nav>

          {/* Right Status & User Badge */}
          <div className="flex items-center gap-3">
            <div className="hidden items-center gap-2 rounded-full border-[1.5px] border-[#E4E1D8] bg-[#FFFFFF] px-3 py-1 font-mono text-xs sm:inline-flex">
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  health === null
                    ? "bg-[#8A8D96]"
                    : sandboxReady
                      ? "bg-[#15803D]"
                      : "bg-[#B45309]"
                }`}
              />
              <span className="text-[#52555E]">
                {health === null
                  ? "Checking..."
                  : sandboxReady
                    ? "Sandbox Ready"
                    : "Sandbox Degraded"}
              </span>
            </div>

            <div className="tabular-metrics rounded-full border-[1.5px] border-[#E4E1D8] bg-[#FFFFFF] px-3 py-1 text-xs font-medium text-[#141518]">
              @{overview?.username ?? "huzefa"} · Elo{" "}
              {overview?.elo_rating ?? 1200}
            </div>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1140px] px-6 pb-16">
        {/* Hero Current Chapter Banner */}
        <section className="atelier-card mt-8 p-7">
          <div className="grid grid-cols-1 items-center gap-6 md:grid-cols-12">
            <div className="md:col-span-8">
              <div className="font-mono text-[11px] font-semibold uppercase tracking-[0.08em] text-[#E04F33]">
                Chapter Focus · Recommended Next
              </div>
              <h1 className="mt-2 text-2xl font-extrabold tracking-tight text-[#141518] sm:text-3xl">
                {recommendedTitle}
              </h1>
              <p className="mt-2 max-w-xl text-[15px] leading-relaxed text-[#52555E]">
                Begin in Learn Mode with an adaptive lesson tailored to your
                mastery profile, then verify your mental model in the C17 / Python
                sandbox.
              </p>

              <div className="mt-5 flex flex-wrap items-center gap-3">
                <Link
                  href={`/workspace/${recommendedSlug}`}
                  className="atelier-btn-primary inline-flex items-center gap-2 rounded-lg px-5 py-2.5 text-sm"
                >
                  Continue Learning
                  <ArrowRight className="h-4 w-4" />
                </Link>
                <Link
                  href="/skill-tree"
                  className="atelier-btn-secondary inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-sm"
                >
                  <GitBranch className="h-4 w-4 text-[#52555E]" />
                  Explore Skill Tree
                </Link>
              </div>
            </div>

            <div className="flex justify-center md:col-span-4 md:justify-end">
              <MasteryGauge
                percentage={avgPct}
                masteredCount={overview?.mastered_count ?? 0}
                totalConcepts={overview?.total_concepts ?? (nodes.length || 6)}
              />
            </div>
          </div>
        </section>

        {/* Asymmetric 2-Column Main Stage */}
        <div className="mt-8 grid grid-cols-1 gap-8 lg:grid-cols-12">
          {/* Left Column: Connected Curriculum Spine */}
          <section className="lg:col-span-8">
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-base font-bold tracking-tight text-[#141518]">
                Curriculum Spine
              </h2>
              <span className="text-xs text-[#52555E]">
                Click any unlocked chapter to enter Learn Mode
              </span>
            </div>

            {lockedNotice && (
              <div className="mb-4 flex items-center justify-between gap-3 rounded-xl border-[1.5px] border-[#E04F33]/40 bg-[#FDF1EE] px-4 py-3 text-xs text-[#141518]">
                <div className="flex items-center gap-2">
                  <Lock className="h-4 w-4 shrink-0 text-[#E04F33]" />
                  <span>
                    <strong>{lockedNotice.title}</strong> requires mastery of:{" "}
                    <span className="font-semibold">
                      {lockedNotice.missing.join(", ") || "prerequisite chapters"}
                    </span>
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setLockedNotice(null)}
                  className="font-mono text-[11px] font-semibold text-[#E04F33] hover:underline"
                >
                  Dismiss
                </button>
              </div>
            )}

            {loading ? (
              <div className="atelier-card p-8 text-center text-sm text-[#52555E]">
                Loading curriculum spine...
              </div>
            ) : (
              <div className="relative space-y-3">
                {nodes.map((node, index) => {
                  const pct = Math.round(node.p_mastery * 100);
                  const isLast = index === nodes.length - 1;
                  const isMastered = node.status === "MASTERED";
                  const isUnlocked = node.status === "UNLOCKED";
                  const isLocked = node.status === "LOCKED";

                  return (
                    <div key={node.id} className="relative flex items-stretch gap-4">
                      {/* Left Spine Track + Index Node */}
                      <div className="relative flex w-9 shrink-0 flex-col items-center">
                        <div
                          className={`z-10 mt-4 flex h-8 w-8 items-center justify-center rounded-full font-mono text-xs font-bold transition-colors ${
                            isMastered
                              ? "bg-[#15803D] text-white"
                              : isUnlocked
                                ? "bg-[#E04F33] text-white ring-4 ring-[#FDF1EE]"
                                : "border-[1.5px] border-[#E4E1D8] bg-[#F1EFEA] text-[#8A8D96]"
                          }`}
                        >
                          {isMastered ? (
                            <Check className="h-4 w-4" />
                          ) : (
                            String(index + 1).padStart(2, "0")
                          )}
                        </div>
                        {!isLast && (
                          <div
                            className={`w-[2px] flex-1 ${
                              isMastered ? "bg-[#15803D]" : "bg-[#E4E1D8]"
                            }`}
                          />
                        )}
                      </div>

                      {/* Chapter Row Card */}
                      <button
                        type="button"
                        onClick={() => {
                          if (isLocked) {
                            setLockedNotice({
                              title: node.title,
                              missing: node.missing_prerequisite_titles,
                            });
                            return;
                          }
                          router.push(`/workspace/${node.slug}`);
                        }}
                        className={`atelier-card group flex flex-1 flex-col gap-2.5 px-5 py-4 text-left transition-colors ${
                          isLocked
                            ? "cursor-not-allowed bg-[#F1EFEA]/70 opacity-85"
                            : "cursor-pointer hover:border-[#D5D0C3]"
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2.5">
                            <span className="font-mono text-[11px] font-medium uppercase tracking-wider text-[#52555E]">
                              {CONCEPT_TYPE_LABELS[node.concept_type] ??
                                node.concept_type}
                            </span>
                            <span className="font-mono text-[11px] text-[#8A8D96]">
                              · Tier {node.difficulty_tier}
                            </span>
                          </div>

                          {isMastered ? (
                            <span className="inline-flex items-center gap-1 rounded-full border border-[#BBF7D0] bg-[#ECFDF3] px-2.5 py-0.5 text-[11px] font-semibold text-[#15803D]">
                              Mastered
                            </span>
                          ) : isUnlocked ? (
                            <span className="inline-flex items-center gap-1 rounded-full border border-[#E04F33]/30 bg-[#FDF1EE] px-2.5 py-0.5 text-[11px] font-semibold text-[#E04F33]">
                              Ready
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 rounded-full border border-[#E4E1D8] bg-[#F1EFEA] px-2.5 py-0.5 text-[11px] font-medium text-[#8A8D96]">
                              <Lock className="h-3 w-3" />
                              Locked
                            </span>
                          )}
                        </div>

                        <div className="flex items-center justify-between gap-4">
                          <h3 className="text-[15px] font-bold text-[#141518] group-hover:text-[#E04F33] transition-colors">
                            {node.title}
                          </h3>
                          {!isLocked && (
                            <ArrowRight className="h-4 w-4 shrink-0 text-[#8A8D96] transition-transform group-hover:translate-x-0.5 group-hover:text-[#E04F33]" />
                          )}
                        </div>

                        <div className="flex items-center gap-3">
                          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#F1EFEA]">
                            <div
                              className={`h-full rounded-full transition-all ${
                                isMastered
                                  ? "bg-[#15803D]"
                                  : isUnlocked
                                    ? "bg-[#E04F33]"
                                    : "bg-[#D5D0C3]"
                              }`}
                              style={{ width: `${Math.max(4, pct)}%` }}
                            />
                          </div>
                          <span className="tabular-metrics w-9 text-right text-xs font-medium text-[#52555E]">
                            {pct}%
                          </span>
                        </div>
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Right Column: Cognitive Margin Ledger */}
          <aside className="space-y-6 lg:col-span-4">
            {/* Card 1: Diagnostic Telemetry */}
            <div className="atelier-card p-5">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-bold text-[#141518]">
                  Diagnostic Telemetry
                </h2>
                <span className="font-mono text-[10px] uppercase tracking-wider text-[#8A8D96]">
                  BKT Live
                </span>
              </div>

              <div className="mt-4 grid grid-cols-2 gap-3">
                <div className="rounded-lg border border-[#E4E1D8] bg-[#F1EFEA] px-3.5 py-2.5">
                  <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#52555E]">
                    <Flame className="h-3.5 w-3.5 text-[#E04F33]" />
                    Streak
                  </div>
                  <div className="tabular-metrics mt-1 text-lg font-bold text-[#141518]">
                    {overview?.streak_days ?? 0}d
                  </div>
                </div>

                <div className="rounded-lg border border-[#E4E1D8] bg-[#F1EFEA] px-3.5 py-2.5">
                  <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#52555E]">
                    <Trophy className="h-3.5 w-3.5 text-[#B45309]" />
                    Elo Rating
                  </div>
                  <div className="tabular-metrics mt-1 text-lg font-bold text-[#141518]">
                    {overview?.elo_rating ?? 1200}
                  </div>
                </div>
              </div>

              <div className="mt-5 border-t border-[#E4E1D8] pt-4">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-[#141518]">
                  <AlertCircle className="h-3.5 w-3.5 text-[#BE123C]" />
                  Recurring Friction
                </div>

                {overview && overview.top_error_patterns.length > 0 ? (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {overview.top_error_patterns.map((err) => (
                      <span
                        key={err.tag}
                        className="tabular-metrics inline-flex items-center gap-1.5 rounded-full border border-[#FECDD3] bg-[#FFF1F2] px-2.5 py-1 text-xs font-medium text-[#BE123C]"
                      >
                        {err.tag} · {err.count}x
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="mt-2 text-xs leading-relaxed text-[#8A8D96]">
                    No recurring compiler faults recorded yet.
                  </p>
                )}
              </div>
            </div>

            {/* Card 2: Open Conceptual Doubts */}
            <div className="atelier-card p-5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1.5">
                  <MessageSquareText className="h-4 w-4 text-[#1D4ED8]" />
                  <h2 className="text-sm font-bold text-[#141518]">
                    Open Conceptual Doubts
                  </h2>
                </div>
                <span className="tabular-metrics rounded-full bg-[#EEF3FE] px-2 py-0.5 text-[11px] font-semibold text-[#1D4ED8]">
                  {overview?.open_doubts_count ?? 0}
                </span>
              </div>

              {overview && overview.recent_doubts.length > 0 ? (
                <div className="mt-3.5 space-y-2.5">
                  {overview.recent_doubts.map((doubt, idx) => (
                    <Link
                      key={`${doubt.concept_slug}-${idx}`}
                      href={`/workspace/${doubt.concept_slug}`}
                      className="block rounded-lg border border-[#E4E1D8] bg-[#F8F7F4] p-3 transition-colors hover:border-[#C7D7FE] hover:bg-[#EEF3FE]/40"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="rounded-full border border-[#C7D7FE] bg-[#EEF3FE] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#1D4ED8]">
                          {doubt.doubt_tag}
                        </span>
                        <span className="truncate text-[11px] font-medium text-[#52555E]">
                          {doubt.concept_title}
                        </span>
                      </div>
                      <p className="mt-1.5 line-clamp-2 text-xs leading-relaxed text-[#141518]">
                        {doubt.summary}
                      </p>
                    </Link>
                  ))}
                </div>
              ) : (
                <p className="mt-3 text-xs leading-relaxed text-[#8A8D96]">
                  Ask your AI Mentor any question in Learn Mode — unresolved
                  conceptual doubts are tracked here automatically.
                </p>
              )}
            </div>
          </aside>
        </div>
      </main>
    </div>
  );
}
