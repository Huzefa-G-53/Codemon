"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Editor, { type OnMount } from "@monaco-editor/react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  AlertTriangle,
  ArrowLeft,
  Bot,
  Flag,
  Lightbulb,
  Loader2,
  ShieldAlert,
} from "lucide-react";
import {
  abandonBugHuntAttempt,
  accuseBugHuntAttempt,
  probeBugHuntAttempt,
  requestBugHuntHint,
} from "@/lib/api";
import { ensureCodemonMonacoThemes } from "@/lib/monacoTheme";
import type {
  BugClass,
  BugHuntAbandonResponse,
  BugHuntAccuseResponse,
  BugHuntAttempt,
  BugHuntLiveStage,
  BugHuntLiveStageEntry,
  BugHuntSourcePref,
} from "@/types/bugHunt";
import type { Language } from "@/types/workspace";
import { describeInputSpec } from "@/components/arena/bughunt/inputFormatHelper";
import { BugHuntSourceControl } from "@/components/arena/bughunt/BugHuntSourceControl";
import { LiveGenerationCard } from "@/components/arena/bughunt/LiveGenerationCard";
import {
  ProbeConsole,
  type ProbeHistoryEntry,
} from "@/components/arena/bughunt/ProbeConsole";
import { AccusePanel } from "@/components/arena/bughunt/AccusePanel";

const MONACO_LANG: Record<Language, string> = {
  c: "c",
  cpp: "cpp",
  java: "java",
  python: "python",
};

const LANG_BADGE: Record<Language, string> = {
  c: "C17 · ASan/UBSan",
  cpp: "C++20 · ASan/UBSan",
  java: "Java 17",
  python: "Python 3",
};

interface BugHuntBoardProps {
  attempt: BugHuntAttempt;
  onBackToCatalog: () => void;
  onCompleted?: () => void | Promise<void>;
  onRegenerate?: () => void | Promise<void>;
  busyRegenerate?: boolean;
  liveStage?: BugHuntLiveStage | null;
  liveStages?: BugHuntLiveStageEntry[];
  sourcePref?: BugHuntSourcePref;
  liveEnabled?: boolean;
  onChangeSourcePref?: (next: BugHuntSourcePref) => void;
}

type MonacoEditorInstance = Parameters<OnMount>[0];
type MonacoApi = Parameters<OnMount>[1];

