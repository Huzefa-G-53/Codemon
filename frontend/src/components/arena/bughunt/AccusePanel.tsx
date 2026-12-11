"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  CheckCircle2,
  Crosshair,
  Gavel,
  Loader2,
  Sparkles,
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
      <div className="space-y-4 rounded-[4px] border border-[#272E42] bg-[#141822] p-5 text-[#F8FAFC]">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#272E42] pb-4">
          <div>
            <div className="font-mono text-[11px] uppercase tracking-wider text-[#F59E0B]">
              Case Closed · Verdict Recorded
            </div>
            <h3 className="mt-1 text-lg font-semibold text-[#F8FAFC]">
              Bug Hunt Score
            </h3>
          </div>
          <div className="text-right">
            <div className="text-3xl font-bold text-[#F59E0B]">
              <NumberTicker value={sb.final_score} triggerOnView={false} />
              <span className="ml-1 text-sm font-normal text-[#94A3B8]">pts</span>
            </div>
            {sb.hint_multiplier < 1 && (
              <div className="font-mono text-[11px] text-[#94A3B8]">
                ×{sb.hint_multiplier} hint multiplier
              </div>
            )}
          </div>
        </div>

        {/* Score Breakdown Grid */}
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          <div className="rounded-[3px] border border-[#272E42] bg-[#1B2130] p-2.5">
            <div className="font-mono text-[10px] uppercase tracking-wider text-[#94A3B8]">
              Break Found
            </div>
            <div className="mt-1 text-base font-semibold text-[#86EFAC]">
              +<NumberTicker value={sb.break_points} triggerOnView={false} />
            </div>
          </div>
          <div className="rounded-[3px] border border-[#272E42] bg-[#1B2130] p-2.5">
            <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-wider text-[#94A3B8]">
              <span>Line Locate</span>
              {sb.located_correct ? (
                <CheckCircle2 className="h-3 w-3 text-[#86EFAC]" />
              ) : (
                <XCircle className="h-3 w-3 text-[#FCA5A5]" />
              )}
            </div>
            <div className="mt-1 text-base font-semibold text-[#F8FAFC]">
              +<NumberTicker value={sb.locate_points} triggerOnView={false} />
            </div>
          </div>
          <div className="rounded-[3px] border border-[#272E42] bg-[#1B2130] p-2.5">
            <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-wider text-[#94A3B8]">
              <span>Bug Class</span>
              {sb.class_correct ? (
                <CheckCircle2 className="h-3 w-3 text-[#86EFAC]" />
              ) : (
                <XCircle className="h-3 w-3 text-[#FCA5A5]" />
              )}
            </div>
            <div className="mt-1 text-base font-semibold text-[#F8FAFC]">
              +<NumberTicker value={sb.class_points} triggerOnView={false} />
            </div>
          </div>
          <div className="rounded-[3px] border border-[#272E42] bg-[#1B2130] p-2.5">
            <div className="font-mono text-[10px] uppercase tracking-wider text-[#94A3B8]">
              Minimal Bonus
            </div>
            <div className="mt-1 text-base font-semibold text-[#F59E0B]">
              +<NumberTicker value={sb.minimal_bonus} triggerOnView={false} />
            </div>
          </div>
        </div>

        {/* Ground Truth */}
        <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
          <span className="rounded-[2px] border border-[#E04F33]/50 bg-[#E04F33]/15 px-2 py-0.5 text-[#FDBA74]">
            True Line(s): {accuseResult.bug_lines.join(", ")}
          </span>
          <span className="rounded-[2px] border border-[#F59E0B]/40 bg-[#F59E0B]/10 px-2 py-0.5 text-[#FDE68A]">
            Class: {labelFor(accuseResult.bug_class)}
          </span>
          {accuseResult.subconcept && (
            <span className="rounded-[2px] border border-[#38BDF8]/40 bg-[#38BDF8]/10 px-2 py-0.5 text-[#7DD3FC]">
              Sub-concept: {accuseResult.subconcept.replace(/_/g, " ")}
            </span>
          )}
          {accuseResult.bkt_mastery_after !== null && (
            <span className="rounded-[2px] border border-[#15803D]/50 bg-[#15803D]/15 px-2 py-0.5 text-[#86EFAC]">
              Concept Mastery: {Math.round(accuseResult.bkt_mastery_after * 100)}%
            </span>
          )}
        </div>

        {/* Post-solve Explanation */}
        <div className="rounded-[4px] border border-[#272E42] bg-[#0C0E14] p-4 text-sm leading-relaxed text-[#CBD5E1]">
          <div className="mb-2 flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-[#94A3B8]">
            <Sparkles className="h-3.5 w-3.5 text-[#F59E0B]" />
            Root Cause &amp; Fix
          </div>
          <ReactMarkdown remarkPlugins={[remarkGfm]}>
            {accuseResult.explanation_markdown}
          </ReactMarkdown>
        </div>

        {(accuseResult.solution_style ||
          accuseResult.subconcept ||
          accuseResult.code_diff) && (
          <div className="space-y-2.5 rounded-[4px] border border-[#272E42] bg-[#0C0E14] p-4">
            <div className="font-mono text-[11px] uppercase tracking-wider text-[#7DD3FC]">
              How this was made
            </div>
            <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
              {accuseResult.solution_style && (
                <span className="rounded-[2px] border border-[#272E42] bg-[#141822] px-2 py-0.5 text-[#CBD5E1]">
                  Style: {accuseResult.solution_style.replace(/_/g, " ")}
                </span>
              )}
              {accuseResult.subconcept && (
                <span className="rounded-[2px] border border-[#38BDF8]/40 bg-[#38BDF8]/10 px-2 py-0.5 text-[#7DD3FC]">
                  Sub-concept: {accuseResult.subconcept.replace(/_/g, " ")}
                </span>
              )}
            </div>
            {accuseResult.code_diff && (
              <pre className="overflow-x-auto rounded-[3px] border border-[#272E42] bg-[#16181D] p-2.5 font-mono text-[11px] leading-relaxed">
                {accuseResult.code_diff.split("\n").map((line, idx) => {
                  const cls = line.startsWith("+") && !line.startsWith("+++")
                    ? "text-[#FCA5A5] bg-[#EF4444]/10 block px-1"
                    : line.startsWith("-") && !line.startsWith("---")
                      ? "text-[#86EFAC] bg-[#15803D]/15 block px-1"
                      : "text-[#94A3B8] block px-1";
                  return (
                    <span key={idx} className={cls}>
                      {line}
                    </span>
                  );
                })}
              </pre>
            )}
          </div>
        )}

        <button
          type="button"
          onClick={onBackToCatalog}
          className="w-full cursor-pointer rounded-[4px] border-b-2 border-[#0E5A2B] bg-[#15803D] px-4 py-2.5 font-mono text-xs font-semibold uppercase tracking-wider text-white transition-colors hover:bg-[#166534]"
        >
          Back to Bug Hunt Challenges →
        </button>
      </div>
    );
  }

  if (abandonResult) {
    const labelFor = (bc: BugClass) =>
      BUG_CLASS_OPTIONS.find((o) => o.value === bc)?.label ?? bc;
    return (
      <div className="space-y-4 rounded-[4px] border border-[#272E42] bg-[#141822] p-5 text-[#F8FAFC]">
        <div className="border-b border-[#272E42] pb-3">
          <div className="font-mono text-[11px] uppercase tracking-wider text-[#94A3B8]">
            Attempt Abandoned
          </div>
          <h3 className="mt-1 text-lg font-semibold text-[#F8FAFC]">
            Solution &amp; Counterexample Revealed
          </h3>
        </div>

        <div className="rounded-[3px] border border-[#E04F33]/40 bg-[#16181D] p-3">
          <div className="font-mono text-[10px] uppercase tracking-wider text-[#FDBA74]">
            Breaking Stdin Counterexample
          </div>
          <pre className="mt-1.5 overflow-x-auto whitespace-pre-wrap font-mono text-xs text-[#F8FAFC]">
            {abandonResult.revealed_breaking_input.trim()}
          </pre>
        </div>

        <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
          <span className="rounded-[2px] border border-[#E04F33]/50 bg-[#E04F33]/15 px-2 py-0.5 text-[#FDBA74]">
            Bug Line(s): {abandonResult.bug_lines.join(", ")}
          </span>
          <span className="rounded-[2px] border border-[#F59E0B]/40 bg-[#F59E0B]/10 px-2 py-0.5 text-[#FDE68A]">
            Class: {labelFor(abandonResult.bug_class)}
          </span>
          {abandonResult.subconcept && (
            <span className="rounded-[2px] border border-[#38BDF8]/40 bg-[#38BDF8]/10 px-2 py-0.5 text-[#7DD3FC]">
              Sub-concept: {abandonResult.subconcept.replace(/_/g, " ")}
            </span>
          )}
        </div>

        <div className="rounded-[4px] border border-[#272E42] bg-[#0C0E14] p-4 text-sm leading-relaxed text-[#CBD5E1]">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>
            {abandonResult.explanation_markdown}
          </ReactMarkdown>
        </div>

        <button
          type="button"
          onClick={onBackToCatalog}
          className="w-full cursor-pointer rounded-[4px] border border-[#272E42] bg-[#1B2130] px-4 py-2.5 font-mono text-xs font-semibold uppercase tracking-wider text-[#F8FAFC] hover:border-[#E04F33]"
        >
          Back to Bug Hunt Challenges →
        </button>
      </div>
    );
  }

  if (!canAccuse) {
    return null;
  }

  return (
    <div className="space-y-4 rounded-[4px] border border-[#F59E0B]/40 bg-[#141822] p-4 text-[#F8FAFC]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#272E42] pb-3">
        <div className="flex items-center gap-2">
          <Gavel className="h-4 w-4 text-[#F59E0B]" />
          <span className="font-mono text-xs font-semibold uppercase tracking-wider text-[#F59E0B]">
            Accuse the Bug
          </span>
        </div>
        <span className="font-mono text-[11px] text-[#94A3B8]">
          Click gutter line + pick bug class
        </span>
      </div>

      {/* Suspect Line Chip */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-[3px] border border-[#272E42] bg-[#1B2130] px-3 py-2.5">
        <div className="flex items-center gap-2">
          <Crosshair className="h-4 w-4 text-[#F59E0B]" />
          <span className="font-mono text-xs text-[#CBD5E1]">
            Suspect Line:
          </span>
          {selectedLine ? (
            <span className="rounded-[2px] border border-[#F59E0B]/60 bg-[#F59E0B]/15 px-2 py-0.5 font-mono text-xs font-semibold text-[#FDE68A]">
              Line {selectedLine}
            </span>
          ) : (
            <span className="font-mono text-xs text-[#94A3B8]">
              Click a line in the editor
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          <label
            htmlFor="bughunt-line-input"
            className="font-mono text-[11px] text-[#94A3B8]"
          >
            Line #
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
            className="w-16 rounded-[2px] border border-[#272E42] bg-[#0C0E14] px-2 py-1 font-mono text-xs text-[#F8FAFC] focus:border-[#F59E0B] focus:outline-none"
          />
        </div>
      </div>

      {/* Bug Class Chips */}
      <div>
        <div className="mb-2 font-mono text-[11px] uppercase tracking-wider text-[#94A3B8]">
          Bug Class (+15 pts)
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
                className={`cursor-pointer rounded-[3px] border px-2.5 py-1.5 font-mono text-[11px] transition-colors ${
                  active
                    ? "border-[#E04F33] bg-[#E04F33]/20 text-[#FDBA74]"
                    : "border-[#272E42] bg-[#0C0E14] text-[#CBD5E1] hover:border-[#475569] hover:text-white"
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
        className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-[4px] border-b-2 border-[#B45309] bg-[#F59E0B] px-4 py-2.5 font-mono text-xs font-bold uppercase tracking-wider text-[#0C0E14] transition-all hover:bg-[#D97706] active:translate-y-[1px] disabled:cursor-not-allowed disabled:border-[#272E42] disabled:bg-[#1B2130] disabled:text-[#64748B]"
      >
        {busy ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : (
          <Gavel className="h-4 w-4" />
        )}
        Submit Accusation
      </button>
    </div>
  );
}
