"use client";

import { Fragment, useEffect, useRef } from "react";
import {
  ArrowRight,
  BookOpen,
  Clock,
  FileCode2,
  GraduationCap,
  PlaySquare,
  Sparkles,
} from "lucide-react";
import { formatMMSS, useWorkspaceStore } from "@/store/useWorkspaceStore";
import type { ConceptType, WorkspaceStage } from "@/types/workspace";

const CONCEPT_TYPE_LABELS: Record<ConceptType, string> = {
  foundational_logic: "Foundational Logic",
  memory_and_pointers: "Memory & Pointers",
  recursive_abstraction: "Recursive Abstraction",
  pointer_data_structures: "Pointer Data Structures",
};

function renderInlineCode(text: string) {
  const parts = text.split(/(`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return (
        <code
          key={idx}
          className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[12px] text-amber-300"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

function renderPromptMarkdown(markdown: string) {
  const lines = markdown.split("\n");
  return lines.map((line, idx) => {
    const trimmed = line.trim();
    if (!trimmed) {
      return <div key={idx} className="h-2" />;
    }
    if (trimmed.startsWith("## ")) {
      return (
        <h3
          key={idx}
          className="mt-3 mb-1.5 text-xs font-semibold uppercase tracking-wider text-indigo-300"
        >
          {trimmed.slice(3)}
        </h3>
      );
    }
    return (
      <p key={idx} className="text-sm leading-relaxed text-slate-300">
        {renderInlineCode(trimmed)}
      </p>
    );
  });
}

export function LectureProblemPane() {
  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const conceptData = useWorkspaceStore((s) => s.conceptData);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const cognitiveState = useWorkspaceStore((s) => s.cognitiveState);
  const isStreamingChat = useWorkspaceStore((s) => s.isStreamingChat);
  const videoTimestampSec = useWorkspaceStore((s) => s.videoTimestampSec);

  const setStage = useWorkspaceStore((s) => s.setStage);
  const setVideoTimestampSec = useWorkspaceStore((s) => s.setVideoTimestampSec);
  const sendMentorMessage = useWorkspaceStore((s) => s.sendMentorMessage);

  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const videoId = conceptData?.youtube_video_id ?? null;
  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";

  useEffect(() => {
    if (!videoId) return;

    const handleMessage = (event: MessageEvent) => {
      if (
        typeof event.origin === "string" &&
        !event.origin.includes("youtube.com") &&
        !event.origin.includes("youtube-nocookie.com")
      ) {
        return;
      }

      try {
        const parsed =
          typeof event.data === "string"
            ? (JSON.parse(event.data) as {
                event?: string;
                info?: { currentTime?: number };
              })
            : (event.data as {
                event?: string;
                info?: { currentTime?: number };
              });

        if (
          parsed &&
          parsed.info &&
          typeof parsed.info.currentTime === "number"
        ) {
          setVideoTimestampSec(parsed.info.currentTime);
        }
      } catch {
        // Ignore unrelated postMessage payloads
      }
    };

    window.addEventListener("message", handleMessage);

    const sendHandshake = () => {
      const win = iframeRef.current?.contentWindow;
      if (!win) return;
      win.postMessage(
        JSON.stringify({ event: "listening" }),
        "https://www.youtube.com",
      );
      win.postMessage(
        JSON.stringify({ event: "command", func: "getCurrentTime", args: [] }),
        "https://www.youtube.com",
      );
    };

    const interval = window.setInterval(sendHandshake, 3000);
    return () => {
      window.removeEventListener("message", handleMessage);
      window.clearInterval(interval);
    };
  }, [videoId, setVideoTimestampSec]);

  const activeQuestion = conceptData?.questions.find(
    (q) => q.id === activeQuestionId,
  );
  const conceptTypeLabel = conceptData?.concept_type
    ? (CONCEPT_TYPE_LABELS[conceptData.concept_type] ?? conceptData.concept_type)
    : "Foundational Logic";
  const isColdStart = (cognitiveState?.valid_attempts_count ?? 0) === 0;

  return (
    <section className="flex h-full flex-col overflow-hidden bg-slate-950">
      {/* Top 2-Stage Switcher Bar */}
      <div className="grid shrink-0 grid-cols-2 gap-1 border-b border-slate-800 bg-slate-900/90 p-2">
        <button
          type="button"
          onClick={() => setStage("learn")}
          className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
            stage === "learn"
              ? "bg-indigo-600 text-white shadow-sm"
              : "text-slate-400 hover:bg-slate-800/80 hover:text-slate-200"
          }`}
        >
          <GraduationCap className="h-3.5 w-3.5" />
          1. Learn Topic
        </button>
        <button
          type="button"
          onClick={() => setStage("practice")}
          className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
            stage === "practice"
              ? "bg-emerald-600 text-white shadow-sm"
              : "text-slate-400 hover:bg-slate-800/80 hover:text-slate-200"
          }`}
        >
          <FileCode2 className="h-3.5 w-3.5" />
          2. Practice Problems
        </button>
      </div>

      {stage === "learn" ? (
        <div className="flex-1 space-y-4 overflow-y-auto p-4">
          {/* Concept Header & Badges */}
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full border border-indigo-500/30 bg-indigo-500/10 px-2.5 py-0.5 text-[11px] font-medium text-indigo-300">
                {conceptTypeLabel}
              </span>
              {isColdStart && (
                <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-0.5 text-[11px] text-slate-400">
                  No history yet — lessons adapt as you practice
                </span>
              )}
            </div>
            <h2 className="text-lg font-semibold tracking-tight text-white">
              {conceptData?.title ?? "Concept Overview"}
            </h2>
          </div>

          {/* Video Lecture Embed or Placeholder */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3">
            <div className="mb-2 flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-medium text-slate-300">
                <PlaySquare className="h-3.5 w-3.5 text-rose-400" />
                <span className="truncate">
                  {conceptData?.video_title ?? "Concept Lecture"}
                </span>
              </div>
              <span className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-900 px-2 py-0.5 font-mono text-[11px] text-slate-300">
                <Clock className="h-3 w-3 text-indigo-400" />
                Watching @ {formatMMSS(videoTimestampSec)}
              </span>
            </div>

            {videoId ? (
              <div className="aspect-video w-full overflow-hidden rounded-lg border border-slate-800 bg-black">
                <iframe
                  ref={iframeRef}
                  src={`https://www.youtube.com/embed/${videoId}?enablejsapi=1`}
                  title={conceptData?.video_title ?? "Codemon Lecture"}
                  className="h-full w-full"
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                  allowFullScreen
                />
              </div>
            ) : (
              <div className="flex aspect-video w-full flex-col items-center justify-center rounded-lg border border-dashed border-slate-800 bg-slate-950/60 px-4 text-center">
                <PlaySquare className="h-7 w-7 text-slate-600" />
                <p className="mt-2 text-xs font-medium text-slate-300">
                  {conceptData?.title ?? "Concept"} — Lecture Video Slot
                </p>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  No verified YouTube video ID attached yet. Use the overview
                  and Teach-First mentor below.
                </p>
              </div>
            )}
          </div>

          {/* Curated Concept Overview Card */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-indigo-300">
              <BookOpen className="h-3.5 w-3.5" />
              Concept Overview
            </div>
            <p className="text-sm leading-relaxed text-slate-200">
              {renderInlineCode(
                conceptData?.overview_md ?? conceptData?.description ?? "",
              )}
            </p>
          </div>

          {/* Primary & Secondary CTAs */}
          <div className="space-y-2.5 pt-1">
            <button
              type="button"
              disabled={isStreamingChat || !conceptData}
              onClick={() =>
                void sendMentorMessage(
                  "Give me a personalized overview and teach me this topic step-by-step based on my learning history.",
                )
              }
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Sparkles className="h-4 w-4" />
              Teach Me This Topic (Personalized)
            </button>

            <button
              type="button"
              onClick={() => setStage("practice")}
              className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-4 py-2 text-xs font-medium text-slate-200 transition hover:border-emerald-500/50 hover:bg-slate-800 hover:text-white"
            >
              Start Practice Problems
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      ) : (
        /* Practice Problems Stage */
        <div className="flex flex-1 flex-col overflow-hidden">
          {videoId && (
            <div className="shrink-0 border-b border-slate-800 bg-slate-900/50 p-3">
              <div className="mb-2 flex items-center justify-between">
                <div className="flex items-center gap-2 text-xs font-medium text-slate-300">
                  <PlaySquare className="h-3.5 w-3.5 text-rose-400" />
                  <span className="truncate">
                    {conceptData?.video_title ?? "Concept Lecture"}
                  </span>
                </div>
                <span className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-900 px-2 py-0.5 font-mono text-[11px] text-slate-300">
                  <Clock className="h-3 w-3 text-indigo-400" />
                  Watching @ {formatMMSS(videoTimestampSec)}
                </span>
              </div>
              <div className="aspect-video w-full overflow-hidden rounded-lg border border-slate-800 bg-black">
                <iframe
                  ref={iframeRef}
                  src={`https://www.youtube.com/embed/${videoId}?enablejsapi=1`}
                  title={conceptData?.video_title ?? "Codemon Lecture"}
                  className="h-full w-full"
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                  allowFullScreen
                />
              </div>
            </div>
          )}

          <div className="flex-1 overflow-y-auto p-4">
            {activeQuestion ? (
              <div>
                <div className="flex items-center justify-between gap-2 border-b border-slate-800 pb-3">
                  <div className="flex items-center gap-2">
                    <FileCode2 className="h-4 w-4 text-emerald-400" />
                    <h2 className="text-base font-semibold text-white">
                      {activeQuestion.title}
                    </h2>
                  </div>
                  <span className="rounded-md border border-slate-800 bg-slate-900 px-2 py-0.5 font-mono text-[11px] text-slate-400">
                    {activeQuestion.time_limit_ms}ms ·{" "}
                    {activeQuestion.memory_limit_mb}MB
                  </span>
                </div>

                <div className="mt-3">
                  {renderPromptMarkdown(activeQuestion.prompt_markdown)}
                </div>

                {activeQuestion.sample_test_cases.length > 0 && (
                  <div className="mt-5 space-y-3">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                      Sample Test Cases
                    </h3>
                    {activeQuestion.sample_test_cases.map((tc, i) => (
                      <div
                        key={tc.index}
                        className="rounded-xl border border-slate-800 bg-slate-900/70 p-3"
                      >
                        <div className="mb-2 text-xs font-medium text-slate-300">
                          Sample #{i + 1}
                        </div>
                        <div className="grid gap-2 sm:grid-cols-2">
                          <div>
                            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                              Input
                            </div>
                            <pre className="overflow-x-auto rounded-md border border-slate-800 bg-slate-950 p-2 font-mono text-xs text-slate-200">
                              {tc.stdin || "(empty)"}
                            </pre>
                          </div>
                          <div>
                            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                              Expected Output
                            </div>
                            <pre className="overflow-x-auto rounded-md border border-slate-800 bg-slate-950 p-2 font-mono text-xs text-emerald-300">
                              {tc.expected_stdout || "(empty)"}
                            </pre>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <div className="text-sm text-slate-500">
                Select a question from the header to view its specification.
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
