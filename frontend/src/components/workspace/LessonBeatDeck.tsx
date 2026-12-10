"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Code2,
  Layers,
  ListChecks,
  Pause,
  Play,
  Sparkles,
} from "lucide-react";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import type {
  BeatVisual,
  ChatMessage,
  CoordinatedLessonPlan,
  Language,
  LessonBeat,
} from "@/types/workspace";

interface LessonBeatDeckProps {
  message: ChatMessage;
  onOpenInEditor: (code: string, lang?: Language) => void;
  onSendReply: (text: string) => void;
}

function normalizeCodeLang(raw?: string | null): Language | undefined {
  const lower = (raw || "").trim().toLowerCase();
  if (lower === "c" || lower === "c17") return "c";
  if (
    lower === "cpp" ||
    lower === "c++" ||
    lower === "cxx" ||
    lower === "cpp20"
  ) {
    return "cpp";
  }
  if (lower === "python" || lower === "py") return "python";
  if (lower === "java" || lower === "java17") return "java";
  return undefined;
}

function langDisplayBadge(raw?: string | null): string {
  const lower = (raw || "").trim().toLowerCase();
  if (lower === "c" || lower === "c17") return "C17";
  if (lower === "cpp" || lower === "c++" || lower === "cpp20") return "C++20";
  if (lower === "python" || lower === "py") return "Python";
  if (lower === "java") return "Java";
  return (raw || "Code").toUpperCase();
}