export function BugHuntBoard({
  attempt,
  onBackToCatalog,
  onCompleted,
  onRegenerate,
  busyRegenerate = false,
  liveStage = null,
  liveStages = [],
  sourcePref = "auto",
  liveEnabled = false,
  onChangeSourcePref,
}: BugHuntBoardProps) {
  const [status, setStatus] = useState(attempt.status);
  const [probesUsed, setProbesUsed] = useState(attempt.probes_used);
  const [probesRemaining, setProbesRemaining] = useState(
    attempt.probes_remaining,
  );
  const [canAccuse, setCanAccuse] = useState(attempt.can_accuse);
  const [hintsUsed, setHintsUsed] = useState(attempt.hints_used);
  const [hintsRevealed, setHintsRevealed] = useState<string[]>(
    attempt.hints_revealed,
  );
  const [stdin, setStdin] = useState(
    attempt.sample_tests[0]?.stdin?.trim() ?? "",
  );
  const [history, setHistory] = useState<ProbeHistoryEntry[]>([]);
  const [selectedLine, setSelectedLine] = useState<number | null>(null);
  const [accuseResult, setAccuseResult] =
    useState<BugHuntAccuseResponse | null>(null);
  const [abandonResult, setAbandonResult] =
    useState<BugHuntAbandonResponse | null>(null);
  const [confirmAbandon, setConfirmAbandon] = useState(false);
  const [busyProbe, setBusyProbe] = useState(false);
  const [busyAction, setBusyAction] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const editorRef = useRef<MonacoEditorInstance | null>(null);
  const monacoRef = useRef<MonacoApi | null>(null);
  const decorationsRef = useRef<string[]>([]);

  const totalLines = useMemo(
    () => attempt.ai_code.split("\n").length,
    [attempt.ai_code],
  );
  const finished = Boolean(accuseResult || abandonResult);
  const inputRules = useMemo(
    () => describeInputSpec(attempt.input_spec),
    [attempt.input_spec],
  );

  // Sync Monaco line highlight decorations for suspect line and true bug lines
  useEffect(() => {
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    if (!editor || !monaco) return;

    const decs: Array<{
      range: InstanceType<MonacoApi["Range"]>;
      options: Record<string, unknown>;
    }> = [];

    const revealedLines =
      accuseResult?.bug_lines ?? abandonResult?.bug_lines ?? [];

    for (const ln of revealedLines) {
      decs.push({
        range: new monaco.Range(ln, 1, ln, 1),
        options: {
          isWholeLine: true,
          className: "codemon-bughunt-true-bug-line",
          glyphMarginClassName: "codemon-bughunt-suspect-glyph",
        },
      });
    }

    if (selectedLine !== null && !revealedLines.includes(selectedLine)) {
      decs.push({
        range: new monaco.Range(selectedLine, 1, selectedLine, 1),
        options: {
          isWholeLine: true,
          className: "codemon-bughunt-suspect-line",
          glyphMarginClassName: "codemon-bughunt-suspect-glyph",
        },
      });
    }

    decorationsRef.current = editor.deltaDecorations(
      decorationsRef.current,
      decs,
    );
  }, [selectedLine, accuseResult, abandonResult]);

  useEffect(() => {
    if (!confirmAbandon) return;
    const t = window.setTimeout(() => setConfirmAbandon(false), 3500);
    return () => window.clearTimeout(t);
  }, [confirmAbandon]);

  const handleMount: OnMount = (editor, monaco) => {
    editorRef.current = editor;
    monacoRef.current = monaco;
    editor.onMouseDown((ev) => {
      const ln = ev.target?.position?.lineNumber;
      if (ln && ln >= 1) {
        setSelectedLine(ln);
      }
    });
  };

  const handleProbe = useCallback(async () => {
    if (busyProbe || finished) return;
    setBusyProbe(true);
    setErrorMsg(null);
    try {
      const res = await probeBugHuntAttempt(attempt.attempt_id, stdin);
      setHistory((prev) => [
        ...prev,
        { id: prev.length + 1, stdin, verdict: res },
      ]);
      setProbesUsed(res.probes_used);
      setProbesRemaining(res.probes_remaining);
      setStatus(res.status);
      setCanAccuse(res.can_accuse);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Probe failed");
    } finally {
      setBusyProbe(false);
    }
  }, [attempt.attempt_id, busyProbe, finished, stdin]);

  const handleHint = async () => {
    if (busyAction || finished || hintsUsed >= attempt.total_hints) return;
    setBusyAction(true);
    setErrorMsg(null);
    try {
      const res = await requestBugHuntHint(attempt.attempt_id);
      setHintsUsed(res.hints_used);
      setHintsRevealed(res.hints_revealed);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to fetch hint");
    } finally {
      setBusyAction(false);
    }
  };

  const handleAccuse = async (line: number, bugClass: BugClass) => {
    if (busyAction || finished) return;
    setBusyAction(true);
    setErrorMsg(null);
    try {
      const res = await accuseBugHuntAttempt(attempt.attempt_id, {
        line,
        bug_class: bugClass,
      });
      setAccuseResult(res);
      if (onCompleted) {
        await onCompleted();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Accusation failed");
    } finally {
      setBusyAction(false);
    }
  };

  const handleAbandon = async () => {
    if (!confirmAbandon) {
      setConfirmAbandon(true);
      return;
    }
    setConfirmAbandon(false);
    setBusyAction(true);
    setErrorMsg(null);
    try {
      const res = await abandonBugHuntAttempt(attempt.attempt_id);
      setAbandonResult(res);
      setStatus("abandoned");
      if (onCompleted) {
        await onCompleted();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Abandon failed");
    } finally {
      setBusyAction(false);
    }
  };

  const hintsRemaining = Math.max(0, attempt.total_hints - hintsUsed);

  return (
    <div className="space-y-4 overflow-x-hidden text-[#F8FAFC]">
      {/* Top Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-[4px] border border-[#272E42] bg-[#141822] px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={onBackToCatalog}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-[3px] border border-[#272E42] bg-[#1B2130] px-2.5 py-1 font-mono text-xs text-[#CBD5E1] hover:border-[#E04F33] hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Challenges
          </button>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-[11px] uppercase tracking-wider text-[#F59E0B]">
                {attempt.concept_title}
              </span>
              <span className="rounded-[2px] border border-[#272E42] bg-[#0C0E14] px-2 py-0.5 font-mono text-[11px] text-[#94A3B8]">
                {LANG_BADGE[attempt.language] ?? attempt.language}
              </span>
              {(attempt.source === "live" || attempt.generated_live) ? (
                <span
                  title={
                    attempt.llm_model
                      ? `Generated live by ${attempt.llm_model}${
                          attempt.generation_ms
                            ? ` (${(attempt.generation_ms / 1000).toFixed(1)}s)`
                            : ""
                        }`
                      : "Live-generated challenge"
                  }
                  className="rounded-[2px] border border-[#38BDF8]/50 bg-[#38BDF8]/15 px-2 py-0.5 font-mono text-[11px] uppercase tracking-wider text-[#7DD3FC]"
                >
                  Live-generated
                </span>
              ) : (attempt.source === "pool_fallback" ||
                  attempt.source === "pool" ||
                  attempt.generated) && (
                <span
                  title={
                    attempt.source === "pool_fallback"
                      ? "Served from verified topic pool (live fallback)"
                      : "Served from verified topic pool"
                  }
                  className="rounded-[2px] border border-[#F59E0B]/40 bg-[#F59E0B]/10 px-2 py-0.5 font-mono text-[11px] uppercase tracking-wider text-[#FDE68A]"
                >
                  {attempt.source === "pool_fallback"
                    ? "From pool (fallback)"
                    : "From pool"}
                </span>
              )}
            </div>
            <h2 className="text-base font-semibold tracking-tight text-[#F8FAFC]">
              {attempt.title}
            </h2>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {onChangeSourcePref && (
            <BugHuntSourceControl
              value={sourcePref}
              liveEnabled={liveEnabled}
              onChange={onChangeSourcePref}
              layoutId="bughunt-board-source-tabs"
            />
          )}
          {onRegenerate && (
            <button
              type="button"
              disabled={busyAction || busyRegenerate || !attempt.has_pool}
              title={
                attempt.has_pool
                  ? "Serve a new challenge from this topic pool"
                  : "No generated pool available for this concept"
              }
              onClick={() => void onRegenerate()}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-[3px] border border-[#38BDF8]/40 bg-[#38BDF8]/10 px-3 py-1.5 font-mono text-xs text-[#BAE6FD] transition-colors hover:bg-[#38BDF8]/20 disabled:cursor-not-allowed disabled:opacity-45"
            >
              {busyRegenerate && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              New code ↻
            </button>
          )}
          <button
            type="button"
            disabled={busyAction || finished || hintsRemaining === 0}
            onClick={() => void handleHint()}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-[3px] border border-[#F59E0B]/40 bg-[#F59E0B]/10 px-3 py-1.5 font-mono text-xs text-[#FDE68A] transition-colors hover:bg-[#F59E0B]/20 disabled:cursor-not-allowed disabled:opacity-45"
          >
            <Lightbulb className="h-3.5 w-3.5 text-[#F59E0B]" />
            Hint ({hintsRemaining} left · −25% score)
          </button>

          {!finished && (
            <button
              type="button"
              disabled={busyAction}
              onClick={() => void handleAbandon()}
              className={`inline-flex cursor-pointer items-center gap-1.5 rounded-[3px] border px-3 py-1.5 font-mono text-xs transition-colors ${
                confirmAbandon
                  ? "border-[#EF4444] bg-[#EF4444] text-white"
                  : "border-[#272E42] bg-[#0C0E14] text-[#94A3B8] hover:border-[#EF4444]/60 hover:text-[#FCA5A5]"
              }`}
            >
              {busyAction ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Flag className="h-3.5 w-3.5" />
              )}
              {confirmAbandon ? "Confirm Give Up?" : "Give Up"}
            </button>
          )}
        </div>
      </div>

      {busyRegenerate && liveStage && (
        <LiveGenerationCard currentStage={liveStage} stages={liveStages} />
      )}

      {attempt.fallback_notice && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-[4px] border border-[#F59E0B]/50 bg-[#F59E0B]/10 px-4 py-2 font-mono text-xs text-[#FDE68A]"
        >
          <AlertTriangle className="h-4 w-4 shrink-0 text-[#F59E0B]" />
          <span>{attempt.fallback_notice}</span>
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-[4px] border border-[#EF4444]/50 bg-[#EF4444]/10 px-4 py-2.5 font-mono text-xs text-[#FCA5A5]"
        >
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* 3-Column Obsidian Workbench (stacks vertically on mobile) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* LEFT: Task Statement + Input-Format Card + Sample Tests + Hints */}
        <div className="min-w-0 space-y-4 lg:col-span-3">
          <div className="rounded-[4px] border border-[#272E42] bg-[#141822] p-4">
            <div className="font-mono text-[11px] uppercase tracking-wider text-[#94A3B8]">
              Specification
            </div>
            <div className="mt-2 space-y-2 text-sm leading-relaxed text-[#CBD5E1]">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {attempt.task_markdown}
              </ReactMarkdown>
            </div>
          </div>

          <div className="rounded-[4px] border border-[#272E42] bg-[#141822] p-4">
            <div className="font-mono text-[11px] uppercase tracking-wider text-[#F59E0B]">
              Input Contract
            </div>
            <ul className="mt-2 space-y-1 font-mono text-xs text-[#CBD5E1]">
              {inputRules.map((rule, idx) => (
                <li key={idx}>• {rule}</li>
              ))}
            </ul>
          </div>

          <div className="rounded-[4px] border border-[#272E42] bg-[#141822] p-4">
            <div className="font-mono text-[11px] uppercase tracking-wider text-[#86EFAC]">
              Visible Sample Tests (AI Passed)
            </div>
            <div className="mt-2 space-y-2">
              {attempt.sample_tests.map((tc, idx) => (
                <div
                  key={idx}
                  className="grid grid-cols-2 gap-2 rounded-[3px] border border-[#272E42] bg-[#16181D] p-2 font-mono text-xs"
                >
                  <div>
                    <span className="block text-[10px] uppercase text-[#94A3B8]">
                      stdin
                    </span>
                    <pre className="mt-0.5 whitespace-pre-wrap break-all text-[#F8FAFC]">
                      {tc.stdin.trim()}
                    </pre>
                  </div>
                  <div>
                    <span className="block text-[10px] uppercase text-[#86EFAC]">
                      output
                    </span>
                    <pre className="mt-0.5 whitespace-pre-wrap break-all text-[#F8FAFC]">
                      {tc.expected_stdout.trim()}
                    </pre>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {hintsRevealed.length > 0 && (
            <div className="rounded-[4px] border border-[#F59E0B]/40 bg-[#F59E0B]/10 p-4">
              <div className="font-mono text-[11px] uppercase tracking-wider text-[#F59E0B]">
                Hints Revealed ({hintsRevealed.length}/{attempt.total_hints})
              </div>
              <ol className="mt-2 list-decimal space-y-1.5 pl-4 text-xs leading-relaxed text-[#FDE68A]">
                {hintsRevealed.map((h, idx) => (
                  <li key={idx}>{h}</li>
                ))}
              </ol>
            </div>
          )}
        </div>

        {/* CENTER: Read-Only Monaco Dark Syntax Island with Gutter Line Selection */}
        <div className="min-w-0 lg:col-span-5 xl:col-span-6">
          <div className="flex h-full flex-col overflow-hidden rounded-[4px] border border-[#2A2D36] bg-[#16181D]">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#2A2D36] bg-[#272A34] px-3.5 py-2.5">
              <div className="flex items-center gap-2">
                <Bot className="h-4 w-4 text-[#F59E0B]" />
                <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[#FDE68A]">
                  AI-generated — may contain a bug
                </span>
              </div>
              <span className="inline-flex items-center gap-1 font-mono text-[11px] text-[#CBD5E1]">
                <ShieldAlert className="h-3 w-3 text-[#E04F33]" />
                {selectedLine ? `Marked L${selectedLine}` : "Click line to mark"}
              </span>
            </div>

            <div className="min-h-[460px] flex-1">
              <Editor
                height="540px"
                theme="codemon-dark"
                beforeMount={ensureCodemonMonacoThemes}
                language={MONACO_LANG[attempt.language] ?? attempt.language}
                value={attempt.ai_code}
                onMount={handleMount}
                options={{
                  readOnly: true,
                  domReadOnly: true,
                  lineNumbers: "on",
                  lineNumbersMinChars: 3,
                  folding: false,
                  glyphMargin: true,
                  wordWrap: "on",
                  wrappingIndent: "indent",
                  minimap: { enabled: false },
                  fontSize: 13.5,
                  automaticLayout: true,
                  scrollBeyondLastLine: false,
                  renderLineHighlight: "all",
                  padding: { top: 10, bottom: 10 },
                }}
              />
            </div>

            <div className="border-t border-[#2A2D36] bg-[#141822] px-3.5 py-2 font-mono text-[11px] text-[#94A3B8]">
              Status:{" "}
              <span className="text-[#F8FAFC]">
                {status === "broken"
                  ? "Bug triggered — locate line & classify"
                  : status === "abandoned"
                    ? "Abandoned"
                    : "Probing"}
              </span>
            </div>
          </div>
        </div>

        {/* RIGHT: ProbeConsole + AccusePanel */}
        <div className="min-w-0 space-y-4 lg:col-span-4 xl:col-span-3">
          <ProbeConsole
            inputSpec={attempt.input_spec}
            stdin={stdin}
            onChangeStdin={setStdin}
            onSubmitProbe={() => void handleProbe()}
            busy={busyProbe}
            finished={finished}
            probeBudget={attempt.probe_budget}
            probesUsed={probesUsed}
            probesRemaining={probesRemaining}
            history={history}
          />

          <AccusePanel
            canAccuse={canAccuse}
            selectedLine={selectedLine}
            totalLines={totalLines}
            onSelectLine={setSelectedLine}
            onSubmitAccuse={(ln, bc) => void handleAccuse(ln, bc)}
            busy={busyAction}
            accuseResult={accuseResult}
            abandonResult={abandonResult}
            onBackToCatalog={onBackToCatalog}
          />
        </div>
      </div>
    </div>
  );
}
