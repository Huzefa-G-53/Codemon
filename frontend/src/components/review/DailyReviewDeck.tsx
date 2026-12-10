"use client";

import { useEffect, useState } from "react";
import { Check, X } from "lucide-react";
import {
  fetchDailyReview,
  submitDailyReview,
  type DailyReviewItemPublic,
  type DailyReviewResponse,
  type DailyReviewSubmitResponse,
} from "@/lib/api";
import { Button, EmptyState } from "@/components/ui/ds";
import { Label } from "@/components/ui/Label";
import { pushToast } from "@/components/ui/Toast";

interface DailyReviewDeckProps {
  initialQueue?: DailyReviewResponse | null;
}

export function DailyReviewDeck({ initialQueue }: DailyReviewDeckProps) {
  const [fetchedQueue, setFetchedQueue] = useState<DailyReviewResponse | null>(
    null,
  );
  const [loading, setLoading] = useState(!initialQueue);
  const [activeIdx, setActiveIdx] = useState(0);
  const [answer, setAnswer] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [results, setResults] = useState<Record<string, DailyReviewSubmitResponse>>({});

  useEffect(() => {
    if (initialQueue) return;
    let active = true;
    void fetchDailyReview()
      .then((res) => {
        if (active) setFetchedQueue(res);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [initialQueue]);

  const queue = initialQueue ?? fetchedQueue;
  const items: DailyReviewItemPublic[] = queue?.items ?? [];
  const totalCount = queue?.total_count || items.length || 3;
  const completedCount =
    items.filter((it) => it.completed).length +
    Object.keys(results).filter((id) => {
      return !items.find((it) => it.review_id === id)?.completed;
    }).length;

  const activeItem = items[activeIdx] ?? null;
  const activeResult = activeItem ? results[activeItem.review_id] : undefined;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeItem || !answer.trim() || submitting) return;
    setSubmitting(true);
    try {
      const res = await submitDailyReview(activeItem.review_id, answer.trim());
      setResults((prev) => ({ ...prev, [activeItem.review_id]: res }));
      pushToast(
        res.passed ? "Stdout matched" : "Stdout mismatch",
        res.passed
          ? "Retention curve reinforced."
          : `Expected: ${res.expected_stdout}`,
        res.passed ? "success" : "danger",
      );
    } catch (err) {
      pushToast(
        "Calibration failed",
        err instanceof Error ? err.message : "Could not submit prediction.",
        "danger",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const isLoading = !initialQueue && loading;

  if (isLoading) {
    return (
      <div className="text-sm text-[var(--fg-secondary)]">
        Loading daily calibration queue...
      </div>
    );
  }

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Label index="03">Daily Calibration</Label>
          <h2
            className="mt-3 font-medium tracking-[-0.03em] text-[var(--fg-primary)]"
            style={{ fontSize: "clamp(1.35rem, 2.2vw, 1.85rem)" }}
          >
            Predict exact stdout on fresh inputs.
          </h2>
        </div>
        <div className="flex items-center gap-6 text-xs font-medium">
          <span className="text-[var(--fg-secondary)]">Streak-safe · 0 Elo risk</span>
          <span className="tabular-nums text-[var(--fg-primary)]">
            {Math.min(completedCount, totalCount)} / {totalCount} done
          </span>
        </div>
      </div>

      {items.length === 0 ? (
        <EmptyState
          className="mt-10"
          title="No calibration drills due"
          description="Complete a chapter problem in Studio to seed your daily stdout retention queue."
        />
      ) : (
        <div className="mt-12 grid grid-cols-1 gap-8 lg:grid-cols-12">
          {/* Left 4 cols: 01 / 02 / 03 numbered selector */}
          <div className="divide-y divide-[var(--border)] border-y border-[var(--border)] lg:col-span-4">
            {items.map((item, idx) => {
              const res = results[item.review_id];
              const done = item.completed || Boolean(res);
              const isSelected = idx === activeIdx;
              const num = String(idx + 1).padStart(2, "0");

              return (
                <button
                  key={item.review_id}
                  type="button"
                  onClick={() => {
                    setActiveIdx(idx);
                    setAnswer("");
                  }}
                  className={`flex w-full cursor-pointer items-baseline justify-between py-5 text-left transition-colors ${
                    isSelected
                      ? "text-[var(--fg-primary)]"
                      : "text-[var(--fg-muted)] hover:text-[var(--fg-secondary)]"
                  }`}
                >
                  <div className="flex items-baseline gap-4">
                    <span
                      className="text-xs font-medium tabular-nums"
                      style={{
                        color: isSelected ? "var(--accent)" : undefined,
                      }}
                    >
                      {num}
                    </span>
                    <div>
                      <p className="text-sm font-medium">{item.concept_title}</p>
                      <p className="mt-0.5 text-xs text-[var(--fg-secondary)]">
                        {done
                          ? res?.passed === false
                            ? "Reviewed · Mismatch"
                            : "Verified"
                          : "Awaiting prediction"}
                      </p>
                    </div>
                  </div>
                  <span
                    className="h-2 w-2 rounded-full border"
                    style={{
                      borderColor: done ? "var(--accent)" : "var(--border-strong)",
                      backgroundColor: done ? "var(--accent)" : "transparent",
                    }}
                  />
                </button>
              );
            })}
          </div>

          {/* Right 8 cols: Read-only code trace + stdout input */}
          {activeItem && (
            <div className="border border-[var(--border)] bg-[var(--bg-surface)] lg:col-span-8">
              <div className="flex items-center justify-between border-b border-[var(--border)] px-5 py-3 text-xs font-medium text-[var(--fg-secondary)]">
                <span>
                  #{String(activeIdx + 1).padStart(2, "0")} · {activeItem.concept_title}
                </span>
                <span>Read-Only · {activeItem.language}</span>
              </div>

              <div className="p-5 sm:p-7">
                {activeItem.prompt && (
                  <p className="mb-4 text-sm text-[var(--fg-secondary)]">
                    {activeItem.prompt}
                  </p>
                )}

                <pre className="overflow-x-auto border border-[var(--border)] bg-[var(--bg-code)] p-4 font-mono text-[13.5px] leading-6 text-[var(--fg-code)]">
                  {activeItem.code
                    .split("\n")
                    .map((line, i) => `${String(i + 1).padStart(2, "0")}  ${line}`)
                    .join("\n")}
                </pre>

                {activeItem.stdin && (
                  <div className="mt-3 border border-[var(--border)] bg-[var(--bg-canvas)] px-4 py-2 font-mono text-[13px] text-[var(--fg-secondary)]">
                    stdin: {activeItem.stdin}
                  </div>
                )}

                {activeResult ? (
                  <div
                    className="mt-5 border px-4 py-3.5 text-sm"
                    style={{
                      borderColor: activeResult.passed
                        ? "var(--success-border)"
                        : "var(--danger-border)",
                      backgroundColor: activeResult.passed
                        ? "var(--success-soft)"
                        : "var(--danger-soft)",
                    }}
                  >
                    <div className="flex items-center gap-2 text-xs font-medium">
                      {activeResult.passed ? (
                        <Check className="h-4 w-4 text-[var(--accent)]" strokeWidth={1.5} />
                      ) : (
                        <X className="h-4 w-4 text-[var(--danger)]" strokeWidth={1.5} />
                      )}
                      <span className="text-[var(--fg-primary)]">
                        {activeResult.passed
                          ? "Exact stdout match"
                          : `Expected: ${activeResult.expected_stdout}`}
                      </span>
                    </div>
                    {activeResult.explanation && (
                      <p className="mt-2 leading-relaxed text-[var(--fg-secondary)]">
                        {activeResult.explanation}
                      </p>
                    )}
                  </div>
                ) : activeItem.completed ? (
                  <div className="mt-5 border border-[var(--border)] px-4 py-3 text-xs font-medium text-[var(--fg-primary)]">
                    Completed for today.
                  </div>
                ) : (
                  <form
                    onSubmit={handleSubmit}
                    className="mt-5 flex flex-col gap-3 sm:flex-row"
                  >
                    <input
                      id="daily-stdout-input"
                      name="stdout_prediction"
                      type="text"
                      value={answer}
                      onChange={(e) => setAnswer(e.target.value)}
                      placeholder="Type exact stdout output..."
                      aria-label="Predicted stdout output"
                      className="h-11 flex-1 border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3.5 font-mono text-sm text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
                    />
                    <Button
                      type="submit"
                      variant="primary"
                      size="lg"
                      className="h-11"
                      loading={submitting}
                      disabled={!answer.trim()}
                    >
                      Verify stdout
                    </Button>
                  </form>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
