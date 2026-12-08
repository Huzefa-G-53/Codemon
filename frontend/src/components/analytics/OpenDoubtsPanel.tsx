"use client";

import { useState } from "react";
import { Check, GitBranch, MessageSquareText } from "lucide-react";
import {
  resolveLearnerDoubt,
  type LearningStyleArm,
  type ProfileOpenDoubtItem,
} from "@/lib/api";

const STRATEGY_LABELS: Record<string, string> = {
  analogy_first: "Analogy First",
  step_by_step_trace: "Step-by-Step Trace",
  minimal_code_example: "Minimal Code",
  socratic_guided: "Socratic Guided",
};

interface OpenDoubtsPanelProps {
  doubts: ProfileOpenDoubtItem[];
  learningStyleProfile: LearningStyleArm[];
  onDismissed: (doubtId: string) => void;
}

export function OpenDoubtsPanel({
  doubts,
  learningStyleProfile,
  onDismissed,
}: OpenDoubtsPanelProps) {
  const [dismissingId, setDismissingId] = useState<string | null>(null);
  const totalPulls = learningStyleProfile.reduce(
    (sum, arm) => sum + arm.total_pulls,
    0,
  );

  const handleDismiss = async (doubtId: string) => {
    setDismissingId(doubtId);
    onDismissed(doubtId);
    try {
      await resolveLearnerDoubt(doubtId);
    } catch {
      // Optimistic removal already applied; next refresh reconciles
    } finally {
      setDismissingId(null);
    }
  };

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
      {/* Open Doubts & Prerequisite Gaps */}
      <section className="rounded-3xl border border-[#E2DFD7] border-b-[3px] border-b-[#D4CFC4] bg-white p-5 sm:p-6">
        <div className="flex items-center gap-2">
          <MessageSquareText className="h-4 w-4 text-[#E04F33]" />
          <h3 className="text-base font-extrabold text-[#141518]">
            Open Doubts &amp; Prerequisite Gaps ({doubts.length})
          </h3>
        </div>
        <p className="mt-0.5 text-xs text-[#52555E]">
          Doubts stay open until proven on a matching skill or dismissed by you.
        </p>

        {doubts.length === 0 ? (
          <p className="mt-4 text-xs text-[#52555E]">
            No unresolved conceptual doubts right now.
          </p>
        ) : (
          <ul className="mt-4 space-y-2.5">
            {doubts.map((doubt) => (
              <li
                key={doubt.doubt_id}
                className="flex items-start justify-between gap-3 rounded-2xl border border-[#E2DFD7] bg-[#F8F7F4] p-3.5"
              >
                <div className="min-w-0 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-md border border-[#E2DFD7] bg-white px-2 py-0.5 font-mono text-[10px] font-bold text-[#141518]">
                      {doubt.concept_slug}
                    </span>
                    {doubt.is_prerequisite_inherited && (
                      <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 font-mono text-[10px] font-bold text-amber-800">
                        <GitBranch className="h-2.5 w-2.5" />
                        Prerequisite Gap
                      </span>
                    )}
                    {doubt.skill_tags.map((tag) => (
                      <span
                        key={tag}
                        className="rounded border border-[#E2DFD7] bg-white px-1.5 py-0.5 font-mono text-[10px] text-[#52555E]"
                      >
                        {tag}
                      </span>
                    ))}
                  </div>
                  <p className="text-xs leading-relaxed text-[#141518]">
                    {doubt.summary}
                  </p>
                </div>

                <button
                  type="button"
                  disabled={dismissingId === doubt.doubt_id}
                  onClick={() => void handleDismiss(doubt.doubt_id)}
                  className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1.5 text-[11px] font-bold text-emerald-800 hover:bg-emerald-100 disabled:opacity-50"
                >
                  <Check className="h-3 w-3" />
                  Got It
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* How You Learn Best (Bandit Style Profile) */}
      <section className="rounded-3xl border border-[#E2DFD7] border-b-[3px] border-b-[#D4CFC4] bg-white p-5 sm:p-6">
        <h3 className="text-base font-extrabold text-[#141518]">
          How You Learn Best
        </h3>
        <p className="mt-0.5 text-xs text-[#52555E]">
          Contextual Thompson Sampling posterior effectiveness across teaching
          modalities.
        </p>

        {totalPulls < 2 ? (
          <div className="mt-5 rounded-2xl border border-[#E2DFD7] bg-[#F8F7F4] p-4 text-xs text-[#52555E]">
            Learning your style... Complete a couple of Mentor Teach or Coach
            turns to calibrate your personalized modality weights.
          </div>
        ) : (
          <div className="mt-4 space-y-3">
            {learningStyleProfile.map((arm) => {
              const effPct = Math.round(
                Math.max(0, Math.min(1, arm.posterior_mean)) * 100,
              );
              return (
                <div key={arm.strategy} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-bold text-[#141518]">
                      {STRATEGY_LABELS[arm.strategy] ?? arm.strategy}
                    </span>
                    <span className="font-mono text-[11px] text-[#5F626B]">
                      <strong className="text-[#141518]">{effPct}%</strong> ·{" "}
                      {arm.total_pulls} pulls
                    </span>
                  </div>
                  <div className="h-2 overflow-hidden rounded-full bg-[#EFECE5]">
                    <div
                      className="h-full rounded-full bg-[#15803D] transition-all"
                      style={{ width: `${effPct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
