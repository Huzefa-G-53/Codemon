"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  ArrowRight,
  Bug,
  Clock,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  TrendingDown,
} from "lucide-react";
import { MistakeSignatureChart } from "@/components/analytics/MistakeSignatureChart";
import { OpenDoubtsPanel } from "@/components/analytics/OpenDoubtsPanel";
import { SkillEvidenceInspector } from "@/components/analytics/SkillEvidenceInspector";
import { TeacherPrescriptionCard } from "@/components/cognitive/TeacherPrescriptionCard";
import { AnimatedNumber } from "@/components/ui/AnimatedNumber";
import { AppNavbar } from "@/components/ui/AppNavbar";
import { EditorialFooter } from "@/components/ui/EditorialFooter";
import { Modal } from "@/components/ui/Modal";
import { ScrollFlow } from "@/components/motion/ScrollFlow";
import {
  Button,
  Chip,
  ErrorState,
  SegmentedControl,
} from "@/components/ui/ds";
import { Reveal } from "@/components/ui/Reveal";
import { SplitText } from "@/components/ui/SplitText";
import {
  checkHealth,
  fetchAnalyticsOverview,
  fetchBattleLobby,
  fetchCohortMisconceptions,
  fetchDemoUser,
  fetchProfileCognitiveOverview,
  type CognitiveOverview,
  type CohortMisconceptionOverview,
  type UserSkillEvidenceItem,
} from "@/lib/api";
import type { BattleMatchRecord } from "@/types/battle";
import type { AnalyticsOverview } from "@/types/cognitive";

const RetentionLineChart = dynamic(
  () =>
    import("@/components/analytics/EditorialCharts").then(
      (m) => m.RetentionLineChart,
    ),
  { ssr: false },
);
const EloLineChart = dynamic(
  () =>
    import("@/components/analytics/EditorialCharts").then(
      (m) => m.EloLineChart,
    ),
  { ssr: false },
);
const ConceptMasteryBars = dynamic(
  () =>
    import("@/components/analytics/EditorialCharts").then(
      (m) => m.ConceptMasteryBars,
    ),
  { ssr: false },
);
const StreakMatrix = dynamic(
  () =>
    import("@/components/analytics/EditorialCharts").then(
      (m) => m.StreakMatrix,
    ),
  { ssr: false },
);

const PERSONAL_SECTIONS = [
  { id: "sec-overview", code: "00", label: "Empirical Proof" },
  { id: "sec-retention", code: "01", label: "Retention Curve" },
  { id: "sec-trajectory", code: "02", label: "Elo & Cadence" },
  { id: "sec-weakness", code: "03", label: "Bottlenecks" },
  { id: "sec-diagnostics", code: "04", label: "Deep Diagnostics" },
] as const;

const COHORT_SECTIONS = [
  { id: "sec-cohort-kpi", code: "00", label: "Cohort Baseline" },
  { id: "sec-cohort-pitfalls", code: "01", label: "Misconceptions" },
  { id: "sec-cohort-matrix", code: "02", label: "Friction Matrix" },
] as const;

function pct(value: number): string {
  return `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`;
}

function fmtSec(value: number | null): string {
  if (value === null) return "—";
  if (value < 60) return `${Math.round(value)}s`;
  const mins = Math.floor(value / 60);
  const secs = Math.round(value % 60);
  return `${mins}m ${secs}s`;
}

