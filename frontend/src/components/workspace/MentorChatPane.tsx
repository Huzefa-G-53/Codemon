"use client";

import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  ArrowRight,
  Bot,
  ChevronsLeft,
  ChevronsRight,
  Code2,
  Loader2,
  Send,
  Sparkles,
} from "lucide-react";
import {
  formatMMSS,
  getActiveCodeKey,
  useWorkspaceStore,
} from "@/store/useWorkspaceStore";
import type { Language, MentorMode, WorkspaceStage } from "@/types/workspace";

const TEACH_QUICK_PROMPTS = [
  "Teach me from scratch",
  "Show memory / stack diagram",
  "Common pitfalls to avoid",
];

const COACH_QUICK_PROMPTS = [
  "Explain my error",
  "Give a Socratic hint",
  "Trace with example",
];

interface MessageSegment {
  kind: "text" | "code";
  content: string;
  langLabel?: string;
  normalizedLang?: Language;
  code?: string;
  closed?: boolean;
}

function normalizeFenceLang(raw: string): Language | undefined {
  const lower = raw.trim().toLowerCase();
  if (lower === "c" || lower === "c17" || lower === "cpp") return "c";
  if (lower === "python" || lower === "py") return "python";
  return undefined;
}

function parseMessageSegments(text: string): MessageSegment[] {
  const segments: MessageSegment[] = [];
  const fenceRegex = /```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = fenceRegex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      segments.push({
        kind: "text",
        content: text.slice(lastIndex, match.index),
      });
    }
    const rawLang = match[1] || "code";
    segments.push({
      kind: "code",
      content: match[0],
      langLabel: rawLang,
      normalizedLang: normalizeFenceLang(rawLang),
      code: match[2].replace(/\n$/, ""),
      closed: true,
    });
    lastIndex = fenceRegex.lastIndex;
  }

  if (lastIndex < text.length) {
    const remainder = text.slice(lastIndex);
    const openFenceIdx = remainder.indexOf("```");
    if (openFenceIdx !== -1) {
      if (openFenceIdx > 0) {
        segments.push({
          kind: "text",
          content: remainder.slice(0, openFenceIdx),
        });
      }
      const afterTicks = remainder.slice(openFenceIdx + 3);
      const nlIdx = afterTicks.indexOf("\n");
      const rawLang =
        nlIdx === -1 ? afterTicks.trim() : afterTicks.slice(0, nlIdx).trim();
      const codeBody = nlIdx === -1 ? "" : afterTicks.slice(nlIdx + 1);
      segments.push({
        kind: "code",
        content: remainder.slice(openFenceIdx),
        langLabel: rawLang || "code",
        normalizedLang: normalizeFenceLang(rawLang),
        code: codeBody,
        closed: false,
      });
    } else {
      segments.push({ kind: "text", content: remainder });
    }
  }

  return segments;
}

