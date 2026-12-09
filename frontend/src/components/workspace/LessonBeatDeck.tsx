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
  if (lower === "cpp" || lower === "c++" || lower === "cxx" || lower === "cpp20") {
    return "cpp";
  }
  if (lower === "python" || lower === "py") return "python";
  if (lower === "java" || lower === "java17") return "java";
  return undefined;
}

function langDisplayBadge(raw?: string | null): string {
  const lower = (raw || "").trim().toLowerCase();
  if (lower === "c" || lower === "c17") return "C17";
  if (lower === "cpp" || lower === "c++" || lower === "cpp20") return "C++17";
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
      <h4 className="text-[14.5px] font-bold tracking-tight text-[#141518]">
        {visual.heading}
      </h4>

      {visual.body_markdown && (
        <div className="space-y-2 text-[14px] leading-[1.65] text-[#141518]">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              p: ({ children }) => <p className="leading-[1.65]">{children}</p>,
              strong: ({ children }) => <strong className="font-bold">{children}</strong>,
              ul: ({ children }) => <ul className="ml-5 list-disc space-y-1">{children}</ul>,
              ol: ({ children }) => <ol className="ml-5 list-decimal space-y-1">{children}</ol>,
              code: ({ children }) => (
                <code className="rounded bg-[#F1EFEA] px-1.5 py-0.5 font-mono text-[12.5px] text-[#E04F33]">
                  {children}
                </code>
              ),
            }}
          >
            {visual.body_markdown}
          </ReactMarkdown>
        </div>
      )}

      {visual.type === "array_states" && visual.array_steps && visual.array_steps.length > 0 && (
        <div className="space-y-2.5 rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] p-3.5">
          {visual.array_steps.map((step, sIdx) => {
            const hlSet = new Set(step.highlight_indices ?? []);
            let flatCursor = 0;
            return (
              <div
                key={`${step.label}-${sIdx}`}
                className="flex flex-col gap-1.5 sm:flex-row sm:items-center sm:justify-between"
              >
                <span className="font-mono text-[11px] font-bold text-[#52555E]">
                  {step.label}
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  {step.groups.map((grp, gIdx) => (
                    <div
                      key={gIdx}
                      className="inline-flex items-center gap-1 rounded-lg border border-[#D4CFC4] bg-white px-2 py-1 shadow-2xs"
                    >
                      {grp.map((val, cIdx) => {
                        const isHl = hlSet.has(flatCursor);
                        flatCursor += 1;
                        return (
                          <span
                            key={cIdx}
                            className={`inline-flex h-7 min-w-[28px] items-center justify-center rounded px-1.5 font-mono text-xs font-bold tabular-nums ${
                              isHl
                                ? "border border-[#E04F33] bg-[#FDF1EE] text-[#E04F33]"
                                : "border border-[#E2DFD7] bg-[#F7F6F2] text-[#141518]"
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
        <div className="overflow-hidden rounded-xl border border-[#2A2D36] bg-[#16181D]">
          <div className="flex items-center justify-between border-b border-[#2A2D36] bg-[#111317] px-3 py-1.5 text-[11px]">
            <div className="flex items-center gap-2">
              <span className="font-mono uppercase tracking-wider text-[#A1A5B0]">
                {langDisplayBadge(visual.language)}
              </span>
              {codeVerified === true && (
                <span className="inline-flex items-center gap-1 rounded-full border border-[#047857]/40 bg-[#064E3B]/60 px-2 py-0.5 font-mono text-[10px] font-semibold text-[#6EE7B7]">
                  <CheckCircle2 className="h-3 w-3" />
                  Verified {langDisplayBadge(visual.language)}
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={() =>
                onOpenInEditor(visual.code ?? "", normalizeCodeLang(visual.language))
              }
              className="inline-flex cursor-pointer items-center gap-1 rounded bg-[#272A34] px-2.5 py-1 text-xs font-medium text-white transition-colors hover:bg-[#343846]"
            >
              <Code2 className="h-3 w-3" />
              Open in editor ↗
            </button>
          </div>
          <pre className="overflow-x-auto p-3 font-mono text-[12.5px] leading-relaxed text-white">
            {visual.code}
          </pre>
        </div>
      )}

      {visual.columns && visual.columns.length > 0 && visual.rows && visual.rows.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-[#E2DFD7]">
          <table className="w-full border-collapse text-left text-xs">
            <thead className="bg-[#F7F6F2] font-semibold text-[#141518]">
              <tr>
                {visual.columns.map((col, idx) => (
                  <th
                    key={idx}
                    className="border-b border-[#E2DFD7] px-3 py-2 font-bold text-[#141518]"
                  >
                    {col}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visual.rows.map((row, rIdx) => (
                <tr key={rIdx} className="even:bg-[#FAF9F6]">
                  {visual.columns!.map((_, cIdx) => (
                    <td
                      key={cIdx}
                      className="border-t border-[#E2DFD7] px-3 py-2 font-mono text-[12px] text-[#141518]"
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
              className="rounded-xl border border-[#FECDD3] bg-[#FFF8F8] px-3.5 py-2.5"
            >
              <div className="text-xs font-extrabold text-[#9F1239]">
                {idx + 1}. {pit.title}
              </div>
              {pit.detail && (
                <p className="mt-1 text-xs leading-relaxed text-[#52555E]">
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
  const activeSpeechMessageId = useWorkspaceStore((s) => s.activeSpeechMessageId);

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
  const isThisPaused = activeSpeechMessageId === message.id && speechStatus === "paused";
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
      {/* Header Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#ECE9E2] pb-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-extrabold tracking-tight text-[#141518]">
              {plan.lesson_title}
            </h3>
            <span className="rounded-full border border-[#C7D7FE] bg-[#EEF3FE] px-2.5 py-0.5 font-mono text-[10px] font-bold text-[#1D4ED8]">
              {plan.active_subtopic}
            </span>
          </div>
          {!viewAll && (
            <div className="mt-1 font-mono text-[11px] font-semibold text-[#5F626B]">
              Beat {activeIndex + 1} / {totalBeats} · {activeBeat.title}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setAutoAdvanceBeats(!autoAdvanceBeats)}
            aria-pressed={autoAdvanceBeats}
            className={`cursor-pointer rounded-lg border px-2.5 py-1 font-mono text-[10px] font-bold transition-colors ${
              autoAdvanceBeats
                ? "border-[#BBF7D0] bg-[#ECFDF5] text-[#047857]"
                : "border-[#E2DFD7] bg-[#F7F6F2] text-[#52555E]"
            }`}
          >
            Auto-Advance: {autoAdvanceBeats ? "ON" : "OFF"}
          </button>
          <button
            type="button"
            onClick={() => setViewAll((prev) => !prev)}
            className={`inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2.5 py-1 font-mono text-[10px] font-bold transition-colors ${
              viewAll
                ? "border-[#141518] bg-[#141518] text-white"
                : "border-[#E2DFD7] bg-[#F7F6F2] text-[#141518] hover:bg-[#ECE9E1]"
            }`}
          >
            {viewAll ? (
              <>
                <Layers className="h-3 w-3" />
                Guided Mode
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

      {/* Step Indicator Pills */}
      {!viewAll && (
        <div className="flex flex-wrap gap-1.5">
          {plan.beats.map((b, idx) => (
            <button
              key={b.id}
              type="button"
              onClick={() => selectLessonBeat(message.id, idx, { autoPlay: true })}
              className={`cursor-pointer rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                idx === activeIndex
                  ? "border-[#E04F33] bg-[#FDF1EE] text-[#E04F33]"
                  : "border-[#E2DFD7] bg-[#FAF9F6] text-[#52555E] hover:border-[#CFCBC0]"
              }`}
            >
              {idx + 1}. {b.title}
            </button>
          ))}
        </div>
      )}

      {/* Visual Whiteboard Stage */}
      {viewAll ? (
        <div className="space-y-6">
          {plan.beats.map((b, idx) => (
            <div
              key={b.id}
              className="rounded-xl border border-[#ECE9E1] bg-[#FAF9F6] p-4"
            >
              <div className="mb-2 flex items-center justify-between">
                <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F626B]">
                  Beat {idx + 1} · {b.title}
                </span>
                <button
                  type="button"
                  onClick={() => selectLessonBeat(message.id, idx, { autoPlay: true })}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#E2DFD7] bg-white px-2 py-0.5 font-mono text-[10px] font-bold text-[#1D4ED8] hover:bg-[#EEF3FE]"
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

      {/* Beat Controls Bar */}
      {!viewAll && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#ECE9E2] pt-3">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={activeIndex === 0}
              onClick={() =>
                selectLessonBeat(message.id, Math.max(0, activeIndex - 1), {
                  autoPlay: true,
                })
              }
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] px-2.5 py-1.5 text-xs font-bold text-[#141518] hover:bg-[#ECE9E1] disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Previous
            </button>
            <button
              type="button"
              onClick={handlePlayPause}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#1D4ED8] px-3 py-1.5 text-xs font-bold text-white hover:bg-[#1E40AF]"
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
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] px-2.5 py-1.5 text-xs font-bold text-[#141518] hover:bg-[#ECE9E1] disabled:cursor-not-allowed disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>

          <button
            type="button"
            onClick={() => setShowScript((prev) => !prev)}
            className="cursor-pointer rounded-lg border border-[#E2DFD7] bg-white px-2.5 py-1 font-mono text-[10px] font-bold text-[#52555E] hover:border-[#C7D7FE] hover:text-[#1D4ED8]"
          >
            {showScript ? "Hide Speech Script" : "Speech Script"}
          </button>
        </div>
      )}

      {showScript && activeBeat.speech && (
        <div className="rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] px-3.5 py-2.5 text-xs leading-relaxed text-[#52555E]">
          <div className="mb-1 font-mono text-[10px] font-bold uppercase tracking-wider text-[#717580]">
            Beat {activeIndex + 1} Spoken Narration
          </div>
          <p>{activeBeat.speech}</p>
        </div>
      )}

      {/* Grounded Check-In on Final Beat (or in View All Mode) */}
      {(viewAll || activeIndex === totalBeats - 1) && plan.check_in && (
        <div className="rounded-xl border border-[#C7D7FE] bg-[#F7FAFF] p-3.5">
          <div className="flex items-start gap-2 text-xs font-semibold text-[#141518]">
            <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#1D4ED8]" />
            <span>{plan.check_in.question}</span>
          </div>
          {plan.check_in.suggested_replies && plan.check_in.suggested_replies.length > 0 && (
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {plan.check_in.suggested_replies.slice(0, 3).map((reply) => (
                <button
                  key={reply}
                  type="button"
                  onClick={() => onSendReply(reply)}
                  className="cursor-pointer rounded-full border border-[#C7D7FE] bg-white px-3 py-1 text-[11px] font-semibold text-[#1D4ED8] transition-colors hover:border-[#1D4ED8] hover:bg-[#EEF3FE]"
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
