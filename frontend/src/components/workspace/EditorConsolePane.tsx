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
  Play,
  Terminal,
  X,
  XCircle,
} from "lucide-react";
import { ConceptVisualizer } from "@/components/ui/ConceptVisualizer";
import { getActiveCodeKey, useWorkspaceStore } from "@/store/useWorkspaceStore";
import type { ErrorTag, WorkspaceStage } from "@/types/workspace";

type ConsoleTab = "results" | "stdin";

const ERROR_TAG_LABELS: Record<ErrorTag, string> = {
  syntax_error: "Syntax / Parse Error",
  null_deref: "Null / Invalid Pointer",
  out_of_bounds: "Array / Memory Bounds",
  recursion_or_loop: "Infinite Loop / Stack Overflow",
  type_or_symbol: "Type / Undeclared Symbol",
  logic_mismatch: "Output Logic Mismatch",
};

export function EditorConsolePane() {
  const [activeTab, setActiveTab] = useState<ConsoleTab>("results");

  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const stageByConcept = useWorkspaceStore((s) => s.stageByConcept);
  const activeQuestionId = useWorkspaceStore((s) => s.activeQuestionId);
  const language = useWorkspaceStore((s) => s.language);
  const codeByKey = useWorkspaceStore((s) => s.codeByKey);
  const customStdin = useWorkspaceStore((s) => s.customStdin);
  const lastExecution = useWorkspaceStore((s) => s.lastExecution);
  const lastEvaluation = useWorkspaceStore((s) => s.lastEvaluation);
  const isRunning = useWorkspaceStore((s) => s.isRunning);
  const isSubmitting = useWorkspaceStore((s) => s.isSubmitting);
  const isTraceOpen = useWorkspaceStore((s) => s.isTraceOpen);
  const traceResult = useWorkspaceStore((s) => s.traceResult);
  const traceLoading = useWorkspaceStore((s) => s.traceLoading);
  const activeTraceStepIndex = useWorkspaceStore((s) => s.activeTraceStepIndex);

  const updateCode = useWorkspaceStore((s) => s.updateCode);
  const setCustomStdin = useWorkspaceStore((s) => s.setCustomStdin);
  const runScratchpad = useWorkspaceStore((s) => s.runScratchpad);
  const runCodeTrace = useWorkspaceStore((s) => s.runCodeTrace);
  const setTraceOpen = useWorkspaceStore((s) => s.setTraceOpen);
  const sendMentorMessage = useWorkspaceStore((s) => s.sendMentorMessage);

  const editorRef = useRef<Parameters<OnMount>[0] | null>(null);
  const monacoRef = useRef<Parameters<OnMount>[1] | null>(null);
  const decorationsRef = useRef<string[]>([]);

  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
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
    if (!editor || !monaco) return;

    const steps = traceResult?.steps ?? [];
    const safeIdx =
      steps.length > 0 ? Math.min(activeTraceStepIndex, steps.length - 1) : -1;
    const activeStep = isTraceOpen && safeIdx >= 0 ? steps[safeIdx] : null;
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
  }, [isTraceOpen, traceResult, activeTraceStepIndex, currentCode]);

  const handleEditorMount: OnMount = (editor, monaco) => {
    editorRef.current = editor;
    monacoRef.current = monaco;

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
  };

  const errorTag = lastEvaluation?.classified_error_tag ?? null;

  return (
    <section className="flex h-full flex-col overflow-hidden bg-[#16181D]">
      {/* Top Carbon Syntax Island Monaco Editor */}
      <div
        className={`relative min-h-[200px] w-full border-b border-[#2A2D36] transition-all ${
          showPracticeTrace ? "h-[52%]" : "h-[68%]"
        }`}
      >
        <Editor
          height="100%"
          theme="vs-dark"
          language={language}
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
        className={`flex min-h-[160px] flex-col overflow-hidden bg-[#16181D] transition-all ${
          showPracticeTrace ? "h-[48%]" : "h-[32%]"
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
              className={`inline-flex cursor-pointer items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${
                !showPracticeTrace && activeTab === "results"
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
              className={`cursor-pointer rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${
                !showPracticeTrace && activeTab === "stdin"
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
                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${
                  showPracticeTrace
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
              disabled={isRunning || isSubmitting || traceLoading}
              onClick={() => void runScratchpad()}
              title="Run code (Ctrl/Cmd + Enter)"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-[#343846] bg-[#272A34] px-2.5 py-1 text-xs font-semibold text-white transition-colors hover:bg-[#343846] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isRunning ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <Play className="h-3 w-3 text-[#22C55E]" />
              )}
              Run
            </button>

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
                className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs ${
                  lastExecution.passed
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
                          className={`font-mono text-[11px] font-semibold tabular-nums ${
                            tc.passed ? "text-[#BBF7D0]" : "text-[#FECDD3]"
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
