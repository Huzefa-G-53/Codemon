"use client";

import { useEffect, useRef, useState } from "react";
import Editor, { type OnMount } from "@monaco-editor/react";
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Cpu,
  Loader2,
  Lock,
  MessageSquare,
  Play,
  Terminal,
  X,
} from "lucide-react";
import { ConceptVisualizer } from "@/components/ui/ConceptVisualizer";
import { Button, ProgressBar } from "@/components/ui/ds";
import { ensureCodemonMonacoThemes, getCodemonMonacoTheme } from "@/lib/monacoTheme";
import { useThemeStore } from "@/store/useThemeStore";
import { getActiveCodeKey, useWorkspaceStore } from "@/store/useWorkspaceStore";
import {
  ALL_LANGUAGES,
  LANGUAGE_LABELS,
  type ErrorTag,
  type Language,
  type WorkspaceStage,
} from "@/types/workspace";

const MONACO_LANGUAGE_MAP: Record<Language, string> = {
  c: "c",
  cpp: "cpp",
  java: "java",
  python: "python",
};

type ConsoleTab = "results" | "stdin";

const ERROR_TAG_LABELS: Record<ErrorTag, string> = {
  syntax_error: "Syntax / Parse Error",
  null_deref: "Null / Invalid Pointer",
  out_of_bounds: "Array / Memory Bounds",
  memory_corruption: "Memory Corruption (UAF / Free)",
  integer_overflow: "Signed Integer Overflow",
  zero_division: "Division by Zero",
  recursion_or_loop: "Infinite Loop / Stack Overflow",
  type_or_symbol: "Type / Undeclared Symbol",
  logic_mismatch: "Output Logic Mismatch",
};

interface ParsedDiagnostic {
  line: number;
  column: number;
  message: string;
  severity: "error" | "warning";
}

function parseCodeDiagnostics(
  sources: Array<string | null | undefined>,
): ParsedDiagnostic[] {
  const seen = new Set<string>();
  const out: ParsedDiagnostic[] = [];
  const push = (d: ParsedDiagnostic) => {
    const key = `${d.line}:${d.severity}:${d.message}`;
    if (!seen.has(key) && d.line >= 1) {
      seen.add(key);
      out.push(d);
    }
  };

  for (const raw of sources) {
    if (!raw) continue;
    const lines = raw.split(/\r?\n/);
    const lastNonEmpty =
      [...lines].reverse().find((l) => l.trim().length > 0)?.trim() ??
      "Runtime error";

    for (const lineText of lines) {
      const gcc = lineText.match(
        /[^\s:]+\.(?:c|cpp):(\d+)(?::(\d+))?:\s*(error|warning):\s*(.+)$/i,
      );
      if (gcc) {
        push({
          line: Number(gcc[1]),
          column: gcc[2] ? Number(gcc[2]) : 1,
          severity: gcc[3].toLowerCase() === "warning" ? "warning" : "error",
          message: gcc[4].trim(),
        });
        continue;
      }
      const javac = lineText.match(
        /[^\s:]+\.java:(\d+):\s*(error|warning):\s*(.+)$/i,
      );
      if (javac) {
        push({
          line: Number(javac[1]),
          column: 1,
          severity: javac[2].toLowerCase() === "warning" ? "warning" : "error",
          message: javac[3].trim(),
        });
        continue;
      }
      const asan = lineText.match(
        /#\d+\s+.*[^\s:]+\.(?:c|cpp):(\d+)(?::(\d+))?/,
      );
      if (asan) {
        push({
          line: Number(asan[1]),
          column: asan[2] ? Number(asan[2]) : 1,
          severity: "error",
          message:
            lines
              .find((l) =>
                /ERROR:\s*(AddressSanitizer|UndefinedBehaviorSanitizer)/i.test(
                  l,
                ),
              )
              ?.trim() ?? lastNonEmpty,
        });
        continue;
      }
      const py = lineText.match(/File\s+"[^"]*\.py",\s+line\s+(\d+)/i);
      if (py) {
        push({
          line: Number(py[1]),
          column: 1,
          severity: "error",
          message: lastNonEmpty,
        });
      }
    }
  }
  return out;
}

