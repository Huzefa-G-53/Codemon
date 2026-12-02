"use client";

import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  Bot,
  Code2,
  Loader2,
  Send,
  Sparkles,
  User as UserIcon,
} from "lucide-react";
import {
  formatMMSS,
  getActiveCodeKey,
  useWorkspaceStore,
} from "@/store/useWorkspaceStore";
import type { Language, MentorMode, WorkspaceStage } from "@/types/workspace";

const TEACH_QUICK_PROMPTS = [
  "Teach me from scratch",
  "Show memory/stack diagram",
  "Common mistakes to avoid",
];

const COACH_QUICK_PROMPTS = [
  "Explain my error",
  "Give me a Socratic hint",
  "Trace with an example",
];

type MessageSegment =
  | { kind: "text"; content: string }
  | {
      kind: "code";
      langLabel: string;
      normalizedLang?: Language;
      code: string;
      closed: boolean;
    };

function normalizeFenceLanguage(rawLang: string): Language | undefined {
  const lower = rawLang.trim().toLowerCase();
  if (lower === "c") return "c";
  if (lower === "python" || lower === "py") return "python";
  return undefined;
}

function parseMessageSegments(text: string): MessageSegment[] {
  const segments: MessageSegment[] = [];
  const fenceRegex = /```([a-zA-Z0-9_-]*)[ \t]*\r?\n([\s\S]*?)```/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = fenceRegex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      segments.push({
        kind: "text",
        content: text.slice(lastIndex, match.index),
      });
    }
    const rawLang = match[1] ?? "";
    segments.push({
      kind: "code",
      langLabel: rawLang.trim() || "code",
      normalizedLang: normalizeFenceLanguage(rawLang),
      code: match[2].replace(/\r?\n$/, ""),
      closed: true,
    });
    lastIndex = fenceRegex.lastIndex;
  }

  const remainder = text.slice(lastIndex);
  if (remainder) {
    const openMatch = remainder.match(/^([\s\S]*?)```([a-zA-Z0-9_-]*)[ \t]*\r?\n([\s\S]*)$/);
    if (openMatch) {
      if (openMatch[1]) {
        segments.push({ kind: "text", content: openMatch[1] });
      }
      const rawLang = openMatch[2] ?? "";
      segments.push({
        kind: "code",
        langLabel: rawLang.trim() || "code",
        normalizedLang: normalizeFenceLanguage(rawLang),
        code: openMatch[3],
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
        <div key={idx} className="space-y-1.5 break-words">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              h1: ({ children }) => (
                <h1 className="mt-2 mb-1 text-sm font-semibold text-white">
                  {children}
                </h1>
              ),
              h2: ({ children }) => (
                <h2 className="mt-2 mb-1 text-xs font-semibold uppercase tracking-wide text-indigo-300">
                  {children}
                </h2>
              ),
              h3: ({ children }) => (
                <h3 className="mt-2 mb-1 text-xs font-semibold text-indigo-200">
                  {children}
                </h3>
              ),
              h4: ({ children }) => (
                <h4 className="mt-1.5 mb-0.5 text-xs font-semibold text-slate-200">
                  {children}
                </h4>
              ),
              p: ({ children }) => (
                <p className="leading-relaxed text-slate-200">{children}</p>
              ),
              strong: ({ children }) => (
                <strong className="font-semibold text-white">{children}</strong>
              ),
              em: ({ children }) => (
                <em className="italic text-slate-300">{children}</em>
              ),
              ul: ({ children }) => (
                <ul className="my-1 ml-4 list-disc space-y-1 text-slate-200">
                  {children}
                </ul>
              ),
              ol: ({ children }) => (
                <ol className="my-1 ml-4 list-decimal space-y-1 text-slate-200">
                  {children}
                </ol>
              ),
              li: ({ children }) => <li className="leading-relaxed">{children}</li>,
              code: ({ children }) => (
                <code className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[11px] text-amber-300">
                  {children}
                </code>
              ),
              hr: () => <hr className="my-2 border-slate-700/80" />,
              blockquote: ({ children }) => (
                <blockquote className="my-1.5 border-l-2 border-indigo-400/60 pl-2.5 text-slate-300">
                  {children}
                </blockquote>
              ),
              table: ({ children }) => (
                <div className="my-2 overflow-x-auto rounded-lg border border-slate-700/80">
                  <table className="w-full border-collapse text-left text-[11px]">
                    {children}
                  </table>
                </div>
              ),
              thead: ({ children }) => (
                <thead className="bg-slate-900/90 text-slate-300">
                  {children}
                </thead>
              ),
              th: ({ children }) => (
                <th className="border-b border-slate-700/80 px-2.5 py-1.5 font-semibold">
                  {children}
                </th>
              ),
              td: ({ children }) => (
                <td className="border-t border-slate-800 px-2.5 py-1.5 text-slate-200">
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
        className="my-2 overflow-hidden rounded-lg border border-slate-700/80 bg-slate-950"
      >
        <div className="flex items-center justify-between border-b border-slate-800 bg-slate-900/90 px-2.5 py-1 text-[10px]">
          <span className="font-mono uppercase tracking-wider text-slate-400">
            {seg.langLabel}
          </span>
          {seg.closed && (
            <button
              type="button"
              onClick={() => onOpenInEditor(seg.code, seg.normalizedLang)}
              className="inline-flex items-center gap-1 rounded border border-indigo-500/40 bg-indigo-500/15 px-2 py-0.5 font-medium text-indigo-200 transition hover:bg-indigo-500/30"
            >
              <Code2 className="h-3 w-3" />
              Open in editor
            </button>
          )}
        </div>
        <pre className="overflow-x-auto p-2.5 font-mono text-[11px] leading-relaxed text-slate-200">
          {seg.code}
        </pre>
      </div>
    );
  });
}

export function MentorChatPane() {
  const [input, setInput] = useState("");
  const endOfMessagesRef = useRef<HTMLDivElement | null>(null);

  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const language = useWorkspaceStore((s) => s.language);
  const codeByKey = useWorkspaceStore((s) => s.codeByKey);
  const lastExecution = useWorkspaceStore((s) => s.lastExecution);
  const videoTimestampSec = useWorkspaceStore((s) => s.videoTimestampSec);
  const cognitiveState = useWorkspaceStore((s) => s.cognitiveState);
  const messages = useWorkspaceStore((s) => s.messages);
  const isStreamingChat = useWorkspaceStore((s) => s.isStreamingChat);
  const streamingBuffer = useWorkspaceStore((s) => s.streamingBuffer);

  const sendMentorMessage = useWorkspaceStore((s) => s.sendMentorMessage);
  const loadExampleIntoEditor = useWorkspaceStore(
    (s) => s.loadExampleIntoEditor,
  );

  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
  const activeMode: MentorMode = stage === "learn" ? "teach" : "coach";
  const visibleMessages = messages.filter((m) => m.mode === activeMode);
  const quickPrompts =
    stage === "learn" ? TEACH_QUICK_PROMPTS : COACH_QUICK_PROMPTS;

  const activeCodeKey = getActiveCodeKey(
    stage,
    conceptSlug,
    activeQuestionId,
    language,
  );
  const currentCode = codeByKey[activeCodeKey] ?? "";
  const codeLines = currentCode ? currentCode.split("\n").length : 0;
  const hasStderr = Boolean(lastExecution?.stderr);

  useEffect(() => {
    endOfMessagesRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [visibleMessages.length, streamingBuffer]);

  const handleSend = () => {
    const trimmed = input.trim();
    if (!trimmed || isStreamingChat) return;
    setInput("");
    void sendMentorMessage(trimmed);
  };

  return (
    <section className="flex h-full flex-col overflow-hidden bg-slate-950">
      {/* Top: Mode Badge & Live Screen-Aware Context Strip */}
      <div className="shrink-0 border-b border-slate-800 bg-slate-900/70 px-3.5 py-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-white">
            <Bot className="h-4 w-4 text-indigo-400" />
            <span>Adaptive AI Mentor</span>
            <span
              className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                stage === "learn"
                  ? "border-indigo-500/40 bg-indigo-500/15 text-indigo-300"
                  : "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
              }`}
            >
              {stage === "learn" ? "Teach Mode" : "Coach Mode"}
            </span>
          </div>
          <span className="inline-flex items-center gap-1 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-2 py-0.5 text-[11px] font-medium text-indigo-300">
            <Sparkles className="h-3 w-3" />
            {cognitiveState?.preferred_pedagogy ?? "analogy_first"}
          </span>
        </div>
        <div className="mt-1.5 flex flex-wrap items-center gap-2 font-mono text-[11px] text-slate-400">
          <span>Code: {codeLines} lines</span>
          <span>•</span>
          <span className={hasStderr ? "text-rose-300" : "text-slate-400"}>
            Stderr: {hasStderr ? "Active" : "None"}
          </span>
          <span>•</span>
          <span>Video: {formatMMSS(videoTimestampSec)}</span>
        </div>
      </div>

      {/* Mode-Specific Quick-Prompt Chips */}
      <div className="flex shrink-0 flex-wrap gap-1.5 border-b border-slate-800/80 bg-slate-900/30 px-3 py-2">
        {quickPrompts.map((prompt) => (
          <button
            key={prompt}
            type="button"
            disabled={isStreamingChat}
            onClick={() => void sendMentorMessage(prompt)}
            className="rounded-full border border-slate-700/80 bg-slate-900 px-2.5 py-1 text-[11px] font-medium text-slate-300 transition hover:border-indigo-500/50 hover:bg-slate-800 hover:text-white disabled:cursor-not-allowed disabled:opacity-50"
          >
            {prompt}
          </button>
        ))}
      </div>

      {/* Message List */}
      <div className="flex-1 space-y-3 overflow-y-auto p-3.5">
        {visibleMessages.length === 0 && !isStreamingChat && (
          <div className="rounded-xl border border-dashed border-slate-800 bg-slate-900/40 p-4 text-xs leading-relaxed text-slate-400">
            {stage === "learn"
              ? 'You are in Teach Mode. Click "Teach Me This Topic (Personalized)" or a quick chip above to explore mental models, diagrams, and runnable examples without risking Q1/Q2 code.'
              : "You are in Coach Mode. Ask about a compiler error or click a Socratic hint chip—the mentor will guide you without giving away the solution."}
          </div>
        )}

        {visibleMessages.map((msg) => {
          if (msg.isNotice) {
            return (
              <div
                key={msg.id}
                className="rounded-lg border border-emerald-500/20 bg-emerald-500/5 px-3 py-2 text-center text-[11px] text-emerald-300"
              >
                {msg.content}
              </div>
            );
          }

          return (
            <div
              key={msg.id}
              className={`flex gap-2.5 ${
                msg.role === "user" ? "justify-end" : "justify-start"
              }`}
            >
              {msg.role === "assistant" && (
                <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-indigo-500/30 bg-indigo-500/15 text-indigo-300">
                  <Bot className="h-3.5 w-3.5" />
                </div>
              )}

              <div
                className={`max-w-[88%] rounded-xl px-3.5 py-2.5 text-xs leading-relaxed ${
                  msg.role === "user"
                    ? "bg-indigo-600 text-white"
                    : "border border-slate-800 bg-slate-900 text-slate-200"
                }`}
              >
                {msg.role === "assistant" && msg.strategyUsed && (
                  <div className="mb-1.5 flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider text-indigo-300">
                    <span>{msg.strategyUsed}</span>
                    {msg.errorTag && (
                      <span className="text-amber-300">· {msg.errorTag}</span>
                    )}
                  </div>
                )}
                {renderRichMessage(msg.content, loadExampleIntoEditor)}
              </div>

              {msg.role === "user" && (
                <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-slate-700 bg-slate-800 text-slate-300">
                  <UserIcon className="h-3.5 w-3.5" />
                </div>
              )}
            </div>
          );
        })}

        {isStreamingChat && (
          <div className="flex justify-start gap-2.5">
            <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-indigo-500/30 bg-indigo-500/15 text-indigo-300">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            </div>
            <div className="max-w-[88%] rounded-xl border border-slate-800 bg-slate-900 px-3.5 py-2.5 text-xs leading-relaxed text-slate-200">
              {streamingBuffer
                ? renderRichMessage(streamingBuffer, loadExampleIntoEditor)
                : "Thinking..."}
            </div>
          </div>
        )}

        <div ref={endOfMessagesRef} />
      </div>

      {/* Bottom: Input Bar */}
      <div className="shrink-0 border-t border-slate-800 bg-slate-900/70 p-3">
        <div className="flex items-end gap-2">
          <textarea
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder={
              stage === "learn"
                ? "Ask a conceptual question or request an example... (Enter to send)"
                : "Ask Codemon about your code or error... (Enter to send)"
            }
            className="flex-1 resize-none rounded-xl border border-slate-800 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
          />
          <button
            type="button"
            disabled={!input.trim() || isStreamingChat}
            onClick={handleSend}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-600 text-white transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isStreamingChat ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Send className="h-4 w-4" />
            )}
          </button>
        </div>
      </div>
    </section>
  );
}
