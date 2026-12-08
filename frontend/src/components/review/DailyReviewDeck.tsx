"use client";

import { useEffect, useState } from "react";
import {
  CheckCircle2,
  Loader2,
  Send,
  Sparkles,
  XCircle,
} from "lucide-react";

import {
  fetchDailyReview,
  submitDailyReview,
  type DailyReviewResponse,
  type DailyReviewSubmitResponse,
} from "@/lib/api";

export function DailyReviewDeck() {
  const [deck, setDeck] = useState<DailyReviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeSlot, setActiveSlot] = useState(0);
  const [predictionById, setPredictionById] = useState<Record<string, string>>(
    {},
  );
  const [resultsById, setResultsById] = useState<
    Record<string, DailyReviewSubmitResponse>
  >({});
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let mounted = true;
    fetchDailyReview()
      .then((res) => {
        if (!mounted) return;
        setDeck(res);
        const firstOpen = res.items.findIndex((it) => !it.completed);
        setActiveSlot(firstOpen >= 0 ? firstOpen : 0);
      })
      .catch((err) => {
        if (!mounted) return;
        setError(
          err instanceof Error ? err.message : "Unable to load daily review",
        );
      })
      .finally(() => {
        if (mounted) setLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, []);

  if (loading) {
    return (
      <section className="mt-8 rounded-3xl border border-[#E2DFD7] bg-[#F6F4EF] p-6">
        <div className="h-44 animate-pulse rounded-2xl bg-[#ECE8DF]" />
      </section>
    );
  }

  if (error || !deck || deck.items.length === 0) {
    return null;
  }

  const safeSlot = Math.min(activeSlot, deck.items.length - 1);
  const activeItem = deck.items[safeSlot];
  const activeResult = resultsById[activeItem.review_id] ?? null;
  const inputVal = predictionById[activeItem.review_id] ?? "";
  const allDone = deck.completed_count >= deck.total_count;

  const handleVerify = async () => {
    if (!inputVal.trim() || submitting) return;
    setSubmitting(true);
    try {
      const res = await submitDailyReview(activeItem.review_id, inputVal);
      setResultsById((prev) => ({ ...prev, [activeItem.review_id]: res }));
      setDeck((prev) =>
        prev
          ? {
              ...prev,
              completed_count: res.completed_count,
              items: prev.items.map((it) =>
                it.review_id === activeItem.review_id
                  ? { ...it, completed: true }
                  : it,
              ),
            }
          : prev,
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to verify prediction",
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="mt-8 rounded-3xl border border-[#E2DFD7] border-b-[3px] border-b-[#D4CFC4] bg-[#F6F4EF] p-6 text-[#111215] sm:p-7">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="inline-flex items-center gap-1.5 font-mono text-[10px] font-bold uppercase tracking-widest text-[#E04F33]">
            <Sparkles className="h-3.5 w-3.5" />
            Daily 3-Question Memory Calibration · {deck.date_utc}
          </div>
          <h2 className="mt-1 text-xl font-extrabold tracking-tight text-[#111215]">
            Recalibrate Decaying Concepts Without Repeating Old Problems
          </h2>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-mono text-xs font-bold tabular-nums ${
            allDone
              ? "border-[#BBF7D0] bg-[#ECFDF3] text-[#15803D]"
              : "border-[#E2DFD7] bg-white text-[#111215]"
          }`}
        >
          {allDone && <CheckCircle2 className="h-3.5 w-3.5 text-[#15803D]" />}
          {deck.completed_count}/{deck.total_count}{" "}
          {allDone ? "Calibrated" : "Completed"}
        </span>
      </div>

      {/* 3 Clickable Slot Tabs */}
      <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
        {deck.items.map((item, idx) => {
          const isSelected = idx === safeSlot;
          const isTrap = item.variant_kind === "pitfall_trap_predict";
          return (
            <button
              key={item.review_id}
              type="button"
              onClick={() => setActiveSlot(idx)}
              className={`flex cursor-pointer flex-col items-start rounded-2xl border p-3 text-left transition-all ${
                isSelected
                  ? "border-[#111215] bg-white shadow-sm"
                  : "border-[#E2DFD7] bg-white/60 hover:bg-white"
              }`}
            >
              <div className="flex w-full items-center justify-between gap-2">
                <span className="font-mono text-[11px] font-black text-[#111215]">
                  N°0{idx + 1}
                </span>
                <div className="flex items-center gap-1.5">
                  <span
                    className={`rounded-full px-2 py-0.5 font-mono text-[9px] font-bold uppercase tracking-wider ${
                      isTrap
                        ? "bg-[#FFF1EE] text-[#E04F33]"
                        : "bg-[#ECFDF3] text-[#15803D]"
                    }`}
                  >
                    {isTrap ? "TRAP SPOTTER" : "FRESH INPUT"}
                  </span>
                  {item.completed && (
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#15803D]" />
                  )}
                </div>
              </div>
              <span className="mt-1 line-clamp-1 text-xs font-bold text-[#111215]">
                {item.concept_title}
              </span>
            </button>
          );
        })}
      </div>

      {/* Active Slot: Obsidian Code Chamber + Prediction Form */}
      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="lg:col-span-7 overflow-hidden rounded-2xl border border-[#272B36] bg-[#14161B] text-white">
          <div className="flex items-center justify-between border-b border-[#272B36] px-4 py-2 font-mono text-[11px] text-[#94A3B8]">
            <span>
              {activeItem.concept_title} · {activeItem.language.toUpperCase()}
            </span>
            <span className="text-[#CBD5E1]">Read-Only Trace</span>
          </div>
          <pre className="max-h-56 overflow-auto p-4 font-mono text-xs leading-relaxed text-[#E2E8F0]">
            {activeItem.code}
          </pre>
          <div className="border-t border-[#272B36] bg-[#0E1015] px-4 py-2.5">
            <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#94A3B8]">
              Input (stdin)
            </div>
            <pre className="mt-1 max-h-20 overflow-auto font-mono text-xs tabular-nums text-[#7DD3FC] whitespace-pre-wrap">
              {activeItem.stdin || "(empty)"}
            </pre>
          </div>
        </div>

        <div className="lg:col-span-5 flex flex-col justify-between rounded-2xl border border-[#E2DFD7] bg-white p-4">
          <div>
            <p className="text-xs font-semibold leading-relaxed text-[#111215]">
              {activeItem.prompt}
            </p>

            {!activeResult && !activeItem.completed ? (
              <div className="mt-3 space-y-2.5">
                <textarea
                  rows={3}
                  value={inputVal}
                  onChange={(e) =>
                    setPredictionById((prev) => ({
                      ...prev,
                      [activeItem.review_id]: e.target.value,
                    }))
                  }
                  placeholder="Type exact predicted stdout..."
                  className="w-full resize-none rounded-xl border border-[#D4CFC4] bg-[#F6F4EF] p-3 font-mono text-xs text-[#111215] placeholder:text-[#6B7280] focus:border-[#111215] focus:outline-none"
                />
                <button
                  type="button"
                  disabled={submitting || !inputVal.trim()}
                  onClick={() => void handleVerify()}
                  className="inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-xl bg-[#15803D] px-4 py-2.5 text-xs font-bold text-white transition-colors hover:bg-[#116932] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {submitting ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Send className="h-3.5 w-3.5" />
                  )}
                  Verify Prediction →
                </button>
              </div>
            ) : activeResult ? (
              <div
                className={`mt-3 rounded-xl border p-3.5 text-xs ${
                  activeResult.passed
                    ? "border-[#BBF7D0] bg-[#ECFDF3] text-[#14532D]"
                    : "border-[#F8C9BE] bg-[#FFF1EE] text-[#9A2E1A]"
                }`}
              >
                <div className="flex items-center gap-1.5 font-bold">
                  {activeResult.passed ? (
                    <>
                      <CheckCircle2 className="h-4 w-4 text-[#15803D]" />
                      <span>Exact Match — Decay Recalibrated!</span>
                    </>
                  ) : (
                    <>
                      <XCircle className="h-4 w-4 text-[#E04F33]" />
                      <span>Output Mismatch — Review Trace Below</span>
                    </>
                  )}
                </div>
                <div className="mt-2 font-mono text-[11px]">
                  Expected Output:{" "}
                  <strong className="text-[#111215]">
                    {activeResult.expected_stdout || "(empty)"}
                  </strong>
                </div>
                {activeResult.explanation && (
                  <p className="mt-1.5 text-[11px] leading-snug text-[#27272A]">
                    {activeResult.explanation}
                  </p>
                )}
                <div className="mt-2.5 border-t border-black/10 pt-2 font-mono text-[11px] font-bold text-[#15803D]">
                  Recalibrated Effective Mastery:{" "}
                  {Math.round(activeResult.updated_effective_mastery * 100)}%
                </div>
              </div>
            ) : (
              <div className="mt-3 rounded-xl border border-[#BBF7D0] bg-[#ECFDF3] p-3 text-xs font-semibold text-[#15803D]">
                Slot already calibrated for today ({deck.date_utc}).
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
