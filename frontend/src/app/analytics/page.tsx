"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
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
import { AppNavbar } from "@/components/ui/AppNavbar";
import {
  checkHealth,
  fetchAnalyticsOverview,
  fetchCohortMisconceptions,
  fetchProfileCognitiveOverview,
  type CognitiveOverview,
  type CohortMisconceptionOverview,
  type UserSkillEvidenceItem,
} from "@/lib/api";
import type { AnalyticsOverview } from "@/types/cognitive";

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
  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [cohortData, setCohortData] =
    useState<CohortMisconceptionOverview | null>(null);
  const [profileOverview, setProfileOverview] =
    useState<CognitiveOverview | null>(null);
  const [sandboxReady, setSandboxReady] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const runFetch = useCallback(async () => {
    const [healthRes, overview, misconceptions, cogProfile] = await Promise.all([
      checkHealth().catch(() => null),
      fetchAnalyticsOverview(),
      fetchCohortMisconceptions().catch(() => null),
      fetchProfileCognitiveOverview().catch(() => null),
    ]);
    return {
      ready: healthRes
        ? healthRes.status === "ok" &&
            healthRes.postgres === "connected" &&
            healthRes.redis === "connected"
        : false,
      overview,
      misconceptions,
      cogProfile,
    };
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const { ready, overview, misconceptions, cogProfile } = await runFetch();
      setSandboxReady(ready);
      setData(overview);
      setCohortData(misconceptions);
      setProfileOverview(cogProfile);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to load learning telemetry",
      );
    } finally {
      setLoading(false);
    }
  }, [runFetch]);

  useEffect(() => {
    let active = true;
    runFetch()
      .then(({ ready, overview, misconceptions, cogProfile }) => {
        if (!active) return;
        setSandboxReady(ready);
        setData(overview);
        setCohortData(misconceptions);
        setProfileOverview(cogProfile);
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

  return (
    <div className="min-h-screen bg-[#F8F7F4] text-[#141518]">
      <AppNavbar sandboxReady={sandboxReady} />

      <main className="mx-auto max-w-[1220px] px-4 py-8 sm:px-6 sm:py-10">
        {/* Header */}
        <section className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-[#E2DFD7] bg-white px-3 py-1 font-mono text-[11px] font-bold uppercase tracking-wider text-[#1D4ED8]">
              <Activity className="h-3.5 w-3.5" />
              Empirical Learning Telemetry
            </div>
            <h1 className="mt-3 text-3xl font-extrabold tracking-tight text-[#141518] sm:text-4xl">
              Mastery, Transfer &amp; Retention Proof
            </h1>
            <p className="mt-1.5 max-w-2xl text-sm text-[#52555E]">
              Quantifies independent problem solving, compiler-to-fix debug
              velocity, unassisted Q3/Q4 transfer readiness, and Ebbinghaus
              retention decay against anonymized cohort benchmarks.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div
              role="tablist"
              aria-label="Analytics view mode"
              className="inline-flex rounded-xl border border-[#E2DFD7] bg-white p-1"
            >
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === "personal"}
                onClick={() => setViewMode("personal")}
                className={`cursor-pointer rounded-lg px-3 py-1.5 text-xs font-bold transition-colors ${
                  viewMode === "personal"
                    ? "bg-[#141518] text-white"
                    : "text-[#52555E] hover:text-[#141518]"
                }`}
              >
                My Telemetry
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === "cohort"}
                onClick={() => setViewMode("cohort")}
                className={`cursor-pointer rounded-lg px-3 py-1.5 text-xs font-bold transition-colors ${
                  viewMode === "cohort"
                    ? "bg-[#1D4ED8] text-white"
                    : "text-[#52555E] hover:text-[#141518]"
                }`}
              >
                Cohort Misconceptions &amp; Trial Proof
              </button>
            </div>

            <button
              type="button"
              onClick={() => void load()}
              disabled={loading}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-[#E2DFD7] bg-white px-3.5 py-2 text-xs font-semibold text-[#141518] transition-colors hover:bg-[#F1EFEA] disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </section>

        {error && (
          <div className="mt-6 flex items-center justify-between gap-4 rounded-2xl border border-[#FECDD3] bg-[#FFF1F2] px-4 py-3 text-xs text-[#9F1239]">
            <span className="flex items-center gap-2 font-semibold">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              {error}
            </span>
            <button
              type="button"
              onClick={() => void load()}
              className="cursor-pointer rounded-lg border border-[#FECDD3] bg-white px-3 py-1 font-semibold text-[#BE123C]"
            >
              Retry
            </button>
          </div>
        )}

        {viewMode === "cohort" ? (
          <div className="mt-7 space-y-8">
            {/* Cohort KPI Strip */}
            <section className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div className="rounded-2xl border border-[#272E42] bg-[#16181D] p-5 text-white">
                <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#94A3B8]">
                  Active Learners (Non-Guest)
                </div>
                <div className="mt-3 font-mono text-3xl font-black tabular-nums">
                  {cohortData ? cohortData.active_learners_count : "—"}
                </div>
              </div>
              <div className="rounded-2xl border border-[#272E42] bg-[#16181D] p-5 text-white">
                <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#94A3B8]">
                  Total Diagnosed Pitfall Hits
                </div>
                <div className="mt-3 font-mono text-3xl font-black tabular-nums text-[#FCD34D]">
                  {cohortData ? cohortData.total_diagnosed_attempts : "—"}
                </div>
              </div>
              <div className="rounded-2xl border border-[#272E42] bg-[#16181D] p-5 text-white">
                <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#94A3B8]">
                  &ldquo;Defend Your Solution&rdquo; Pass Rate
                </div>
                <div className="mt-3 font-mono text-3xl font-black tabular-nums text-[#4ADE80]">
                  {cohortData
                    ? pct(cohortData.overall_defense_pass_rate)
                    : "—"}
                </div>
              </div>
            </section>

            {/* Top Misconception Fingerprints */}
            <section className="rounded-3xl border border-[#E2DFD7] border-b-[3px] border-b-[#D4CFC4] bg-white p-6 sm:p-7">
              <h2 className="text-lg font-extrabold tracking-tight text-[#141518]">
                Top Misconception Fingerprints Across Cohort
              </h2>
              <p className="mt-0.5 text-xs text-[#52555E]">
                Deterministic test-failure patterns matched against verified
                buggy pitfalls.
              </p>

              {!cohortData || cohortData.top_misconceptions.length === 0 ? (
                <p className="mt-4 text-sm text-[#52555E]">
                  No misconception fingerprints diagnosed yet across non-guest
                  submissions.
                </p>
              ) : (
                <div className="mt-5 space-y-3">
                  {cohortData.top_misconceptions.map((m) => (
                    <div
                      key={`${m.pitfall_id}-${m.concept_slug}`}
                      className="rounded-2xl border border-[#E2DFD7] bg-[#F8F7F4] p-4"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-sm font-extrabold text-[#141518]">
                              {m.label}
                            </span>
                            <span className="rounded-full bg-[#EEF3FE] px-2 py-0.5 font-mono text-[10px] font-bold text-[#1D4ED8]">
                              {m.concept_title}
                            </span>
                          </div>
                          {m.diagnostic_hint && (
                            <p className="mt-1 text-xs text-[#52555E]">
                              {m.diagnostic_hint}
                            </p>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] tabular-nums">
                          <span className="rounded-lg border border-[#F8C9BE] bg-[#FFF1EE] px-2.5 py-1 font-bold text-[#E04F33]">
                            {m.hit_count} hits
                          </span>
                          <span className="rounded-lg border border-[#E2DFD7] bg-white px-2.5 py-1 font-semibold text-[#141518]">
                            {m.affected_learners} learners
                          </span>
                          <span className="rounded-lg border border-[#BBF7D0] bg-[#ECFDF3] px-2.5 py-1 font-bold text-[#15803D]">
                            {pct(m.subsequent_mastery_rate)} resolved
                          </span>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* Per-Concept Friction Matrix */}
            <section className="rounded-3xl border border-[#E2DFD7] border-b-[3px] border-b-[#D4CFC4] bg-white p-6 sm:p-7">
              <h2 className="text-lg font-extrabold tracking-tight text-[#141518]">
                Per-Concept Friction Matrix
              </h2>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[#E2DFD7] font-mono text-[10px] uppercase tracking-wider text-[#5F626B]">
                      <th className="py-2.5 pr-4">Concept</th>
                      <th className="py-2.5 pr-4">Avg Attempts to Pass</th>
                      <th className="py-2.5 pr-4">Dominant Error</th>
                      <th className="py-2.5 pr-4">Top Misconception</th>
                      <th className="py-2.5 text-right">Defense Pass Rate</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#ECEAE3]">
                    {(cohortData?.concept_friction ?? []).map((cf) => (
                      <tr key={cf.concept_slug}>
                        <td className="py-3 pr-4 font-bold text-[#141518]">
                          {cf.concept_title}
                        </td>
                        <td className="py-3 pr-4 font-mono tabular-nums text-[#141518]">
                          {cf.avg_attempts_before_pass > 0
                            ? cf.avg_attempts_before_pass.toFixed(1)
                            : "—"}
                        </td>
                        <td className="py-3 pr-4 font-mono text-[#BE123C]">
                          {cf.dominant_error_tag ?? "—"}
                        </td>
                        <td className="py-3 pr-4 text-[#52555E]">
                          {cf.top_pitfall_label ?? "—"}
                        </td>
                        <td className="py-3 text-right font-mono font-bold tabular-nums text-[#15803D]">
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
        <>
        {/* Cognitive Profile & Open Learner Model Evidence */}
        {profileOverview && (
          <div className="mt-7 space-y-6">
            <TeacherPrescriptionCard
              initialAction={profileOverview.recommended_action}
            />
            <SkillEvidenceInspector
              overview={profileOverview}
              onSkillUpdated={handleSkillUpdated}
            />
            <MistakeSignatureChart breakdown={profileOverview.mistake_breakdown} />
            <OpenDoubtsPanel
              doubts={profileOverview.open_doubts}
              learningStyleProfile={profileOverview.learning_style_profile}
              onDismissed={handleDoubtDismissed}
            />
          </div>
        )}

        {/* 4 Empirical Proof KPI Cards (Dark Diagnostic Surface) */}
        <section className="mt-7 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {loading || !data ? (
            Array.from({ length: 4 }).map((_, i) => (
              <div
                key={i}
                className="h-40 animate-pulse rounded-2xl border border-[#272E42] bg-[#16181D]"
              />
            ))
          ) : (
            <>
              {/* 1. Hint-Dependency Decay */}
              <div className="flex flex-col justify-between rounded-2xl border border-[#272E42] bg-[#16181D] p-5 text-white">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#94A3B8]">
                    Hint-Dependency Decay
                  </span>
                  <TrendingDown className="h-4 w-4 text-[#15803D]" />
                </div>
                <div className="mt-3 flex items-baseline gap-2 font-mono text-2xl font-black tabular-nums">
                  <span>{pct(data.hint_dependency_decay.early_hint_rate)}</span>
                  <span className="text-sm text-[#64748B]">→</span>
                  <span className="text-[#4ADE80]">
                    {pct(data.hint_dependency_decay.recent_hint_rate)}
                  </span>
                </div>
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#94A3B8]">
                  <span
                    className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold ${
                      hintDeltaPct <= 0
                        ? "bg-[#15803D]/25 text-[#86EFAC]"
                        : "bg-[#E04F33]/20 text-[#FCA5A5]"
                    }`}
                  >
                    {hintDeltaPct <= 0
                      ? `${Math.abs(hintDeltaPct)}% independence gain`
                      : `+${hintDeltaPct}% hint reliance`}
                  </span>
                  <span className="font-mono">
                    {data.hint_dependency_decay.total_unassisted_passes} solo /{" "}
                    {data.hint_dependency_decay.total_assisted_passes} hinted
                  </span>
                </div>
              </div>

              {/* 2. Debug Velocity */}
              <div className="flex flex-col justify-between rounded-2xl border border-[#272E42] bg-[#16181D] p-5 text-white">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#94A3B8]">
                    Debug Velocity
                  </span>
                  <Clock className="h-4 w-4 text-[#60A5FA]" />
                </div>
                <div className="mt-3 font-mono text-2xl font-black tabular-nums text-white">
                  {fmtSec(data.debug_velocity.median_recovery_seconds)}
                </div>
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-[#94A3B8]">
                  <span>
                    Cohort:{" "}
                    <strong className="text-[#93C5FD]">
                      {fmtSec(data.cohort_benchmark.cohort_median_debug_sec)}
                    </strong>
                  </span>
                  <span>
                    {data.debug_velocity.resolved_fault_chains} fault chains
                  </span>
                </div>
              </div>

              {/* 3. Unassisted Transfer Rate (Q3/Q4) */}
              <div className="flex flex-col justify-between rounded-2xl border border-[#272E42] bg-[#16181D] p-5 text-white">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#94A3B8]">
                    Unassisted Transfer (Q3/Q4)
                  </span>
                  <Sparkles className="h-4 w-4 text-[#E04F33]" />
                </div>
                <div className="mt-3 font-mono text-2xl font-black tabular-nums text-white">
                  {pct(data.transfer_readiness.unassisted_transfer_rate)}
                </div>
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-[#94A3B8]">
                  <span>
                    Trace Pred:{" "}
                    <strong className="text-[#86EFAC]">
                      {pct(data.transfer_readiness.trace_prediction_accuracy)}
                    </strong>
                  </span>
                  <span>
                    {data.transfer_readiness.transfer_passes}/
                    {data.transfer_readiness.transfer_attempts} passes
                  </span>
                </div>
              </div>

              {/* 4. Retention & Calibration Health */}
              <div className="flex flex-col justify-between rounded-2xl border border-[#272E42] bg-[#16181D] p-5 text-white">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#94A3B8]">
                    Retention &amp; Calibration
                  </span>
                  <ShieldCheck className="h-4 w-4 text-[#4ADE80]" />
                </div>
                <div className="mt-3 flex items-baseline gap-2 font-mono text-2xl font-black tabular-nums">
                  <span className="text-[#4ADE80]">
                    {pct(data.retention_health.average_effective_mastery)}
                  </span>
                  <span className="text-xs font-semibold text-[#94A3B8]">
                    vs {pct(data.retention_health.average_raw_mastery)} raw
                  </span>
                </div>
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-[#94A3B8]">
                  <span>
                    <strong className="text-[#86EFAC]">
                      {data.retention_health.active_mastered_count}
                    </strong>{" "}
                    active ·{" "}
                    <strong className="text-[#FCA5A5]">
                      {data.retention_health.decayed_count}
                    </strong>{" "}
                    decayed
                  </span>
                  <span>
                    Cohort {pct(data.cohort_benchmark.cohort_avg_mastery)}
                  </span>
                </div>
              </div>
            </>
          )}
        </section>

        {/* Per-Concept Mastery vs. Retention Matrix */}
        <section className="mt-8 rounded-3xl border border-[#E2DFD7] border-b-[3px] border-b-[#D4CFC4] bg-white p-6 sm:p-7">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-extrabold tracking-tight text-[#141518]">
                Per-Concept Mastery vs. Retention Matrix
              </h2>
              <p className="mt-0.5 text-xs text-[#52555E]">
                Solid bar shows decayed effective mastery; translucent track
                shows peak raw BKT mastery.
              </p>
            </div>
            <div className="flex items-center gap-4 font-mono text-[11px] text-[#52555E]">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-sm bg-[#15803D]" />
                Effective
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-sm bg-[#1D4ED8]/25" />
                Raw BKT
              </span>
            </div>
          </div>

          <div className="mt-5 divide-y divide-[#ECEAE3]">
            {loading || !data ? (
              <div className="space-y-3 py-4">
                {Array.from({ length: 6 }).map((_, i) => (
                  <div
                    key={i}
                    className="h-14 animate-pulse rounded-xl bg-[#F4F2EC]"
                  />
                ))}
              </div>
            ) : (
              data.concept_breakdown.map((c) => {
                const rawPct = Math.round(c.raw_mastery * 100);
                const effPct = Math.round(c.effective_mastery * 100);
                const focusQuery = c.dominant_error_tag
                  ? `&focus_error=${encodeURIComponent(c.dominant_error_tag)}`
                  : "";
                return (
                  <div
                    key={c.slug}
                    className="grid grid-cols-1 items-center gap-4 py-4 md:grid-cols-12"
                  >
                    <div className="md:col-span-4">
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-[#F1EFEA] px-1.5 py-0.5 font-mono text-[10px] font-bold text-[#52555E]">
                          T{c.tier}
                        </span>
                        <span className="text-sm font-bold text-[#141518]">
                          {c.title}
                        </span>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-[11px] text-[#52555E]">
                        <span>{c.passes_count} passes</span>
                        <span>·</span>
                        <span>{c.transfer_passes_count} transfer</span>
                        <span>·</span>
                        <span>
                          Arena:{" "}
                          {c.arena_win_rate !== null
                            ? pct(c.arena_win_rate)
                            : "—"}
                        </span>
                      </div>
                    </div>

                    {/* Comparative Horizontal Bar */}
                    <div className="md:col-span-4">
                      <div className="flex items-center justify-between font-mono text-[11px] tabular-nums">
                        <span className="font-bold text-[#141518]">
                          {effPct}% effective
                        </span>
                        <span className="text-[#5F626B]">{rawPct}% raw</span>
                      </div>
                      <div className="relative mt-1.5 h-3 w-full overflow-hidden rounded-full bg-[#ECEAE3]">
                        <div
                          className="absolute inset-y-0 left-0 rounded-full bg-[#1D4ED8]/25"
                          style={{ width: `${rawPct}%` }}
                        />
                        <div
                          className={`absolute inset-y-0 left-0 rounded-full ${
                            c.needs_calibration
                              ? "bg-[#E04F33]"
                              : effPct >= 80
                                ? "bg-[#15803D]"
                                : "bg-[#1D4ED8]"
                          }`}
                          style={{ width: `${effPct}%` }}
                        />
                      </div>
                    </div>

                    {/* Dominant Error Pill & Direct Practice CTA */}
                    <div className="flex flex-wrap items-center justify-between gap-2 md:col-span-4 md:justify-end">
                      {c.dominant_error_tag ? (
                        <span className="rounded-full border border-[#FECDD3] bg-[#FFF1F2] px-2.5 py-0.5 font-mono text-[10px] font-bold text-[#BE123C]">
                          {c.dominant_error_tag}
                        </span>
                      ) : (
                        <span className="rounded-full border border-[#BBF7D0] bg-[#F0FDF4] px-2.5 py-0.5 font-mono text-[10px] font-bold text-[#15803D]">
                          clean
                        </span>
                      )}

                      <Link
                        href={`/workspace/${c.slug}?stage=practice${focusQuery}`}
                        className={`inline-flex items-center gap-1 rounded-xl px-3 py-1.5 text-xs font-bold transition-colors ${
                          c.needs_calibration
                            ? "bg-[#E04F33] text-white hover:bg-[#C94126]"
                            : "border border-[#E2DFD7] bg-[#F8F7F4] text-[#141518] hover:bg-[#ECEAE3]"
                        }`}
                      >
                        {c.needs_calibration ? "Recalibrate" : "Practice"}
                        <ArrowRight className="h-3.5 w-3.5" />
                      </Link>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </section>
        </>
        )}
      </main>
    </div>
  );
}
