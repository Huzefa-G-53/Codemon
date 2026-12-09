"use client";

import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  AlertCircle,
  Bot,
  Check,
  ChevronDown,
  ChevronsLeft,
  ChevronsRight,
  Code2,
  Cpu,
  Loader2,
  MessageSquareText,
  Minimize2,
  Pause,
  Play,
  RotateCcw,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { ConceptVisualizer } from "@/components/ui/ConceptVisualizer";
import { LessonBeatDeck } from "@/components/workspace/LessonBeatDeck";
import { resolveConceptDoubt } from "@/lib/api";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import {
  PERSONA_META,
  type ConceptType,
  type Language,
  type MentorMode,
  type MentorPersonaId,
  type WorkspaceStage,
} from "@/types/workspace";

const PERSONA_LIST = Object.values(PERSONA_META);

const CONCEPT_TYPE_LABELS: Record<ConceptType, string> = {
  foundational_logic: "Foundational Logic",
  memory_and_pointers: "Memory & Pointers",
  recursive_abstraction: "Recursive Abstraction",
  pointer_data_structures: "Pointer Data Structures",
};

const STRATEGY_PILL_LABELS: Record<string, string> = {
  visual_trace: "Memory Trace",
  step_trace: "Memory Trace",
  step_by_step_trace: "Memory Trace",
  minimal_counterexample: "Minimal Code",
  minimal_code_example: "Minimal Code",
  analogy: "Analogy",
  analogy_first: "Analogy",
  socratic_question: "Socratic",
  socratic_hint: "Socratic",
  socratic_guided: "Socratic",
};

const TEACH_QUICK_PROMPTS = [
  "Teach me this topic step by step",
  "Compare the key approaches",
  "Walk through common pitfalls",
];

