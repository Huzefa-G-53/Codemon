"use client";

import { useState } from "react";
import { Check, GitBranch, MessageSquareText } from "lucide-react";
import {
  resolveLearnerDoubt,
  type LearningStyleArm,
  type ProfileOpenDoubtItem,
} from "@/lib/api";
import { Chip } from "@/components/ui/ds";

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
      // Optimistic removal
    } finally {
      setDismissingId(null);
    }
  };

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
      <section className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-6">
        <div className="flex items-center gap-2 text-xs font-medium text-[var(--fg-secondary)]">
          <MessageSquareText className="h-3.5 w-3.5 text-[var(--accent)]" />
          Unresolved Conceptual Doubts ({doubts.length})
        </div>
        <p className="mt-1 text-sm text-[var(--fg-secondary)]">
          Active until proven on a matching skill or dismissed.
        </p>

        {doubts.length === 0 ? (
          <p className="mt-5 text-sm text-[var(--fg-secondary)]">
            Zero unresolved conceptual doubts queued.
          </p>
        ) : (
          <ul className="mt-4 divide-y divide-[var(--border)] border border-[var(--border)]">
            {doubts.map((doubt) => (
              <li
                key={doubt.doubt_id}
                className="flex items-start justify-between gap-3 bg-[var(--bg-canvas)] p-3.5"
              >
                <div className="min-w-0 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Chip tone="neutral" mono>
                      {doubt.concept_slug}
                    </Chip>
                    {doubt.is_prerequisite_inherited && (
                      <Chip tone="amber" mono>
                        <GitBranch className="h-2.5 w-2.5" />
                        Prerequisite Gap
                      </Chip>
                    )}
                  </div>
                  <p className="text-sm leading-relaxed text-[var(--text-primary)]">
                    {doubt.summary}
                  </p>
                </div>

                <button
                  type="button"
                  disabled={dismissingId === doubt.doubt_id}
                  onClick={() => void handleDismiss(doubt.doubt_id)}
                  className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--fg-primary)] hover:border-[var(--accent)] disabled:opacity-50"
                >
                  <Check className="h-3 w-3 text-[var(--accent)]" />
                  Got It
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-6">
        <div className="text-xs font-medium text-[var(--fg-secondary)]">
          Modality Calibration
        </div>
        <h3 className="mt-1 text-lg font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
          Thompson Sampling Posterior
        </h3>
        <p className="mt-0.5 text-sm text-[var(--fg-secondary)]">
          Measured teaching strategy effectiveness across mentor sessions.
        </p>

        {totalPulls < 2 ? (
          <div className="mt-5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] p-4 text-sm text-[var(--fg-secondary)]">
            Complete a couple of Mentor turns to calibrate your modality weights.
          </div>
        ) : (
          <div className="mt-5 space-y-3.5">
            {learningStyleProfile.map((arm) => {
              const effPct = Math.round(
                Math.max(0, Math.min(1, arm.posterior_mean)) * 100,
              );
              return (
                <div key={arm.strategy} className="space-y-1.5">
                  <div className="flex items-center justify-between text-sm">
                    <span className="font-medium text-[var(--fg-primary)]">
                      {STRATEGY_LABELS[arm.strategy] ?? arm.strategy}
                    </span>
                    <span className="text-xs tabular-nums text-[var(--fg-secondary)]">
                      <strong className="text-[var(--fg-primary)]">
                        {effPct}%
                      </strong>{" "}
                      · {arm.total_pulls} samples
                    </span>
                  </div>
                  <div className="h-[4px] overflow-hidden bg-[var(--bg-surface-2)]">
                    <div
                      className="h-full bg-[var(--accent)] transition-all duration-500"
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
