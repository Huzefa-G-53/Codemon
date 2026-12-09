"use client";

import { useEffect, useRef, useState } from "react";
import Editor, { type OnMount } from "@monaco-editor/react";
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Clock,
  Cpu,
  Loader2,
  Lock,
  MessageSquare,
  Terminal,
  X,
  XCircle,
} from "lucide-react";
import { ConceptVisualizer } from "@/components/ui/ConceptVisualizer";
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

function parseCodeDiagnostics(sources: Array<string | null | undefined>): ParsedDiagnostic[] {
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
    const lastNonEmpty = [...lines].reverse().find((l) => l.trim().length > 0)?.trim() ?? "Runtime error";

    for (const lineText of lines) {
      // GCC / G++: main.c:12:5: error: ... or main.cpp:12:5: error: ...
      const gcc = lineText.match(/[^\s:]+\.(?:c|cpp):(\d+)(?::(\d+))?:\s*(error|warning):\s*(.+)$/i);
      if (gcc) {
        push({
          line: Number(gcc[1]),
          column: gcc[2] ? Number(gcc[2]) : 1,
          severity: gcc[3].toLowerCase() === "warning" ? "warning" : "error",
          message: gcc[4].trim(),
        });
        continue;
      }
      // javac: Main.java:12: error: ...
      const javac = lineText.match(/[^\s:]+\.java:(\d+):\s*(error|warning):\s*(.+)$/i);
      if (javac) {
        push({
          line: Number(javac[1]),
          column: 1,
          severity: javac[2].toLowerCase() === "warning" ? "warning" : "error",
          message: javac[3].trim(),
        });
        continue;
      }
      // ASan / UBSan stack frame: #0 0x... in main ... main.c:18 / main.cpp:18
      const asan = lineText.match(/#\d+\s+.*[^\s:]+\.(?:c|cpp):(\d+)(?::(\d+))?/);
      if (asan) {
        push({
          line: Number(asan[1]),
          column: asan[2] ? Number(asan[2]) : 1,
          severity: "error",
          message: lines.find((l) => /ERROR:\s*(AddressSanitizer|UndefinedBehaviorSanitizer)/i.test(l))?.trim() ?? lastNonEmpty,
        });
        continue;
      }
      // Python traceback: File "main.py", line 7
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
  const [activeTab, setActiveTab] = useState<ConsoleTab>("results");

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

  // Keyboard shortcuts 1–4 for MCQ / Predict option selection when not typing in an input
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

  // Inline Monaco Compiler, ASan & Crash Gutter Markers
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
        startColumn: Math.max(1, Math.min(d.column, model.getLineMaxColumn(d.line))),
        endColumn: model.getLineMaxColumn(d.line),
        message: d.message,
        severity:
          d.severity === "warning"
            ? monaco.MarkerSeverity.Warning
            : monaco.MarkerSeverity.Error,
      }));

    monaco.editor.setModelMarkers(model, "codemon-diagnostics", markers);
  }, [editorReady, lastExecution, traceResult]);

