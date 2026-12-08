"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  HelpCircle,
  Loader2,
  ShieldAlert,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import {
  overrideSkillState,
  type CognitiveOverview,
  type SkillClassification,
  type UserSkillEvidenceItem,
} from "@/lib/api";

type BucketFilter =
  | "all"
  | "strong_suits"
  | "weak_areas"
  | "pressure_fragile"
  | "fading_skills";

const CLASS_BADGES: Record<
  SkillClassification,
  { label: string; className: string }
> = {
  strong_suit: {
    label: "Strong Suit",
    className: "border-emerald-200 bg-emerald-50 text-emerald-700",
  },
  proficient: {
    label: "Proficient",
    className: "border-sky-200 bg-sky-50 text-sky-700",
  },
  developing: {
    label: "Developing",
    className: "border-slate-200 bg-slate-100 text-slate-700",
  },
  weak_area: {
    label: "Weak Area",
    className: "border-rose-200 bg-rose-50 text-rose-700",
  },
  pressure_fragile: {
    label: "Pressure-Fragile",
    className: "border-amber-200 bg-amber-50 text-amber-800",
  },
  unassessed: {
    label: "Unassessed",
    className: "border-[#E2DFD7] bg-[#F7F6F2] text-[#5F626B]",
  },
};

function formatSkillTag(tag: string): string {
  return tag
    .replace(/:/g, " · ")
    .replace(/-/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function relativeTimeLabel(iso: string | null): string {
  if (!iso) return "";
  const ms = Date.now() - Date.parse(iso);
  if (Number.isNaN(ms) || ms < 0) return "just now";
  const mins = Math.floor(ms / 60000);
  if (mins < 60) return `${Math.max(1, mins)}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

function velocityCue(velocity: number): { label: string; className: string } {
  if (velocity > 0.12) {
    return {
      label: "Fast Grasp",
      className: "text-emerald-700 bg-emerald-50 border-emerald-200",
    };
  }
  if (velocity >= 0) {
    return {
      label: "Steady",
      className: "text-slate-700 bg-slate-50 border-slate-200",
    };
  }
  return {
    label: "Slow Climb",
    className: "text-amber-800 bg-amber-50 border-amber-200",
  };
}

interface SkillEvidenceInspectorProps {
  overview: CognitiveOverview;
  onSkillUpdated: (updated: UserSkillEvidenceItem) => void;
}

export function SkillEvidenceInspector({
  overview,
  onSkillUpdated,
}: SkillEvidenceInspectorProps) {
  const router = useRouter();
  const [bucket, setBucket] = useState<BucketFilter>("all");
  const [expandedTag, setExpandedTag] = useState<string | null>(null);
  const [busyTag, setBusyTag] = useState<string | null>(null);

  const fadingSet = useMemo(
    () => new Set(overview.summary_buckets.fading_skills.skills),
    [overview.summary_buckets.fading_skills.skills],
  );

  const filteredSkills = useMemo(() => {
    if (bucket === "all") return overview.skills;
    if (bucket === "strong_suits") {
      return overview.skills.filter((s) => s.classification === "strong_suit");
    }
    if (bucket === "weak_areas") {
      return overview.skills.filter((s) => s.classification === "weak_area");
    }
    if (bucket === "pressure_fragile") {
      return overview.skills.filter(
        (s) => s.classification === "pressure_fragile",
      );
    }
    return overview.skills.filter((s) => fadingSet.has(s.skill_tag));
  }, [overview.skills, bucket, fadingSet]);

  const handleMarkUnderstood = async (skill: UserSkillEvidenceItem) => {
    setBusyTag(skill.skill_tag);
    try {
      const res = await overrideSkillState(skill.skill_tag, {
        action: "mark_understood",
      });
      onSkillUpdated({
        ...skill,
        classification: res.classification,
        user_override_status: "marked_understood",
      });
    } finally {
      setBusyTag(null);
    }
  };

  const handleRecheck = async (skill: UserSkillEvidenceItem) => {
    setBusyTag(skill.skill_tag);
    try {
      const res = await overrideSkillState(skill.skill_tag, {
        action: "request_recheck",
      });
      onSkillUpdated({
        ...skill,
        user_override_status: "disputed",
      });
      if (res.verification_target?.target_route) {
        router.push(res.verification_target.target_route);
      }
    } finally {
      setBusyTag(null);
    }
  };

  const buckets: Array<{
    id: Exclude<BucketFilter, "all">;
    label: string;
    count: number;
    activeClass: string;
    valueClass: string;
  }> = [
    {
      id: "strong_suits",
      label: "Strong Suits",
      count: overview.summary_buckets.strong_suits.count,
      activeClass: "border-emerald-500 ring-2 ring-emerald-500/20",
      valueClass: "text-emerald-700",
    },
    {
      id: "weak_areas",
      label: "Weak Areas",
      count: overview.summary_buckets.weak_areas.count,
      activeClass: "border-rose-500 ring-2 ring-rose-500/20",
      valueClass: "text-rose-700",
    },
    {
      id: "pressure_fragile",
      label: "Pressure-Fragile",
      count: overview.summary_buckets.pressure_fragile.count,
      activeClass: "border-amber-500 ring-2 ring-amber-500/20",
      valueClass: "text-amber-700",
    },
    {
      id: "fading_skills",
      label: "Fading Memory (R < 82%)",
      count: overview.summary_buckets.fading_skills.count,
      activeClass: "border-cyan-500 ring-2 ring-cyan-500/20",
      valueClass: "text-cyan-700",
    },
  ];

  return (
    <section className="space-y-4">
      {/* 4-Bucket Cognitive Summary Strip */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {buckets.map((b) => {
          const isActive = bucket === b.id;
          return (
            <button
              key={b.id}
              type="button"
              onClick={() => setBucket(isActive ? "all" : b.id)}
              className={`cursor-pointer rounded-2xl border bg-white p-4 text-left transition-all hover:bg-[#FAF9F6] ${
                isActive ? b.activeClass : "border-[#E2DFD7]"
              }`}
            >
              <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F626B]">
                {b.label}
              </div>
              <div
                className={`mt-2 font-mono text-2xl font-black tabular-nums ${b.valueClass}`}
              >
                {b.count}
              </div>
            </button>
          );
        })}
      </div>

      {/* Inspectable Skill Matrix */}
      <div className="rounded-3xl border border-[#E2DFD7] border-b-[3px] border-b-[#D4CFC4] bg-white p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-lg font-extrabold tracking-tight text-[#141518]">
              Open Learner Model — Micro-Skill Evidence
            </h2>
            <p className="text-xs text-[#52555E]">
              Click any skill to inspect its live telemetry proof or dispute the
              system&apos;s classification.
            </p>
          </div>
          {bucket !== "all" && (
            <button
              type="button"
              onClick={() => setBucket("all")}
              className="cursor-pointer rounded-full border border-[#E2DFD7] bg-[#F7F6F2] px-3 py-1 text-xs font-bold text-[#141518] hover:bg-[#EFECE5]"
            >
              All Skills ({overview.skills.length})
            </button>
          )}
        </div>

        {filteredSkills.length === 0 ? (
          <p className="mt-5 text-sm text-[#52555E]">
            No skills match this filter yet. Complete practice problems or Arena
            drills to populate granular skill evidence.
          </p>
        ) : (
          <div className="mt-4 divide-y divide-[#EFECE5]">
            {filteredSkills.map((skill) => {
              const badge =
                CLASS_BADGES[skill.classification] ?? CLASS_BADGES.unassessed;
              const vel = velocityCue(skill.learning_velocity);
              const eloPct = Math.round(
                Math.max(0, Math.min(100, ((skill.theta + 4) / 8) * 100)),
              );
              const retPct = Math.round(
                Math.max(0, Math.min(1, skill.retrievability)) * 100,
              );
              const retBarColor =
                retPct >= 82
                  ? "bg-emerald-500"
                  : retPct >= 60
                    ? "bg-amber-500"
                    : "bg-rose-500";
              const isExpanded = expandedTag === skill.skill_tag;
              const canOverride =
                skill.classification === "weak_area" ||
                skill.classification === "pressure_fragile" ||
                skill.classification === "developing";
              const isBusy = busyTag === skill.skill_tag;

              return (
                <div key={skill.skill_tag} className="py-3.5 first:pt-1 last:pb-0">
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedTag(isExpanded ? null : skill.skill_tag)
                      }
                      className="flex min-w-0 flex-1 cursor-pointer items-start gap-2.5 text-left"
                    >
                      <span className="mt-0.5 text-[#5F626B]">
                        {isExpanded ? (
                          <ChevronUp className="h-4 w-4" />
                        ) : (
                          <ChevronDown className="h-4 w-4" />
                        )}
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-extrabold text-[#141518]">
                            {formatSkillTag(skill.skill_tag)}
                          </span>
                          <span className="rounded-md border border-[#E2DFD7] bg-[#F7F6F2] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#52555E]">
                            {skill.concept_slug}
                          </span>
                          <span
                            className={`inline-flex items-center rounded-full border px-2 py-0.5 font-mono text-[10px] font-bold ${badge.className}`}
                          >
                            {badge.label}
                          </span>
                          <span
                            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold ${vel.className}`}
                          >
                            <TrendingUp className="h-2.5 w-2.5" />
                            {vel.label}
                          </span>
                          {skill.user_override_status === "marked_understood" && (
                            <span className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 font-mono text-[10px] font-bold text-indigo-700">
                              <Sparkles className="h-2.5 w-2.5" />
                              Student-marked — verify anytime
                            </span>
                          )}
                        </div>
                      </div>
                    </button>

                    {/* Meters: M-Elo Strength & FSRS-6 Retention */}
                    <div className="flex flex-wrap items-center gap-4 pl-6 lg:pl-0">
                      <div className="w-28">
                        <div className="flex items-center justify-between font-mono text-[10px] text-[#5F626B]">
                          <span>M-Elo</span>
                          <span className="font-bold text-[#141518]">
                            {skill.theta >= 0 ? `+${skill.theta.toFixed(2)}` : skill.theta.toFixed(2)}
                          </span>
                        </div>
                        <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-[#EFECE5]">
                          <div
                            className="h-full rounded-full bg-[#1D4ED8]"
                            style={{ width: `${eloPct}%` }}
                          />
                        </div>
                      </div>

                      <div className="w-32">
                        <div className="flex items-center justify-between font-mono text-[10px] text-[#5F626B]">
                          <span>Retention</span>
                          <span className="font-bold text-[#141518]">
                            {retPct}%{retPct < 60 && skill.attempts > 0 ? " · Review Due" : ""}
                          </span>
                        </div>
                        <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-[#EFECE5]">
                          <div
                            className={`h-full rounded-full ${retBarColor}`}
                            style={{ width: `${retPct}%` }}
                          />
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Expanded Telemetry Proof & Override Controls */}
                  {isExpanded && (
                    <div className="mt-3 ml-6 space-y-3 rounded-2xl border border-[#E2DFD7] bg-[#F8F7F4] p-3.5">
                      <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F626B]">
                        Recent Telemetry Proof ({skill.attempts} total attempts ·{" "}
                        {skill.clean_passes} clean · {skill.arena_passes}W/
                        {skill.arena_failures}L Arena)
                      </div>

                      {skill.recent_evidence.length === 0 ? (
                        <p className="text-xs text-[#52555E]">
                          No granular diagnostic events logged for this skill yet.
                        </p>
                      ) : (
                        <ul className="space-y-1.5">
                          {skill.recent_evidence.map((ev, idx) => (
                            <li
                              key={`${skill.skill_tag}-ev-${idx}`}
                              className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E2DFD7] bg-white px-3 py-2 text-xs"
                            >
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="rounded bg-[#14161B] px-1.5 py-0.5 font-mono text-[10px] font-bold uppercase text-white">
                                  {ev.source_mode.replace(/_/g, " ")}
                                </span>
                                <span
                                  className={`font-mono text-[11px] font-bold ${
                                    ev.outcome === "pass"
                                      ? "text-emerald-700"
                                      : ev.outcome === "hint_assisted_pass"
                                        ? "text-amber-700"
                                        : "text-rose-700"
                                  }`}
                                >
                                  {ev.outcome.replace(/_/g, " ")}
                                </span>
                                {ev.error_category && (
                                  <span className="font-mono text-[10px] text-[#52555E]">
                                    ({ev.error_category})
                                  </span>
                                )}
                                {ev.misconception_evidence && (
                                  <span className="text-[#141518]">
                                    {ev.misconception_evidence}
                                  </span>
                                )}
                              </div>
                              <span className="font-mono text-[10px] text-[#5F626B]">
                                {relativeTimeLabel(ev.created_at)}
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}

                      {canOverride && (
                        <div className="flex flex-wrap items-center gap-2 pt-1">
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleMarkUnderstood(skill)}
                            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-bold text-emerald-800 hover:bg-emerald-100 disabled:opacity-50"
                          >
                            {isBusy ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <CheckCircle2 className="h-3.5 w-3.5" />
                            )}
                            Mark Understood
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleRecheck(skill)}
                            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-bold text-amber-900 hover:bg-amber-100 disabled:opacity-50"
                          >
                            {isBusy ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <HelpCircle className="h-3.5 w-3.5" />
                            )}
                            This isn&apos;t right — Recheck Me
                          </button>
                          <span className="inline-flex items-center gap-1 text-[11px] text-[#5F626B]">
                            <ShieldAlert className="h-3 w-3" />
                            Overrides preserve raw history
                          </span>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
