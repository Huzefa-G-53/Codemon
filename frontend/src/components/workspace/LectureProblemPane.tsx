"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import Editor from "@monaco-editor/react";
import {
  ChevronDown,
  ChevronUp,
  Code2,
  Copy,
  Check,
  Link2,
  Loader2,
  Play,
  PlaySquare,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { resolveAssetUrl } from "@/lib/api";
import {
  formatMMSS,
  getActiveCodeKey,
  useWorkspaceStore,
} from "@/store/useWorkspaceStore";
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
          className="rounded bg-[#F1EFEA] px-1.5 py-0.5 font-mono text-[13px] text-[#E04F33]"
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
      return <div key={idx} className="h-2.5" />;
    }
    if (trimmed.startsWith("## ")) {
      return (
        <h3
          key={idx}
          className="mt-4 mb-1.5 font-mono text-[11px] font-bold uppercase tracking-wider text-[#52555E]"
        >
          {trimmed.slice(3)}
        </h3>
      );
    }
    if (trimmed.startsWith("### ")) {
      return (
        <h4 key={idx} className="mt-3 mb-1 text-sm font-bold text-[#141518]">
          {trimmed.slice(4)}
        </h4>
      );
    }
    return (
      <p key={idx} className="text-[14px] leading-[1.65] text-[#141518]">
        {renderInlineCode(trimmed)}
      </p>
    );
  });
}