const handleEditorMount: OnMount = (editor, monaco) => {
  editorRef.current = editor;
  monacoRef.current = monaco;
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
      // Clear diagnostics on any line the learner actively edits
      const model = editor.getModel();
      if (model) {
        const existing = monaco.editor.getModelMarkers({
          owner: "codemon-diagnostics",
          resource: model.uri,
        });
        if (existing.length > 0) {
          const editedLines = new Set<number>();
          for (const ch of e.changes) {
            for (let ln = ch.range.startLineNumber; ln <= ch.range.endLineNumber; ln++) {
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
  const snippetLines = snippetCode ? snippetCode.replace(/\n$/, "").split("\n") : [];
  const effectiveMastery =
    cognitiveState?.effective_mastery ?? cognitiveState?.p_mastery ?? 0.25;
  const masteryPct = Math.round(effectiveMastery * 100);

  return (
    <section className="flex h-full flex-col overflow-hidden bg-[#F7F6F2] text-[#141518]">
      {/* Header Bar */}
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-[#E2DFD7] bg-white px-5 py-3">
        <div className="flex items-center gap-2">
          <span
            className={`rounded px-2 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wider ${
              activeQuestionType === "predict"
                ? "bg-[#FEF7EC] text-[#B45309]"
                : "bg-[#EEF2FF] text-[#4F46E5]"
            }`}
          >
            {activeQuestionType === "predict" ? "PREDICT OUTPUT" : "MCQ"}
          </span>
          <h2 className="text-sm font-bold text-[#141518]">
            {activeQuestion.title}
          </h2>
        </div>
        <span className="font-mono text-[11px] text-[#52555E]">
          Keys <kbd className="rounded border border-[#D4CFC4] bg-[#F7F6F2] px-1">1</kbd>–
          <kbd className="rounded border border-[#D4CFC4] bg-[#F7F6F2] px-1">4</kbd> to select
        </span>
      </div>

      {/* Main Scrollable Card Body */}
      <div className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-2xl space-y-5">
          {/* Read-only Carbon Syntax Block for Predict questions */}
          {activeQuestionType === "predict" && snippetLines.length > 0 && (
            <div className="overflow-hidden rounded-xl border border-[#2A2D36] bg-[#14161B] shadow-sm">
              <div className="flex items-center justify-between border-b border-[#2A2D36] px-4 py-2">
                <span className="text-xs font-semibold text-[#F7F6F2]">
                  What does this program output?
                </span>
                <span className="rounded bg-[#232630] px-2 py-0.5 font-mono text-[10px] font-semibold uppercase text-[#A1A5B0]">
                  {LANGUAGE_LABELS[primaryLang]} · Read-only
                </span>
              </div>
              <pre className="overflow-x-auto p-4 font-mono text-[13px] leading-6 text-[#F7F6F2]">
                {snippetLines.map((lineText, idx) => (
                  <div key={idx} className="flex gap-4">
                    <span className="w-6 shrink-0 select-none text-right text-[#64748B] tabular-nums">
                      {idx + 1}
                    </span>
                    <span className="whitespace-pre">{lineText}</span>
                  </div>
                ))}
              </pre>
            </div>
          )}

          {/* 4 Option Cards (A, B, C, D) */}
          <div role="radiogroup" aria-label="Answer choices" className="space-y-2.5">
            {options.map((opt, idx) => {
              const isSelected = selectedOptionIndex === idx;
              const isCorrectOption =
                optionFeedback !== null && optionFeedback.correctIndex === idx;
              const isWrongSelection =
                optionFeedback !== null &&
                optionFeedback.selectedIndex === idx &&
                !optionFeedback.passed;

              let cardClasses =
                "border-[#E2DFD7] bg-white text-[#141518] hover:border-[#141518]/40";
              let badgeClasses = "bg-[#F1EFEA] text-[#52555E]";

              if (isCorrectOption) {
                cardClasses =
                  "border-[#15803D] bg-[#ECFDF3] text-[#14532D] ring-1 ring-[#15803D]/30";
                badgeClasses = "bg-[#15803D] text-white";
              } else if (isWrongSelection) {
                cardClasses =
                  "border-[#E04F33] bg-[#FFF1EE] text-[#9A2E1A] ring-1 ring-[#E04F33]/30";
                badgeClasses = "bg-[#E04F33] text-white";
              } else if (isSelected) {
                cardClasses =
                  "border-[#4F46E5] bg-[#EEF2FF] text-[#141518] ring-1 ring-[#4F46E5]/30";
                badgeClasses = "bg-[#4F46E5] text-white";
              }

              return (
                <button
                  key={idx}
                  type="button"
                  role="radio"
                  aria-checked={isSelected}
                  onClick={() => setSelectedOptionIndex(idx)}
                  className={`flex w-full cursor-pointer items-center gap-3.5 rounded-xl border px-4 py-3.5 text-left transition-all ${cardClasses}`}
                >
                  <span
                    className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg font-mono text-xs font-bold ${badgeClasses}`}
                  >
                    {letters[idx] ?? idx + 1}
                  </span>
                  <span className="flex-1 text-sm font-medium leading-snug">
                    {opt}
                  </span>
                  {isCorrectOption && (
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-[#15803D]" />
                  )}
                  {isWrongSelection && (
                    <XCircle className="h-4 w-4 shrink-0 text-[#E04F33]" />
                  )}
                </button>
              );
            })}
          </div>

          {/* Submit Action */}
          <div className="flex items-center justify-between gap-3 pt-1">
            <button
              type="button"
              disabled={selectedOptionIndex === null || isSubmitting}
              onClick={() => void submitOptionAnswer()}
              className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-[#15803D] px-5 py-2.5 text-xs font-bold text-white shadow-xs transition-colors hover:bg-[#116932] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Grading...
                </>
              ) : activeQuestionType === "predict" ? (
                "Submit Prediction"
              ) : (
                "Submit Answer"
              )}
            </button>
          </div>

          {/* Post-Submission Feedback + Explanation + BKT Mastery Bar */}
          {optionFeedback && (
            <div
              className={`rounded-xl border p-4 ${
                optionFeedback.passed
                  ? "border-[#BBF7D0] bg-[#ECFDF3]"
                  : "border-[#F8C9BE] bg-[#FFF1EE]"
              }`}
            >
              <div className="flex items-center gap-2 text-xs font-bold">
                {optionFeedback.passed ? (
                  <>
                    <CheckCircle2 className="h-4 w-4 text-[#15803D]" />
                    <span className="text-[#15803D]">
                      Correct — Option {letters[optionFeedback.correctIndex]}
                    </span>
                  </>
                ) : (
                  <>
                    <XCircle className="h-4 w-4 text-[#E04F33]" />
                    <span className="text-[#E04F33]">
                      Not quite — Correct answer is Option{" "}
                      {letters[optionFeedback.correctIndex]}
                    </span>
                  </>
                )}
              </div>

              {optionFeedback.explanation && (
                <p className="mt-2 text-sm leading-relaxed text-[#27272A]">
                  {optionFeedback.explanation}
                </p>
              )}

              <div className="mt-4 border-t border-black/10 pt-3">
                <div className="flex items-center justify-between font-mono text-[11px] text-[#52555E]">
                  <span>Updated BKT Mastery</span>
                  <strong className="text-[#141518] tabular-nums">
                    {masteryPct}% / 80%
                  </strong>
                </div>
                <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-black/10">
                  <div
                    className="h-full rounded-full bg-[#15803D] transition-all duration-300"
                    style={{ width: `${Math.min(100, Math.max(0, masteryPct))}%` }}
                  />
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

return (
  <section className="flex h-full flex-col overflow-hidden bg-[#16181D]">
    {/* Editor Language Toolbar */}
    <div className="flex items-center justify-between gap-2 border-b border-[#2A2D36] bg-[#12141A] px-3 py-1.5">
      <div
        role="group"
        aria-label="Editor language selector"
        className="inline-flex items-center rounded-lg border border-[#2A2D36] bg-[#16181D] p-0.5"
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
              title={
                supported
                  ? `Switch editor to ${LANGUAGE_LABELS[lang]}`
                  : `${LANGUAGE_LABELS[lang]} is not available for this question`
              }
              className={`rounded-md px-2.5 py-0.5 font-mono text-[11px] font-semibold transition-colors ${
                isSelected
                  ? "bg-[#E04F33] text-white shadow-xs"
                  : supported
                    ? "cursor-pointer text-[#A1A5B0] hover:bg-[#232630] hover:text-white"
                    : "cursor-not-allowed text-[#525663] line-through opacity-55"
              }`}
            >
              {LANGUAGE_LABELS[lang]}
            </button>
          );
        })}
      </div>
      <span className="hidden font-mono text-[10px] uppercase tracking-wider text-[#7A7F8D] sm:inline">
        {stage === "learn" ? "Scratchpad" : "Practice"} · {LANGUAGE_LABELS[language]}
      </span>
    </div>

    {/* Top Carbon Syntax Island Monaco Editor */}
    <div
      className={`relative min-h-[200px] w-full border-b border-[#2A2D36] transition-all ${showPracticeTrace ? "h-[52%]" : "h-[68%]"
        }`}
    >
      <Editor
        height="100%"
        theme="vs-dark"
        language={MONACO_LANGUAGE_MAP[language]}
        value={currentCode}
        onChange={(val) => updateCode(val ?? "")}
        onMount={handleEditorMount}
        options={{
          lineNumbers: "on",
          minimap: { enabled: false },
          fontSize: 14,
          automaticLayout: true,
          scrollBeyondLastLine: false,
          tabSize: language === "python" ? 4 : 2,
          padding: { top: 12 },
        }}
      />
    </div>

    {/* Bottom Tabbed Execution & Trace Console */}
    <div
      aria-live="polite"
      className={`flex min-h-[160px] flex-col overflow-hidden bg-[#16181D] transition-all ${showPracticeTrace ? "h-[48%]" : "h-[32%]"
        }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#2A2D36] px-3 py-1.5">
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => {
              if (stage === "practice") setTraceOpen(false);
              setActiveTab("results");
            }}
            className={`inline-flex cursor-pointer items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${!showPracticeTrace && activeTab === "results"
              ? "bg-[#272A34] text-white"
              : "text-[#A1A5B0] hover:text-white"
              }`}
          >
            <Terminal className="h-3.5 w-3.5" />
            Results &amp; Output
          </button>
          <button
            type="button"
            onClick={() => {
              if (stage === "practice") setTraceOpen(false);
              setActiveTab("stdin");
            }}
            className={`cursor-pointer rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${!showPracticeTrace && activeTab === "stdin"
              ? "bg-[#272A34] text-white"
              : "text-[#A1A5B0] hover:text-white"
              }`}
          >
            Custom Stdin
          </button>
          {stage === "practice" && (
            <button
              type="button"
              onClick={() => setTraceOpen(!isTraceOpen)}
              className={`inline-flex cursor-pointer items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${showPracticeTrace
                ? "bg-[#1D4ED8] text-white"
                : "text-[#A1A5B0] hover:text-white"
                }`}
            >
              <Cpu className="h-3.5 w-3.5" />
              Memory Trace
            </button>
          )}
        </div>

        <div className="flex items-center gap-2">
          {lastExecution && !showPracticeTrace && (
            <div className="hidden items-center gap-2 font-mono text-[11px] tabular-nums text-[#A1A5B0] sm:flex">
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3 w-3" />
                {lastExecution.runtime_ms}ms
              </span>
              <span>exit {lastExecution.exit_code}</span>
            </div>
          )}

          <button
            type="button"
            disabled={traceLoading || isRunning || isSubmitting}
            onClick={() => void runCodeTrace(conceptSlug)}
            title="Step through execution memory trace (Ctrl/Cmd + Alt + Enter)"
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-md bg-[#1D4ED8] px-2.5 py-1 text-xs font-semibold text-white transition-colors hover:bg-[#1E40AF] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {traceLoading ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <Activity className="h-3 w-3" />
            )}
            Trace
          </button>

          {showPracticeTrace && (
            <button
              type="button"
              onClick={() => setTraceOpen(false)}
              aria-label="Close memory trace"
              className="inline-flex cursor-pointer items-center rounded-md p-1 text-[#A1A5B0] transition-colors hover:bg-[#272A34] hover:text-white"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-3.5">
        {showPracticeTrace ? (
          <ConceptVisualizer slug={conceptSlug} variant="dark" />
        ) : activeTab === "stdin" ? (
          <div className="flex h-full flex-col gap-1.5">
            <label
              htmlFor="custom-stdin-input"
              className="text-[11px] text-[#A1A5B0]"
            >
              Provided to <code className="font-mono text-white">stdin</code>{" "}
              when clicking <strong>Run</strong>.
            </label>
            <textarea
              id="custom-stdin-input"
              value={customStdin}
              onChange={(e) => setCustomStdin(e.target.value)}
              placeholder="Enter custom test input here..."
              className="flex-1 resize-none rounded-lg border border-[#2A2D36] bg-[#111317] p-2.5 font-mono text-xs text-white placeholder:text-[#646770] focus:border-[#E04F33] focus:outline-none"
            />
          </div>
        ) : isRunning || isSubmitting ? (
          <div className="flex h-full items-center justify-center font-mono text-xs text-[#A1A5B0]">
            {isSubmitting
              ? "Running server-side grading suite in isolated sandbox..."
              : "Running code in isolated sandbox..."}
          </div>
        ) : !lastExecution ? (
          <div className="flex h-full items-center justify-center text-xs text-[#A1A5B0]">
            {stage === "learn" ? (
              <>
                Scratchpad IDE ready — press{" "}
                <kbd className="mx-1 rounded bg-[#272A34] px-1.5 py-0.5 font-mono text-[11px] text-white">
                  Ctrl+Enter
                </kbd>{" "}
                or click <strong className="mx-1 text-white">Run</strong>.
              </>
            ) : (
              <>
                Press{" "}
                <kbd className="mx-1 rounded bg-[#272A34] px-1.5 py-0.5 font-mono text-[11px] text-white">
                  Ctrl+Enter
                </kbd>{" "}
                to Run or{" "}
                <strong className="mx-1 text-[#BBF7D0]">Submit</strong> to
                grade.
              </>
            )}
          </div>
        ) : (
          <div className="space-y-3">
            {/* Summary Banner */}
            <div
              className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs ${lastExecution.passed
                ? "border-[#15803D]/60 bg-[#15803D]/15 text-[#BBF7D0]"
                : "border-[#BE123C]/60 bg-[#BE123C]/15 text-[#FECDD3]"
                }`}
            >
              <div className="flex items-center gap-2 font-semibold">
                {lastExecution.passed ? (
                  <CheckCircle2 className="h-4 w-4 text-[#BBF7D0]" />
                ) : (
                  <XCircle className="h-4 w-4 text-[#FECDD3]" />
                )}
                <span>
                  {lastExecution.phase === "compile"
                    ? "Compilation Failed"
                    : lastExecution.timed_out
                      ? "Time Limit Exceeded"
                      : lastExecution.passed
                        ? "All Test Cases Passed"
                        : "Test Cases Failed"}
                </span>
                {lastExecution.output_truncated && (
                  <span className="rounded-full border border-[#FDE68A]/40 bg-[#B45309]/25 px-2 py-0.5 font-mono text-[10px] font-semibold text-[#FDE68A]">
                    Output capped at 64 KB — check for infinite print loops
                  </span>
                )}
              </div>

              {!lastExecution.passed && errorTag && (
                <div className="flex items-center gap-2">
                  <span className="inline-flex items-center gap-1 rounded-full border border-[#FDE68A]/40 bg-[#B45309]/25 px-2.5 py-0.5 font-mono text-[11px] text-[#FDE68A]">
                    <AlertCircle className="h-3 w-3" />
                    {ERROR_TAG_LABELS[errorTag] ?? errorTag}
                  </span>
                  {stage === "practice" && (
                    <button
                      type="button"
                      onClick={() =>
                        void sendMentorMessage("Explain my error")
                      }
                      className="inline-flex cursor-pointer items-center gap-1 rounded-md bg-[#272A34] px-2 py-0.5 text-[11px] font-semibold text-white transition-colors hover:bg-[#343846]"
                    >
                      <MessageSquare className="h-3 w-3" />
                      Ask Coach →
                    </button>
                  )}
                </div>
              )}
            </div>

            {!lastExecution.passed && lastExecution.suspected_pitfall && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#F59E0B]/40 bg-[#B45309]/15 px-3 py-2 text-xs text-[#FDE68A]">
                <div className="flex items-center gap-2 min-w-0">
                  <AlertCircle className="h-3.5 w-3.5 shrink-0 text-[#FBBF24]" />
                  <span className="truncate">
                    <strong className="font-semibold text-[#FCD34D]">
                      Likely trap:
                    </strong>{" "}
                    {lastExecution.suspected_pitfall.label}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    const trap = lastExecution.suspected_pitfall!;
                    void sendMentorMessage(
                      `My submission may have hit a known pitfall: "${trap.label}".${
                        trap.diagnostic_hint ? ` (${trap.diagnostic_hint})` : ""
                      } Help me check if this is what went wrong in my code without giving away the fix.`,
                    );
                  }}
                  className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-md border border-[#F59E0B]/45 bg-[#272A34] px-2.5 py-1 text-[11px] font-semibold text-[#FDE68A] transition-colors hover:bg-[#343846]"
                >
                  <MessageSquare className="h-3 w-3" />
                  Discuss Trap with Mentor →
                </button>
              </div>
            )}

            {lastExecution.passed &&
              lastExecution.defense_challenge &&
              (() => {
                const dc = lastExecution.defense_challenge!;
                const defenseResult =
                  defenseResultsByToken[dc.defense_token] ?? null;
                return (
                  <div className="rounded-lg border border-[#38BDF8]/45 bg-[#0F1A2B] p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-bold text-[#7DD3FC]">
                        Defend Your Solution
                      </span>
                      <span className="font-mono text-[10px] text-[#94A3B8]">
                        {defenseResult
                          ? defenseResult.defended
                            ? "Comprehension verified · Transfer credit unlocked"
                            : "Prediction mismatch"
                          : "Confirm you can trace your own code"}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] text-[#CBD5E1]">
                      {dc.prompt}
                    </p>
                    <div className="mt-2 rounded-md border border-[#2A2D36] bg-[#111317] p-2">
                      <div className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[#94A3B8]">
                        Fresh Input (stdin)
                      </div>
                      <pre className="mt-1 max-h-20 overflow-auto font-mono text-[11px] tabular-nums text-white whitespace-pre-wrap">
                        {dc.stdin || "(empty)"}
                      </pre>
                    </div>

                    {!defenseResult ? (
                      <div className="mt-2.5 flex flex-col gap-2 sm:flex-row sm:items-end">
                        <textarea
                          rows={2}
                          value={defenseInput}
                          onChange={(e) => setDefenseInput(e.target.value)}
                          placeholder="Type exact stdout..."
                          className="flex-1 resize-none rounded-md border border-[#2A2D36] bg-[#111317] p-2 font-mono text-xs text-white placeholder:text-[#64748B] focus:border-[#38BDF8] focus:outline-none"
                        />
                        <button
                          type="button"
                          disabled={
                            defenseSubmitting || !defenseInput.trim()
                          }
                          onClick={async () => {
                            await submitDefensePrediction(
                              dc.defense_token,
                              defenseInput,
                            );
                            setDefenseInput("");
                          }}
                          className="inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-md bg-[#0284C7] px-3.5 py-2 text-[11px] font-bold text-white transition-colors hover:bg-[#0369A1] disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {defenseSubmitting ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : null}
                          Verify Output →
                        </button>
                      </div>
                    ) : (
                      <div
                        className={`mt-2.5 rounded-md border px-3 py-2 text-[11px] ${
                          defenseResult.defended
                            ? "border-[#15803D]/60 bg-[#15803D]/20 text-[#BBF7D0]"
                            : "border-[#BE123C]/50 bg-[#BE123C]/15 text-[#FECDD3]"
                        }`}
                      >
                        <div className="font-semibold">
                          {defenseResult.defended
                            ? `Verified! Transfer mastery credit unlocked (+${Math.round(defenseResult.mastery_delta * 100)}% BKT confidence).`
                            : "Not quite — your prediction didn't match your code's output."}
                        </div>
                        <div className="mt-1 font-mono text-[11px] text-[#E2E8F0]">
                          Expected Output:{" "}
                          <span className="text-[#BBF7D0]">
                            {defenseResult.expected_output || "(empty)"}
                          </span>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })()}

            {!lastExecution.passed && lastExecution.minimal_counterexample && (
              <div className="rounded-lg border border-[#F59E0B]/50 bg-[#1C160E] p-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-[#FCD34D]">
                      Minimal Failing Input (&ldquo;Break My Code&rdquo;)
                    </span>
                    <span className="rounded-full border border-[#F59E0B]/40 bg-[#F59E0B]/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-[#FDE68A]">
                      Smallest failing case ·{" "}
                      {lastExecution.minimal_counterexample.input_size_label}
                    </span>
                  </div>
                </div>

                <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-3">
                  <div className="rounded-md border border-[#2A2D36] bg-[#111317] p-2">
                    <div className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[#94A3B8]">
                      Input (stdin)
                    </div>
                    <pre className="mt-1 max-h-24 overflow-auto font-mono text-[11px] tabular-nums text-white whitespace-pre-wrap">
                      {lastExecution.minimal_counterexample.stdin || "(empty)"}
                    </pre>
                  </div>
                  <div className="rounded-md border border-[#BE123C]/40 bg-[#111317] p-2">
                    <div className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[#FECDD3]">
                      Your Output
                    </div>
                    <pre className="mt-1 max-h-24 overflow-auto font-mono text-[11px] tabular-nums text-[#FECDD3] whitespace-pre-wrap">
                      {lastExecution.minimal_counterexample.actual_output ||
                        "(empty)"}
                    </pre>
                  </div>
                  <div className="rounded-md border border-[#15803D]/40 bg-[#111317] p-2">
                    <div className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[#BBF7D0]">
                      Expected Output
                    </div>
                    <pre className="mt-1 max-h-24 overflow-auto font-mono text-[11px] tabular-nums text-[#BBF7D0] whitespace-pre-wrap">
                      {lastExecution.minimal_counterexample.expected_output ||
                        "(empty)"}
                    </pre>
                  </div>
                </div>

                <div className="mt-2.5 flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={traceLoading || isRunning || isSubmitting}
                    onClick={() =>
                      void inspectCounterexampleInVisualizer(
                        lastExecution.minimal_counterexample!.stdin,
                      )
                    }
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-md bg-[#1D4ED8] px-3 py-1.5 text-[11px] font-semibold text-white transition-colors hover:bg-[#1E40AF] disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <Activity className="h-3.5 w-3.5" />
                    Inspect This Input in 2D Visualizer →
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const ce = lastExecution.minimal_counterexample!;
                      void sendMentorMessage(
                        `My ${language} solution failed on the minimal counterexample (${ce.input_size_label}):\nInput:\n${ce.stdin}\nYour Output:\n${ce.actual_output}\nExpected Output:\n${ce.expected_output}\nHelp me see why my logic disagrees on this small input without giving away the full code.`,
                      );
                    }}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-[#F59E0B]/45 bg-[#272A34] px-3 py-1.5 text-[11px] font-semibold text-[#FDE68A] transition-colors hover:bg-[#343846]"
                  >
                    <MessageSquare className="h-3.5 w-3.5" />
                    Ask Mentor Why This Fails →
                  </button>
                </div>
              </div>
            )}

            {lastExecution.passed && lastEvaluation?.is_suspicious_paste && (
              <div className="flex items-start gap-2 rounded-lg border border-[#FDE68A]/40 bg-[#B45309]/20 px-3 py-2 text-xs text-[#FDE68A]">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#FBBF24]" />
                <div>
                  <span className="font-semibold">
                    Large paste burst detected:
                  </span>{" "}
                  BKT mastery gain weighted at{" "}
                  <span className="font-mono font-semibold">0.20×</span> and{" "}
                  <span className="font-mono font-semibold">Q3/Q4</span>{" "}
                  transfer credit withheld. Type your solution directly or
                  solve a transfer problem to earn full credit.
                </div>
              </div>
            )}

            {/* Per-Test-Case Results */}
            {lastExecution.test_results.length > 0 && (
              <div className="grid gap-2 sm:grid-cols-2">
                {lastExecution.test_results.map((tc) => (
                  <div
                    key={tc.index}
                    className="rounded-lg border border-[#2A2D36] bg-[#111317] p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-white">
                        {tc.is_hidden ? (
                          <span className="inline-flex items-center gap-1 text-[#A1A5B0]">
                            <Lock className="h-3 w-3" />
                            Hidden Test Case #{tc.index + 1}
                          </span>
                        ) : (
                          `Test Case #${tc.index + 1}`
                        )}
                      </span>
                      <span
                        className={`font-mono text-[11px] font-semibold tabular-nums ${tc.passed ? "text-[#BBF7D0]" : "text-[#FECDD3]"
                          }`}
                      >
                        {tc.passed ? "PASS" : "FAIL"} · {tc.runtime_ms}ms
                      </span>
                    </div>

                    {!tc.is_hidden && !tc.passed && (
                      <div className="mt-2 space-y-1 font-mono text-[11px]">
                        {tc.expected_stdout !== null && (
                          <div className="text-[#A1A5B0]">
                            Expected:{" "}
                            <span className="text-[#BBF7D0]">
                              {JSON.stringify(tc.expected_stdout)}
                            </span>
                          </div>
                        )}
                        {tc.actual_stdout !== null && (
                          <div className="text-[#A1A5B0]">
                            Actual:{" "}
                            <span className="text-[#FECDD3]">
                              {JSON.stringify(tc.actual_stdout)}
                            </span>
                          </div>
                        )}
                        {tc.stderr && (
                          <pre className="mt-1 overflow-x-auto rounded bg-[#16181D] p-1.5 text-[#FECDD3]">
                            {tc.stderr}
                          </pre>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {lastExecution.sanitizer_triggered && (
              <div className="rounded-lg border border-[#E04F33]/70 bg-[#E04F33]/15 px-3 py-2.5 text-xs text-[#FEE2E2]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 font-semibold text-[#FCA5A5]">
                    <AlertCircle className="h-4 w-4 shrink-0 text-[#E04F33]" />
                    <span>
                      {language === "cpp"
                        ? "C++20 Memory / UB Sanitizer Alert"
                        : "C17 Memory / UB Sanitizer Alert"}
                    </span>
                    {errorTag && (
                      <span className="rounded-full border border-[#E04F33]/50 bg-[#E04F33]/25 px-2 py-0.5 font-mono text-[10px] text-[#FFE4DF]">
                        {ERROR_TAG_LABELS[errorTag] ?? errorTag}
                      </span>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      void sendMentorMessage(
                        lastExecution.sanitizer_summary
                          ? `Help me diagnose this C17 sanitizer fault without giving away the answer: ${lastExecution.sanitizer_summary}`
                          : "Help me diagnose this C17 memory/UB sanitizer fault without giving away the answer.",
                      )
                    }
                    className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#E04F33]/60 bg-[#E04F33] px-2.5 py-1 text-[11px] font-semibold text-white transition-colors hover:bg-[#C94127]"
                  >
                    <MessageSquare className="h-3 w-3" />
                    Ask Socratic Coach about this memory fault →
                  </button>
                </div>
                {lastExecution.sanitizer_summary && (
                  <p className="mt-1.5 font-mono text-[11px] leading-relaxed text-[#FFE4DF]">
                    {lastExecution.sanitizer_summary}
                  </p>
                )}
              </div>
            )}

            {/* Stdout & Stderr */}
            {lastExecution.stdout && (
              <div>
                <div className="mb-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#A1A5B0]">
                  stdout
                </div>
                <pre className="overflow-x-auto rounded-lg border border-[#2A2D36] bg-[#111317] p-2.5 font-mono text-xs text-white">
                  {lastExecution.stdout}
                </pre>
              </div>
            )}

            {lastExecution.stderr && (
              <div>
                <div className="mb-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#FECDD3]">
                  stderr
                </div>
                <pre className="overflow-x-auto rounded-lg border border-[#BE123C]/40 bg-[#BE123C]/10 p-2.5 font-mono text-xs text-[#FECDD3]">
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