function renderRichMessage(
  text: string,
  onOpenInEditor: (code: string, lang?: Language) => void,
) {
  const segments = parseMessageSegments(text);
  return segments.map((seg, idx) => {
    if (seg.kind === "text") {
      return (
        <div key={idx} className="space-y-2 break-words text-[14.5px] leading-[1.65] text-[#141518]">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              h1: ({ children }) => (
                <h1 className="mt-3 mb-1 text-base font-extrabold tracking-tight text-[#141518]">
                  {children}
                </h1>
              ),
              h2: ({ children }) => (
                <h2 className="mt-3 mb-1 text-sm font-bold tracking-tight text-[#141518]">
                  {children}
                </h2>
              ),
              h3: ({ children }) => (
                <h3 className="mt-3 mb-1 text-[13.5px] font-bold text-[#141518]">
                  {children}
                </h3>
              ),
              h4: ({ children }) => (
                <h4 className="mt-2 mb-0.5 text-xs font-bold uppercase tracking-wider text-[#52555E]">
                  {children}
                </h4>
              ),
              p: ({ children }) => (
                <p className="leading-[1.65] text-[#141518]">{children}</p>
              ),
              strong: ({ children }) => (
                <strong className="font-bold text-[#141518]">{children}</strong>
              ),
              em: ({ children }) => (
                <em className="italic text-[#52555E]">{children}</em>
              ),
              ul: ({ children }) => (
                <ul className="my-1.5 ml-5 list-disc space-y-1 text-[#141518]">
                  {children}
                </ul>
              ),
              ol: ({ children }) => (
                <ol className="my-1.5 ml-5 list-decimal space-y-1 text-[#141518]">
                  {children}
                </ol>
              ),
              li: ({ children }) => <li className="leading-[1.6]">{children}</li>,
              code: ({ children }) => (
                <code className="rounded bg-[#F1EFEA] px-1.5 py-0.5 font-mono text-[13px] text-[#E04F33]">
                  {children}
                </code>
              ),
              hr: () => <hr className="my-3 border-[#E4E1D8]" />,
              blockquote: ({ children }) => (
                <blockquote className="my-2 border-l-2 border-[#1D4ED8] bg-[#EEF3FE]/50 py-1 pl-3 text-[#52555E]">
                  {children}
                </blockquote>
              ),
              table: ({ children }) => (
                <div className="my-3 overflow-x-auto rounded-lg border border-[#E4E1D8]">
                  <table className="w-full border-collapse text-left text-xs">
                    {children}
                  </table>
                </div>
              ),
              thead: ({ children }) => (
                <thead className="bg-[#F1EFEA] font-semibold text-[#141518]">
                  {children}
                </thead>
              ),
              th: ({ children }) => (
                <th className="border-b border-[#E4E1D8] px-3 py-2 font-semibold">
                  {children}
                </th>
              ),
              td: ({ children }) => (
                <td className="border-t border-[#E4E1D8] px-3 py-2 text-[#141518]">
                  {children}
                </td>
              ),
            }}
          >
            {seg.content}
          </ReactMarkdown>
        </div>
      );
    }

    return (
      <div
        key={idx}
        className="my-4 overflow-hidden rounded-lg border border-[#2A2D36] bg-[#16181D]"
      >
        <div className="flex items-center justify-between border-b border-[#2A2D36] bg-[#111317] px-3 py-1.5 text-[11px]">
          <span className="font-mono uppercase tracking-wider text-[#8A8D96]">
            {seg.langLabel}
          </span>
          {seg.closed && (
            <button
              type="button"
              onClick={() => onOpenInEditor(seg.code ?? "", seg.normalizedLang)}
              className="inline-flex items-center gap-1 rounded border border-[#E04F33]/40 bg-[#E04F33]/15 px-2.5 py-0.5 font-medium text-[#FDF1EE] transition-colors hover:bg-[#E04F33]"
            >
              <Code2 className="h-3 w-3" />
              Open in editor ↗
            </button>
          )}
        </div>
        <pre className="overflow-x-auto p-3 font-mono text-[12.5px] leading-relaxed text-white">
          {seg.code}
        </pre>
      </div>
    );
  });
}

interface MentorChatPaneProps {
  isCollapsed?: boolean;
  onToggleCollapse?: () => void;
}