const COACH_QUICK_PROMPTS = [
  "Explain my error",
  "Socratic hint",
  "Trace example",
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
  if (lower === "c" || lower === "c17") return "c";
  if (lower === "cpp" || lower === "c++" || lower === "cxx" || lower === "cpp20") return "cpp";
  if (lower === "java" || lower === "java17") return "java";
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
        <div
          key={idx}
          className="space-y-2 break-words text-[14.5px] leading-[1.65] text-[#141518]"
        >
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
              li: ({ children }) => (
                <li className="leading-[1.6]">{children}</li>
              ),
              code: ({ children }) => (
                <code className="rounded bg-[#F1EFEA] px-1.5 py-0.5 font-mono text-[13px] text-[#E04F33]">
                  {children}
                </code>
              ),
              hr: () => <hr className="my-3 border-[#E2DFD7]" />,
              blockquote: ({ children }) => (
                <blockquote className="my-2 border-l-2 border-[#1D4ED8] bg-[#EEF3FE]/50 py-1 pl-3 text-[#52555E]">
                  {children}
                </blockquote>
              ),
              table: ({ children }) => (
                <div className="my-3 overflow-x-auto rounded-lg border border-[#E2DFD7]">
                  <table className="w-full border-collapse text-left text-xs">
                    {children}
                  </table>
                </div>
              ),
              thead: ({ children }) => (
                <thead className="bg-[#F7F6F2] font-semibold text-[#141518]">
                  {children}
                </thead>
              ),
              th: ({ children }) => (
                <th className="border-b border-[#E2DFD7] px-3 py-2 font-semibold">
                  {children}
                </th>
              ),
              td: ({ children }) => (
                <td className="border-t border-[#E2DFD7] px-3 py-2 text-[#141518]">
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
          <span className="font-mono uppercase tracking-wider text-[#A1A5B0]">
            {seg.langLabel}
          </span>
          {seg.closed && (
            <button
              type="button"
              onClick={() => onOpenInEditor(seg.code ?? "", seg.normalizedLang)}
              className="inline-flex cursor-pointer items-center gap-1 rounded bg-[#272A34] px-2.5 py-1 text-xs font-medium text-white transition-colors hover:bg-[#343846]"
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
  const [resolvedDoubtId, setResolvedDoubtId] = useState<string | null>(null);
  const [isResolvingDoubt, setIsResolvingDoubt] = useState(false);
  const [doubtError, setDoubtError] = useState<string | null>(null);
  const [personaMenuOpen, setPersonaMenuOpen] = useState(false);
  const [openScriptIds, setOpenScriptIds] = useState<Record<string, boolean>>({});
  const personaMenuRef = useRef<HTMLDivElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const searchParams = useSearchParams();

  const doubtId = searchParams.get("doubtId")?.trim() || null;
  const doubtSummary = searchParams.get("doubt")?.trim() || null;
  const showActiveDoubtBanner =
    Boolean(doubtId && doubtSummary) && resolvedDoubtId !== doubtId;

  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const conceptData = useWorkspaceStore((s) => s.conceptData);
  const cognitiveState = useWorkspaceStore((s) => s.cognitiveState);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const isTraceOpen = useWorkspaceStore((s) => s.isTraceOpen);
  const messages = useWorkspaceStore((s) => s.messages);
  const isStreamingChat = useWorkspaceStore((s) => s.isStreamingChat);
  const streamingBuffer = useWorkspaceStore((s) => s.streamingBuffer);
  const isVoiceAutoSpeak = useWorkspaceStore((s) => s.isVoiceAutoSpeak);
  const activePersona = useWorkspaceStore((s) => s.activePersona);
  const speechStatus = useWorkspaceStore((s) => s.speechStatus);
  const speechError = useWorkspaceStore((s) => s.speechError);
  const pendingReplayScript = useWorkspaceStore((s) => s.pendingReplayScript);
  const activeSpeechMessageId = useWorkspaceStore(
    (s) => s.activeSpeechMessageId,
  );
  const speechScriptsByMessageId = useWorkspaceStore(
    (s) => s.speechScriptsByMessageId,
  );
  const speechDirectionByMessageId = useWorkspaceStore(
    (s) => s.speechDirectionByMessageId,
  );

  const toggleTrace = useWorkspaceStore((s) => s.toggleTrace);
  const setTraceOpen = useWorkspaceStore((s) => s.setTraceOpen);
  const sendMentorMessage = useWorkspaceStore((s) => s.sendMentorMessage);
  const loadExampleIntoEditor = useWorkspaceStore(
    (s) => s.loadExampleIntoEditor,
  );
  const setMentorMinimized = useWorkspaceStore((s) => s.setMentorMinimized);
  const setVoiceAutoSpeak = useWorkspaceStore((s) => s.setVoiceAutoSpeak);
  const setMentorPersona = useWorkspaceStore((s) => s.setMentorPersona);
  const speakMessage = useWorkspaceStore((s) => s.speakMessage);
  const pauseSpeech = useWorkspaceStore((s) => s.pauseSpeech);
  const resumeSpeech = useWorkspaceStore((s) => s.resumeSpeech);
  const resumeBlockedPlayback = useWorkspaceStore(
    (s) => s.resumeBlockedPlayback,
  );
  const retrySpeech = useWorkspaceStore((s) => s.retrySpeech);
  const dismissSpeechError = useWorkspaceStore((s) => s.dismissSpeechError);
  const stopSpeech = useWorkspaceStore((s) => s.stopSpeech);

  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
  const activeMode: MentorMode = stage === "learn" ? "teach" : "coach";
  const isColdStart = (cognitiveState?.valid_attempts_count ?? 0) === 0;
  const latestAssistantMsgId =
    [...messages].reverse().find((m) => m.role === "assistant" && !m.isNotice)
      ?.id ?? null;

  // Smart auto-scroll: only follow bottom if learner hasn't scrolled up to read
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    if (distanceFromBottom < 80) {
      el.scrollTop = el.scrollHeight;
    }
  }, [messages, streamingBuffer]);

  useEffect(() => {
    if (!isTraceOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setTraceOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isTraceOpen, setTraceOpen]);

  useEffect(() => {
    if (!personaMenuOpen) return;
    const onMouseDown = (e: MouseEvent) => {
      if (
        personaMenuRef.current &&
        !personaMenuRef.current.contains(e.target as Node)
      ) {
        setPersonaMenuOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setPersonaMenuOpen(false);
    };
    window.addEventListener("mousedown", onMouseDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("mousedown", onMouseDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [personaMenuOpen]);

  const activePersonaMeta =
    PERSONA_META[activePersona] ?? PERSONA_META.study_buddy;

  const personaSelectorPill = (
    <div ref={personaMenuRef} className="relative">
      <button
        type="button"
        onClick={() => setPersonaMenuOpen((prev) => !prev)}
        aria-expanded={personaMenuOpen}
        aria-label="Select AI Mentor persona"
        className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-[#E2DFD7] bg-[#F7F6F2] px-2.5 py-0.5 text-[11px] font-semibold text-[#141518] transition-colors hover:border-[#C7D7FE] hover:bg-[#EEF3FE] hover:text-[#1D4ED8]"
      >
        <span>{activePersonaMeta.label}</span>
        <ChevronDown className="h-3 w-3 opacity-70" />
      </button>

      {personaMenuOpen && (
        <div className="absolute top-full left-0 z-50 mt-1.5 w-64 rounded-2xl border border-[#E2DFD7] bg-white p-1.5 shadow-xl">
          <div className="px-2.5 py-1 font-mono text-[10px] font-bold uppercase tracking-wider text-[#5F626B]">
            MENTOR VOICE
          </div>
          {PERSONA_LIST.map((p) => {
            const isSelected = p.id === activePersona;
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => {
                  setMentorPersona(p.id as MentorPersonaId);
                  setPersonaMenuOpen(false);
                }}
                className={`flex w-full cursor-pointer flex-col items-start rounded-xl px-2.5 py-2 text-left transition-colors ${isSelected
                  ? "bg-[#EEF3FE] text-[#1D4ED8]"
                  : "text-[#141518] hover:bg-[#F7F6F2]"
                  }`}
              >
                <div className="flex w-full items-center justify-between gap-2 text-xs font-bold">
                  <span>{p.label}</span>
                  {isSelected && <Check className="h-3.5 w-3.5 shrink-0" />}
                </div>
                <span className="mt-0.5 text-[11px] leading-snug text-[#52555E]">
                  {p.tagline}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );

  const handleSend = async (promptText?: string) => {
    const msg = (promptText ?? input).trim();
    if (!msg || isStreamingChat) return;
    if (!promptText) {
      setInput("");
    }
    await sendMentorMessage(msg);
  };

  const handleResolveDoubt = async () => {
    if (!doubtId || isResolvingDoubt) return;
    setIsResolvingDoubt(true);
    setDoubtError(null);
    try {
      await resolveConceptDoubt(doubtId);
      setResolvedDoubtId(doubtId);
    } catch (err) {
      setDoubtError(
        err instanceof Error ? err.message : "Failed to mark doubt resolved",
      );
    } finally {
      setIsResolvingDoubt(false);
    }
  };

  const activeDoubtBanner = showActiveDoubtBanner ? (
    <div className="rounded-2xl border border-[#C7D7FE] border-b-2 border-b-[#93C5FD] bg-[#EEF3FE] p-4 text-xs text-[#141518]">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 font-mono text-[10px] font-bold uppercase tracking-wider text-[#1D4ED8]">
          <MessageSquareText className="h-3.5 w-3.5" />
          Active Doubt Focus
        </div>
      </div>
      <p className="mt-1.5 text-sm font-semibold leading-snug text-[#141518]">
        {doubtSummary}
      </p>
      {doubtError && (
        <p className="mt-1.5 text-xs font-medium text-[#BE123C]">
          {doubtError}
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={isStreamingChat}
          onClick={() =>
            void handleSend(
              `Please explain and help me resolve this conceptual doubt step by step: "${doubtSummary}"`,
            )
          }
          className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border-b-2 border-[#1E40AF] bg-[#1D4ED8] px-3 py-1.5 text-xs font-semibold text-white transition-all hover:bg-[#1E40AF] active:translate-y-[1px] disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Sparkles className="h-3.5 w-3.5" />
          Explain &amp; Clear Doubt
        </button>
        <button
          type="button"
          disabled={isResolvingDoubt}
          onClick={() => void handleResolveDoubt()}
          className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border-b-2 border-[#0E5A2B] bg-[#15803D] px-3 py-1.5 text-xs font-semibold text-white transition-all hover:bg-[#116932] active:translate-y-[1px] disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isResolvingDoubt ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Check className="h-3.5 w-3.5" />
          )}
          Mark Resolved ✓
        </button>
      </div>
    </div>
  ) : null;

  // Collapsed Coach Rail in Practice Mode
  if (stage === "practice" && isCollapsed) {
    return (
      <section className="flex h-full w-full flex-col items-center border-l border-[#E2DFD7] bg-white py-3">
        <button
          type="button"
          onClick={onToggleCollapse}
          title="Expand Socratic AI Coach"
          className="flex cursor-pointer flex-col items-center gap-3 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] p-1.5 text-[#15803D] transition-colors hover:bg-[#ECFDF3]"
        >
          <ChevronsLeft className="h-4 w-4" />
          <span
            className="font-mono text-[11px] font-bold uppercase tracking-widest"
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

  // STAGE 1: LEARN MODE — Adaptive AI Mentor + Inline Collapsible Memory Trace
  if (stage === "learn") {
    return (
      <section className="flex h-full flex-col overflow-hidden bg-[#F7F6F2]">
        {/* Panel Header Bar (Single canonical Memory Trace toggle) */}
        <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-[#E2DFD7] bg-white px-5">
          <div className="flex items-center gap-2.5">
            <Bot className="h-4 w-4 text-[#1D4ED8]" />
            <span className="text-xs font-bold text-[#141518]">
              Adaptive AI Mentor
            </span>
            <span className="rounded-full border border-[#C7D7FE] bg-[#EEF3FE] px-2.5 py-0.5 text-xs font-semibold text-[#1D4ED8]">
              Teach Mode
            </span>
            {personaSelectorPill}
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setVoiceAutoSpeak(!isVoiceAutoSpeak)}
              title={
                isVoiceAutoSpeak
                  ? "Auto-Speak On (click to mute)"
                  : "Auto-Speak Off (click to enable)"
              }
              aria-label="Toggle Mentor auto-speak"
              className={`inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2 py-1.5 text-xs font-semibold transition-colors ${isVoiceAutoSpeak
                ? "border-[#C7D7FE] bg-[#EEF3FE] text-[#1D4ED8]"
                : "border-[#E2DFD7] bg-[#F7F6F2] text-[#52555E]"
                }`}
            >
              {isVoiceAutoSpeak ? (
                <Volume2 className="h-3.5 w-3.5" />
              ) : (
                <VolumeX className="h-3.5 w-3.5" />
              )}
            </button>

            {(speechStatus === "fetching_script" ||
              speechStatus === "synthesizing") && (
                <span className="inline-flex items-center gap-1 rounded-lg border border-[#C7D7FE] bg-[#EEF3FE] px-2 py-1.5 font-mono text-[11px] font-semibold text-[#1D4ED8]">
                  <Loader2 className="h-3 w-3 animate-spin" />
                  {speechStatus === "fetching_script"
                    ? "Preparing script..."
                    : "Buffering voice..."}
                </span>
              )}
            {speechStatus === "autoplay_blocked" && (
              <button
                type="button"
                onClick={resumeBlockedPlayback}
                className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#F59E0B] bg-[#FEF3C7] px-2.5 py-1.5 text-xs font-bold text-[#92400E] hover:bg-[#FDE68A]"
              >
                <Play className="h-3 w-3 fill-current" />
                Click to Play Mentor Voice
              </button>
            )}
            {speechStatus === "speaking" && (
              <button
                type="button"
                onClick={pauseSpeech}
                title="Pause Mentor voice"
                className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#FDE68A] bg-[#FEF7EC] px-2 py-1.5 text-xs font-semibold text-[#B45309] hover:bg-[#FEF3C7]"
              >
                <Pause className="h-3 w-3" />
                Pause
              </button>
            )}
            {speechStatus === "paused" && (
              <button
                type="button"
                onClick={resumeSpeech}
                title="Resume Mentor voice"
                className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#BBF7D0] bg-[#ECFDF3] px-2 py-1.5 text-xs font-semibold text-[#15803D] hover:bg-[#DCFCE7]"
              >
                <Play className="h-3 w-3" />
                Resume
              </button>
            )}
            {speechStatus !== "idle" && speechStatus !== "error" && (
              <button
                type="button"
                onClick={stopSpeech}
                title="Stop Mentor voice"
                className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#FECDD3] bg-[#FFF1F2] px-2 py-1.5 text-xs font-semibold text-[#BE123C] hover:bg-[#FFE4E6]"
              >
                <Square className="h-2.5 w-2.5 fill-current" />
                Stop
              </button>
            )}
            {speechStatus === "error" && speechError && (
              <div className="inline-flex items-center gap-1.5 rounded-lg border border-[#FECDD3] bg-[#FFF1F2] px-2 py-1 text-[11px] font-medium text-[#BE123C]">
                <AlertCircle className="h-3 w-3 shrink-0" />
                <span className="max-w-[180px] truncate" title={speechError.message}>
                  {speechError.message}
                </span>
                {pendingReplayScript && (
                  <button
                    type="button"
                    onClick={retrySpeech}
                    className="inline-flex cursor-pointer items-center gap-0.5 rounded bg-[#BE123C] px-1.5 py-0.5 text-[10px] font-bold text-white hover:bg-[#9F1239]"
                  >
                    <RotateCcw className="h-2.5 w-2.5" />
                    Retry Voice
                  </button>
                )}
                <button
                  type="button"
                  aria-label="Dismiss voice error"
                  onClick={dismissSpeechError}
                  className="cursor-pointer rounded p-0.5 text-[#BE123C] hover:bg-[#FFE4E6]"
                >
                  <X className="h-3 w-3" />
                </button>
              </div>
            )}

            <button
              type="button"
              aria-expanded={isTraceOpen}
              onClick={toggleTrace}
              className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition-all ${isTraceOpen
                ? "border-[#1D4ED8] bg-[#1D4ED8] text-white"
                : "border-[#C7D7FE] bg-[#EEF3FE] text-[#1D4ED8] hover:bg-[#E0EAFF]"
                }`}
            >
              <Cpu className="h-3.5 w-3.5" />
              <span className="hidden xl:inline">
                {isTraceOpen ? "Hide Trace" : "Memory Trace"}
              </span>
            </button>

            <button
              type="button"
              onClick={() => setMentorMinimized(true)}
              title="Minimize Mentor to Floating Orb (keeps voice active)"
              aria-label="Minimize Mentor to Orb"
              className="inline-flex cursor-pointer items-center justify-center rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] p-1.5 text-[#52555E] transition-colors hover:border-[#C7D7FE] hover:bg-[#EEF3FE] hover:text-[#1D4ED8]"
            >
              <Minimize2 className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {/* Inline Collapsible Memory Trace Panel (Never covers lesson prose) */}
        <AnimatePresence initial={false}>
          {isTraceOpen && (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.2, ease: "easeOut" }}
              className="shrink-0 overflow-hidden border-b border-[#C7D7FE] bg-[#EEF3FE]/50"
            >
              <div className="px-5 py-4">
                <div className="mb-2.5 flex items-center justify-between">
                  <span className="font-mono text-[11px] font-bold uppercase tracking-wider text-[#1D4ED8]">
                    Live Execution Memory Trace
                  </span>
                  <button
                    type="button"
                    onClick={() => setTraceOpen(false)}
                    className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#E2DFD7] bg-white px-2.5 py-1 text-xs font-semibold text-[#141518] transition-colors hover:bg-[#F1EFEA]"
                  >
                    Close
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
                <ConceptVisualizer
                  conceptType={conceptData?.concept_type ?? "foundational_logic"}
                  slug={conceptData?.slug}
                />
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Scrollable Adaptive AI Mentor Feed */}
        <div
          ref={scrollRef}
          aria-live="polite"
          className="flex-1 overflow-y-auto px-6 py-6"
        >
          <div className="mx-auto max-w-[64ch] space-y-5">
            {activeDoubtBanner}
            {conceptData && (
              <div className="rounded-2xl border border-[#E2DFD7] border-b-2 border-b-[#D4CFC4] bg-white p-6">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center rounded-full border border-[#E2DFD7] bg-[#F1EFEA] px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#52555E]">
                    {CONCEPT_TYPE_LABELS[conceptData.concept_type] ??
                      conceptData.concept_type}
                  </span>
                  <span className="inline-flex items-center rounded-full border border-[#E2DFD7] bg-[#F7F6F2] px-2.5 py-0.5 font-mono text-[10px] font-semibold text-[#52555E]">
                    Tier {conceptData.difficulty_tier}
                  </span>
                  {isColdStart && (
                    <span className="inline-flex items-center rounded-full border border-[#C7D7FE] bg-[#EEF3FE] px-2.5 py-0.5 font-mono text-[10px] font-semibold text-[#1D4ED8]">
                      Fresh Chapter · Cold Start
                    </span>
                  )}
                </div>

                <h2 className="mt-3 text-lg font-extrabold tracking-tight text-[#141518]">
                  Chapter Brief
                </h2>
                <p className="mt-2 text-[14.5px] leading-[1.65] text-[#27272A]">
                  {conceptData.overview_md || conceptData.description}
                </p>

                {!hasTeachMessages && !isStreamingChat && (
                  <div className="mt-5 border-t border-[#E2DFD7] pt-5">
                    <button
                      type="button"
                      disabled={isStreamingChat}
                      onClick={() =>
                        void handleSend("Teach me this topic step by step")
                      }
                      className="inline-flex cursor-pointer items-center gap-2 rounded-lg border-b-2 border-[#A8321B] bg-[#E04F33] px-5 py-2.5 text-sm font-semibold text-white transition-all hover:bg-[#C94126]"
                    >
                      <Sparkles className="h-4 w-4" />
                      Teach me this topic step by step
                    </button>

                    <div className="mt-3.5 flex flex-wrap gap-2">
                      {TEACH_QUICK_PROMPTS.map((q) => (
                        <button
                          key={q}
                          type="button"
                          onClick={() => void handleSend(q)}
                          className="cursor-pointer rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] px-3 py-1.5 text-xs font-semibold text-[#141518] transition-colors hover:border-[#C7D7FE] hover:bg-[#EEF3FE] hover:text-[#1D4ED8]"
                        >
                          {q}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {messages.map((msg) => {
              if (msg.isNotice) {
                return (
                  <div
                    key={msg.id}
                    className="rounded-lg border border-[#E2DFD7] bg-[#F1EFEA] px-3.5 py-2 text-center text-xs text-[#52555E]"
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

              const strategyKey = msg.strategy_used ?? msg.strategyUsed;
              const strategyLabel = strategyKey
                ? (STRATEGY_PILL_LABELS[strategyKey] ?? strategyKey)
                : null;
              const isThisSpeaking =
                activeSpeechMessageId === msg.id && speechStatus !== "idle";
              const speechScript = speechScriptsByMessageId[msg.id];
              const isScriptOpen = Boolean(openScriptIds[msg.id]);
              return (
                <article
                  key={msg.id}
                  className="rounded-2xl border border-[#E2DFD7] bg-white p-6 shadow-[0_1px_2px_rgba(20,21,24,0.03)]"
                >
                  <div className="mb-2.5 flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      {msg.persona_used && PERSONA_META[msg.persona_used] && (
                        <span className="rounded-full border border-[#C7D7FE] bg-[#EEF3FE] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#1D4ED8]">
                          {PERSONA_META[msg.persona_used].label}
                        </span>
                      )}
                      {strategyLabel && (
                        <span className="rounded-full border border-[#E2DFD7] bg-[#F7F6F2] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#52555E]">
                          {strategyLabel}
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5">
                      {speechScript && (
                        <button
                          type="button"
                          onClick={() =>
                            setOpenScriptIds((prev) => ({
                              ...prev,
                              [msg.id]: !prev[msg.id],
                            }))
                          }
                          title="Inspect generated TTS speech_script"
                          className={`inline-flex cursor-pointer items-center rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold transition-colors ${isScriptOpen
                            ? "border-[#1D4ED8] bg-[#EEF3FE] text-[#1D4ED8]"
                            : "border-[#E2DFD7] bg-[#F7F6F2] text-[#717580] hover:border-[#C7D7FE] hover:text-[#1D4ED8]"
                            }`}
                        >
                          Script
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() =>
                          isThisSpeaking
                            ? stopSpeech()
                            : speakMessage(msg.id, msg.content)
                        }
                        className={`inline-flex cursor-pointer items-center gap-1 rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-semibold transition-colors ${isThisSpeaking
                          ? "border-[#1D4ED8] bg-[#EEF3FE] text-[#1D4ED8]"
                          : "border-[#E2DFD7] bg-[#F7F6F2] text-[#52555E] hover:border-[#C7D7FE] hover:text-[#1D4ED8]"
                          }`}
                      >
                        {isThisSpeaking ? (
                          <>
                            <Square className="h-2.5 w-2.5 fill-current" />
                            Stop
                          </>
                        ) : (
                          <>
                            <Volume2 className="h-3 w-3" />
                            Listen
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                  {isScriptOpen && speechScript && (
                    <div className="mb-3 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] px-3 py-2 font-mono text-[11px] leading-relaxed text-[#52555E]">
                      <div className="mb-1 text-[9px] font-bold uppercase tracking-wider text-[#717580]">
                        Speech Script (Debug)
                      </div>
                      <p className="whitespace-pre-wrap">{speechScript}</p>
                    </div>
                  )}
                  {msg.lessonPlan ? (
                    <LessonBeatDeck
                      message={msg}
                      onOpenInEditor={loadExampleIntoEditor}
                      onSendReply={(reply) => void handleSend(reply)}
                    />
                  ) : (
                    renderRichMessage(msg.content, loadExampleIntoEditor)
                  )}
                  {msg.leak_guard_triggered && (
                    <div className="mt-3 inline-flex items-center gap-1.5 rounded-full border border-[#FDE68A] bg-[#FEF7EC] px-2.5 py-1 font-mono text-[10px] font-bold text-[#B45309]">
                      <ShieldCheck className="h-3 w-3" />
                      Solution Guardrail Active — Guided Scaffolding Enforced
                    </div>
                  )}
                  {!isStreamingChat &&
                    msg.id === latestAssistantMsgId &&
                    speechDirectionByMessageId[msg.id]?.await_student_response &&
                    (speechDirectionByMessageId[msg.id]?.suggested_replies?.length ?? 0) > 0 && (
                      <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-[#ECE9E2] pt-3">
                        {speechDirectionByMessageId[msg.id].suggested_replies
                          .slice(0, 3)
                          .map((reply) => (
                            <button
                              key={reply}
                              type="button"
                              onClick={() => void handleSend(reply)}
                              className="cursor-pointer rounded-full border border-[#C7D7FE] bg-[#F7FAFF] px-3 py-1 text-[11px] font-semibold text-[#1D4ED8] transition-colors hover:border-[#1D4ED8] hover:bg-[#EEF3FE]"
                            >
                              {reply}
                            </button>
                          ))}
                      </div>
                    )}
                </article>
              );
            })}

            {isStreamingChat && (
              <article className="rounded-2xl border border-[#E2DFD7] bg-white p-6 shadow-[0_1px_2px_rgba(20,21,24,0.03)]">
                {streamingBuffer ? (
                  renderRichMessage(streamingBuffer, loadExampleIntoEditor)
                ) : (
                  <div className="flex items-center gap-2 text-xs font-medium text-[#52555E]">
                    <Loader2 className="h-4 w-4 animate-spin text-[#1D4ED8]" />
                    Preparing personalized lesson...
                  </div>
                )}
              </article>
            )}
          </div>
        </div>

        {/* Sticky Bottom Composer */}
        <div className="shrink-0 border-t border-[#E2DFD7] bg-white px-6 py-3.5">
          <div className="mx-auto flex max-w-[64ch] flex-wrap items-center gap-2">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleSend();
              }}
              className="flex flex-1 items-center gap-2"
            >
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask a conceptual question or answer the check-in..."
                className="flex-1 rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] px-4 py-2.5 text-sm text-[#141518] placeholder:text-[#5C5F69] focus:border-[#1D4ED8] focus:outline-none"
              />
              <button
                type="submit"
                disabled={isStreamingChat || !input.trim()}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border-b-2 border-[#1E40AF] bg-[#1D4ED8] px-4 py-2.5 text-xs font-semibold text-white transition-all hover:bg-[#1E40AF] active:translate-y-[1px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1D4ED8] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {isStreamingChat ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Send className="h-3.5 w-3.5" />
                )}
                Send
              </button>
            </form>
          </div>
        </div>
      </section>
    );
  }

  // STAGE 2: PRACTICE MODE — Socratic AI Coach
  return (
    <section className="flex h-full flex-col overflow-hidden border-l border-[#E2DFD7] bg-white">
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-[#E2DFD7] px-3.5">
        <div className="flex items-center gap-1.5">
          <span className="rounded-full border border-[#BBF7D0] bg-[#ECFDF3] px-2 py-0.5 text-[11px] font-semibold text-[#15803D]">
            Coach
          </span>
          {personaSelectorPill}
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setVoiceAutoSpeak(!isVoiceAutoSpeak)}
            title={isVoiceAutoSpeak ? "Auto-Speak On" : "Auto-Speak Off"}
            aria-label="Toggle Coach auto-speak"
            className={`cursor-pointer rounded-md border p-1 transition-colors ${isVoiceAutoSpeak
              ? "border-[#BBF7D0] bg-[#ECFDF3] text-[#15803D]"
              : "border-[#E2DFD7] bg-[#F7F6F2] text-[#52555E]"
              }`}
          >
            {isVoiceAutoSpeak ? (
              <Volume2 className="h-3.5 w-3.5" />
            ) : (
              <VolumeX className="h-3.5 w-3.5" />
            )}
          </button>
          {(speechStatus === "fetching_script" ||
            speechStatus === "synthesizing") && (
              <span
                title={
                  speechStatus === "fetching_script"
                    ? "Preparing script..."
                    : "Buffering voice..."
                }
                className="inline-flex items-center gap-1 rounded-md border border-[#C7D7FE] bg-[#EEF3FE] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#1D4ED8]"
              >
                <Loader2 className="h-3 w-3 animate-spin" />
                {speechStatus === "fetching_script" ? "Script..." : "Buffering..."}
              </span>
            )}
          {speechStatus === "autoplay_blocked" && (
            <button
              type="button"
              onClick={resumeBlockedPlayback}
              title="Click to Play Mentor Voice"
              className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#F59E0B] bg-[#FEF3C7] px-2 py-0.5 text-[10px] font-bold text-[#92400E]"
            >
              <Play className="h-3 w-3 fill-current" />
              Play Voice
            </button>
          )}
          {speechStatus === "speaking" && (
            <button
              type="button"
              onClick={pauseSpeech}
              title="Pause voice"
              className="cursor-pointer rounded-md border border-[#FDE68A] bg-[#FEF7EC] p-1 text-[#B45309]"
            >
              <Pause className="h-3.5 w-3.5" />
            </button>
          )}
          {speechStatus === "paused" && (
            <button
              type="button"
              onClick={resumeSpeech}
              title="Resume voice"
              className="cursor-pointer rounded-md border border-[#BBF7D0] bg-[#ECFDF3] p-1 text-[#15803D]"
            >
              <Play className="h-3.5 w-3.5" />
            </button>
          )}
          {speechStatus !== "idle" && speechStatus !== "error" && (
            <button
              type="button"
              onClick={stopSpeech}
              title="Stop voice"
              className="cursor-pointer rounded-md border border-[#FECDD3] bg-[#FFF1F2] p-1 text-[#BE123C]"
            >
              <Square className="h-3 w-3 fill-current" />
            </button>
          )}
          {speechStatus === "error" && speechError && (
            <div className="inline-flex items-center gap-1 rounded-md border border-[#FECDD3] bg-[#FFF1F2] px-1.5 py-0.5 text-[10px] font-semibold text-[#BE123C]">
              <AlertCircle className="h-3 w-3 shrink-0" />
              {pendingReplayScript && (
                <button
                  type="button"
                  onClick={retrySpeech}
                  title={speechError.message}
                  className="cursor-pointer underline"
                >
                  Retry
                </button>
              )}
              <button
                type="button"
                aria-label="Dismiss voice error"
                onClick={dismissSpeechError}
                className="cursor-pointer"
              >
                <X className="h-3 w-3" />
              </button>
            </div>
          )}
          <button
            type="button"
            onClick={() => setMentorMinimized(true)}
            title="Minimize Coach to Floating Orb"
            aria-label="Minimize Coach to Orb"
            className="cursor-pointer rounded-md border border-[#E2DFD7] bg-[#F7F6F2] p-1 text-[#52555E] transition-colors hover:bg-[#EEF3FE] hover:text-[#1D4ED8]"
          >
            <Minimize2 className="h-3.5 w-3.5" />
          </button>
          {onToggleCollapse && (
            <button
              type="button"
              onClick={onToggleCollapse}
              title="Collapse Coach panel"
              className="cursor-pointer rounded-md border border-[#E2DFD7] bg-[#F7F6F2] p-1 text-[#52555E] transition-colors hover:bg-[#F1EFEA] hover:text-[#141518]"
            >
              <ChevronsRight className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      <div className="flex shrink-0 flex-wrap gap-1.5 border-b border-[#E2DFD7] bg-[#F7F6F2] px-3 py-2">
        {COACH_QUICK_PROMPTS.map((q) => (
          <button
            key={q}
            type="button"
            disabled={isStreamingChat}
            onClick={() => void handleSend(q)}
            className="cursor-pointer rounded-lg border border-[#E2DFD7] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#141518] transition-colors hover:border-[#BBF7D0] hover:bg-[#ECFDF3] hover:text-[#15803D] disabled:opacity-50"
          >
            {q}
          </button>
        ))}
      </div>

      <div
        ref={scrollRef}
        aria-live="polite"
        className="flex-1 space-y-3 overflow-y-auto p-3.5"
      >
        {activeDoubtBanner}
        {messages.length === 0 && !isStreamingChat && (
          <div className="rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] p-3.5 text-xs leading-relaxed text-[#52555E]">
            Coach Mode is active. Run your code or ask for a Socratic hint — I
            will guide your debugging without spoiling the solution.
          </div>
        )}

        {messages.map((msg) => {
          if (msg.isNotice) {
            return (
              <div
                key={msg.id}
                className="rounded-lg border border-[#E2DFD7] bg-[#F1EFEA] px-3 py-1.5 text-center text-[11px] text-[#52555E]"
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

          const strategyKey = msg.strategy_used ?? msg.strategyUsed;
          const strategyLabel = strategyKey
            ? (STRATEGY_PILL_LABELS[strategyKey] ?? strategyKey)
            : null;
          const isThisSpeaking =
            activeSpeechMessageId === msg.id && speechStatus !== "idle";
          const speechScript = speechScriptsByMessageId[msg.id];
          const isScriptOpen = Boolean(openScriptIds[msg.id]);
          return (
            <div
              key={msg.id}
              className="rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] p-3.5 text-xs"
            >
              <div className="mb-2 flex items-center justify-between gap-1.5">
                <div className="flex flex-wrap items-center gap-1">
                  {msg.persona_used && PERSONA_META[msg.persona_used] && (
                    <span className="rounded-full border border-[#BBF7D0] bg-[#ECFDF3] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#15803D]">
                      {PERSONA_META[msg.persona_used].label}
                    </span>
                  )}
                  {strategyLabel && (
                    <span className="rounded-full border border-[#E2DFD7] bg-white px-2 py-0.5 font-mono text-[10px] font-semibold text-[#52555E]">
                      {strategyLabel}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-1">
                  {speechScript && (
                    <button
                      type="button"
                      onClick={() =>
                        setOpenScriptIds((prev) => ({
                          ...prev,
                          [msg.id]: !prev[msg.id],
                        }))
                      }
                      title="Inspect generated TTS speech_script"
                      className={`inline-flex cursor-pointer items-center rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold transition-colors ${isScriptOpen
                        ? "border-[#15803D] bg-[#ECFDF3] text-[#15803D]"
                        : "border-[#E2DFD7] bg-white text-[#717580] hover:border-[#BBF7D0] hover:text-[#15803D]"
                        }`}
                    >
                      Script
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() =>
                      isThisSpeaking
                        ? stopSpeech()
                        : speakMessage(msg.id, msg.content)
                    }
                    className={`inline-flex cursor-pointer items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold transition-colors ${isThisSpeaking
                      ? "border-[#15803D] bg-[#ECFDF3] text-[#15803D]"
                      : "border-[#E2DFD7] bg-white text-[#52555E] hover:border-[#BBF7D0] hover:text-[#15803D]"
                      }`}
                  >
                    {isThisSpeaking ? (
                      <>
                        <Square className="h-2.5 w-2.5 fill-current" />
                        Stop
                      </>
                    ) : (
                      <>
                        <Volume2 className="h-3 w-3" />
                        Listen
                      </>
                    )}
                  </button>
                </div>
              </div>
              {isScriptOpen && speechScript && (
                <div className="mb-2.5 rounded-lg border border-[#E2DFD7] bg-white px-2.5 py-2 font-mono text-[10px] leading-relaxed text-[#52555E]">
                  <div className="mb-1 text-[9px] font-bold uppercase tracking-wider text-[#717580]">
                    Speech Script (Debug)
                  </div>
                  <p className="whitespace-pre-wrap">{speechScript}</p>
                </div>
              )}
              {renderRichMessage(msg.content, loadExampleIntoEditor)}
              {msg.leak_guard_triggered && (
                <div className="mt-2.5 inline-flex items-center gap-1.5 rounded-full border border-[#C7D7FE] bg-[#EEF3FE] px-2.5 py-0.5 font-mono text-[10px] font-bold text-[#1D4ED8]">
                  <ShieldCheck className="h-3 w-3" />
                  Solution Guardrail Active — Guided Scaffolding Enforced
                </div>
              )}
              {!isStreamingChat &&
                msg.id === latestAssistantMsgId &&
                speechDirectionByMessageId[msg.id]?.await_student_response &&
                (speechDirectionByMessageId[msg.id]?.suggested_replies?.length ?? 0) > 0 && (
                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-[#E2DFD7] pt-2.5">
                    {speechDirectionByMessageId[msg.id].suggested_replies
                      .slice(0, 3)
                      .map((reply) => (
                        <button
                          key={reply}
                          type="button"
                          onClick={() => void handleSend(reply)}
                          className="cursor-pointer rounded-full border border-[#BBF7D0] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#15803D] transition-colors hover:border-[#15803D] hover:bg-[#ECFDF3]"
                        >
                          {reply}
                        </button>
                      ))}
                  </div>
                )}
            </div>
          );
        })}

        {isStreamingChat && (
          <div className="rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] p-3.5 text-xs">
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

      <form
        onSubmit={(e) => {
          e.preventDefault();
          void handleSend();
        }}
        className="shrink-0 border-t border-[#E2DFD7] bg-white p-3"
      >
        <div className="flex items-center gap-1.5">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask for a hint..."
            className="flex-1 rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] px-3 py-2 text-xs text-[#141518] placeholder:text-[#5C5F69] focus:border-[#15803D] focus:outline-none"
          />
          <button
            type="submit"
            disabled={isStreamingChat || !input.trim()}
            className="inline-flex cursor-pointer items-center justify-center rounded-xl border-b-2 border-[#0E5A2B] bg-[#15803D] px-3 py-2 text-xs font-semibold text-white transition-all hover:bg-[#116932] active:translate-y-[1px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#15803D] disabled:cursor-not-allowed disabled:opacity-50"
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