export default function AnalyticsPage() {
  const [viewMode, setViewMode] = useState<"personal" | "cohort">("personal");
  const [activeSection, setActiveSection] = useState<string>("sec-overview");
  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [cohortData, setCohortData] =
    useState<CohortMisconceptionOverview | null>(null);
  const [profileOverview, setProfileOverview] =
    useState<CognitiveOverview | null>(null);
  const [matches, setMatches] = useState<BattleMatchRecord[]>([]);
  const [userElo, setUserElo] = useState(1000);
  const [streakDays, setStreakDays] = useState(0);
  const [sandboxReady, setSandboxReady] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [detailModal, setDetailModal] = useState<
    null | "skills" | "mistakes" | "doubts" | "ledger"
  >(null);

  const runFetch = useCallback(async () => {
    const [healthRes, overview, misconceptions, cogProfile, demoUser] =
      await Promise.all([
        checkHealth().catch(() => null),
        fetchAnalyticsOverview(),
        fetchCohortMisconceptions().catch(() => null),
        fetchProfileCognitiveOverview().catch(() => null),
        fetchDemoUser().catch(() => null),
      ]);
    const lobby = demoUser
      ? await fetchBattleLobby(demoUser.id).catch(() => null)
      : null;

    return {
      ready: healthRes
        ? healthRes.status === "ok" &&
          healthRes.postgres === "connected" &&
          healthRes.redis === "connected"
        : false,
      overview,
      misconceptions,
      cogProfile,
      matches: lobby?.recent_matches ?? [],
      elo: demoUser?.elo_rating ?? lobby?.elo_rating ?? 1000,
      streak: demoUser?.streak_days ?? 0,
    };
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await runFetch();
      setSandboxReady(res.ready);
      setData(res.overview);
      setCohortData(res.misconceptions);
      setProfileOverview(res.cogProfile);
      setMatches(res.matches);
      setUserElo(res.elo);
      setStreakDays(res.streak);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load learning telemetry",
      );
    } finally {
      setLoading(false);
    }
  }, [runFetch]);

  useEffect(() => {
    let active = true;
    runFetch()
      .then((res) => {
        if (!active) return;
        setSandboxReady(res.ready);
        setData(res.overview);
        setCohortData(res.misconceptions);
        setProfileOverview(res.cogProfile);
        setMatches(res.matches);
        setUserElo(res.elo);
        setStreakDays(res.streak);
      })
      .catch((err) => {
        if (!active) return;
        setError(
          err instanceof Error
            ? err.message
            : "Failed to load learning telemetry",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [runFetch]);

  useEffect(() => {
    const sections =
      viewMode === "personal" ? PERSONAL_SECTIONS : COHORT_SECTIONS;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setActiveSection(entry.target.id);
            break;
          }
        }
      },
      { rootMargin: "-18% 0px -65% 0px", threshold: 0.05 },
    );

    for (const item of sections) {
      const el = document.getElementById(item.id);
      if (el) observer.observe(el);
    }

    return () => observer.disconnect();
  }, [viewMode, data, cohortData, profileOverview]);

  const handleSkillUpdated = useCallback((updated: UserSkillEvidenceItem) => {
    setProfileOverview((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        skills: prev.skills.map((s) =>
          s.skill_tag === updated.skill_tag ? updated : s,
        ),
      };
    });
  }, []);

  const handleDoubtDismissed = useCallback((doubtId: string) => {
    setProfileOverview((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        open_doubts: prev.open_doubts.filter((d) => d.doubt_id !== doubtId),
      };
    });
  }, []);

  const hintDeltaPct = data
    ? Math.round(data.hint_dependency_decay.delta * 100)
    : 0;

  const sectionIndex =
    viewMode === "personal" ? PERSONAL_SECTIONS : COHORT_SECTIONS;

  const jumpToSection = (id: string) => {
    setActiveSection(id);
    const target = document.getElementById(id);
    if (target) {
      target.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  const editorialSummary = data
    ? `Effective mastery sits at ${pct(data.retention_health.average_effective_mastery)} across ${data.concept_breakdown.length} chapters — ${data.retention_health.active_mastered_count} lit above gate, ${data.retention_health.decayed_count} cooling.`
    : "Collecting BKT telemetry across your solved practice and debug runs.";

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <AppNavbar
        sandboxReady={sandboxReady}
        eloRating={userElo}
        streakDays={streakDays}
      />

      <main className="mx-auto max-w-[1440px] px-4 pt-24 pb-24 sm:px-8 lg:px-12">
        {/* Editorial Header */}
        <section className="border-b border-[var(--border)] pb-12">
          <div className="flex flex-wrap items-end justify-between gap-8">
            <div>
              <p className="text-xs font-medium text-[var(--fg-secondary)]">
                Cognitive Telemetry
              </p>
              <h1 className="mt-3 text-[clamp(2.2rem,4.6vw,4.2rem)] font-normal leading-[1.02] tracking-[-0.038em] text-[var(--fg-primary)]">
                <SplitText text="Learning Telemetry" as="span" trigger="mount" />
              </h1>
              <p className="mt-4 max-w-2xl text-sm leading-[1.65] text-[var(--fg-secondary)] sm:text-base">
                {editorialSummary}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <SegmentedControl<"personal" | "cohort">
                ariaLabel="Analytics view mode"
                value={viewMode}
                onChange={(next) => {
                  setViewMode(next);
                  setActiveSection(
                    next === "personal" ? "sec-overview" : "sec-cohort-kpi",
                  );
                }}
                options={[
                  { value: "personal", label: "My Telemetry" },
                  { value: "cohort", label: "Cohort Proof" },
                ]}
              />
              <Button
                size="sm"
                variant="secondary"
                disabled={loading}
                onClick={() => void load()}
                iconLeft={
                  <RefreshCw
                    className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
                  />
                }
              >
                Refresh
              </Button>
            </div>
          </div>
        </section>

        {error && (
          <ErrorState
            className="mt-8"
            message={error}
            onRetry={() => void load()}
          />
        )}

        {/* Mobile Sticky Quick Index */}
        <nav
          aria-label="Analytics sections"
          className="mt-6 flex gap-2 overflow-x-auto border-b border-[var(--border)] pb-3 lg:hidden"
        >
          {sectionIndex.map((item) => {
            const active = activeSection === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => jumpToSection(item.id)}
                className={`shrink-0 cursor-pointer border px-3 py-1.5 text-xs font-medium transition-colors ${
                  active
                    ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                    : "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--fg-secondary)]"
                }`}
              >
                {item.code} · {item.label}
              </button>
            );
          })}
        </nav>

        <div className="mt-10 grid grid-cols-1 gap-10 lg:grid-cols-12">
          {/* Desktop Sticky Left Section Index */}
          <aside className="hidden lg:col-span-3 lg:block">
            <div className="sticky top-24 space-y-6 border-r border-[var(--border)] pr-6">
              <div>
                <div className="text-[13px] font-medium text-[var(--fg-secondary)]">
                  Index
                </div>
                <ul className="mt-4 space-y-1.5">
                  {sectionIndex.map((item) => {
                    const active = activeSection === item.id;
                    return (
                      <li key={item.id}>
                        <button
                          type="button"
                          onClick={() => jumpToSection(item.id)}
                          className={`group flex w-full cursor-pointer items-center justify-between border-l-2 py-1.5 pl-3 text-left text-sm font-medium transition-colors ${
                            active
                              ? "border-[var(--accent)] text-[var(--fg-primary)]"
                              : "border-transparent text-[var(--fg-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--fg-primary)]"
                          }`}
                        >
                          <span>
                            <span
                              className={
                                active
                                  ? "mr-2 tabular-nums text-[var(--accent)]"
                                  : "mr-2 tabular-nums text-[var(--fg-muted)]"
                              }
                            >
                              {item.code}
                            </span>
                            {item.label}
                          </span>
                          <span
                            className={`h-1.5 w-1.5 rounded-full transition-opacity ${
                              active
                                ? "bg-[var(--accent)] opacity-100"
                                : "opacity-0"
                            }`}
                          />
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>

              {data && viewMode === "personal" && (
                <div className="space-y-2 border-t border-[var(--border)] pt-4 text-sm text-[var(--fg-secondary)]">
                  <div className="flex justify-between">
                    <span>Rating</span>
                    <span className="font-medium tabular-nums text-[var(--fg-primary)]">
                      {userElo} Elo
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span>Streak</span>
                    <span className="font-medium tabular-nums text-[var(--accent)]">
                      {streakDays}d
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span>Cohort avg</span>
                    <span className="font-medium tabular-nums text-[var(--fg-primary)]">
                      {pct(data.cohort_benchmark.cohort_avg_mastery)}
                    </span>
                  </div>
                </div>
              )}
            </div>
          </aside>

          {/* Main Editorial Column */}
          <div className="lg:col-span-9">
            {viewMode === "cohort" ? (
              <div className="space-y-12">
                <section id="sec-cohort-kpi" className="scroll-mt-24">
                  <p className="mb-4 text-2xl font-medium tracking-[-0.025em] text-[var(--fg-primary)]">
                    {cohortData
                      ? `${cohortData.active_learners_count} active learners recorded ${cohortData.total_diagnosed_attempts} diagnosed attempts at ${pct(cohortData.overall_defense_pass_rate)} defense pass rate.`
                      : "Loading cohort telemetry baseline."}
                  </p>
                  <div className="grid grid-cols-1 divide-y divide-[var(--border)] border border-[var(--border)] bg-[var(--bg-surface)] sm:grid-cols-3 sm:divide-x sm:divide-y-0">
                    <div className="p-6">
                      <div className="text-xs font-medium text-[var(--fg-secondary)]">
                        Active Learners
                      </div>
                      <div className="mt-2 text-4xl font-medium tabular-nums text-[var(--fg-primary)]">
                        {cohortData ? (
                          <AnimatedNumber value={cohortData.active_learners_count} />
                        ) : (
                          "—"
                        )}
                      </div>
                    </div>
                    <div className="p-6">
                      <div className="text-xs font-medium text-[var(--fg-secondary)]">
                        Diagnosed Pitfalls
                      </div>
                      <div className="mt-2 text-4xl font-medium tabular-nums text-[var(--accent)]">
                        {cohortData ? (
                          <AnimatedNumber value={cohortData.total_diagnosed_attempts} />
                        ) : (
                          "—"
                        )}
                      </div>
                    </div>
                    <div className="p-6">
                      <div className="text-xs font-medium text-[var(--fg-secondary)]">
                        Defense Pass Rate
                      </div>
                      <div className="mt-2 text-4xl font-medium tabular-nums text-[var(--fg-primary)]">
                        {cohortData
                          ? pct(cohortData.overall_defense_pass_rate)
                          : "—"}
                      </div>
                    </div>
                  </div>
                </section>

                <section
                  id="sec-cohort-pitfalls"
                  className="scroll-mt-24 border border-[var(--border)] bg-[var(--bg-surface)] p-6"
                >
                  <div className="text-xs font-medium text-[var(--fg-secondary)]">
                    01 · Cohort Misconception Fingerprints
                  </div>
                  <h2 className="mt-1.5 text-xl font-medium tracking-[-0.02em]">
                    Recurring Diagnostic Pitfalls
                  </h2>
                  {!cohortData || cohortData.top_misconceptions.length === 0 ? (
                    <p className="mt-4 text-sm text-[var(--fg-secondary)]">
                      No misconception fingerprints diagnosed yet.
                    </p>
                  ) : (
                    <div className="mt-4 divide-y divide-[var(--border)] border border-[var(--border)]">
                      {cohortData.top_misconceptions.map((m) => (
                        <div
                          key={`${m.pitfall_id}-${m.concept_slug}`}
                          className="flex flex-wrap items-start justify-between gap-3 bg-[var(--bg-canvas)] p-4"
                        >
                          <div>
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-sm font-medium">
                                {m.label}
                              </span>
                              <Chip tone="neutral">
                                {m.concept_title}
                              </Chip>
                            </div>
                            {m.diagnostic_hint && (
                              <p className="mt-1 text-sm text-[var(--fg-secondary)]">
                                {m.diagnostic_hint}
                              </p>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5 text-xs">
                            <Chip tone="red">
                              {m.hit_count} hits
                            </Chip>
                            <Chip tone="neutral">
                              {m.affected_learners} learners
                            </Chip>
                            <Chip tone="accent">
                              {pct(m.subsequent_mastery_rate)} resolved
                            </Chip>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </section>

                <section
                  id="sec-cohort-matrix"
                  className="scroll-mt-24 border border-[var(--border)] bg-[var(--bg-surface)] p-6"
                >
                  <div className="text-xs font-medium text-[var(--fg-secondary)]">
                    02 · Friction Matrix
                  </div>
                  <h2 className="mt-1.5 text-xl font-medium tracking-[-0.02em]">
                    Per-Concept Attempt &amp; Defense Matrix
                  </h2>
                  <div className="mt-4 overflow-x-auto">
                    <table className="w-full text-left text-sm">
                      <thead>
                        <tr className="border-b border-[var(--border)] text-[13px] font-medium text-[var(--fg-secondary)]">
                          <th className="py-2.5 pr-4">Concept</th>
                          <th className="py-2.5 pr-4">Avg Attempts</th>
                          <th className="py-2.5 pr-4">Dominant Error</th>
                          <th className="py-2.5 pr-4">Top Pitfall</th>
                          <th className="py-2.5 text-right">Defense Pass</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--border)]">
                        {(cohortData?.concept_friction ?? []).map((cf) => (
                          <tr key={cf.concept_slug}>
                            <td className="py-3 pr-4 font-medium">
                              {cf.concept_title}
                            </td>
                            <td className="py-3 pr-4 tabular-nums">
                              {cf.avg_attempts_before_pass > 0
                                ? cf.avg_attempts_before_pass.toFixed(1)
                                : "—"}
                            </td>
                            <td className="py-3 pr-4 text-[var(--danger)]">
                              {cf.dominant_error_tag ?? "—"}
                            </td>
                            <td className="py-3 pr-4 text-[var(--fg-secondary)]">
                              {cf.top_pitfall_label ?? "—"}
                            </td>
                            <td className="py-3 text-right font-medium tabular-nums text-[var(--fg-primary)]">
                              {pct(cf.defense_pass_rate)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              </div>
            ) : (
              <div className="space-y-20">
                {/* 00 Empirical Proof KPIs */}
                <section id="sec-overview" className="scroll-mt-24 space-y-6">
                  <ScrollFlow variant="headline" intensity={0.7}>
                    <Reveal>
                      <p className="text-2xl font-normal leading-[1.25] tracking-[-0.025em] text-[var(--fg-primary)] sm:text-3xl">
                        {data
                          ? `Hint reliance shifted from ${pct(data.hint_dependency_decay.early_hint_rate)} early to ${pct(data.hint_dependency_decay.recent_hint_rate)} recently, with ${fmtSec(data.debug_velocity.median_recovery_seconds)} median recovery.`
                          : "Measuring independence, recovery speed, transfer readiness, and decay."}
                      </p>
                    </Reveal>
                  </ScrollFlow>

                  <ScrollFlow variant="card" intensity={0.7}>
                    <div className="grid grid-cols-1 divide-y divide-[var(--border)] border border-[var(--border)] bg-[var(--bg-surface)] sm:grid-cols-2 lg:grid-cols-4 lg:divide-x lg:divide-y-0">
                    {loading || !data ? (
                      Array.from({ length: 4 }).map((_, i) => (
                        <div key={i} className="p-5">
                          <div className="codemon-skeleton h-28" />
                        </div>
                      ))
                    ) : (
                      <>
                        <div className="flex flex-col justify-between p-5">
                          <div className="flex items-center justify-between text-sm font-medium text-[var(--fg-secondary)]">
                            <span>Hint Decay</span>
                            <TrendingDown className="h-3.5 w-3.5 text-[var(--accent)]" />
                          </div>
                          <div className="mt-4 flex items-baseline gap-2 text-3xl font-medium tabular-nums">
                            <span>{pct(data.hint_dependency_decay.early_hint_rate)}</span>
                            <span className="text-sm text-[var(--fg-muted)]">→</span>
                            <span className="text-[var(--fg-primary)]">
                              {pct(data.hint_dependency_decay.recent_hint_rate)}
                            </span>
                          </div>
                          <div className="mt-4 flex items-center justify-between border-t border-[var(--border)] pt-3 text-[13px] text-[var(--fg-secondary)]">
                            <span
                              className={
                                hintDeltaPct <= 0
                                  ? "text-[var(--fg-primary)]"
                                  : "text-[var(--danger)]"
                              }
                            >
                              {hintDeltaPct <= 0
                                ? `${Math.abs(hintDeltaPct)}% more solo`
                                : `+${hintDeltaPct}% hints`}
                            </span>
                            <span>
                              {data.hint_dependency_decay.total_unassisted_passes} solo
                            </span>
                          </div>
                        </div>

                        <div className="flex flex-col justify-between p-5">
                          <div className="flex items-center justify-between text-sm font-medium text-[var(--fg-secondary)]">
                            <span>Debug Velocity</span>
                            <Clock className="h-3.5 w-3.5 text-[var(--accent)]" />
                          </div>
                          <div className="mt-4 text-3xl font-medium tabular-nums">
                            {fmtSec(data.debug_velocity.median_recovery_seconds)}
                          </div>
                          <div className="mt-4 flex items-center justify-between border-t border-[var(--border)] pt-3 text-[13px] text-[var(--fg-secondary)]">
                            <span>
                              Cohort{" "}
                              {fmtSec(data.cohort_benchmark.cohort_median_debug_sec)}
                            </span>
                            <span>{data.debug_velocity.resolved_fault_chains} fixes</span>
                          </div>
                        </div>

                        <div className="flex flex-col justify-between p-5">
                          <div className="flex items-center justify-between text-sm font-medium text-[var(--fg-secondary)]">
                            <span>Transfer (Q3/Q4)</span>
                            <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
                          </div>
                          <div className="mt-4 text-3xl font-medium tabular-nums">
                            {pct(data.transfer_readiness.unassisted_transfer_rate)}
                          </div>
                          <div className="mt-4 flex items-center justify-between border-t border-[var(--border)] pt-3 text-[13px] text-[var(--fg-secondary)]">
                            <span>
                              Trace{" "}
                              {pct(data.transfer_readiness.trace_prediction_accuracy)}
                            </span>
                            <span>
                              {data.transfer_readiness.transfer_passes}/
                              {data.transfer_readiness.transfer_attempts}
                            </span>
                          </div>
                        </div>

                        <div className="flex flex-col justify-between p-5">
                          <div className="flex items-center justify-between text-sm font-medium text-[var(--fg-secondary)]">
                            <span>Retention Health</span>
                            <ShieldCheck className="h-3.5 w-3.5 text-[var(--accent)]" />
                          </div>
                          <div className="mt-4 flex items-baseline gap-2 text-3xl font-medium tabular-nums">
                            <span className="text-[var(--fg-primary)]">
                              {pct(data.retention_health.average_effective_mastery)}
                            </span>
                            <span className="text-sm text-[var(--fg-secondary)]">
                              / {pct(data.retention_health.average_raw_mastery)}
                            </span>
                          </div>
                          <div className="mt-4 flex items-center justify-between border-t border-[var(--border)] pt-3 text-[13px] text-[var(--fg-secondary)]">
                            <span>
                              {data.retention_health.active_mastered_count} lit ·{" "}
                              {data.retention_health.decayed_count} fading
                            </span>
                            <span>
                              Cohort {pct(data.cohort_benchmark.cohort_avg_mastery)}
                            </span>
                          </div>
                        </div>
                      </>
                    )}
                    </div>
                  </ScrollFlow>

                  {data?.code_review && (
                    <div className="flex flex-wrap items-center justify-between gap-4 border border-[var(--border)] bg-[var(--bg-surface)] px-5 py-4">
                      <div className="flex items-center gap-3">
                        <Bug className="h-4 w-4 text-[var(--accent)]" />
                        <div>
                          <div className="text-sm font-medium text-[var(--fg-primary)]">
                            Code Review (Bug Hunt)
                          </div>
                          <div className="text-xs text-[var(--fg-secondary)]">
                            {data.code_review.attempts_completed} broken ·{" "}
                            {data.code_review.clean_solves} clean solves ·{" "}
                            {pct(data.code_review.location_accuracy)} line accuracy
                          </div>
                        </div>
                      </div>
                      <div className="flex items-center gap-6 tabular-nums">
                        <div className="text-right">
                          <div className="text-[11px] uppercase tracking-wider text-[var(--fg-secondary)]">
                            Avg Score
                          </div>
                          <div className="text-lg font-medium text-[var(--fg-primary)]">
                            {data.code_review.average_score !== null
                              ? `${data.code_review.average_score} pts`
                              : "—"}
                          </div>
                        </div>
                        <div className="text-right">
                          <div className="text-[11px] uppercase tracking-wider text-[var(--fg-secondary)]">
                            Skill Tier
                          </div>
                          <div className="text-sm font-medium capitalize text-[var(--accent)]">
                            {(data.code_review.code_review_classification ?? "unassessed").replace("_", " ")}
                          </div>
                        </div>
                      </div>
                    </div>
                  )}
                </section>

                {/* 01 Retention Curve */}
                {data && (
                  <ScrollFlow variant="card" intensity={0.65}>
                    <section id="sec-retention" className="scroll-mt-24">
                    <RetentionLineChart
                      points={[
                        { day: 0, codemon: 100, baseline: 100 },
                        {
                          day: 3,
                          codemon: Math.max(
                            72,
                            Math.round((data.retention_health.average_raw_mastery || 0.78) * 100),
                          ),
                          baseline: 58,
                        },
                        {
                          day: 7,
                          codemon: Math.max(
                            68,
                            Math.round((data.retention_health.average_effective_mastery || 0.84) * 100),
                          ),
                          baseline: 40,
                        },
                        {
                          day: 14,
                          codemon: Math.max(
                            64,
                            Math.round((data.retention_health.average_effective_mastery || 0.82) * 98),
                          ),
                          baseline: 28,
                        },
                        {
                          day: 30,
                          codemon: Math.max(
                            60,
                            Math.round((data.retention_health.average_effective_mastery || 0.8) * 96),
                          ),
                          baseline: 19,
                        },
                      ]}
                    />
                    </section>
                  </ScrollFlow>
                )}

                {/* 02 Elo Trajectory & Cadence */}
                <section
                  id="sec-trajectory"
                  className="scroll-mt-24 grid grid-cols-1 gap-5 lg:grid-cols-12"
                >
                  <ScrollFlow variant="column-up" intensity={0.6} className="lg:col-span-7">
                    <EloLineChart
                      points={
                        matches.length > 0
                          ? [
                              { label: "Start", elo: 1000 },
                              ...matches.slice(-8).map((m, idx) => ({
                                label: `M${idx + 1}`,
                                elo: userElo - (matches.length - 1 - idx) * 6,
                              })),
                              { label: "Now", elo: userElo },
                            ]
                          : [
                              { label: "Start", elo: 1000 },
                              { label: "Now", elo: userElo },
                            ]
                      }
                    />
                  </ScrollFlow>
                  <ScrollFlow variant="column-down" intensity={0.6} className="lg:col-span-5">
                    <StreakMatrix streakDays={streakDays} />
                  </ScrollFlow>
                </section>

                {/* 03 Weak-Concept Priority Bars */}
                {data && (
                  <ScrollFlow variant="card" intensity={0.6}>
                    <section id="sec-weakness" className="scroll-mt-24">
                    <ConceptMasteryBars
                      concepts={data.concept_breakdown.map((c) => ({
                        slug: c.slug,
                        name: c.title,
                        mastery: c.effective_mastery,
                      }))}
                    />
                  </section>
                  </ScrollFlow>
                )}

                {/* 04 Deep Diagnostics (Modalized to keep telemetry surface uncluttered) */}
                {(profileOverview || data) && (
                  <ScrollFlow variant="card" intensity={0.55}>
                    <section id="sec-diagnostics" className="scroll-mt-24 space-y-6">
                      <TeacherPrescriptionCard />

                      <div className="border border-[var(--border)] bg-[var(--bg-surface)] p-6">
                        <div className="text-sm font-medium text-[var(--fg-secondary)]">
                          04 · Deep Diagnostics
                        </div>
                        <h2 className="mt-1.5 text-xl font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
                          Detailed ledgers &amp; breakdowns
                        </h2>

                        <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                          {profileOverview && (
                            <button
                              type="button"
                              onClick={() => setDetailModal("skills")}
                              className="flex cursor-pointer flex-col justify-between border border-[var(--border)] bg-[var(--bg-canvas)] p-4 text-left transition-colors hover:border-[var(--accent)]"
                            >
                              <span className="text-sm text-[var(--fg-secondary)]">Micro-Skills</span>
                              <span className="mt-2 text-base font-medium text-[var(--fg-primary)]">
                                Skill Evidence ({profileOverview.skills.length}) →
                              </span>
                            </button>
                          )}
                          {profileOverview && (
                            <button
                              type="button"
                              onClick={() => setDetailModal("mistakes")}
                              className="flex cursor-pointer flex-col justify-between border border-[var(--border)] bg-[var(--bg-canvas)] p-4 text-left transition-colors hover:border-[var(--accent)]"
                            >
                              <span className="text-sm text-[var(--fg-secondary)]">Error Taxonomy</span>
                              <span className="mt-2 text-base font-medium text-[var(--fg-primary)]">
                                Fault Signatures →
                              </span>
                            </button>
                          )}
                          {profileOverview && (
                            <button
                              type="button"
                              onClick={() => setDetailModal("doubts")}
                              className="flex cursor-pointer flex-col justify-between border border-[var(--border)] bg-[var(--bg-canvas)] p-4 text-left transition-colors hover:border-[var(--accent)]"
                            >
                              <span className="text-sm text-[var(--fg-secondary)]">Mentor Queue</span>
                              <span className="mt-2 text-base font-medium text-[var(--fg-primary)]">
                                Open Doubts ({profileOverview.open_doubts.length}) →
                              </span>
                            </button>
                          )}
                          {data && (
                            <button
                              type="button"
                              onClick={() => setDetailModal("ledger")}
                              className="flex cursor-pointer flex-col justify-between border border-[var(--border)] bg-[var(--bg-canvas)] p-4 text-left transition-colors hover:border-[var(--accent)]"
                            >
                              <span className="text-sm text-[var(--fg-secondary)]">Full Breakdown</span>
                              <span className="mt-2 text-base font-medium text-[var(--fg-primary)]">
                                Chapter Ledger ({data.concept_breakdown.length}) →
                              </span>
                            </button>
                          )}
                        </div>
                      </div>
                    </section>
                  </ScrollFlow>
                )}

                <Modal
                  open={detailModal === "skills" && Boolean(profileOverview)}
                  onClose={() => setDetailModal(null)}
                  title="Micro-Skill Evidence Inspector"
                  subtitle="Inspect individual skill mastery, decay, and dispute overrides."
                  maxWidthClass="max-w-4xl"
                >
                  {profileOverview && (
                    <SkillEvidenceInspector
                      overview={profileOverview}
                      onSkillUpdated={handleSkillUpdated}
                    />
                  )}
                </Modal>

                <Modal
                  open={detailModal === "mistakes" && Boolean(profileOverview)}
                  onClose={() => setDetailModal(null)}
                  title="Fault Signature Breakdown"
                  subtitle="Practice mode vs. timed Arena errors by category."
                  maxWidthClass="max-w-3xl"
                >
                  {profileOverview && (
                    <MistakeSignatureChart
                      breakdown={profileOverview.mistake_breakdown}
                    />
                  )}
                </Modal>

                <Modal
                  open={detailModal === "doubts" && Boolean(profileOverview)}
                  onClose={() => setDetailModal(null)}
                  title={`Open Doubts & Modality Calibration`}
                  subtitle="Active mentor doubts and measured teaching strategy weights."
                  maxWidthClass="max-w-4xl"
                >
                  {profileOverview && (
                    <OpenDoubtsPanel
                      doubts={profileOverview.open_doubts}
                      learningStyleProfile={profileOverview.learning_style_profile}
                      onDismissed={handleDoubtDismissed}
                    />
                  )}
                </Modal>

                <Modal
                  open={detailModal === "ledger" && Boolean(data)}
                  onClose={() => setDetailModal(null)}
                  title={`All ${data?.concept_breakdown.length ?? 0} Chapters · Effective vs. Raw BKT`}
                  subtitle="Direct jump to Practice Mode for any concept."
                  maxWidthClass="max-w-4xl"
                >
                  {data && (
                    <div className="divide-y divide-[var(--border)]">
                      {data.concept_breakdown.map((c) => {
                        const rawPct = Math.round(c.raw_mastery * 100);
                        const effPct = Math.round(c.effective_mastery * 100);
                        const focusQuery = c.dominant_error_tag
                          ? `&focus_error=${encodeURIComponent(c.dominant_error_tag)}`
                          : "";
                        return (
                          <div
                            key={c.slug}
                            className="editorial-row grid grid-cols-1 items-center gap-3 py-4 md:grid-cols-12"
                          >
                            <div className="md:col-span-4">
                              <div className="flex items-center gap-2">
                                <span className="text-xs font-medium text-[var(--fg-secondary)]">
                                  T{c.tier}
                                </span>
                                <span className="text-sm font-medium text-[var(--fg-primary)]">
                                  {c.title}
                                </span>
                              </div>
                              <div className="mt-0.5 text-xs tabular-nums text-[var(--fg-secondary)]">
                                {c.passes_count} passes · {c.transfer_passes_count}{" "}
                                transfer
                              </div>
                            </div>

                            <div className="md:col-span-4">
                              <div className="flex justify-between text-xs tabular-nums">
                                <span className="font-medium text-[var(--fg-primary)]">{effPct}%</span>
                                <span className="text-[var(--fg-secondary)]">
                                  raw {rawPct}%
                                </span>
                              </div>
                              <div className="relative mt-1 h-[4px] w-full overflow-hidden bg-[var(--bg-surface-2)]">
                                <div
                                  className="absolute inset-y-0 left-0 bg-[var(--accent)] opacity-30"
                                  style={{ width: `${rawPct}%` }}
                                />
                                <div
                                  className={`absolute inset-y-0 left-0 ${
                                    c.needs_calibration
                                      ? "bg-[var(--accent)]"
                                      : effPct >= 80
                                        ? "bg-[var(--fg-primary)]"
                                        : "bg-[var(--accent)]"
                                  }`}
                                  style={{ width: `${effPct}%` }}
                                />
                              </div>
                            </div>

                            <div className="flex items-center justify-between gap-2 md:col-span-4 md:justify-end">
                              <Chip
                                tone={c.dominant_error_tag ? "red" : "neutral"}
                              >
                                {c.dominant_error_tag ?? "clean"}
                              </Chip>
                              <Link
                                href={`/workspace/${c.slug}?stage=practice${focusQuery}`}
                                className="inline-flex items-center gap-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-3 py-1 text-xs font-medium text-[var(--fg-primary)] transition-colors hover:border-[var(--accent)] hover:text-[var(--accent)]"
                              >
                                {c.needs_calibration ? "Recalibrate" : "Practice"}
                                <ArrowRight className="h-3 w-3" />
                              </Link>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </Modal>
              </div>
            )}
          </div>
        </div>
      </main>

      <EditorialFooter />
    </div>
  );
}