export function MentorChatPane({
  isCollapsed = false,
  onToggleCollapse,
}: MentorChatPaneProps) {
  const [input, setInput] = useState("");
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const language = useWorkspaceStore((s) => s.language);
  const codeByKey = useWorkspaceStore((s) => s.codeByKey);
  const videoTimestampSec = useWorkspaceStore((s) => s.videoTimestampSec);
  const messages = useWorkspaceStore((s) => s.messages);
  const isStreamingChat = useWorkspaceStore((s) => s.isStreamingChat);
  const streamingBuffer = useWorkspaceStore((s) => s.streamingBuffer);
  const sendMentorMessage = useWorkspaceStore((s) => s.sendMentorMessage);
  const loadExampleIntoEditor = useWorkspaceStore(
    (s) => s.loadExampleIntoEditor,
  );
  const setStage = useWorkspaceStore((s) => s.setStage);

  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
  const activeMode: MentorMode = stage === "learn" ? "teach" : "coach";

  const codeKey = getActiveCodeKey(
    stage,
    conceptSlug,
    activeQuestionId,
    language,
  );
  const currentCode = codeByKey[codeKey] ?? "";
  const lineCount = currentCode ? currentCode.split("\n").length : 0;

  useEffect(() => {
    const el = scrollRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [messages, streamingBuffer]);

  const handleSend = async (promptText?: string) => {
    const msg = (promptText ?? input).trim();
    if (!msg || isStreamingChat) return;
    if (!promptText) {
      setInput("");
    }
    await sendMentorMessage(msg);
  };

  // Collapsed Coach Rail in Practice Mode
  if (stage === "practice" && isCollapsed) {
    return (
      <section className="flex h-full w-full flex-col items-center border-l-[1.5px] border-[#E4E1D8] bg-[#FFFFFF] py-3">
        <button
          type="button"
          onClick={onToggleCollapse}
          title="Expand Socratic AI Coach"
          className="flex flex-col items-center gap-3 rounded-lg p-1.5 text-[#52555E] transition-colors hover:bg-[#F1EFEA] hover:text-[#141518]"
        >
          <ChevronsLeft className="h-4 w-4 text-[#15803D]" />
          <span
            className="font-mono text-[11px] font-semibold uppercase tracking-widest text-[#15803D]"
            style={{ writingMode: "vertical-rl" }}
          >
            Coach Mode
          </span>
        </button>
      </section>
    );
  }

  const hasTeachMessages = messages.some(
    (m) => m.mode === "teach" && !m.isNotice,
  );

  // STAGE 1: LEARN MODE — Spacious Editorial AI Lesson Stream
  if (stage === "learn") {
    return (
      <section className="flex h-full flex-col overflow-hidden bg-[#F8F7F4]">
        {/* Slim Context Header */}
        <div className="flex h-11 shrink-0 items-center justify-between border-b border-[#E4E1D8] bg-[#FFFFFF] px-6">
          <div className="flex items-center gap-2.5">
            <Bot className="h-4 w-4 text-[#1D4ED8]" />
            <span className="text-xs font-bold text-[#141518]">
              Adaptive AI Mentor
            </span>
            <span className="rounded-full border border-[#C7D7FE] bg-[#EEF3FE] px-2.5 py-0.5 text-[11px] font-semibold text-[#1D4ED8]">
              Teach Mode
            </span>
          </div>

          <span className="tabular-metrics hidden font-mono text-[11px] text-[#8A8D96] sm:inline">
            Sees: Video {formatMMSS(videoTimestampSec)} · Scratchpad {lineCount}L
          </span>
        </div>

        {/* Scrollable Editorial Reading Container */}
        <div ref={scrollRef} className="flex-1 overflow-y-auto px-6 py-6">
          <div className="mx-auto max-w-[66ch] space-y-5">
            {!hasTeachMessages && !isStreamingChat && (
              <div className="atelier-card p-6">
                <div className="flex items-center gap-2 font-mono text-[11px] font-semibold uppercase tracking-wider text-[#1D4ED8]">
                  <Sparkles className="h-3.5 w-3.5" />
                  Personalized Chapter Lesson
                </div>
                <h3 className="mt-2 text-lg font-extrabold tracking-tight text-[#141518]">
                  Ready for a guided walkthrough?
                </h3>
                <p className="mt-1.5 text-[14.5px] leading-relaxed text-[#52555E]">
                  Your mentor adapts this 5-section lesson to your cross-concept
                  mastery, recurring compiler faults, and open conceptual doubts.
                </p>

                <div className="mt-5">
                  <button
                    type="button"
                    disabled={isStreamingChat}
                    onClick={() =>
                      void handleSend(
                        "Teach me this topic clearly with a mental model, worked example, and common pitfalls.",
                      )
                    }
                    className="atelier-btn-primary inline-flex items-center gap-2 rounded-lg px-5 py-2.5 text-sm"
                  >
                    <Sparkles className="h-4 w-4" />
                    Teach Me This Topic (Personalized)
                  </button>
                </div>

                <div className="mt-4 flex flex-wrap gap-2 border-t border-[#E4E1D8] pt-4">
                  {TEACH_QUICK_PROMPTS.map((q) => (
                    <button
                      key={q}
                      type="button"
                      onClick={() => void handleSend(q)}
                      className="rounded-full border border-[#E4E1D8] bg-[#F1EFEA] px-3 py-1 text-xs font-medium text-[#141518] transition-colors hover:border-[#C7D7FE] hover:bg-[#EEF3FE] hover:text-[#1D4ED8]"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((msg) => {
              if (msg.isNotice) {
                return (
                  <div
                    key={msg.id}
                    className="rounded-lg border border-[#E4E1D8] bg-[#F1EFEA] px-3.5 py-2 text-center text-xs text-[#52555E]"
                  >
                    {msg.content}
                  </div>
                );
              }

              if (msg.role === "user") {
                return (
                  <div key={msg.id} className="flex justify-end">
                    <div className="max-w-[82%] rounded-xl border border-[#C7D7FE] bg-[#EEF3FE] px-4 py-2.5 text-[14px] font-medium text-[#141518]">
                      {msg.content}
                    </div>
                  </div>
                );
              }

              return (
                <article key={msg.id} className="atelier-card p-6">
                  {renderRichMessage(msg.content, loadExampleIntoEditor)}
                </article>
              );
            })}

            {isStreamingChat && (
              <article className="atelier-card p-6">
                {streamingBuffer ? (
                  renderRichMessage(streamingBuffer, loadExampleIntoEditor)
                ) : (
                  <div className="flex items-center gap-2 text-xs text-[#52555E]">
                    <Loader2 className="h-4 w-4 animate-spin text-[#1D4ED8]" />
                    Preparing personalized lesson...
                  </div>
                )}
              </article>
            )}
          </div>
        </div>

        {/* Sticky Bottom Composer */}
        <div className="shrink-0 border-t border-[#E4E1D8] bg-[#FFFFFF] px-6 py-3.5">
          <div className="mx-auto max-w-[66ch]">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleSend();
              }}
              className="flex items-center gap-2 rounded-xl border-[1.5px] border-[#E4E1D8] bg-[#F8F7F4] px-3 py-2 focus-within:border-[#1D4ED8]"
            >
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask a conceptual question or answer the check-in..."
                className="flex-1 bg-transparent text-sm text-[#141518] placeholder:text-[#8A8D96] focus:outline-none"
              />
              <button
                type="submit"
                disabled={isStreamingChat || !input.trim()}
                className="atelier-btn-primary inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs disabled:opacity-50"
              >
                {isStreamingChat ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Send className="h-3.5 w-3.5" />
                )}
                Send
              </button>
            </form>

            <div className="mt-2 flex items-center justify-between text-xs text-[#8A8D96]">
              <span>
                Mode:{" "}
                <strong className="font-semibold text-[#1D4ED8]">
                  Teach Mode
                </strong>{" "}
                · Direct explanations &amp; examples
              </span>
              <button
                type="button"
                onClick={() => setStage("practice")}
                className="inline-flex items-center gap-1 font-semibold text-[#15803D] hover:underline"
              >
                Start Practice Problems
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>
      </section>
    );
  }

  // STAGE 2: PRACTICE MODE — Compact Socratic AI Coach Column
  return (
    <section className="flex h-full flex-col overflow-hidden border-l-[1.5px] border-[#E4E1D8] bg-[#FFFFFF]">
      {/* Header */}
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-[#E4E1D8] px-3.5">
        <div className="flex items-center gap-2">
          <span className="rounded-full border border-[#BBF7D0] bg-[#ECFDF3] px-2.5 py-0.5 text-[11px] font-semibold text-[#15803D]">
            Coach Mode
          </span>
          <span className="font-mono text-[10px] text-[#8A8D96]">
            {activeMode === "coach" ? "Socratic" : "Teach"}
          </span>
        </div>

        {onToggleCollapse && (
          <button
            type="button"
            onClick={onToggleCollapse}
            title="Collapse Coach panel"
            className="rounded p-1 text-[#52555E] transition-colors hover:bg-[#F1EFEA] hover:text-[#141518]"
          >
            <ChevronsRight className="h-4 w-4" />
          </button>
        )}
      </div>

      {/* Quick Action Chips */}
      <div className="flex shrink-0 flex-wrap gap-1.5 border-b border-[#E4E1D8] bg-[#F8F7F4] px-3 py-2">
        {COACH_QUICK_PROMPTS.map((q) => (
          <button
            key={q}
            type="button"
            disabled={isStreamingChat}
            onClick={() => void handleSend(q)}
            className="rounded-full border border-[#E4E1D8] bg-[#FFFFFF] px-2.5 py-1 text-[11px] font-medium text-[#141518] transition-colors hover:border-[#BBF7D0] hover:bg-[#ECFDF3] hover:text-[#15803D] disabled:opacity-50"
          >
            {q}
          </button>
        ))}
      </div>

      {/* Message Feed */}
      <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto p-3.5">
        {messages.length === 0 && !isStreamingChat && (
          <div className="rounded-xl border border-[#E4E1D8] bg-[#F8F7F4] p-3.5 text-xs leading-relaxed text-[#52555E]">
            Coach Mode is active. Run your code or ask for a Socratic hint — I
            will guide your debugging without spoiling the solution.
          </div>
        )}

        {messages.map((msg) => {
          if (msg.isNotice) {
            return (
              <div
                key={msg.id}
                className="rounded-lg border border-[#E4E1D8] bg-[#F1EFEA] px-3 py-1.5 text-center text-[11px] text-[#52555E]"
              >
                {msg.content}
              </div>
            );
          }

          if (msg.role === "user") {
            return (
              <div key={msg.id} className="flex justify-end">
                <div className="max-w-[88%] rounded-xl border border-[#BBF7D0] bg-[#ECFDF3] px-3 py-2 text-xs font-medium text-[#141518]">
                  {msg.content}
                </div>
              </div>
            );
          }

          return (
            <div
              key={msg.id}
              className="rounded-xl border border-[#E4E1D8] bg-[#F8F7F4] p-3.5 text-xs"
            >
              {renderRichMessage(msg.content, loadExampleIntoEditor)}
            </div>
          );
        })}

        {isStreamingChat && (
          <div className="rounded-xl border border-[#E4E1D8] bg-[#F8F7F4] p-3.5 text-xs">
            {streamingBuffer ? (
              renderRichMessage(streamingBuffer, loadExampleIntoEditor)
            ) : (
              <div className="flex items-center gap-2 text-[#52555E]">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-[#15803D]" />
                Thinking...
              </div>
            )}
          </div>
        )}
      </div>

      {/* Bottom Input */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void handleSend();
        }}
        className="shrink-0 border-t border-[#E4E1D8] bg-[#FFFFFF] p-3"
      >
        <div className="flex items-center gap-1.5 rounded-xl border-[1.5px] border-[#E4E1D8] bg-[#F8F7F4] px-2.5 py-1.5 focus-within:border-[#15803D]">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask for a hint..."
            className="flex-1 bg-transparent text-xs text-[#141518] placeholder:text-[#8A8D96] focus:outline-none"
          />
          <button
            type="submit"
            disabled={isStreamingChat || !input.trim()}
            className="atelier-btn-forest inline-flex items-center justify-center rounded-lg p-1.5 disabled:opacity-50"
            aria-label="Send message"
          >
            {isStreamingChat ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Send className="h-3.5 w-3.5" />
            )}
          </button>
        </div>
      </form>
    </section>
  );
}