export function LectureProblemPane() {
  const [showVideoPicker, setShowVideoPicker] = useState(false);
  const [pickerTab, setPickerTab] = useState<"youtube" | "upload">("youtube");
  const [ytUrl, setYtUrl] = useState("");
  const [videoTitleInput, setVideoTitleInput] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const conceptData = useWorkspaceStore((s) => s.conceptData);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const language = useWorkspaceStore((s) => s.language);
  const codeByKey = useWorkspaceStore((s) => s.codeByKey);
  const isScratchpadOpen = useWorkspaceStore((s) => s.isScratchpadOpen);
  const isRunning = useWorkspaceStore((s) => s.isRunning);
  const lastExecution = useWorkspaceStore((s) => s.lastExecution);
  const isUpdatingVideo = useWorkspaceStore((s) => s.isUpdatingVideo);
  const videoTimestampSec = useWorkspaceStore((s) => s.videoTimestampSec);

  const selectQuestion = useWorkspaceStore((s) => s.selectQuestion);
  const updateCode = useWorkspaceStore((s) => s.updateCode);
  const setScratchpadOpen = useWorkspaceStore((s) => s.setScratchpadOpen);
  const runScratchpad = useWorkspaceStore((s) => s.runScratchpad);
  const setVideoTimestampSec = useWorkspaceStore((s) => s.setVideoTimestampSec);
  const attachYoutubeVideo = useWorkspaceStore((s) => s.attachYoutubeVideo);
  const uploadVideoFile = useWorkspaceStore((s) => s.uploadVideoFile);
  const clearConceptVideo = useWorkspaceStore((s) => s.clearConceptVideo);

  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const videoId = conceptData?.youtube_video_id ?? null;
  const localVideoUrl = conceptData?.local_video_url ?? null;
  const hasAnyVideo = Boolean(videoId || localVideoUrl);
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

  const handleSaveYoutube = async () => {
    if (!ytUrl.trim() || isUpdatingVideo) return;
    const ok = await attachYoutubeVideo(ytUrl, videoTitleInput);
    if (ok) {
      setShowVideoPicker(false);
      setYtUrl("");
      setVideoTitleInput("");
    }
  };

  const handleUploadFile = async () => {
    if (!selectedFile || isUpdatingVideo) return;
    const ok = await uploadVideoFile(selectedFile, videoTitleInput);
    if (ok) {
      setShowVideoPicker(false);
      setSelectedFile(null);
      setVideoTitleInput("");
    }
  };

  const handleCopySample = async (idx: number, stdin: string) => {
    try {
      await navigator.clipboard.writeText(stdin);
      setCopiedIdx(idx);
      window.setTimeout(() => setCopiedIdx(null), 1500);
    } catch {
      // Ignore clipboard failures
    }
  };

  // STAGE 2: PRACTICE MODE — Problem Spec + Sample Test Cases
  if (stage === "practice") {
    const activeQuestion = conceptData?.questions.find(
      (q) => q.id === activeQuestionId,
    );

    return (
      <section className="flex h-full flex-col overflow-hidden border-r-[1.5px] border-[#E4E1D8] bg-[#FFFFFF]">
        {/* Q1 / Q2 Tabs */}
        <div className="flex shrink-0 items-center justify-between border-b border-[#E4E1D8] px-4 py-2.5">
          <div className="flex items-center gap-1 rounded-lg border border-[#E4E1D8] bg-[#F1EFEA] p-0.5">
            {conceptData?.questions.map((q, idx) => {
              const isActive = q.id === activeQuestionId;
              return (
                <button
                  key={q.id}
                  type="button"
                  onClick={() => selectQuestion(q.id)}
                  className={`rounded-md px-3 py-1 text-xs font-semibold transition-all ${
                    isActive
                      ? "bg-[#FFFFFF] text-[#15803D] shadow-2xs"
                      : "text-[#52555E] hover:text-[#141518]"
                  }`}
                >
                  Q{idx + 1}
                </button>
              );
            })}
          </div>

          {activeQuestion && (
            <span
              className={`rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-semibold ${
                activeQuestion.difficulty <= 1
                  ? "border-[#BBF7D0] bg-[#ECFDF3] text-[#15803D]"
                  : "border-[#FDE68A] bg-[#FEF7EC] text-[#B45309]"
              }`}
            >
              {activeQuestion.difficulty <= 1 ? "Core" : "Challenge"}
            </span>
          )}
        </div>

        {/* Scrollable Problem Spec */}
        <div className="flex-1 overflow-y-auto px-5 py-5">
          {!activeQuestion ? (
            <div className="text-sm text-[#8A8D96]">
              No practice problems available for this concept.
            </div>
          ) : (
            <div className="space-y-6">
              <div>
                <h2 className="text-lg font-extrabold tracking-tight text-[#141518]">
                  {activeQuestion.title}
                </h2>
                <div className="mt-1 flex items-center gap-2 font-mono text-[11px] text-[#8A8D96]">
                  <span>Time limit: {activeQuestion.time_limit_ms}ms</span>
                  <span>·</span>
                  <span>Memory: {activeQuestion.memory_limit_mb}MB</span>
                </div>
              </div>

              <div className="space-y-1">
                {renderPromptMarkdown(activeQuestion.prompt_markdown)}
              </div>

              {/* Sample Test Cases */}
              {activeQuestion.sample_test_cases.length > 0 && (
                <div className="space-y-3 border-t border-[#E4E1D8] pt-5">
                  <div className="font-mono text-[11px] font-bold uppercase tracking-wider text-[#52555E]">
                    Sample Test Cases
                  </div>

                  {activeQuestion.sample_test_cases.map((tc) => (
                    <div
                      key={tc.index}
                      className="rounded-xl border border-[#E4E1D8] bg-[#F1EFEA] p-3.5"
                    >
                      <div className="mb-2 flex items-center justify-between">
                        <span className="font-mono text-[11px] font-semibold text-[#52555E]">
                          Example #{tc.index + 1}
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            void handleCopySample(tc.index, tc.stdin)
                          }
                          className="inline-flex items-center gap-1 rounded border border-[#E4E1D8] bg-[#FFFFFF] px-2 py-0.5 text-[11px] font-medium text-[#52555E] transition-colors hover:text-[#141518]"
                        >
                          {copiedIdx === tc.index ? (
                            <>
                              <Check className="h-3 w-3 text-[#15803D]" />
                              Copied
                            </>
                          ) : (
                            <>
                              <Copy className="h-3 w-3" />
                              Copy stdin
                            </>
                          )}
                        </button>
                      </div>

                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <div>
                          <div className="mb-1 font-mono text-[10px] uppercase text-[#8A8D96]">
                            Input (stdin)
                          </div>
                          <pre className="overflow-x-auto rounded-lg border border-[#E4E1D8] bg-[#FFFFFF] p-2 font-mono text-xs text-[#141518]">
                            {tc.stdin || "(empty)"}
                          </pre>
                        </div>
                        <div>
                          <div className="mb-1 font-mono text-[10px] uppercase text-[#8A8D96]">
                            Expected Output
                          </div>
                          <pre className="overflow-x-auto rounded-lg border border-[#E4E1D8] bg-[#FFFFFF] p-2 font-mono text-xs text-[#15803D]">
                            {tc.expected_stdout || "(empty)"}
                          </pre>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </section>
    );
  }

  // STAGE 1: LEARN MODE — Lecture Theater + Chapter Brief + Collapsible Scratchpad
  const learnCodeKey = getActiveCodeKey("learn", conceptSlug, activeQuestionId, language);
  const learnCode = codeByKey[learnCodeKey] ?? "";

  return (
    <section className="flex h-full flex-col overflow-hidden border-r-[1.5px] border-[#E4E1D8] bg-[#FFFFFF]">
      {/* 16:9 Video Theater */}
      <div className="relative aspect-video w-full shrink-0 bg-[#16181D]">
        {localVideoUrl ? (
          <video
            key={localVideoUrl}
            src={resolveAssetUrl(localVideoUrl)}
            controls
            onTimeUpdate={(e) => setVideoTimestampSec(e.currentTarget.currentTime)}
            className="h-full w-full bg-[#16181D] object-contain"
          />
        ) : videoId ? (
          <iframe
            ref={iframeRef}
            className="h-full w-full"
            src={`https://www.youtube.com/embed/${videoId}?enablejsapi=1&rel=0`}
            title={conceptData?.video_title ?? "Concept Lecture Video"}
            allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
            allowFullScreen
          />
        ) : (
          <div className="flex h-full flex-col items-center justify-center gap-2.5 p-6 text-center">
            <PlaySquare className="h-7 w-7 text-[#8A8D96]" />
            <div className="text-xs font-medium text-white">
              No lecture video attached to this chapter
            </div>
            <button
              type="button"
              onClick={() => setShowVideoPicker(true)}
              className="atelier-btn-primary inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs"
            >
              <Upload className="h-3.5 w-3.5" />
              Add YouTube Link or Video File
            </button>
          </div>
        )}

        {/* Floating Monospace Timecode Pill */}
        {hasAnyVideo && (
          <div className="pointer-events-none absolute right-2.5 top-2.5 rounded-md bg-[#16181D]/90 px-2.5 py-1 font-mono text-xs text-white">
            {formatMMSS(videoTimestampSec)}
          </div>
        )}
      </div>

      {/* Compact Video Switcher Bar */}
      <div className="relative flex shrink-0 items-center justify-between border-b border-[#E4E1D8] bg-[#F8F7F4] px-4 py-2 text-xs">
        <span className="tabular-metrics truncate font-mono text-[11px] text-[#52555E]">
          {hasAnyVideo
            ? `Watching @ ${formatMMSS(videoTimestampSec)}${
                conceptData?.video_title ? ` · ${conceptData.video_title}` : ""
              }`
            : "Chapter Lecture Slot"}
        </span>

        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={() => setShowVideoPicker((prev) => !prev)}
            className="font-semibold text-[#1D4ED8] hover:underline"
          >
            {hasAnyVideo ? "Change Video" : "Attach Video"}
          </button>
          {hasAnyVideo && (
            <button
              type="button"
              disabled={isUpdatingVideo}
              onClick={() => void clearConceptVideo()}
              title="Remove attached video"
              className="text-[#8A8D96] transition-colors hover:text-[#BE123C]"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        {/* Inline Video Picker Popover */}
        {showVideoPicker && (
          <div className="absolute left-3 right-3 top-full z-30 mt-1.5 rounded-xl border-[1.5px] border-[#E4E1D8] bg-[#FFFFFF] p-4">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-1 rounded-lg border border-[#E4E1D8] bg-[#F1EFEA] p-0.5 text-xs">
                <button
                  type="button"
                  onClick={() => setPickerTab("youtube")}
                  className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium ${
                    pickerTab === "youtube"
                      ? "bg-[#FFFFFF] text-[#141518]"
                      : "text-[#52555E]"
                  }`}
                >
                  <Link2 className="h-3 w-3" />
                  YouTube Link
                </button>
                <button
                  type="button"
                  onClick={() => setPickerTab("upload")}
                  className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium ${
                    pickerTab === "upload"
                      ? "bg-[#FFFFFF] text-[#141518]"
                      : "text-[#52555E]"
                  }`}
                >
                  <Upload className="h-3 w-3" />
                  Upload File
                </button>
              </div>
              <button
                type="button"
                onClick={() => setShowVideoPicker(false)}
                className="rounded p-1 text-[#8A8D96] hover:bg-[#F1EFEA] hover:text-[#141518]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="space-y-2.5">
              <input
                type="text"
                value={videoTitleInput}
                onChange={(e) => setVideoTitleInput(e.target.value)}
                placeholder="Optional video title..."
                className="w-full rounded-lg border border-[#E4E1D8] bg-[#F8F7F4] px-3 py-1.5 text-xs text-[#141518] placeholder:text-[#8A8D96] focus:border-[#1D4ED8] focus:outline-none"
              />

              {pickerTab === "youtube" ? (
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={ytUrl}
                    onChange={(e) => setYtUrl(e.target.value)}
                    placeholder="Paste YouTube URL or 11-char ID..."
                    className="flex-1 rounded-lg border border-[#E4E1D8] bg-[#F8F7F4] px-3 py-1.5 text-xs text-[#141518] placeholder:text-[#8A8D96] focus:border-[#1D4ED8] focus:outline-none"
                  />
                  <button
                    type="button"
                    disabled={isUpdatingVideo || !ytUrl.trim()}
                    onClick={() => void handleSaveYoutube()}
                    className="atelier-btn-primary rounded-lg px-3 py-1.5 text-xs disabled:opacity-60"
                  >
                    {isUpdatingVideo ? "Saving..." : "Save"}
                  </button>
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="file"
                    accept="video/mp4,video/webm,video/ogg,video/quicktime,.mp4,.webm,.mov,.mkv"
                    onChange={(e) =>
                      setSelectedFile(e.target.files?.[0] ?? null)
                    }
                    className="flex-1 text-xs text-[#52555E] file:mr-2 file:rounded-md file:border file:border-[#E4E1D8] file:bg-[#F1EFEA] file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-[#141518]"
                  />
                  <button
                    type="button"
                    disabled={isUpdatingVideo || !selectedFile}
                    onClick={() => void handleUploadFile()}
                    className="atelier-btn-primary rounded-lg px-3 py-1.5 text-xs disabled:opacity-60"
                  >
                    {isUpdatingVideo ? "Uploading..." : "Upload"}
                  </button>
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Scrollable Middle Area: Chapter Brief */}
      <div className="flex-1 overflow-y-auto px-5 py-5">
        {conceptData && (
          <div>
            <div className="inline-flex items-center rounded-full border border-[#E4E1D8] bg-[#F1EFEA] px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#52555E]">
              {CONCEPT_TYPE_LABELS[conceptData.concept_type] ??
                conceptData.concept_type}
            </div>
            <h2 className="mt-2.5 text-base font-extrabold tracking-tight text-[#141518]">
              Chapter Brief
            </h2>
            <p className="mt-2 text-[15px] leading-[1.65] text-[#52555E]">
              {conceptData.overview_md || conceptData.description}
            </p>
          </div>
        )}
      </div>

      {/* Collapsible Bottom Scratchpad Drawer */}
      {!isScratchpadOpen ? (
        <button
          type="button"
          onClick={() => setScratchpadOpen(true)}
          className="flex h-10 w-full shrink-0 cursor-pointer items-center justify-between border-t border-[#E4E1D8] bg-[#F1EFEA] px-4 text-xs transition-colors hover:bg-[#EAE6DD]"
        >
          <span className="flex items-center gap-2 font-medium text-[#141518]">
            <Code2 className="h-3.5 w-3.5 text-[#E04F33]" />
            Live C17 / Python Scratchpad — Click to test code examples
          </span>
          <span className="inline-flex items-center gap-1 font-mono text-[11px] font-semibold text-[#52555E]">
            Expand
            <ChevronUp className="h-3.5 w-3.5" />
          </span>
        </button>
      ) : (
        <div className="flex h-[46%] shrink-0 flex-col overflow-hidden border-t-[1.5px] border-[#E4E1D8] bg-[#16181D]">
          {/* Drawer Header */}
          <div className="flex shrink-0 items-center justify-between border-b border-[#2A2D36] bg-[#16181D] px-3 py-1.5 text-xs">
            <div className="flex items-center gap-2 font-mono text-[11px] text-[#8A8D96]">
              <span className="h-2 w-2 rounded-full bg-[#E04F33]" />
              <span>Scratchpad · {language === "c" ? "C17" : "Python"}</span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={isRunning}
                onClick={() => void runScratchpad()}
                className="inline-flex items-center gap-1 rounded bg-[#E04F33] px-2.5 py-1 text-[11px] font-semibold text-white transition-colors hover:bg-[#C94126] disabled:opacity-60"
              >
                {isRunning ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <Play className="h-3 w-3" />
                )}
                Run
              </button>
              <button
                type="button"
                onClick={() => setScratchpadOpen(false)}
                className="inline-flex items-center gap-1 rounded px-2 py-1 font-mono text-[11px] text-[#8A8D96] transition-colors hover:bg-[#2A2D36] hover:text-white"
              >
                Collapse
                <ChevronDown className="h-3 w-3" />
              </button>
            </div>
          </div>

          {/* Monaco Editor */}
          <div className="min-h-0 flex-1">
            <Editor
              height="100%"
              theme="vs-dark"
              language={language}
              value={learnCode}
              onChange={(val) => updateCode(val ?? "")}
              options={{
                lineNumbers: "on",
                minimap: { enabled: false },
                fontSize: 13.5,
                automaticLayout: true,
                scrollBeyondLastLine: false,
                tabSize: language === "python" ? 4 : 2,
                padding: { top: 8 },
              }}
            />
          </div>

          {/* Compact Output Strip */}
          <div className="max-h-[96px] shrink-0 overflow-y-auto border-t border-[#2A2D36] bg-[#16181D] px-3 py-2 font-mono text-[11px]">
            {isRunning ? (
              <span className="text-[#8A8D96]">
                Executing in isolated sandbox...
              </span>
            ) : !lastExecution ? (
              <span className="text-[#8A8D96]">
                Output will appear here when you click Run.
              </span>
            ) : (
              <div className="space-y-1">
                {lastExecution.stdout && (
                  <pre className="whitespace-pre-wrap text-[#BBF7D0]">
                    {lastExecution.stdout}
                  </pre>
                )}
                {lastExecution.stderr && (
                  <pre className="whitespace-pre-wrap text-[#FECDD3]">
                    {lastExecution.stderr}
                  </pre>
                )}
                {!lastExecution.stdout && !lastExecution.stderr && (
                  <span className="text-[#8A8D96]">
                    (exited with code {lastExecution.exit_code} in{" "}
                    {lastExecution.runtime_ms}ms)
                  </span>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