function BeatVisualStage({
  visual,
  codeVerified,
  onOpenInEditor,
}: {
  visual: BeatVisual;
  codeVerified: boolean | null | undefined;
  onOpenInEditor: (code: string, lang?: Language) => void;
}) {
  return (
    <div className="space-y-3">
      <h4 className="text-[15.5px] font-semibold tracking-tight text-[var(--text-primary)]">
        {visual.heading}
      </h4>

      {visual.body_markdown && (
        <div className="space-y-2 text-[15px] leading-[1.7] text-[var(--text-secondary)]">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              p: ({ children }) => <p className="leading-[1.7]">{children}</p>,
              strong: ({ children }) => (
                <strong className="font-semibold text-[var(--text-primary)]">
                  {children}
                </strong>
              ),
              ul: ({ children }) => (
                <ul className="ml-5 list-disc space-y-1">{children}</ul>
              ),
              ol: ({ children }) => (
                <ol className="ml-5 list-decimal space-y-1">{children}</ol>
              ),
              code: ({ children }) => (
                <code className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-1.5 py-0.5 font-mono text-[13.5px] text-[var(--accent)]">
                  {children}
                </code>
              ),
            }}
          >
            {visual.body_markdown}
          </ReactMarkdown>
        </div>
      )}

      {visual.type === "array_states" &&
        visual.array_steps &&
        visual.array_steps.length > 0 && (
          <div className="space-y-2.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] p-3.5">
            {visual.array_steps.map((step, sIdx) => {
              const hlSet = new Set(step.highlight_indices ?? []);
              let flatCursor = 0;
              return (
                <div
                  key={`${step.label}-${sIdx}`}
                  className="flex flex-col gap-1.5 sm:flex-row sm:items-center sm:justify-between"
                >
                  <span className="font-mono text-[13px] font-medium uppercase tracking-[0.06em] text-[var(--text-secondary)]">
                    {step.label}
                  </span>
                  <div className="flex flex-wrap items-center gap-2">
                    {step.groups.map((grp, gIdx) => (
                      <div
                        key={gIdx}
                        className="inline-flex items-center gap-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-2 py-1"
                      >
                        {grp.map((val, cIdx) => {
                          const isHl = hlSet.has(flatCursor);
                          flatCursor += 1;
                          return (
                            <span
                              key={cIdx}
                              className={`inline-flex h-7 min-w-[28px] items-center justify-center rounded-[2px] px-1.5 font-mono text-xs font-medium tabular-nums ${
                                isHl
                                  ? "border border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                                  : "border border-[var(--border)] bg-[var(--bg-surface-2)] text-[var(--text-primary)]"
                              }`}
                            >
                              {val}
                            </span>
                          );
                        })}
                      </div>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        )}

      {visual.code && (
        <div className="overflow-hidden rounded-[2px] border border-[var(--border)] bg-[var(--bg-code)] text-[var(--fg-code)]">
          <div className="flex items-center justify-between border-b border-white/15 px-3 py-1.5 text-xs">
            <div className="flex items-center gap-2">
              <span className="font-mono uppercase tracking-[0.08em] text-[var(--fg-code-muted)]">
                {langDisplayBadge(visual.language)}
              </span>
              {codeVerified === true && (
                <span className="inline-flex items-center gap-1 rounded-[2px] border border-white/25 bg-white/10 px-2 py-0.5 font-mono text-xs text-[var(--fg-code)]">
                  <CheckCircle2 className="h-3 w-3" />
                  Verified {langDisplayBadge(visual.language)}
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={() =>
                onOpenInEditor(
                  visual.code ?? "",
                  normalizeCodeLang(visual.language),
                )
              }
              className="inline-flex cursor-pointer items-center gap-1 rounded-[2px] border border-white/20 bg-white/10 px-2.5 py-1 text-xs font-medium text-[var(--fg-code)] transition-colors hover:border-[var(--accent)] hover:text-[var(--accent)]"
            >
              <Code2 className="h-3 w-3" />
              Open in editor ↗
            </button>
          </div>
          <pre className="overflow-x-auto p-3 font-mono text-sm leading-relaxed text-[var(--fg-code)]">
            {visual.code}
          </pre>
        </div>
      )}

      {visual.columns &&
        visual.columns.length > 0 &&
        visual.rows &&
        visual.rows.length > 0 && (
          <div className="overflow-x-auto rounded-[2px] border border-[var(--border)]">
            <table className="w-full border-collapse text-left text-[13.5px]">
              <thead className="bg-[var(--bg-surface-2)] font-mono text-[13px] uppercase tracking-[0.08em] text-[var(--text-secondary)]">
                <tr>
                  {visual.columns.map((col, idx) => (
                    <th
                      key={idx}
                      className="border-b border-[var(--border)] px-3 py-2 font-medium"
                    >
                      {col}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visual.rows.map((row, rIdx) => (
                  <tr
                    key={rIdx}
                    className="even:bg-[var(--bg-surface-2)]/50"
                  >
                    {visual.columns!.map((_, cIdx) => (
                      <td
                        key={cIdx}
                        className="border-t border-[var(--border)] px-3 py-2 font-mono text-[13.5px] text-[var(--text-primary)]"
                      >
                        {row[cIdx] ?? ""}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

      {visual.pitfalls && visual.pitfalls.length > 0 && (
        <div className="space-y-2">
          {visual.pitfalls.map((pit, idx) => (
            <div
              key={idx}
              className="rounded-[2px] border border-[var(--status-err)]/40 bg-[var(--status-err)]/10 px-3.5 py-2.5"
            >
              <div className="font-mono text-[13px] uppercase tracking-[0.06em] text-[var(--status-err)]">
                {idx + 1}. {pit.title}
              </div>
              {pit.detail && (
                <p className="mt-1 text-sm leading-relaxed text-[var(--text-secondary)]">
                  {pit.detail}
                </p>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function LessonBeatDeck({
  message,
  onOpenInEditor,
  onSendReply,
}: LessonBeatDeckProps) {
  const plan: CoordinatedLessonPlan | undefined = message.lessonPlan;
  const activeBeatMessageId = useWorkspaceStore((s) => s.activeBeatMessageId);
  const storeBeatIndex = useWorkspaceStore((s) => s.activeBeatIndex);
  const autoAdvanceBeats = useWorkspaceStore((s) => s.autoAdvanceBeats);
  const setAutoAdvanceBeats = useWorkspaceStore((s) => s.setAutoAdvanceBeats);
  const selectLessonBeat = useWorkspaceStore((s) => s.selectLessonBeat);
  const playActiveLessonBeat = useWorkspaceStore((s) => s.playActiveLessonBeat);
  const pauseSpeech = useWorkspaceStore((s) => s.pauseSpeech);
  const resumeSpeech = useWorkspaceStore((s) => s.resumeSpeech);
  const speechStatus = useWorkspaceStore((s) => s.speechStatus);
  const activeSpeechMessageId = useWorkspaceStore(
    (s) => s.activeSpeechMessageId,
  );

  const [viewAll, setViewAll] = useState(false);
  const [showScript, setShowScript] = useState(false);

  if (!plan || !plan.beats || plan.beats.length === 0) {
    return null;
  }

  const totalBeats = plan.beats.length;
  const isCurrentMessageActive = activeBeatMessageId === message.id;
  const activeIndex = isCurrentMessageActive
    ? Math.max(0, Math.min(storeBeatIndex, totalBeats - 1))
    : 0;
  const activeBeat: LessonBeat = plan.beats[activeIndex];
  const isThisPlaying =
    activeSpeechMessageId === message.id &&
    (speechStatus === "speaking" || speechStatus === "synthesizing");
  const isThisPaused =
    activeSpeechMessageId === message.id && speechStatus === "paused";
  const codeVerified = message.verificationSummary?.code_verified;

  const handlePlayPause = () => {
    if (isThisPlaying) {
      pauseSpeech();
    } else if (isThisPaused) {
      resumeSpeech();
    } else {
      playActiveLessonBeat(message.id, activeIndex);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-[15px] font-medium tracking-[-0.01em] text-[var(--text-primary)]">
              {plan.lesson_title}
            </h3>
            <span className="rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface-2)] px-2 py-0.5 text-xs font-medium text-[var(--fg-secondary)]">
              {plan.active_subtopic}
            </span>
          </div>
          {!viewAll && (
            <div className="mt-1 text-xs font-medium text-[var(--fg-secondary)]">
              Beat {activeIndex + 1} / {totalBeats} · {activeBeat.title}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setAutoAdvanceBeats(!autoAdvanceBeats)}
            aria-pressed={autoAdvanceBeats}
            className={`cursor-pointer rounded-[2px] border px-2.5 py-1 text-xs font-medium transition-colors ${
              autoAdvanceBeats
                ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                : "border-[var(--border)] bg-[var(--bg-surface-2)] text-[var(--fg-secondary)]"
            }`}
          >
            Auto-Advance: {autoAdvanceBeats ? "ON" : "OFF"}
          </button>
          <button
            type="button"
            onClick={() => setViewAll((prev) => !prev)}
            className={`inline-flex cursor-pointer items-center gap-1 rounded-[2px] border px-2.5 py-1 text-xs font-medium transition-colors ${
              viewAll
                ? "border-[var(--border-strong)] bg-[var(--bg-surface-3)] text-[var(--fg-primary)]"
                : "border-[var(--border)] bg-[var(--bg-surface-2)] text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
            }`}
          >
            {viewAll ? (
              <>
                <Layers className="h-3 w-3" />
                Guided
              </>
            ) : (
              <>
                <ListChecks className="h-3 w-3" />
                View All
              </>
            )}
          </button>
        </div>
      </div>

      {!viewAll && (
        <div className="flex flex-wrap gap-1.5">
          {plan.beats.map((b, idx) => (
            <button
              key={b.id}
              type="button"
              onClick={() =>
                selectLessonBeat(message.id, idx, { autoPlay: true })
              }
              className={`cursor-pointer rounded-[2px] border px-2.5 py-1 font-mono text-xs transition-colors ${
                idx === activeIndex
                  ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "border-[var(--border)] bg-[var(--bg-surface-2)] text-[var(--text-secondary)] hover:border-[var(--border-strong)]"
              }`}
            >
              {idx + 1}. {b.title}
            </button>
          ))}
        </div>
      )}

      {viewAll ? (
        <div className="space-y-5">
          {plan.beats.map((b, idx) => (
            <div
              key={b.id}
              className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] p-4"
            >
              <div className="mb-2 flex items-center justify-between">
                <span className="font-mono text-xs uppercase tracking-[0.12em] text-[var(--text-muted)]">
                  Beat {idx + 1} · {b.title}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    selectLessonBeat(message.id, idx, { autoPlay: true })
                  }
                  className="inline-flex cursor-pointer items-center gap-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-2 py-0.5 font-mono text-xs uppercase tracking-[0.08em] text-[var(--text-primary)] hover:border-[var(--border-strong)] hover:text-[var(--accent)]"
                >
                  <Play className="h-2.5 w-2.5" />
                  Speak Beat
                </button>
              </div>
              <BeatVisualStage
                visual={b.visual}
                codeVerified={codeVerified}
                onOpenInEditor={onOpenInEditor}
              />
            </div>
          ))}
        </div>
      ) : (
        <BeatVisualStage
          visual={activeBeat.visual}
          codeVerified={codeVerified}
          onOpenInEditor={onOpenInEditor}
        />
      )}

      {!viewAll && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-3">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={activeIndex === 0}
              onClick={() =>
                selectLessonBeat(message.id, Math.max(0, activeIndex - 1), {
                  autoPlay: true,
                })
              }
              className="inline-flex cursor-pointer items-center gap-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-2.5 py-1.5 text-xs font-medium text-[var(--fg-primary)] disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Prev
            </button>
            <button
              type="button"
              onClick={handlePlayPause}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] bg-[var(--accent)] px-3 py-1.5 text-xs font-medium text-[var(--accent-fg)] transition-opacity hover:opacity-90"
            >
              {isThisPlaying ? (
                <>
                  <Pause className="h-3.5 w-3.5" />
                  Pause
                </>
              ) : (
                <>
                  <Play className="h-3.5 w-3.5" />
                  {isThisPaused ? "Resume" : "Play Beat"}
                </>
              )}
            </button>
            <button
              type="button"
              disabled={activeIndex >= totalBeats - 1}
              onClick={() =>
                selectLessonBeat(
                  message.id,
                  Math.min(totalBeats - 1, activeIndex + 1),
                  { autoPlay: true },
                )
              }
              className="inline-flex cursor-pointer items-center gap-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-2.5 py-1.5 text-xs font-medium text-[var(--fg-primary)] disabled:cursor-not-allowed disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>

          <button
            type="button"
            onClick={() => setShowScript((prev) => !prev)}
            className="cursor-pointer rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-2.5 py-1 text-xs font-medium text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
          >
            {showScript ? "Hide Script" : "Speech Script"}
          </button>
        </div>
      )}

      {showScript && activeBeat.speech && (
        <div className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-3.5 py-2.5 text-sm leading-relaxed text-[var(--fg-secondary)]">
          <div className="mb-1 text-[13px] font-medium text-[var(--fg-primary)]">
            Beat {activeIndex + 1} Spoken Narration
          </div>
          <p>{activeBeat.speech}</p>
        </div>
      )}

      {(viewAll || activeIndex === totalBeats - 1) && plan.check_in && (
        <div className="rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface-2)] p-3.5">
          <div className="flex items-start gap-2 text-sm font-medium text-[var(--fg-primary)]">
            <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--accent)]" />
            <span>{plan.check_in.question}</span>
          </div>
          {plan.check_in.suggested_replies &&
            plan.check_in.suggested_replies.length > 0 && (
              <div className="mt-2.5 flex flex-wrap gap-1.5">
                {plan.check_in.suggested_replies.slice(0, 3).map((reply) => (
                  <button
                    key={reply}
                    type="button"
                    onClick={() => onSendReply(reply)}
                    className="cursor-pointer rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-3 py-1 text-xs font-medium text-[var(--fg-primary)] transition-colors hover:border-[var(--accent)] hover:text-[var(--accent)]"
                  >
                    {reply}
                  </button>
                ))}
              </div>
            )}
        </div>
      )}
    </div>
  );
}
