"use client";

import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  AlertCircle,
  BookOpen,
  Check,
  ChevronDown,
  ChevronsLeft,
  ChevronsRight,
  Code2,
  Cpu,
  Lightbulb,
  Loader2,
  MessageSquareText,
  Minimize2,
  MoreVertical,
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
import { Button, Chip } from "@/components/ui/ds";
import { Modal } from "@/components/ui/Modal";
import { ConceptVisualizer } from "@/components/ui/ConceptVisualizer";
import { LessonBeatDeck } from "@/components/workspace/LessonBeatDeck";
import { resolveConceptDoubt } from "@/lib/api";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import {
  PERSONA_META,
  type ConceptType,
  type Language,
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
  "Compare the key approaches",
  "Walk through common pitfalls",
  "Show a minimal worked example",
];

const HINT_LADDER = [
  {
    level: 1,
    label: "1. Concept Nudge",
    prompt: "Socratic hint",
  },
  {
    level: 2,
    label: "2. Trace Example",
    prompt: "Trace example",
  },
  {
    level: 3,
    label: "3. Diagnose Error",
    prompt: "Explain my error",
  },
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
  if (
    lower === "cpp" ||
    lower === "c++" ||
    lower === "cxx" ||
    lower === "cpp20"
  )
    return "cpp";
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
          className="space-y-2 break-words text-[15px] leading-[1.7] text-[var(--text-primary)]"
        >
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              h1: ({ children }) => (
                <h1 className="mt-3 mb-1 text-base font-bold tracking-tight text-[var(--text-primary)]">
                  {children}
                </h1>
              ),
              h2: ({ children }) => (
                <h2 className="mt-3 mb-1 text-[15px] font-bold tracking-tight text-[var(--text-primary)]">
                  {children}
                </h2>
              ),
              h3: ({ children }) => (
                <h3 className="mt-3 mb-1 text-sm font-semibold text-[var(--text-primary)]">
                  {children}
                </h3>
              ),
              h4: ({ children }) => (
                <h4 className="mt-2 mb-0.5 text-[13px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  {children}
                </h4>
              ),
              p: ({ children }) => (
                <p className="leading-[1.65] text-[var(--text-secondary)]">
                  {children}
                </p>
              ),
              strong: ({ children }) => (
                <strong className="font-semibold text-[var(--text-primary)]">
                  {children}
                </strong>
              ),
              em: ({ children }) => (
                <em className="italic text-[var(--text-secondary)]">
                  {children}
                </em>
              ),
              ul: ({ children }) => (
                <ul className="my-1.5 ml-5 list-disc space-y-1 text-[var(--text-secondary)]">
                  {children}
                </ul>
              ),
              ol: ({ children }) => (
                <ol className="my-1.5 ml-5 list-decimal space-y-1 text-[var(--text-secondary)]">
                  {children}
                </ol>
              ),
              li: ({ children }) => (
                <li className="leading-[1.6]">{children}</li>
              ),
              code: ({ children }) => (
                <code className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-1.5 py-0.5 font-mono text-[13.5px] text-[var(--accent)]">
                  {children}
                </code>
              ),
              hr: () => (
                <hr className="my-3 border-[var(--border)]" />
              ),
              blockquote: ({ children }) => (
                <blockquote className="my-2 border-l-2 border-[var(--accent)] bg-[var(--accent-soft)] py-1 pl-3 text-[var(--text-secondary)]">
                  {children}
                </blockquote>
              ),
              table: ({ children }) => (
                <div className="my-3 overflow-x-auto rounded-[2px] border border-[var(--border)]">
                  <table className="w-full border-collapse text-left text-[13.5px]">
                    {children}
                  </table>
                </div>
              ),
              thead: ({ children }) => (
                <thead className="bg-[var(--bg-surface-2)] font-mono text-[13px] uppercase tracking-[0.06em] text-[var(--text-primary)]">
                  {children}
                </thead>
              ),
              th: ({ children }) => (
                <th className="border-b border-[var(--border)] px-3 py-2 font-medium">
                  {children}
                </th>
              ),
              td: ({ children }) => (
                <td className="border-t border-[var(--border)] px-3 py-2 text-[var(--text-secondary)]">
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
        className="my-3.5 overflow-hidden rounded-[2px] border border-[var(--border)] bg-[var(--bg-code)] text-[var(--fg-code)]"
      >
        <div className="flex items-center justify-between border-b border-white/15 px-3 py-1.5 text-xs">
          <span className="font-mono uppercase tracking-[0.08em] text-[var(--fg-code-muted)]">
            {seg.langLabel}
          </span>
          {seg.closed && (
            <button
              type="button"
              onClick={() => onOpenInEditor(seg.code ?? "", seg.normalizedLang)}
              className="inline-flex cursor-pointer items-center gap-1 rounded-[2px] border border-white/20 bg-white/10 px-2.5 py-1 text-xs font-medium text-[var(--fg-code)] transition-colors hover:border-[var(--accent)] hover:text-[var(--accent)]"
            >
              <Code2 className="h-3 w-3" />
              Open in editor ↗
            </button>
          )}
        </div>
        <pre className="overflow-x-auto p-3 font-mono text-sm leading-relaxed text-[var(--fg-code)]">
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
  const [hintStep, setHintStep] = useState(0);
  const [resolvedDoubtId, setResolvedDoubtId] = useState<string | null>(null);
  const [isResolvingDoubt, setIsResolvingDoubt] = useState(false);
  const [doubtError, setDoubtError] = useState<string | null>(null);
  const [personaMenuOpen, setPersonaMenuOpen] = useState(false);
  const [toolsMenuOpen, setToolsMenuOpen] = useState(false);
  const [briefModalOpen, setBriefModalOpen] = useState(false);
  const [openScriptIds, setOpenScriptIds] = useState<Record<string, boolean>>(
    {},
  );
  const personaMenuRef = useRef<HTMLDivElement | null>(null);
  const toolsMenuRef = useRef<HTMLDivElement | null>(null);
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
  const mentorError = useWorkspaceStore((s) => s.mentorError);
  const clearMentorError = useWorkspaceStore((s) => s.clearMentorError);
  const retryLastMentorMessage = useWorkspaceStore(
    (s) => s.retryLastMentorMessage,
  );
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
  const isColdStart = (cognitiveState?.valid_attempts_count ?? 0) === 0;
  const latestAssistantMsgId =
    [...messages].reverse().find((m) => m.role === "assistant" && !m.isNotice)
      ?.id ?? null;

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
    if (!personaMenuOpen && !toolsMenuOpen) return;
    const onMouseDown = (e: MouseEvent) => {
      if (
        personaMenuRef.current &&
        !personaMenuRef.current.contains(e.target as Node)
      ) {
        setPersonaMenuOpen(false);
      }
      if (
        toolsMenuRef.current &&
        !toolsMenuRef.current.contains(e.target as Node)
      ) {
        setToolsMenuOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setPersonaMenuOpen(false);
        setToolsMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", onMouseDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("mousedown", onMouseDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [personaMenuOpen, toolsMenuOpen]);

  const activePersonaMeta =
    PERSONA_META[activePersona] ?? PERSONA_META.study_buddy;

  const personaSelectorPill = (
    <div ref={personaMenuRef} className="relative">
      <button
        type="button"
        onClick={() => setPersonaMenuOpen((prev) => !prev)}
        aria-expanded={personaMenuOpen}
        aria-label="Select AI Mentor persona"
        className="inline-flex cursor-pointer items-center gap-1.5 rounded-[6px] bg-[var(--bg-elevated)] px-2.5 py-1 text-[12px] font-medium text-[var(--fg-secondary)] transition-colors hover:bg-[var(--bg-hover)] hover:text-[var(--fg-primary)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
      >
        <span>{activePersonaMeta.label}</span>
        <ChevronDown className="h-3 w-3 text-[var(--fg-muted)]" />
      </button>

      {personaMenuOpen && (
        <div className="absolute top-full left-0 z-50 mt-1.5 w-64 rounded-[8px] bg-[var(--bg-surface)] p-1.5 shadow-2xl ring-1 ring-[var(--border-strong)]">
          <div className="px-2.5 py-1 text-[12px] font-medium text-[var(--fg-muted)]">
            Mentor voice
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
                className={`flex w-full cursor-pointer flex-col items-start rounded-[2px] px-2.5 py-2 text-left transition-colors ${
                  isSelected
                    ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                    : "text-[var(--text-primary)] hover:bg-[var(--bg-surface-2)]"
                }`}
              >
                <div className="flex w-full items-center justify-between gap-2 text-xs font-medium">
                  <span>{p.label}</span>
                  {isSelected && <Check className="h-3.5 w-3.5 shrink-0" />}
                </div>
                <span className="mt-0.5 text-[13px] leading-snug text-[var(--text-secondary)]">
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
    <div className="rounded-[2px] border border-[var(--accent-border)] bg-[var(--accent-soft)] p-4 text-xs text-[var(--fg-primary)]">
      <div className="flex items-center gap-2 text-xs font-medium text-[var(--accent)]">
        <MessageSquareText className="h-3.5 w-3.5" />
        Active Doubt Focus
      </div>
      <p className="mt-1.5 text-sm font-medium leading-snug">
        {doubtSummary}
      </p>
      {doubtError && (
        <p className="mt-1.5 text-xs font-medium text-[var(--danger)]">
          {doubtError}
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant="secondary"
          disabled={isStreamingChat}
          onClick={() =>
            void handleSend(
              `Please explain and help me resolve this conceptual doubt step by step: "${doubtSummary}"`,
            )
          }
          iconLeft={<Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />}
        >
          Explain &amp; Clear
        </Button>
        <Button
          size="sm"
          variant="primary"
          loading={isResolvingDoubt}
          onClick={() => void handleResolveDoubt()}
          iconLeft={<Check className="h-3.5 w-3.5" />}
        >
          Mark Resolved
        </Button>
      </div>
    </div>
  ) : null;

  if (stage === "practice" && isCollapsed) {
    return (
      <section className="flex h-full w-full flex-col items-center border-l border-[var(--border)] bg-[var(--bg-surface)] py-3">
        <button
          type="button"
          onClick={onToggleCollapse}
          title="Expand Socratic AI Coach"
          className="flex cursor-pointer flex-col items-center gap-3 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] p-1.5 text-[var(--accent)] transition-colors hover:border-[var(--accent)]"
        >
          <ChevronsLeft className="h-4 w-4" />
          <span
            className="text-xs font-medium"
            style={{ writingMode: "vertical-rl" }}
          >
            Coach
          </span>
        </button>
      </section>
    );
  }

  const hasTeachMessages = messages.some(
    (m) => m.mode === "teach" && !m.isNotice,
  );

  // STAGE 1: LEARN MODE
  if (stage === "learn") {
    return (
      <section className="flex h-full flex-col overflow-hidden bg-[var(--bg-canvas)]">
        <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--bg-surface)] px-5">
          <div className="flex items-center gap-2.5">
            <span className="text-[14px] font-medium text-[var(--fg-primary)]">
              Mentor
            </span>
            {personaSelectorPill}
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setVoiceAutoSpeak(!isVoiceAutoSpeak)}
              title={
                isVoiceAutoSpeak
                  ? "Auto-speak on (click to mute)"
                  : "Auto-speak off (click to enable)"
              }
              aria-label="Toggle Mentor auto-speak"
              className={`inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-[6px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] ${
                isVoiceAutoSpeak
                  ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "text-[var(--fg-secondary)] hover:bg-[var(--bg-elevated)] hover:text-[var(--fg-primary)]"
              }`}
            >
              {isVoiceAutoSpeak ? (
                <Volume2 className="h-4 w-4" strokeWidth={1.6} />
              ) : (
                <VolumeX className="h-4 w-4" strokeWidth={1.6} />
              )}
            </button>

            {(speechStatus === "fetching_script" ||
              speechStatus === "synthesizing") && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--bg-elevated)] px-2.5 py-1 text-[12px] text-[var(--fg-secondary)]">
                <Loader2 className="h-3 w-3 animate-spin" />
                {speechStatus === "fetching_script" ? "Scripting…" : "Buffering…"}
              </span>
            )}
            {speechStatus === "autoplay_blocked" && (
              <button
                type="button"
                onClick={resumeBlockedPlayback}
                className="inline-flex cursor-pointer items-center gap-1 rounded-[6px] bg-[var(--bg-elevated)] px-2.5 py-1 text-[12px] font-medium text-[var(--fg-primary)] hover:bg-[var(--bg-hover)]"
              >
                <Play className="h-3 w-3 fill-current" />
                Play voice
              </button>
            )}
            {speechStatus === "speaking" && (
              <button
                type="button"
                onClick={pauseSpeech}
                title="Pause Mentor voice"
                className="inline-flex cursor-pointer items-center gap-1 rounded-[6px] bg-[var(--bg-elevated)] px-2.5 py-1 text-[12px] font-medium text-[var(--fg-primary)] hover:bg-[var(--bg-hover)]"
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
                className="inline-flex cursor-pointer items-center gap-1 rounded-[6px] bg-[var(--bg-elevated)] px-2.5 py-1 text-[12px] font-medium text-[var(--fg-primary)] hover:bg-[var(--bg-hover)]"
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
                className="inline-flex cursor-pointer items-center gap-1 rounded-[6px] bg-[var(--danger-soft)] px-2.5 py-1 text-[12px] font-medium text-[var(--danger)]"
              >
                <Square className="h-2.5 w-2.5 fill-current" />
                Stop
              </button>
            )}
            {speechStatus === "error" && speechError && (
              <div className="inline-flex items-center gap-1.5 rounded-[6px] bg-[var(--danger-soft)] px-2.5 py-1 text-[12px] text-[var(--danger)]">
                <AlertCircle className="h-3 w-3 shrink-0" />
                <span className="max-w-[120px] truncate" title={speechError.message}>
                  {speechError.message}
                </span>
                {pendingReplayScript && (
                  <button
                    type="button"
                    onClick={retrySpeech}
                    className="inline-flex cursor-pointer items-center gap-0.5 rounded-[4px] bg-[var(--danger)] px-1.5 py-0.5 text-[12px] font-medium text-[var(--accent-fg)]"
                  >
                    <RotateCcw className="h-2.5 w-2.5" />
                    Retry
                  </button>
                )}
                <button
                  type="button"
                  aria-label="Dismiss voice error"
                  onClick={dismissSpeechError}
                  className="cursor-pointer p-0.5"
                >
                  <X className="h-3 w-3" />
                </button>
              </div>
            )}

            {/* Brief & Memory Trace collapsed into an icon menu */}
            <div ref={toolsMenuRef} className="relative">
              <button
                type="button"
                aria-expanded={toolsMenuOpen}
                aria-haspopup="menu"
                aria-label="Brief and memory trace menu"
                title="Brief & Memory Trace"
                onClick={() => setToolsMenuOpen((prev) => !prev)}
                className={`inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-[6px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] ${
                  toolsMenuOpen || isTraceOpen || briefModalOpen
                    ? "bg-[var(--bg-elevated)] text-[var(--fg-primary)]"
                    : "text-[var(--fg-secondary)] hover:bg-[var(--bg-elevated)] hover:text-[var(--fg-primary)]"
                }`}
              >
                <MoreVertical className="h-4 w-4" strokeWidth={1.6} />
              </button>

              {toolsMenuOpen && (
                <div
                  role="menu"
                  className="absolute top-full right-0 z-50 mt-1.5 w-48 rounded-[8px] bg-[var(--bg-surface)] p-1.5 text-[13px] text-[var(--fg-primary)] shadow-2xl ring-1 ring-[var(--border-strong)]"
                >
                  <button
                    type="button"
                    role="menuitem"
                    disabled={!conceptData}
                    onClick={() => {
                      setBriefModalOpen(true);
                      setToolsMenuOpen(false);
                    }}
                    className="flex w-full cursor-pointer items-center gap-2.5 rounded-[6px] px-3 py-2 text-left transition-colors hover:bg-[var(--bg-elevated)] disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    <BookOpen className="h-4 w-4 text-[var(--fg-secondary)]" strokeWidth={1.6} />
                    Chapter brief
                  </button>
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      toggleTrace();
                      setToolsMenuOpen(false);
                    }}
                    className="flex w-full cursor-pointer items-center justify-between rounded-[6px] px-3 py-2 text-left transition-colors hover:bg-[var(--bg-elevated)]"
                  >
                    <span className="inline-flex items-center gap-2.5">
                      <Cpu className="h-4 w-4 text-[var(--fg-secondary)]" strokeWidth={1.6} />
                      Memory trace
                    </span>
                    {isTraceOpen && <Check className="h-3.5 w-3.5 text-[var(--accent)]" />}
                  </button>
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={() => setMentorMinimized(true)}
              title="Minimize Mentor to Floating Orb"
              aria-label="Minimize Mentor to Orb"
              className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-[6px] text-[var(--fg-secondary)] transition-colors hover:bg-[var(--bg-elevated)] hover:text-[var(--fg-primary)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
            >
              <Minimize2 className="h-4 w-4" strokeWidth={1.6} />
            </button>
          </div>
        </div>

        <Modal
          open={isTraceOpen}
          onClose={() => setTraceOpen(false)}
          title="Live Execution Memory Trace"
          subtitle={conceptData?.title}
          maxWidthClass="max-w-4xl"
        >
          <ConceptVisualizer
            conceptType={conceptData?.concept_type ?? "foundational_logic"}
            slug={conceptData?.slug}
          />
        </Modal>

        <Modal
          open={briefModalOpen && Boolean(conceptData)}
          onClose={() => setBriefModalOpen(false)}
          title={conceptData?.title ?? "Chapter Brief"}
          subtitle={
            conceptData
              ? `${CONCEPT_TYPE_LABELS[conceptData.concept_type] ?? conceptData.concept_type} · Tier ${conceptData.difficulty_tier}`
              : undefined
          }
          maxWidthClass="max-w-2xl"
        >
          {conceptData && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <Chip tone="neutral">
                  {CONCEPT_TYPE_LABELS[conceptData.concept_type] ??
                    conceptData.concept_type}
                </Chip>
                <Chip tone="neutral">Tier {conceptData.difficulty_tier}</Chip>
                {isColdStart && <Chip tone="accent">Fresh Chapter</Chip>}
              </div>
              <p className="text-sm leading-relaxed text-[var(--fg-secondary)]">
                {conceptData.overview_md || conceptData.description}
              </p>
            </div>
          )}
        </Modal>

        <div
          ref={scrollRef}
          aria-live="polite"
          className="flex flex-1 flex-col overflow-y-auto px-6 py-6"
        >
          <div className="mx-auto flex w-full max-w-[64ch] flex-1 flex-col space-y-5">
            {activeDoubtBanner}
            {mentorError && (
              <div
                role="alert"
                className="flex flex-wrap items-center justify-between gap-3 rounded-[8px] border border-[var(--danger-border)] bg-[var(--danger-soft)] px-4 py-3 text-[13px] text-[var(--fg-primary)]"
              >
                <div className="flex min-w-0 items-center gap-2">
                  <AlertCircle className="h-4 w-4 shrink-0 text-[var(--danger)]" />
                  <span className="truncate">
                    Mentor is offline — {mentorError}
                  </span>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => void retryLastMentorMessage()}
                    className="inline-flex cursor-pointer items-center gap-1 rounded-[6px] bg-[var(--bg-surface)] px-2.5 py-1 text-[12px] font-medium text-[var(--fg-primary)] hover:bg-[var(--bg-hover)]"
                  >
                    <RotateCcw className="h-3 w-3" />
                    Retry
                  </button>
                  <button
                    type="button"
                    aria-label="Dismiss mentor error"
                    onClick={clearMentorError}
                    className="inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-[6px] text-[var(--fg-secondary)] hover:bg-[var(--bg-hover)]"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            )}
            {!hasTeachMessages && !isStreamingChat && (
              <div className="flex flex-1 flex-col items-center justify-center py-8 text-center">
                <h2 className="text-[20px] font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
                  {conceptData
                    ? `Explore ${conceptData.title}`
                    : "Ready to explore this chapter"}
                </h2>
                <p className="mt-2 max-w-[42ch] text-[14px] leading-relaxed text-[var(--fg-secondary)]">
                  Ask a conceptual question, trace memory step by step, or start with a prompt below.
                </p>

                <div className="mt-6 flex flex-wrap justify-center gap-2">
                  {TEACH_QUICK_PROMPTS.map((q) => (
                    <button
                      key={q}
                      type="button"
                      disabled={isStreamingChat}
                      onClick={() => void handleSend(q)}
                      className="cursor-pointer rounded-full bg-[var(--bg-surface)] px-4 py-2 text-[13px] font-medium text-[var(--fg-primary)] transition-colors hover:bg-[var(--bg-elevated)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {q}
                    </button>
                  ))}
                </div>

                {conceptData?.overview_md && (
                  <article className="mt-8 w-full rounded-[8px] border border-[var(--border)] bg-[var(--bg-surface)] p-6 text-left">
                    <div className="mb-2 text-[11px] font-medium tracking-wide text-[var(--fg-muted)] uppercase">
                      Chapter Reference
                    </div>
                    {renderRichMessage(conceptData.overview_md, loadExampleIntoEditor)}
                  </article>
                )}
              </div>
            )}

            {messages.map((msg) => {
              if (msg.isNotice) {
                return (
                  <div
                    key={msg.id}
                    className="rounded-[6px] bg-[var(--bg-surface)] px-3.5 py-2 text-center text-[12px] text-[var(--fg-muted)]"
                  >
                    {msg.content}
                  </div>
                );
              }

              if (msg.role === "user") {
                return (
                  <div key={msg.id} className="flex justify-end">
                    <div className="max-w-[82%] rounded-[8px] bg-[var(--bg-elevated)] px-4 py-2.5 text-[14px] font-medium text-[var(--fg-primary)]">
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
                  className="rounded-[8px] bg-[var(--bg-surface)] p-6"
                >
                  <div className="mb-3 flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      {msg.persona_used && PERSONA_META[msg.persona_used] && (
                        <span className="rounded-full bg-[var(--bg-elevated)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--fg-secondary)]">
                          {PERSONA_META[msg.persona_used].label}
                        </span>
                      )}
                      {strategyLabel && (
                        <span className="rounded-full bg-[var(--bg-elevated)] px-2.5 py-0.5 text-[12px] text-[var(--fg-muted)]">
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
                          className={`inline-flex cursor-pointer items-center rounded-[6px] px-2.5 py-1 text-[12px] font-medium transition-colors ${
                            isScriptOpen
                              ? "bg-[var(--bg-hover)] text-[var(--fg-primary)]"
                              : "bg-[var(--bg-elevated)] text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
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
                        className={`inline-flex cursor-pointer items-center gap-1 rounded-[6px] px-2.5 py-1 text-[12px] font-medium transition-colors ${
                          isThisSpeaking
                            ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                            : "bg-[var(--bg-elevated)] text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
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
                    <div className="mb-3 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-3 py-2 text-sm leading-relaxed text-[var(--fg-secondary)]">
                      <div className="mb-1 text-xs font-medium text-[var(--fg-primary)]">
                        Speech Script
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
                    <div className="mt-3">
                      <Chip tone="accent">
                        <ShieldCheck className="h-3 w-3" />
                        Solution Guardrail Active
                      </Chip>
                    </div>
                  )}

                  {!isStreamingChat &&
                    msg.id === latestAssistantMsgId &&
                    speechDirectionByMessageId[msg.id]?.await_student_response &&
                    (speechDirectionByMessageId[msg.id]?.suggested_replies
                      ?.length ?? 0) > 0 && (
                      <div className="mt-4 flex flex-wrap items-center gap-2 pt-3">
                        {speechDirectionByMessageId[msg.id].suggested_replies
                          .slice(0, 3)
                          .map((reply) => (
                            <button
                              key={reply}
                              type="button"
                              onClick={() => void handleSend(reply)}
                              className="cursor-pointer rounded-full bg-[var(--bg-elevated)] px-3 py-1 text-[12px] font-medium text-[var(--fg-primary)] transition-colors hover:bg-[var(--bg-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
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
              <article className="rounded-[8px] bg-[var(--bg-surface)] p-6">
                {streamingBuffer ? (
                  renderRichMessage(streamingBuffer, loadExampleIntoEditor)
                ) : (
                  <div className="flex items-center gap-2 text-xs font-medium text-[var(--fg-secondary)]">
                    <Loader2 className="h-4 w-4 animate-spin text-[var(--accent)]" />
                    Preparing personalized lesson...
                  </div>
                )}
              </article>
            )}
          </div>
        </div>

        <div className="shrink-0 border-t border-[var(--border)] bg-[var(--bg-canvas)] px-6 py-3.5">
          <div className="mx-auto flex max-w-[64ch] items-center gap-2">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleSend();
              }}
              className="flex flex-1 items-center gap-2.5"
            >
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask a question or paste a snippet..."
                className="h-10 flex-1 rounded-[8px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-[14px] text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
              />
              <button
                type="submit"
                disabled={isStreamingChat || !input.trim()}
                className="inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-[8px] bg-[var(--accent)] px-4 text-[14px] font-medium text-[var(--accent-fg)] transition-colors hover:bg-[var(--accent-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-45"
              >
                <Send className="h-3.5 w-3.5" strokeWidth={1.6} />
                <span>Send</span>
              </button>
            </form>
          </div>
        </div>
      </section>
    );
  }

  // STAGE 2: PRACTICE MODE — Socratic AI Coach + Hint Ladder
  return (
    <section className="flex h-full flex-col overflow-hidden bg-[var(--bg-surface)]">
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-[var(--border)] px-3.5">
        <div className="flex items-center gap-1.5">
          <Chip tone="accent">Coach</Chip>
          {personaSelectorPill}
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setVoiceAutoSpeak(!isVoiceAutoSpeak)}
            title={isVoiceAutoSpeak ? "Auto-Speak On" : "Auto-Speak Off"}
            aria-label="Toggle Coach auto-speak"
            className={`cursor-pointer rounded-[2px] border p-1 transition-colors ${
              isVoiceAutoSpeak
                ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                : "border-[var(--border)] bg-[var(--bg-surface-2)] text-[var(--text-secondary)]"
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
            <Chip tone="accent">
              <Loader2 className="h-3 w-3 animate-spin" />
            </Chip>
          )}
          {speechStatus === "autoplay_blocked" && (
            <button
              type="button"
              onClick={resumeBlockedPlayback}
              className="inline-flex cursor-pointer items-center gap-1 rounded-[2px] border border-[var(--accent-border)] bg-[var(--accent-soft)] px-2 py-0.5 text-xs font-medium text-[var(--accent)]"
            >
              <Play className="h-3 w-3 fill-current" />
              Play
            </button>
          )}
          {speechStatus === "speaking" && (
            <button
              type="button"
              onClick={pauseSpeech}
              title="Pause voice"
              className="cursor-pointer rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface-2)] p-1 text-[var(--fg-primary)]"
            >
              <Pause className="h-3.5 w-3.5" />
            </button>
          )}
          {speechStatus === "paused" && (
            <button
              type="button"
              onClick={resumeSpeech}
              title="Resume voice"
              className="cursor-pointer rounded-[2px] border border-[var(--accent)] bg-[var(--accent-soft)] p-1 text-[var(--accent)]"
            >
              <Play className="h-3.5 w-3.5" />
            </button>
          )}
          {speechStatus !== "idle" && speechStatus !== "error" && (
            <button
              type="button"
              onClick={stopSpeech}
              title="Stop voice"
              className="cursor-pointer rounded-[2px] border border-[var(--danger-border)] bg-[var(--danger-soft)] p-1 text-[var(--danger)]"
            >
              <Square className="h-3 w-3 fill-current" />
            </button>
          )}
          {speechStatus === "error" && speechError && (
            <div className="inline-flex items-center gap-1 rounded-[2px] border border-[var(--danger-border)] bg-[var(--danger-soft)] px-1.5 py-0.5 text-xs text-[var(--danger)]">
              <AlertCircle className="h-3 w-3 shrink-0" />
              {pendingReplayScript && (
                <button
                  type="button"
                  onClick={retrySpeech}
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
            className="cursor-pointer rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] p-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          >
            <Minimize2 className="h-3.5 w-3.5" />
          </button>
          {onToggleCollapse && (
            <button
              type="button"
              onClick={onToggleCollapse}
              title="Collapse Coach panel"
              className="cursor-pointer rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] p-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              <ChevronsRight className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      {/* Hint Ladder */}
      <div className="shrink-0 border-b border-[var(--border)] bg-[var(--bg-canvas)]/45 px-3 py-3">
        <div className="mb-2 flex items-center justify-between text-xs font-medium text-[var(--fg-secondary)]">
          <span className="inline-flex items-center gap-1">
            <Lightbulb className="h-3.5 w-3.5 text-[var(--accent)]" />
            Hint Ladder
          </span>
          <span className="tabular-nums">{hintStep}/3</span>
        </div>
        <div className="flex items-center justify-between gap-2">
          {HINT_LADDER.map((step) => {
            const reached = hintStep >= step.level;
            return (
              <button
                key={step.level}
                type="button"
                disabled={isStreamingChat}
                onClick={() => {
                  setHintStep((prev) => Math.max(prev, step.level));
                  void handleSend(step.prompt);
                }}
                title={step.label}
                className="group flex flex-1 cursor-pointer flex-col items-center gap-1 disabled:opacity-50"
              >
                <span
                  className={`flex h-7 w-full items-center justify-center rounded-[2px] border text-xs font-medium tabular-nums transition-colors ${
                    reached
                      ? "border-[var(--accent)] bg-[var(--accent)] text-[var(--accent-fg)]"
                      : "border-[var(--border-strong)] bg-[var(--bg-surface-2)] text-[var(--fg-secondary)] group-hover:border-[var(--accent)] group-hover:text-[var(--accent)]"
                  }`}
                >
                  0{step.level}
                </span>
                <span className="truncate text-xs text-[var(--fg-secondary)] group-hover:text-[var(--fg-primary)]">
                  {step.label.replace(/^\d+\.\s*/, "")}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div
        ref={scrollRef}
        aria-live="polite"
        className="flex-1 space-y-3 overflow-y-auto p-3.5"
      >
        {activeDoubtBanner}
        {mentorError && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-2 rounded-[4px] border border-[var(--danger-border)] bg-[var(--danger-soft)] px-3 py-2 text-xs text-[var(--fg-primary)]"
          >
            <span className="min-w-0 truncate">Mentor offline: {mentorError}</span>
            <button
              type="button"
              onClick={() => void retryLastMentorMessage()}
              className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-[4px] bg-[var(--bg-surface)] px-2 py-1 text-xs font-medium text-[var(--fg-primary)] hover:bg-[var(--bg-hover)]"
            >
              <RotateCcw className="h-3 w-3" />
              Retry
            </button>
          </div>
        )}
        {messages.length === 0 && !isStreamingChat && (
          <div className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] p-3.5 text-sm leading-relaxed text-[var(--fg-secondary)]">
            Coach Mode is active. Run your code or step through the Hint Ladder
            above — I will guide your debugging without spoiling the solution.
          </div>
        )}

        {messages.map((msg) => {
          if (msg.isNotice) {
            return (
              <div
                key={msg.id}
                className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-3 py-1.5 text-center text-xs text-[var(--fg-secondary)]"
              >
                {msg.content}
              </div>
            );
          }

          if (msg.role === "user") {
            return (
              <div key={msg.id} className="flex justify-end">
                <div className="max-w-[88%] rounded-[2px] border border-[var(--accent-border)] bg-[var(--accent-soft)] px-3 py-2 text-sm font-medium text-[var(--fg-primary)]">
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
              className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] p-3.5 text-sm"
            >
              <div className="mb-2 flex items-center justify-between gap-1.5">
                <div className="flex flex-wrap items-center gap-1">
                  {msg.persona_used && PERSONA_META[msg.persona_used] && (
                    <Chip tone="accent">
                      {PERSONA_META[msg.persona_used].label}
                    </Chip>
                  )}
                  {strategyLabel && (
                    <Chip tone="neutral">
                      {strategyLabel}
                    </Chip>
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
                      className={`cursor-pointer rounded-[2px] border px-2 py-0.5 text-xs font-medium ${
                        isScriptOpen
                          ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                          : "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--fg-secondary)]"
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
                    className={`inline-flex cursor-pointer items-center gap-1 rounded-[2px] border px-2 py-0.5 text-xs font-medium ${
                      isThisSpeaking
                        ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                        : "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--fg-secondary)]"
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
                <div className="mb-2.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-2.5 py-2 text-xs leading-relaxed text-[var(--fg-secondary)]">
                  <p className="whitespace-pre-wrap">{speechScript}</p>
                </div>
              )}

              {renderRichMessage(msg.content, loadExampleIntoEditor)}

              {msg.leak_guard_triggered && (
                <div className="mt-2.5">
                  <Chip tone="accent">
                    <ShieldCheck className="h-3 w-3" />
                    Guardrail Active
                  </Chip>
                </div>
              )}

              {!isStreamingChat &&
                msg.id === latestAssistantMsgId &&
                speechDirectionByMessageId[msg.id]?.await_student_response &&
                (speechDirectionByMessageId[msg.id]?.suggested_replies
                  ?.length ?? 0) > 0 && (
                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-[var(--border)] pt-2.5">
                    {speechDirectionByMessageId[msg.id].suggested_replies
                      .slice(0, 3)
                      .map((reply) => (
                        <button
                          key={reply}
                          type="button"
                          onClick={() => void handleSend(reply)}
                          className="cursor-pointer rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-2.5 py-1 text-xs font-medium text-[var(--fg-primary)] hover:border-[var(--accent)] hover:text-[var(--accent)]"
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
          <div className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] p-3.5 text-xs">
            {streamingBuffer ? (
              renderRichMessage(streamingBuffer, loadExampleIntoEditor)
            ) : (
              <div className="flex items-center gap-2 text-xs font-medium text-[var(--fg-secondary)]">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--accent)]" />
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
        className="shrink-0 border-t border-[var(--border)] bg-[var(--bg-surface)] p-3"
      >
        <div className="flex items-center gap-1.5">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask for a hint..."
            className="h-9 flex-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-3 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent)] focus:outline-none"
          />
          <Button
            type="submit"
            variant="primary"
            size="sm"
            loading={isStreamingChat}
            disabled={isStreamingChat || !input.trim()}
            aria-label="Send message"
            iconLeft={<Send className="h-3.5 w-3.5" />}
          />
        </div>
      </form>
    </section>
  );
}