export function EditorConsolePane() {
  const theme = useThemeStore((s) => s.theme);
  const [activeTab, setActiveTab] = useState<ConsoleTab>("results");
  const [editorPct, setEditorPct] = useState(56);
  const [runPhaseTick, setRunPhaseTick] = useState(0);
  const [expandedCaseIdx, setExpandedCaseIdx] = useState<number | null>(null);

  const paneRef = useRef<HTMLElement | null>(null);
  const draggingRef = useRef(false);

  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const conceptData = useWorkspaceStore((s) => s.conceptData);
  const cognitiveState = useWorkspaceStore((s) => s.cognitiveState);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const selectedOptionIndex = useWorkspaceStore((s) => s.selectedOptionIndex);
  const optionFeedbackByQuestion = useWorkspaceStore(
    (s) => s.optionFeedbackByQuestion,
  );
  const setSelectedOptionIndex = useWorkspaceStore(
    (s) => s.setSelectedOptionIndex,
  );
  const submitOptionAnswer = useWorkspaceStore((s) => s.submitOptionAnswer);
  const language = useWorkspaceStore((s) => s.language);
  const setLanguage = useWorkspaceStore((s) => s.setLanguage);
  const codeByKey = useWorkspaceStore((s) => s.codeByKey);
  const draftSavedAt = useWorkspaceStore((s) => s.draftSavedAt);
  const customStdin = useWorkspaceStore((s) => s.customStdin);
  const lastExecution = useWorkspaceStore((s) => s.lastExecution);
  const lastEvaluation = useWorkspaceStore((s) => s.lastEvaluation);
  const isRunning = useWorkspaceStore((s) => s.isRunning);
  const isSubmitting = useWorkspaceStore((s) => s.isSubmitting);
  const isTraceOpen = useWorkspaceStore((s) => s.isTraceOpen);
  const traceResult = useWorkspaceStore((s) => s.traceResult);
  const tracedCodeSnapshot = useWorkspaceStore((s) => s.tracedCodeSnapshot);
  const traceLoading = useWorkspaceStore((s) => s.traceLoading);
  const activeTraceStepIndex = useWorkspaceStore((s) => s.activeTraceStepIndex);

  const updateCode = useWorkspaceStore((s) => s.updateCode);
  const setCustomStdin = useWorkspaceStore((s) => s.setCustomStdin);
  const runCodeTrace = useWorkspaceStore((s) => s.runCodeTrace);
  const inspectCounterexampleInVisualizer = useWorkspaceStore(
    (s) => s.inspectCounterexampleInVisualizer,
  );
  const submitDefensePrediction = useWorkspaceStore(
    (s) => s.submitDefensePrediction,
  );
  const defenseSubmitting = useWorkspaceStore((s) => s.defenseSubmitting);
  const defenseResultsByToken = useWorkspaceStore(
    (s) => s.defenseResultsByToken,
  );
  const setTraceOpen = useWorkspaceStore((s) => s.setTraceOpen);
  const sendMentorMessage = useWorkspaceStore((s) => s.sendMentorMessage);

  const [defenseInput, setDefenseInput] = useState("");
  const [editorReady, setEditorReady] = useState(false);
  const editorRef = useRef<Parameters<OnMount>[0] | null>(null);
  const monacoRef = useRef<Parameters<OnMount>[1] | null>(null);
  const decorationsRef = useRef<string[]>([]);

  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
  const activeQuestion = conceptData?.questions.find(
    (q) => q.id === activeQuestionId,
  );
  const activeQuestionType = activeQuestion?.question_type ?? "code";
  const isOptionQuestion =
    stage === "practice" &&
    (activeQuestionType === "mcq" || activeQuestionType === "predict");
  const optionFeedback = activeQuestionId
    ? optionFeedbackByQuestion[activeQuestionId] ?? null
    : null;

  useEffect(() => {
    if (!isRunning && !isSubmitting) return;
    const t0 = window.setTimeout(() => setRunPhaseTick(1), 0);
    const t1 = window.setTimeout(() => setRunPhaseTick(2), 260);
    const t2 = window.setTimeout(() => setRunPhaseTick(3), 750);
    return () => {
      window.clearTimeout(t0);
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    };
  }, [isRunning, isSubmitting]);

  useEffect(() => {
    const onMove = (e: PointerEvent) => {
      if (!draggingRef.current || !paneRef.current) return;
      const rect = paneRef.current.getBoundingClientRect();
      if (rect.height <= 0) return;
      const pct = ((e.clientY - rect.top) / rect.height) * 100;
      setEditorPct(Math.max(30, Math.min(78, pct)));
    };
    const onUp = () => {
      if (draggingRef.current) {
        draggingRef.current = false;
        document.body.style.cursor = "";
        document.body.style.userSelect = "";
      }
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
  }, []);

  useEffect(() => {
    if (!isOptionQuestion) return;
    const optionCount = activeQuestion?.options?.length ?? 0;
    if (optionCount === 0) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const num = Number(e.key);
      if (num >= 1 && num <= optionCount) {
        setSelectedOptionIndex(num - 1);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOptionQuestion, activeQuestion?.options?.length, setSelectedOptionIndex]);

  const supportedLanguages: Language[] =
    activeQuestion?.supported_languages ?? ALL_LANGUAGES;
  const showPracticeTrace = stage === "practice" && isTraceOpen;
  const codeKey = getActiveCodeKey(
    stage,
    conceptSlug,
    activeQuestionId,
    language,
  );
  const currentCode = codeByKey[codeKey] ?? "";

  useEffect(() => {
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    if (!editorReady || !editor || !monaco) return;

    const isFreshTrace =
      isTraceOpen &&
      traceResult !== null &&
      tracedCodeSnapshot !== null &&
      tracedCodeSnapshot === currentCode;
    const steps = isFreshTrace ? traceResult.steps : [];
    const safeIdx =
      steps.length > 0 ? Math.min(activeTraceStepIndex, steps.length - 1) : -1;
    const activeStep = safeIdx >= 0 ? steps[safeIdx] : null;
    const model = editor.getModel();
    const maxLine = model ? model.getLineCount() : 0;

    if (!activeStep || activeStep.line < 1 || activeStep.line > maxLine) {
      decorationsRef.current = editor.deltaDecorations(
        decorationsRef.current,
        [],
      );
      return;
    }

    const isCrashStep =
      (traceResult?.status === "runtime_error" ||
        traceResult?.status === "timeout") &&
      safeIdx === steps.length - 1;

    decorationsRef.current = editor.deltaDecorations(
      decorationsRef.current,
      [
        {
          range: new monaco.Range(activeStep.line, 1, activeStep.line, 1),
          options: {
            isWholeLine: true,
            className: isCrashStep
              ? "codemon-trace-crash-line"
              : "codemon-trace-active-line",
          },
        },
      ],
    );
    editor.revealLineInCenterIfOutsideViewport(activeStep.line);
  }, [
    editorReady,
    isTraceOpen,
    traceResult,
    tracedCodeSnapshot,
    activeTraceStepIndex,
    currentCode,
  ]);

  useEffect(() => {
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    if (!editorReady || !editor || !monaco) return;
    const model = editor.getModel();
    if (!model) return;

    if (lastExecution?.passed && (!traceResult || traceResult.status === "ok")) {
      monaco.editor.setModelMarkers(model, "codemon-diagnostics", []);
      return;
    }

    const parsed = parseCodeDiagnostics([
      lastExecution && !lastExecution.passed ? lastExecution.stderr : null,
      lastExecution && !lastExecution.passed
        ? lastExecution.sanitizer_summary
        : null,
      traceResult && traceResult.status !== "ok"
        ? traceResult.error_message
        : null,
    ]);

    const maxLine = model.getLineCount();
    const markers = parsed
      .filter((d) => d.line >= 1 && d.line <= maxLine)
      .map((d) => ({
        startLineNumber: d.line,
        endLineNumber: d.line,
        startColumn: Math.max(
          1,
          Math.min(d.column, model.getLineMaxColumn(d.line)),
        ),
        endColumn: model.getLineMaxColumn(d.line),
        message: d.message,
        severity:
          d.severity === "warning"
            ? monaco.MarkerSeverity.Warning
            : monaco.MarkerSeverity.Error,
      }));

    monaco.editor.setModelMarkers(model, "codemon-diagnostics", markers);
  }, [editorReady, lastExecution, traceResult]);

  useEffect(() => {
    if (!editorReady || !monacoRef.current) return;
    monacoRef.current.editor.setTheme(getCodemonMonacoTheme(theme));
  }, [editorReady, theme]);

  const handleEditorMount: OnMount = (editor, monaco) => {
    editorRef.current = editor;
    monacoRef.current = monaco;
    ensureCodemonMonacoThemes(monaco);
    monaco.editor.setTheme(getCodemonMonacoTheme(theme));
    setEditorReady(true);

    editor.addAction({
      id: "codemon-run-code",
      label: "Run Code",
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter],
      run: () => {
        void useWorkspaceStore.getState().runScratchpad();
      },
    });
    editor.addAction({
      id: "codemon-trace-code",
      label: "Trace Execution",
      keybindings: [
        monaco.KeyMod.CtrlCmd | monaco.KeyMod.Alt | monaco.KeyCode.Enter,
      ],
      run: () => {
        void useWorkspaceStore.getState().runCodeTrace();
      },
    });
    editor.addAction({
      id: "codemon-submit-solution",
      label: "Submit Solution",
      keybindings: [
        monaco.KeyMod.CtrlCmd | monaco.KeyMod.Shift | monaco.KeyCode.Enter,
      ],
      run: () => {
        const st = useWorkspaceStore.getState();
        if (st.stageByConcept[st.conceptSlug] === "practice") {
          void st.submitSolution();
        }
      },
    });

    editor.onDidChangeModelContent((e) => {
      if (e.isFlush) return;
      const model = editor.getModel();
      if (model) {
        const existing = monaco.editor.getModelMarkers({
          owner: "codemon-diagnostics",
          resource: model.uri,
        });
        if (existing.length > 0) {
          const editedLines = new Set<number>();
          for (const ch of e.changes) {
            for (
              let ln = ch.range.startLineNumber;
              ln <= ch.range.endLineNumber;
              ln++
            ) {
              editedLines.add(ln);
            }
          }
          const remaining = existing.filter(
            (m: { startLineNumber: number }) =>
              !editedLines.has(m.startLineNumber),
          );
          if (remaining.length !== existing.length) {
            monaco.editor.setModelMarkers(model, "codemon-diagnostics", remaining);
          }
        }
      }
      const st = useWorkspaceStore.getState();
      if (st.stageByConcept[st.conceptSlug] !== "practice") return;
      let insertedChars = 0;
      let removedChars = 0;
      let nonWhitespaceInserted = 0;
      for (const change of e.changes) {
        insertedChars += change.text.length;
        removedChars += change.rangeLength;
        nonWhitespaceInserted += change.text.replace(/\s+/g, "").length;
      }
      if (insertedChars > 0 || removedChars > 0) {
        st.recordEditorEdit(insertedChars, removedChars, nonWhitespaceInserted);
      }
    });

    editor.onDidPaste((e) => {
      const st = useWorkspaceStore.getState();
      if (st.stageByConcept[st.conceptSlug] !== "practice") return;
      const pasted = editor.getModel()?.getValueInRange(e.range) ?? "";
      if (pasted.length > 0) {
        st.recordEditorPaste(pasted.length, pasted.replace(/\s+/g, "").length);
      }
    });
  };

  const errorTag = lastEvaluation?.classified_error_tag ?? null;

  const isFreeRun =
    lastExecution?.execution_mode === "free_run" ||
    (lastExecution != null &&
      lastExecution.execution_mode !== "evaluate" &&
      lastExecution.test_results.length === 0 &&
      stage === "learn");

  const executionStatusLabel = lastExecution
    ? lastExecution.phase === "compile"
      ? isFreeRun
        ? "Compile Error"
        : "Compilation failed"
      : lastExecution.timed_out
        ? "Timed out"
        : isFreeRun
          ? lastExecution.passed
            ? "Ran"
            : "Runtime Error"
          : lastExecution.passed
            ? "Passed"
            : "Failed"
    : null;

  if (isOptionQuestion && activeQuestion) {
    const options = activeQuestion.options ?? [];
    const letters = ["A", "B", "C", "D"];
    const primaryLang = activeQuestion.supported_languages.includes("cpp")
      ? "cpp"
      : (activeQuestion.supported_languages[0] ?? "cpp");
    const snippetCode =
      activeQuestion.starter_code_json?.[primaryLang] ??
      Object.values(activeQuestion.starter_code_json ?? {})[0] ??
      "";
    const snippetLines = snippetCode
      ? snippetCode.replace(/\n$/, "").split("\n")
      : [];
    const effectiveMastery =
      cognitiveState?.effective_mastery ?? cognitiveState?.p_mastery ?? 0.25;
    const masteryPct = Math.round(effectiveMastery * 100);

    return (
      <section className="flex h-full flex-col overflow-hidden bg-[var(--bg-canvas)] text-[var(--fg-primary)]">
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--bg-surface)] px-5 py-3">
          <div className="flex items-center gap-3">
            <span className="border border-[var(--border-strong)] px-2 py-0.5 text-xs font-medium text-[var(--accent)]">
              {activeQuestionType === "predict" ? "Predict Output" : "MCQ"}
            </span>
            <h2 className="text-sm font-medium text-[var(--fg-primary)]">
              {activeQuestion.title}
            </h2>
          </div>
          <span className="text-xs font-medium text-[var(--fg-secondary)]">
            Keys 1–4
          </span>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-6">
          <div className="mx-auto max-w-2xl space-y-5">
            {activeQuestionType === "predict" && snippetLines.length > 0 && (
              <div className="border border-[var(--border)] bg-[var(--bg-code)] text-[var(--fg-code)]">
                <div className="flex items-center justify-between border-b border-white/10 px-4 py-2 text-xs font-medium">
                  <span>Program Output</span>
                  <span className="text-white/60">
                    {LANGUAGE_LABELS[primaryLang]} · Read-only
                  </span>
                </div>
                <pre className="overflow-x-auto p-4 font-mono text-sm leading-6">
                  {snippetLines.map((lineText, idx) => (
                    <div key={idx} className="flex gap-4">
                      <span className="w-6 shrink-0 select-none text-right tabular-nums text-white/30">
                        {idx + 1}
                      </span>
                      <span className="whitespace-pre">{lineText}</span>
                    </div>
                  ))}
                </pre>
              </div>
            )}

            <div
              role="radiogroup"
              aria-label="Answer choices"
              className="divide-y divide-[var(--border)] border-y border-[var(--border)]"
            >
              {options.map((opt, idx) => {
                const isSelected = selectedOptionIndex === idx;
                const isCorrectOption =
                  optionFeedback !== null &&
                  optionFeedback.correctIndex === idx;
                const isWrongSelection =
                  optionFeedback !== null &&
                  optionFeedback.selectedIndex === idx &&
                  !optionFeedback.passed;

                let rowClasses =
                  "bg-[var(--bg-canvas)] text-[var(--fg-primary)] hover:bg-[var(--bg-surface)]";
                let badgeClasses =
                  "border-[var(--border)] text-[var(--fg-muted)]";

                if (isCorrectOption) {
                  rowClasses = "bg-[var(--accent-soft)] text-[var(--fg-primary)]";
                  badgeClasses =
                    "border-[var(--accent)] bg-[var(--accent)] text-[var(--accent-fg)]";
                } else if (isWrongSelection) {
                  rowClasses = "bg-[var(--danger-soft)] text-[var(--fg-primary)]";
                  badgeClasses =
                    "border-[var(--danger)] bg-[var(--danger)] text-[var(--accent-fg)]";
                } else if (isSelected) {
                  rowClasses = "bg-[var(--bg-elevated)] text-[var(--fg-primary)]";
                  badgeClasses =
                    "border-[var(--fg-primary)] bg-[var(--fg-primary)] text-[var(--bg-canvas)]";
                }

                return (
                  <button
                    key={idx}
                    type="button"
                    role="radio"
                    aria-checked={isSelected}
                    onClick={() => setSelectedOptionIndex(idx)}
                    className={`flex w-full cursor-pointer items-center gap-4 px-4 py-4 text-left transition-colors ${rowClasses}`}
                  >
                    <span
                      className={`flex h-7 w-7 shrink-0 items-center justify-center border text-xs font-medium tabular-nums ${badgeClasses}`}
                    >
                      {letters[idx] ?? idx + 1}
                    </span>
                    <span className="flex-1 text-sm font-medium leading-snug">
                      {opt}
                    </span>
                    {isCorrectOption && (
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--accent)]" strokeWidth={1.5} />
                    )}
                    {isWrongSelection && (
                      <AlertCircle className="h-4 w-4 shrink-0 text-[var(--danger)]" strokeWidth={1.5} />
                    )}
                  </button>
                );
              })}
            </div>

            <div className="flex items-center justify-between gap-3 pt-1">
              <Button
                variant="primary"
                size="md"
                loading={isSubmitting}
                disabled={selectedOptionIndex === null || isSubmitting}
                onClick={() => void submitOptionAnswer()}
              >
                {activeQuestionType === "predict"
                  ? "Submit Prediction"
                  : "Submit Answer"}
              </Button>
            </div>

            {optionFeedback && (
              <div
                className={`border p-4 ${
                  optionFeedback.passed
                    ? "border-[var(--accent-border)] bg-[var(--accent-soft)]"
                    : "border-[var(--danger-border)] bg-[var(--danger-soft)]"
                }`}
              >
                <div className="flex items-center gap-2 text-xs font-medium">
                  {optionFeedback.passed ? (
                    <span className="text-[var(--fg-primary)]">
                      Verified — Option {letters[optionFeedback.correctIndex]}
                    </span>
                  ) : (
                    <span className="text-[var(--danger)]">
                      Incorrect — Correct Option {letters[optionFeedback.correctIndex]}
                    </span>
                  )}
                </div>

                {optionFeedback.explanation && (
                  <p className="mt-2 text-sm leading-relaxed text-[var(--fg-secondary)]">
                    {optionFeedback.explanation}
                  </p>
                )}

                <div className="mt-4 border-t border-[var(--border)] pt-3">
                  <div className="mb-1.5 flex items-center justify-between text-xs font-medium text-[var(--fg-secondary)]">
                    <span>Updated BKT Mastery</span>
                    <span className="tabular-nums text-[var(--fg-primary)]">
                      {masteryPct}% / 80%
                    </span>
                  </div>
                  <ProgressBar value={masteryPct} tone="accent" />
                </div>
              </div>
            )}
          </div>
        </div>
      </section>
    );
  }

  const resolvedEditorPct = showPracticeTrace
    ? Math.min(editorPct, 54)
    : editorPct;

  return (
    <section
      ref={paneRef}
      className="flex h-full flex-col overflow-hidden bg-[var(--bg-canvas)] text-[var(--fg-primary)]"
    >
      {/* Editor Language Selector Header (shown once here) */}
      <div className="flex shrink-0 items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--bg-surface)] px-4 py-2">
        <div
          role="group"
          aria-label="Editor language selector"
          className="inline-flex items-center rounded-[6px] bg-[var(--bg-canvas)] p-0.5"
        >
          {ALL_LANGUAGES.map((lang) => {
            const supported =
              stage === "learn" || supportedLanguages.includes(lang);
            const isSelected = language === lang;
            return (
              <button
                key={lang}
                type="button"
                disabled={!supported}
                onClick={() => setLanguage(lang)}
                className={`rounded-[4px] px-2.5 py-1 text-[12px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] ${
                  isSelected
                    ? "bg-[var(--bg-elevated)] text-[var(--fg-primary)]"
                    : supported
                      ? "cursor-pointer text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                      : "cursor-not-allowed text-[var(--fg-muted)] line-through opacity-45"
                }`}
              >
                {LANGUAGE_LABELS[lang]}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          {draftSavedAt !== null && (
            <span className="hidden text-[11px] text-[var(--fg-muted)] sm:inline">
              Draft saved
            </span>
          )}
          <button
            type="button"
            disabled={isRunning || isSubmitting}
            onClick={() => useWorkspaceStore.getState().resetStarterCode()}
            title="Reset active draft back to starter code"
            className="inline-flex cursor-pointer items-center gap-1 rounded-[6px] bg-[var(--bg-canvas)] px-2.5 py-1 text-[12px] font-medium text-[var(--fg-secondary)] transition-colors hover:bg-[var(--bg-elevated)] hover:text-[var(--fg-primary)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-45"
          >
            Reset to Starter
          </button>
          {stage === "practice" && (
            <button
              type="button"
              disabled={isRunning || isSubmitting}
              onClick={() => void useWorkspaceStore.getState().runScratchpad()}
              title="Run code (⌘↵)"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-[6px] bg-[var(--bg-elevated)] px-3 py-1 text-[12px] font-medium text-[var(--fg-primary)] transition-colors hover:bg-[var(--bg-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Play className="h-3 w-3" strokeWidth={1.6} />
              {isRunning ? "Running…" : "Run"}
            </button>
          )}
        </div>
      </div>

      {/* Top Monaco Editor */}
      <div
        style={{ height: `${resolvedEditorPct}%` }}
        className="relative min-h-[160px] w-full shrink-0"
      >
        <Editor
          height="100%"
          theme={getCodemonMonacoTheme(theme)}
          language={MONACO_LANGUAGE_MAP[language]}
          value={currentCode}
          onChange={(val) => updateCode(val ?? "")}
          onMount={handleEditorMount}
          options={{
            lineNumbers: "on",
            minimap: { enabled: false },
            fontSize: 14,
            fontFamily: "var(--font-jetbrains-mono), ui-monospace, SFMono-Regular, Menlo, monospace",
            automaticLayout: true,
            scrollBeyondLastLine: false,
            tabSize: language === "python" ? 4 : 2,
            padding: { top: 14 },
          }}
        />
      </div>

      {/* Draggable Vertical Split Handle */}
      <div
        role="separator"
        aria-orientation="horizontal"
        aria-label="Resize editor and console panes"
        onPointerDown={() => {
          draggingRef.current = true;
          document.body.style.cursor = "row-resize";
          document.body.style.userSelect = "none";
        }}
        onDoubleClick={() => setEditorPct(56)}
        title="Drag to resize · Double-click to reset"
        className="group flex h-2.5 shrink-0 cursor-row-resize items-center justify-center bg-[var(--bg-canvas)]"
      >
        <span className="h-[1px] w-full bg-[var(--border)] transition-colors group-hover:bg-[var(--accent)]" />
      </div>

      {/* Bottom Execution & Trace Console */}
      <div
        aria-live="polite"
        className="flex min-h-[180px] flex-1 flex-col overflow-hidden bg-[var(--bg-surface)]"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-2">
          <div className="flex items-center gap-2 text-[12px] font-medium">
            <div className="flex items-center rounded-[6px] bg-[var(--bg-canvas)] p-0.5">
              <button
                type="button"
                onClick={() => {
                  if (stage === "practice") setTraceOpen(false);
                  setActiveTab("results");
                }}
                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-[4px] px-2.5 py-1 transition-colors ${
                  !showPracticeTrace && activeTab === "results"
                    ? "bg-[var(--bg-elevated)] text-[var(--fg-primary)]"
                    : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                }`}
              >
                <Terminal className="h-3 w-3" strokeWidth={1.6} />
                Output
              </button>
              <button
                type="button"
                onClick={() => {
                  if (stage === "practice") setTraceOpen(false);
                  setActiveTab("stdin");
                }}
                className={`cursor-pointer rounded-[4px] px-2.5 py-1 transition-colors ${
                  !showPracticeTrace && activeTab === "stdin"
                    ? "bg-[var(--bg-elevated)] text-[var(--fg-primary)]"
                    : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                }`}
              >
                Stdin
              </button>
              {stage === "practice" && (
                <button
                  type="button"
                  onClick={() => setTraceOpen(!isTraceOpen)}
                  className={`inline-flex cursor-pointer items-center gap-1.5 rounded-[4px] px-2.5 py-1 transition-colors ${
                    showPracticeTrace
                      ? "bg-[var(--bg-elevated)] text-[var(--fg-primary)]"
                      : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                  }`}
                >
                  <Cpu className="h-3 w-3" strokeWidth={1.6} />
                  Trace
                </button>
              )}
            </div>

            {/* Single status indicator ("Passed" shown ONLY here in green) */}
            {executionStatusLabel && !isRunning && !isSubmitting && !showPracticeTrace && (
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[12px] font-medium ${
                  lastExecution?.passed
                    ? "bg-[var(--success-soft)] text-[var(--success)]"
                    : "bg-[var(--danger-soft)] text-[var(--danger)]"
                }`}
              >
                <span
                  className="h-1.5 w-1.5 rounded-full"
                  style={{
                    backgroundColor: lastExecution?.passed
                      ? "var(--success)"
                      : "var(--danger)",
                  }}
                />
                {executionStatusLabel}
              </span>
            )}
          </div>

          <div className="flex items-center gap-3">
            {lastExecution && !showPracticeTrace && (
              <div className="hidden items-center gap-2 font-mono text-[12px] tabular-nums text-[var(--fg-muted)] sm:flex">
                <span>{lastExecution.runtime_ms}ms</span>
                {activeQuestion && (
                  <>
                    <span aria-hidden="true">·</span>
                    <span>{activeQuestion.memory_limit_mb}MB</span>
                  </>
                )}
                <span aria-hidden="true">·</span>
                <span>exit {lastExecution.exit_code}</span>
              </div>
            )}

            <button
              type="button"
              disabled={traceLoading || isRunning || isSubmitting}
              onClick={() => void runCodeTrace(conceptSlug)}
              title="Step through execution memory trace (⌘⌥↵)"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-[6px] bg-[var(--bg-elevated)] px-2.5 py-1 text-[12px] font-medium text-[var(--fg-primary)] transition-colors hover:bg-[var(--bg-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-45"
            >
              {traceLoading ? (
                <Loader2 className="h-3 w-3 animate-spin" strokeWidth={1.6} />
              ) : (
                <Activity className="h-3 w-3" strokeWidth={1.6} />
              )}
              Trace
            </button>

            {showPracticeTrace && (
              <button
                type="button"
                onClick={() => setTraceOpen(false)}
                aria-label="Close memory trace"
                className="inline-flex cursor-pointer items-center rounded-[4px] p-1 text-[var(--fg-muted)] hover:text-[var(--fg-primary)]"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.6} />
              </button>
            )}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-4">
          {showPracticeTrace ? (
            <ConceptVisualizer slug={conceptSlug} variant={theme} />
          ) : activeTab === "stdin" ? (
            <div className="flex h-full flex-col gap-2">
              <label
                htmlFor="custom-stdin-input"
                className="text-[12px] font-medium text-[var(--fg-secondary)]"
              >
                Provided to <code className="text-[var(--fg-primary)]">stdin</code> on run.
              </label>
              <textarea
                id="custom-stdin-input"
                value={customStdin}
                onChange={(e) => setCustomStdin(e.target.value)}
                placeholder="Enter custom test input here..."
                className="flex-1 resize-none rounded-[6px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] p-3 font-mono text-[14px] text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
              />
            </div>
          ) : isRunning || isSubmitting ? (
            <div className="space-y-1.5 rounded-[6px] bg-[var(--bg-canvas)] p-4 text-[13px]">
              <div className="flex items-center gap-2 font-medium text-[var(--fg-primary)]">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--accent)]" strokeWidth={1.6} />
                <span>
                  {isSubmitting ? "Grading submission…" : "Executing in sandbox…"}
                </span>
              </div>
              {runPhaseTick >= 2 && (
                <div className="font-mono text-[12px] text-[var(--fg-muted)]">
                  Compiling {LANGUAGE_LABELS[language]} source
                </div>
              )}
              {runPhaseTick >= 3 && (
                <div className="font-mono text-[12px] text-[var(--fg-muted)]">
                  Evaluating test matrix
                </div>
              )}
            </div>
          ) : !lastExecution ? (
            <div className="flex h-full items-center justify-center text-[13px] text-[var(--fg-muted)]">
              {stage === "learn" ? (
                <span>Press ⌘↵ to run your code.</span>
              ) : (
                <span>Press ⌘↵ to Run or ⌘⇧↵ to Submit.</span>
              )}
            </div>
          ) : (
            <div className="space-y-4">
              {/* Error diagnosis bar (only shown on failure; Passed lives solely in header) */}
              {!lastExecution.passed && (errorTag || stage === "practice") && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-[6px] bg-[var(--danger-soft)] px-3.5 py-2.5 text-[13px]">
                  <div className="flex items-center gap-2 text-[var(--danger)]">
                    <AlertCircle className="h-4 w-4 shrink-0" strokeWidth={1.6} />
                    <span className="font-medium">
                      {errorTag
                        ? (ERROR_TAG_LABELS[errorTag] ?? errorTag)
                        : executionStatusLabel}
                    </span>
                    {lastExecution.output_truncated && (
                      <span className="rounded-full bg-[var(--bg-canvas)] px-2 py-0.5 font-mono text-[12px] text-[var(--fg-muted)]">
                        64KB cap
                      </span>
                    )}
                  </div>
                  {stage === "practice" && (
                    <button
                      type="button"
                      onClick={() => void sendMentorMessage("Explain my error")}
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-[6px] bg-[var(--bg-canvas)] px-2.5 py-1 text-[12px] font-medium text-[var(--fg-primary)] transition-colors hover:bg-[var(--bg-elevated)]"
                    >
                      <MessageSquare className="h-3 w-3" strokeWidth={1.6} />
                      Ask coach
                    </button>
                  )}
                </div>
              )}

              {/* Suspected Pitfall */}
              {!lastExecution.passed && lastExecution.suspected_pitfall && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-[6px] bg-[var(--bg-canvas)] px-3.5 py-2.5 text-[12px] text-[var(--fg-primary)]">
                  <span className="truncate text-[var(--fg-secondary)]">
                    Trap: {lastExecution.suspected_pitfall.label}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      const trap = lastExecution.suspected_pitfall!;
                      void sendMentorMessage(
                        `My submission may have hit a known pitfall: "${trap.label}".${
                          trap.diagnostic_hint ? ` (${trap.diagnostic_hint})` : ""
                        } Help me check if this is what went wrong without giving away the fix.`,
                      );
                    }}
                    className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-[6px] bg-[var(--bg-elevated)] px-2.5 py-1 text-[12px] font-medium text-[var(--fg-primary)] transition-colors hover:bg-[var(--bg-hover)]"
                  >
                    Discuss trap
                  </button>
                </div>
              )}

              {/* Defend Your Solution */}
              {lastExecution.passed &&
                lastExecution.defense_challenge &&
                (() => {
                  const dc = lastExecution.defense_challenge!;
                  const defenseResult =
                    defenseResultsByToken[dc.defense_token] ?? null;
                  return (
                    <div className="rounded-[6px] bg-[var(--bg-canvas)] p-4 text-[14px]">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium text-[var(--fg-primary)]">
                          Defend your solution
                        </span>
                        <span className="text-[12px] text-[var(--fg-muted)]">
                          {defenseResult
                            ? defenseResult.defended
                              ? "Verified · Transfer credit unlocked"
                              : "Prediction mismatch"
                            : "Trace verification"}
                        </span>
                      </div>
                      <p className="mt-1.5 text-[14px] text-[var(--fg-secondary)]">
                        {dc.prompt}
                      </p>
                      <div className="mt-3 rounded-[6px] bg-[var(--bg-surface)] p-3">
                        <div className="text-[12px] text-[var(--fg-muted)]">
                          Fresh input
                        </div>
                        <pre className="mt-1 max-h-20 overflow-auto whitespace-pre-wrap font-mono text-[13px] tabular-nums text-[var(--fg-primary)]">
                          {dc.stdin || "(empty)"}
                        </pre>
                      </div>

                      {!defenseResult ? (
                        <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-end">
                          <textarea
                            rows={2}
                            value={defenseInput}
                            onChange={(e) => setDefenseInput(e.target.value)}
                            placeholder="Type exact stdout..."
                            className="flex-1 resize-none rounded-[6px] border border-[var(--border-strong)] bg-[var(--bg-surface)] p-2.5 font-mono text-[13px] text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
                          />
                          <Button
                            type="button"
                            variant="primary"
                            size="sm"
                            loading={defenseSubmitting}
                            disabled={defenseSubmitting || !defenseInput.trim()}
                            onClick={async () => {
                              await submitDefensePrediction(
                                dc.defense_token,
                                defenseInput,
                              );
                              setDefenseInput("");
                            }}
                          >
                            Verify output
                          </Button>
                        </div>
                      ) : (
                        <div
                          className={`mt-3 rounded-[6px] px-3 py-2 text-[12px] ${
                            defenseResult.defended
                              ? "bg-[var(--success-soft)] text-[var(--success)]"
                              : "bg-[var(--danger-soft)] text-[var(--danger)]"
                          }`}
                        >
                          <div>
                            {defenseResult.defended
                              ? `Verified (+${Math.round(defenseResult.mastery_delta * 100)}% BKT confidence).`
                              : "Prediction did not match output."}
                          </div>
                          <div className="mt-1 font-mono">
                            Expected: {defenseResult.expected_output || "(empty)"}
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })()}

              {/* Minimal Counterexample */}
              {!lastExecution.passed &&
                lastExecution.minimal_counterexample && (
                  <div className="rounded-[6px] bg-[var(--bg-canvas)] p-4 text-[12px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[13px] font-medium text-[var(--fg-primary)]">
                        Minimal failing input
                      </span>
                      <span className="text-[12px] text-[var(--fg-muted)]">
                        {lastExecution.minimal_counterexample.input_size_label}
                      </span>
                    </div>

                    <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <div className="rounded-[6px] bg-[var(--bg-surface)] p-2.5">
                        <div className="text-[12px] text-[var(--fg-muted)]">
                          Input
                        </div>
                        <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap font-mono text-[13px] text-[var(--fg-primary)]">
                          {lastExecution.minimal_counterexample.stdin || "(empty)"}
                        </pre>
                      </div>
                      <div className="rounded-[6px] bg-[var(--danger-soft)] p-2.5">
                        <div className="text-[12px] font-medium text-[var(--danger)]">
                          Actual
                        </div>
                        <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap font-mono text-[13px] text-[var(--danger)]">
                          {lastExecution.minimal_counterexample.actual_output ||
                            "(empty)"}
                        </pre>
                      </div>
                      <div className="rounded-[6px] bg-[var(--bg-surface)] p-2.5">
                        <div className="text-[12px] text-[var(--fg-muted)]">
                          Expected
                        </div>
                        <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap font-mono text-[13px] text-[var(--fg-primary)]">
                          {lastExecution.minimal_counterexample.expected_output ||
                            "(empty)"}
                        </pre>
                      </div>
                    </div>

                    <div className="mt-3 flex flex-wrap items-center gap-2">
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        disabled={traceLoading || isRunning || isSubmitting}
                        onClick={() =>
                          void inspectCounterexampleInVisualizer(
                            lastExecution.minimal_counterexample!.stdin,
                          )
                        }
                      >
                        Inspect trace
                      </Button>
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        onClick={() => {
                          const ce = lastExecution.minimal_counterexample!;
                          void sendMentorMessage(
                            `My ${language} solution failed on the minimal counterexample (${ce.input_size_label}):\nInput:\n${ce.stdin}\nYour Output:\n${ce.actual_output}\nExpected Output:\n${ce.expected_output}\nHelp me see why my logic disagrees without giving away the full code.`,
                          );
                        }}
                      >
                        Ask coach
                      </Button>
                    </div>
                  </div>
                )}

              {/* Large paste warning */}
              {lastExecution.passed && lastEvaluation?.is_suspicious_paste && (
                <div className="rounded-[6px] bg-[var(--bg-canvas)] px-3.5 py-2.5 text-[12px] text-[var(--fg-secondary)]">
                  Large paste burst detected: BKT gain weighted at 0.20× and
                  transfer credit withheld.
                </div>
              )}

              {/* Test Cases */}
              {!isFreeRun && lastExecution.test_results.length > 0 && (
                <div className="space-y-3">
                  <div
                    role="tablist"
                    aria-label="Test case results"
                    className="flex flex-wrap items-center gap-2"
                  >
                    {lastExecution.test_results.map((tc) => {
                      const isExpanded = expandedCaseIdx === tc.index;
                      return (
                        <button
                          key={tc.index}
                          type="button"
                          role="tab"
                          aria-selected={isExpanded}
                          onClick={() =>
                            setExpandedCaseIdx(isExpanded ? null : tc.index)
                          }
                          className={`inline-flex cursor-pointer items-center gap-2 rounded-[6px] px-2.5 py-1 text-[12px] font-medium tabular-nums transition-colors ${
                            tc.passed
                              ? isExpanded
                                ? "bg-[var(--success-soft)] text-[var(--success)] ring-1 ring-[var(--success-border)]"
                                : "bg-[var(--bg-canvas)] text-[var(--success)] hover:bg-[var(--bg-elevated)]"
                              : isExpanded
                                ? "bg-[var(--danger-soft)] text-[var(--danger)] ring-1 ring-[var(--danger-border)]"
                                : "bg-[var(--danger-soft)] text-[var(--danger)]"
                          }`}
                        >
                          {tc.is_hidden && <Lock className="h-3 w-3" strokeWidth={1.6} />}
                          <span className="font-mono">#{tc.index + 1}</span>
                          <span className="font-mono text-[var(--fg-muted)]">
                            {tc.runtime_ms}ms
                          </span>
                        </button>
                      );
                    })}
                  </div>

                  {(() => {
                    const activeTc =
                      lastExecution.test_results.find(
                        (tc) => tc.index === expandedCaseIdx,
                      ) ??
                      lastExecution.test_results.find((tc) => !tc.passed) ??
                      null;
                    if (!activeTc) return null;
                    return (
                      <div className="rounded-[6px] bg-[var(--bg-canvas)] px-4 py-3 text-[12px]">
                        <div className="flex items-center justify-between gap-2 font-medium">
                          <span className="text-[var(--fg-primary)]">
                            {activeTc.is_hidden
                              ? `Hidden case #${activeTc.index + 1}`
                              : `Case #${activeTc.index + 1}`}
                          </span>
                          <span
                            className={`font-mono tabular-nums ${
                              activeTc.passed ? "text-[var(--success)]" : "text-[var(--danger)]"
                            }`}
                          >
                            {activeTc.passed ? "Passed" : "Failed"} · {activeTc.runtime_ms}ms
                          </span>
                        </div>
                        {!activeTc.is_hidden && !activeTc.passed && (
                          <div className="mt-2.5 space-y-1.5 border-t border-[var(--border)] pt-2.5 font-mono text-[13px]">
                            {activeTc.expected_stdout !== null && (
                              <div className="text-[var(--fg-muted)]">
                                Expected:{" "}
                                <span className="text-[var(--fg-primary)]">
                                  {JSON.stringify(activeTc.expected_stdout)}
                                </span>
                              </div>
                            )}
                            {activeTc.actual_stdout !== null && (
                              <div className="text-[var(--fg-muted)]">
                                Actual:{" "}
                                <span className="text-[var(--danger)]">
                                  {JSON.stringify(activeTc.actual_stdout)}
                                </span>
                              </div>
                            )}
                            {activeTc.stderr && (
                              <pre className="mt-1 overflow-x-auto rounded-[4px] bg-[var(--bg-surface)] p-2 text-[var(--danger)]">
                                {activeTc.stderr}
                              </pre>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </div>
              )}

              {/* Sanitizer Alert */}
              {lastExecution.sanitizer_triggered && (
                <div className="rounded-[6px] bg-[var(--danger-soft)] px-3.5 py-2.5 text-[12px] text-[var(--danger)]">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">
                      {language === "cpp" ? "C++20" : "C17"} sanitizer alert
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        void sendMentorMessage(
                          lastExecution.sanitizer_summary
                            ? `Help me diagnose this memory/UB sanitizer fault without giving away the answer: ${lastExecution.sanitizer_summary}`
                            : "Help me diagnose this memory/UB sanitizer fault without giving away the answer.",
                        )
                      }
                      className="cursor-pointer rounded-[6px] bg-[var(--bg-canvas)] px-2.5 py-1 text-[12px] font-medium text-[var(--fg-primary)]"
                    >
                      Ask coach
                    </button>
                  </div>
                  {lastExecution.sanitizer_summary && (
                    <p className="mt-1.5 font-mono text-[13px] leading-relaxed text-[var(--fg-secondary)]">
                      {lastExecution.sanitizer_summary}
                    </p>
                  )}
                </div>
              )}

              {isFreeRun && lastExecution.passed && !lastExecution.stdout && !lastExecution.stderr ? (
                <div>
                  <div className="mb-1.5 text-[12px] text-[var(--fg-muted)]">
                    stdout
                  </div>
                  <pre className="overflow-x-auto rounded-[6px] bg-[var(--bg-canvas)] p-3 font-mono text-[13px] text-[var(--fg-muted)]">
                    (no output)
                  </pre>
                </div>
              ) : (
                lastExecution.stdout && (
                  <div>
                    <div className="mb-1.5 text-[12px] text-[var(--fg-muted)]">
                      stdout
                    </div>
                    <pre className="overflow-x-auto rounded-[6px] bg-[var(--bg-canvas)] p-3 font-mono text-[13px] text-[var(--fg-primary)]">
                      {lastExecution.stdout}
                    </pre>
                  </div>
                )
              )}

              {lastExecution.stderr && (
                <div>
                  <div className="mb-1.5 text-[12px] text-[var(--danger)]">
                    stderr
                  </div>
                  <pre className="overflow-x-auto rounded-[6px] bg-[var(--danger-soft)] p-3 font-mono text-[13px] text-[var(--danger)]">
                    {lastExecution.stderr}
                  </pre>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
