"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  CheckCircle2,
  Loader2,
  XCircle,
} from "lucide-react";
import { NumberTicker } from "@/components/ui/AnimatedNumber";
import {
  BUG_CLASS_OPTIONS,
  type BugClass,
  type BugHuntAbandonResponse,
  type BugHuntAccuseResponse,
} from "@/types/bugHunt";

interface AccusePanelProps {
  canAccuse: boolean;
  selectedLine: number | null;
  totalLines: number;
  onSelectLine: (line: number) => void;
  onSubmitAccuse: (line: number, bugClass: BugClass) => void;
  busy: boolean;
  accuseResult: BugHuntAccuseResponse | null;
  abandonResult: BugHuntAbandonResponse | null;
  onBackToCatalog: () => void;
}

export function AccusePanel({
  canAccuse,
  selectedLine,
  totalLines,
  onSelectLine,
  onSubmitAccuse,
  busy,
  accuseResult,
  abandonResult,
  onBackToCatalog,
}: AccusePanelProps) {
  const [selectedBugClass, setSelectedBugClass] = useState<BugClass | null>(
    null,
  );

  if (accuseResult) {
    const sb = accuseResult.score_breakdown;
    const labelFor = (bc: BugClass) =>
      BUG_CLASS_OPTIONS.find((o) => o.value === bc)?.label ?? bc;

    return (
      <div className="space-y-4 rounded-lg border border-[var(--border)] bg-[var(--bg-surface)] p-5 text-[var(--fg-primary)]">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] pb-4">
          <div>
            <div className="text-xs font-medium text-[var(--fg-secondary)]">
              Verdict Recorded
            </div>
            <h3 className="mt-0.5 text-lg font-medium text-[var(--fg-primary)]">
              Score
            </h3>
          </div>
          <div className="text-right">
            <div className="text-3xl font-medium tabular-nums text-[var(--accent)]">
              <NumberTicker value={sb.final_score} triggerOnView={false} />
              <span className="ml-1 text-sm font-normal text-[var(--fg-secondary)]">pts</span>
            </div>
            {sb.hint_multiplier < 1 && (
              <div className="font-mono text-[11px] text-[var(--fg-secondary)]">
                ×{sb.hint_multiplier} hint multiplier
              </div>
            )}
          </div>
        </div>

        {/* Score Breakdown Grid */}
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          <div className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] p-2.5">
            <div className="text-[11px] text-[var(--fg-secondary)]">
              Break
            </div>
            <div className="mt-1 text-base font-medium tabular-nums text-[var(--fg-primary)]">
              +<NumberTicker value={sb.break_points} triggerOnView={false} />
            </div>
          </div>
          <div className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] p-2.5">
            <div className="flex items-center justify-between text-[11px] text-[var(--fg-secondary)]">
              <span>Line</span>
              {sb.located_correct ? (
                <CheckCircle2 className="h-3 w-3 text-[var(--success)]" />
              ) : (
                <XCircle className="h-3 w-3 text-[var(--danger)]" />
              )}
            </div>
            <div className="mt-1 text-base font-medium tabular-nums text-[var(--fg-primary)]">
              +<NumberTicker value={sb.locate_points} triggerOnView={false} />
            </div>
          </div>
          <div className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] p-2.5">
            <div className="flex items-center justify-between text-[11px] text-[var(--fg-secondary)]">
              <span>Class</span>
              {sb.class_correct ? (
                <CheckCircle2 className="h-3 w-3 text-[var(--success)]" />
              ) : (
                <XCircle className="h-3 w-3 text-[var(--danger)]" />
              )}
            </div>
            <div className="mt-1 text-base font-medium tabular-nums text-[var(--fg-primary)]">
              +<NumberTicker value={sb.class_points} triggerOnView={false} />
            </div>
          </div>
          <div className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] p-2.5">
            <div className="text-[11px] text-[var(--fg-secondary)]">
              Efficiency
            </div>
            <div className="mt-1 text-base font-medium tabular-nums text-[var(--fg-primary)]">
              +<NumberTicker value={sb.minimal_bonus} triggerOnView={false} />
            </div>
          </div>
        </div>

        {/* Ground Truth */}
        <div className="flex flex-wrap items-center gap-2 font-mono text-xs text-[var(--fg-primary)]">
          <span className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] px-2.5 py-1">
            Line: {accuseResult.bug_lines.join(", ")}
          </span>
          <span className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] px-2.5 py-1">
            {labelFor(accuseResult.bug_class)}
          </span>
          {accuseResult.bkt_mastery_after !== null && (
            <span className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] px-2.5 py-1 text-[var(--accent)]">
              Mastery {Math.round(accuseResult.bkt_mastery_after * 100)}%
            </span>
          )}
        </div>

        {/* Post-solve Explanation */}
        <div className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] p-4 text-sm leading-relaxed text-[var(--fg-secondary)]">
          <div className="mb-2 text-xs font-medium text-[var(--fg-primary)]">
            Explanation
          </div>
          <ReactMarkdown remarkPlugins={[remarkGfm]}>
            {accuseResult.explanation_markdown}
          </ReactMarkdown>
        </div>

        {accuseResult.code_diff && (
          <div className="space-y-2 rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] p-4">
            <div className="text-xs font-medium text-[var(--fg-secondary)]">
              Diff
            </div>
            <pre className="overflow-x-auto font-mono text-[11px] leading-relaxed">
              {accuseResult.code_diff.split("\n").map((line, idx) => {
                const cls = line.startsWith("+") && !line.startsWith("+++")
                  ? "text-[var(--danger)] block px-1"
                  : line.startsWith("-") && !line.startsWith("---")
                    ? "text-[var(--success)] block px-1"
                    : "text-[var(--fg-secondary)] block px-1";
                return (
                  <span key={idx} className={cls}>
                    {line}
                  </span>
                );
              })}
            </pre>
          </div>
        )}

        <button
          type="button"
          onClick={onBackToCatalog}
          className="h-9 w-full cursor-pointer rounded-md bg-[var(--fg-primary)] px-4 text-xs font-medium text-[var(--bg-canvas)] transition-colors hover:bg-[var(--accent)] hover:text-[var(--accent-fg)]"
        >
          Back to Challenges
        </button>
      </div>
    );
  }

  if (abandonResult) {
    const labelFor = (bc: BugClass) =>
      BUG_CLASS_OPTIONS.find((o) => o.value === bc)?.label ?? bc;
    return (
      <div className="space-y-4 rounded-lg border border-[var(--border)] bg-[var(--bg-surface)] p-5 text-[var(--fg-primary)]">
        <div className="border-b border-[var(--border)] pb-3">
          <div className="text-xs font-medium text-[var(--fg-secondary)]">
            Abandoned
          </div>
          <h3 className="mt-0.5 text-lg font-medium text-[var(--fg-primary)]">
            Counterexample &amp; Solution
          </h3>
        </div>

        <div className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] p-3">
          <div className="text-xs font-medium text-[var(--fg-secondary)]">
            Breaking Stdin
          </div>
          <pre className="mt-1.5 overflow-x-auto whitespace-pre-wrap font-mono text-xs text-[var(--fg-primary)]">
            {abandonResult.revealed_breaking_input.trim()}
          </pre>
        </div>

        <div className="flex flex-wrap items-center gap-2 font-mono text-xs text-[var(--fg-primary)]">
          <span className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] px-2.5 py-1">
            Line: {abandonResult.bug_lines.join(", ")}
          </span>
          <span className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] px-2.5 py-1">
            {labelFor(abandonResult.bug_class)}
          </span>
        </div>

        <div className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] p-4 text-sm leading-relaxed text-[var(--fg-secondary)]">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>
            {abandonResult.explanation_markdown}
          </ReactMarkdown>
        </div>

        <button
          type="button"
          onClick={onBackToCatalog}
          className="h-9 w-full cursor-pointer rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-4 text-xs font-medium text-[var(--fg-primary)] transition-colors hover:border-[var(--fg-primary)]"
        >
          Back to Challenges
        </button>
      </div>
    );
  }

  if (!canAccuse) {
    return null;
  }

  return (
    <div className="space-y-4 rounded-lg border border-[var(--border)] bg-[var(--bg-surface)] p-4 text-[var(--fg-primary)]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-3">
        <span className="text-xs font-medium text-[var(--fg-primary)]">
          Accuse Bug
        </span>
        <span className="text-xs text-[var(--fg-muted)]">
          Line + class
        </span>
      </div>

      {/* Suspect Line */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] px-3 py-2.5">
        <div className="flex items-center gap-2 text-xs">
          <span className="text-[var(--fg-secondary)]">Line:</span>
          {selectedLine ? (
            <span className="font-mono font-medium text-[var(--accent)]">
              L{selectedLine}
            </span>
          ) : (
            <span className="text-[var(--fg-muted)]">Select in editor</span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          <label
            htmlFor="bughunt-line-input"
            className="text-xs text-[var(--fg-secondary)]"
          >
            #
          </label>
          <input
            id="bughunt-line-input"
            type="number"
            min={1}
            max={totalLines}
            value={selectedLine ?? ""}
            onChange={(e) => {
              const v = parseInt(e.target.value, 10);
              if (!Number.isNaN(v) && v >= 1 && v <= totalLines) {
                onSelectLine(v);
              }
            }}
            placeholder="1"
            className="w-16 rounded-md border border-[var(--border)] bg-[var(--bg-surface)] px-2 py-1 font-mono text-xs text-[var(--fg-primary)] focus:border-[var(--accent)] focus:outline-none"
          />
        </div>
      </div>

      {/* Bug Class Chips */}
      <div>
        <div className="mb-2 text-xs font-medium text-[var(--fg-secondary)]">
          Defect Class
        </div>
        <div className="flex flex-wrap gap-1.5">
          {BUG_CLASS_OPTIONS.map((opt) => {
            const active = selectedBugClass === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                title={opt.hint}
                onClick={() => setSelectedBugClass(opt.value)}
                className={`cursor-pointer rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                  active
                    ? "border-[var(--fg-primary)] bg-[var(--fg-primary)] text-[var(--bg-canvas)]"
                    : "border-[var(--border)] bg-[var(--bg-canvas)] text-[var(--fg-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--fg-primary)]"
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>
      </div>

      <button
        type="button"
        disabled={busy || !selectedLine || !selectedBugClass}
        onClick={() => {
          if (selectedLine && selectedBugClass) {
            onSubmitAccuse(selectedLine, selectedBugClass);
          }
        }}
        className="inline-flex h-9 w-full cursor-pointer items-center justify-center gap-2 rounded-md bg-[var(--fg-primary)] px-4 text-xs font-medium text-[var(--bg-canvas)] transition-colors hover:bg-[var(--accent)] hover:text-[var(--accent-fg)] disabled:cursor-not-allowed disabled:opacity-40"
      >
        {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
        Submit Accusation
      </button>
    </div>
  );
}
