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
import { Chip, type SemanticTone } from "@/components/ui/ds";

type BucketFilter =
  | "all"
  | "strong_suits"
  | "weak_areas"
  | "pressure_fragile"
  | "fading_skills";

const CLASS_TONES: Record<
  SkillClassification,
  { label: string; tone: SemanticTone }
> = {
  strong_suit: { label: "Strong Suit", tone: "neutral" },
  proficient: { label: "Proficient", tone: "neutral" },
  developing: { label: "Developing", tone: "neutral" },
  weak_area: { label: "Weak Area", tone: "red" },
  pressure_fragile: { label: "Pressure-Fragile", tone: "accent" },
  unassessed: { label: "Unassessed", tone: "neutral" },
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
  return `${Math.floor(hrs / 24)}d ago`;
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
    color: string;
  }> = [
    {
      id: "strong_suits",
      label: "Strong Suits",
      count: overview.summary_buckets.strong_suits.count,
      color: "text-[var(--fg-primary)]",
    },
    {
      id: "weak_areas",
      label: "Weak Areas",
      count: overview.summary_buckets.weak_areas.count,
      color: "text-[var(--danger)]",
    },
    {
      id: "pressure_fragile",
      label: "Pressure-Fragile",
      count: overview.summary_buckets.pressure_fragile.count,
      color: "text-[var(--accent)]",
    },
    {
      id: "fading_skills",
      label: "Fading (R < 82%)",
      count: overview.summary_buckets.fading_skills.count,
      color: "text-[var(--accent)]",
    },
  ];

  return (
    <section className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {buckets.map((b) => {
          const isActive = bucket === b.id;
          return (
            <button
              key={b.id}
              type="button"
              onClick={() => setBucket(isActive ? "all" : b.id)}
              className={`cursor-pointer rounded-[2px] border p-4 text-left transition-colors ${
                isActive
                  ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                  : "border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)]"
              }`}
            >
              <div className="text-xs font-medium text-[var(--fg-secondary)]">
                {b.label}
              </div>
              <div
                className={`mt-2 text-3xl font-medium tabular-nums ${b.color}`}
              >
                {b.count}
              </div>
            </button>
          );
        })}
      </div>

      <div className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="text-xs font-medium text-[var(--fg-secondary)]">
              Open Learner Model
            </div>
            <h2 className="mt-1 text-lg font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
              Micro-Skill Evidence Inspector
            </h2>
            <p className="text-xs text-[var(--fg-secondary)]">
              Inspect telemetry proof or dispute any classification.
            </p>
          </div>
          {bucket !== "all" && (
            <button
              type="button"
              onClick={() => setBucket("all")}
              className="cursor-pointer rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-3 py-1 text-xs font-medium text-[var(--fg-primary)] hover:border-[var(--accent)]"
            >
              All ({overview.skills.length})
            </button>
          )}
        </div>

        {filteredSkills.length === 0 ? (
          <p className="mt-5 text-xs text-[var(--fg-secondary)]">
            No skills match this filter yet.
          </p>
        ) : (
          <div className="mt-4 divide-y divide-[var(--border)]">
            {filteredSkills.map((skill) => {
              const badge =
                CLASS_TONES[skill.classification] ?? CLASS_TONES.unassessed;
              const eloPct = Math.round(
                Math.max(0, Math.min(100, ((skill.theta + 4) / 8) * 100)),
              );
              const retPct = Math.round(
                Math.max(0, Math.min(1, skill.retrievability)) * 100,
              );
              const retBarColor =
                retPct >= 82
                  ? "bg-[var(--fg-primary)]"
                  : retPct >= 60
                    ? "bg-[var(--accent)]"
                    : "bg-[var(--danger)]";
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
                      <span className="mt-0.5 text-[var(--fg-secondary)]">
                        {isExpanded ? (
                          <ChevronUp className="h-4 w-4" />
                        ) : (
                          <ChevronDown className="h-4 w-4" />
                        )}
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-medium text-[var(--fg-primary)]">
                            {formatSkillTag(skill.skill_tag)}
                          </span>
                          <Chip tone={badge.tone}>
                            {badge.label}
                          </Chip>
                          <Chip tone="neutral">
                            <TrendingUp className="h-3 w-3" />
                            {skill.learning_velocity > 0.12
                              ? "Fast"
                              : skill.learning_velocity >= 0
                                ? "Steady"
                                : "Slow"}
                          </Chip>
                          {skill.user_override_status ===
                            "marked_understood" && (
                            <Chip tone="accent">
                              <Sparkles className="h-3 w-3" />
                              Student-marked
                            </Chip>
                          )}
                        </div>
                      </div>
                    </button>

                    <div className="flex flex-wrap items-center gap-4 pl-6 lg:pl-0">
                      <div className="w-28">
                        <div className="flex items-center justify-between text-xs text-[var(--fg-secondary)]">
                          <span>M-Elo</span>
                          <span className="font-medium tabular-nums text-[var(--fg-primary)]">
                            {skill.theta >= 0
                              ? `+${skill.theta.toFixed(2)}`
                              : skill.theta.toFixed(2)}
                          </span>
                        </div>
                        <div className="mt-1 h-[3px] w-full overflow-hidden bg-[var(--bg-surface-2)]">
                          <div
                            className="h-full bg-[var(--accent)]"
                            style={{ width: `${eloPct}%` }}
                          />
                        </div>
                      </div>

                      <div className="w-32">
                        <div className="flex items-center justify-between text-xs text-[var(--fg-secondary)]">
                          <span>Retention</span>
                          <span className="font-medium tabular-nums text-[var(--fg-primary)]">
                            {retPct}%
                          </span>
                        </div>
                        <div className="mt-1 h-[3px] w-full overflow-hidden bg-[var(--bg-surface-2)]">
                          <div
                            className={`h-full ${retBarColor}`}
                            style={{ width: `${retPct}%` }}
                          />
                        </div>
                      </div>
                    </div>
                  </div>

                  {isExpanded && (
                    <div className="mt-3 ml-6 space-y-3 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] p-3.5">
                      <div className="text-xs font-medium text-[var(--fg-secondary)]">
                        {skill.attempts} attempts · {skill.clean_passes} clean ·{" "}
                        {skill.arena_passes}W/{skill.arena_failures}L Arena
                      </div>

                      {skill.recent_evidence.length === 0 ? (
                        <p className="text-sm text-[var(--fg-secondary)]">
                          No diagnostic events logged yet.
                        </p>
                      ) : (
                        <ul className="space-y-1.5">
                          {skill.recent_evidence.map((ev, idx) => (
                            <li
                              key={`${skill.skill_tag}-ev-${idx}`}
                              className="flex flex-wrap items-center justify-between gap-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-3 py-2 text-[13px]"
                            >
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-1.5 py-0.5 text-xs font-medium text-[var(--fg-primary)]">
                                  {ev.source_mode.replace(/_/g, " ")}
                                </span>
                                <span
                                  className={`text-xs font-medium capitalize ${
                                    ev.outcome === "pass"
                                      ? "text-[var(--fg-primary)]"
                                      : ev.outcome === "hint_assisted_pass"
                                        ? "text-[var(--accent)]"
                                        : "text-[var(--danger)]"
                                  }`}
                                >
                                  {ev.outcome.replace(/_/g, " ")}
                                </span>
                                {ev.misconception_evidence && (
                                  <span className="text-[var(--fg-secondary)]">
                                    {ev.misconception_evidence}
                                  </span>
                                )}
                              </div>
                              <span className="text-xs text-[var(--fg-secondary)]">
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
                            className="inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--fg-primary)] hover:border-[var(--accent)] disabled:opacity-50"
                          >
                            {isBusy ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <CheckCircle2 className="h-3.5 w-3.5 text-[var(--accent)]" />
                            )}
                            Mark Understood
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleRecheck(skill)}
                            className="inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--fg-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--fg-primary)] disabled:opacity-50"
                          >
                            {isBusy ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <HelpCircle className="h-3.5 w-3.5" />
                            )}
                            Recheck Me
                          </button>
                          <span className="inline-flex items-center gap-1 text-xs text-[var(--fg-secondary)]">
                            <ShieldAlert className="h-3 w-3" />
                            Raw history preserved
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
