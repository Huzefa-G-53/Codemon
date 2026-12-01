"use client";

import { useState } from "react";
import Editor from "@monaco-editor/react";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Lock,
  Terminal,
  XCircle,
} from "lucide-react";
import { getActiveCodeKey, useWorkspaceStore } from "@/store/useWorkspaceStore";
import type { WorkspaceStage } from "@/types/workspace";

type ConsoleTab = "results" | "stdin";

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

  const updateCode = useWorkspaceStore((s) => s.updateCode);
  const setCustomStdin = useWorkspaceStore((s) => s.setCustomStdin);

  const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
  const codeKey = getActiveCodeKey(
    stage,
    conceptSlug,
    activeQuestionId,
    language,
  );
  const currentCode = codeByKey[codeKey] ?? "";

  return (
    <section className="flex h-full flex-col overflow-hidden bg-slate-950">
      {/* Top 66%: Monaco Code Editor */}
      <div className="relative h-[66%] min-h-[220px] w-full border-b border-slate-800">
        <Editor
          height="100%"
          theme="vs-dark"
          language={language}
          value={currentCode}
          onChange={(val) => updateCode(val ?? "")}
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

      {/* Bottom 34%: Tabbed Execution Console */}
      <div className="flex h-[34%] min-h-[160px] flex-col overflow-hidden bg-slate-900/60">
        <div className="flex items-center justify-between border-b border-slate-800 px-3 py-1.5">
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setActiveTab("results")}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition ${
                activeTab === "results"
                  ? "bg-slate-800 text-white"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Terminal className="h-3.5 w-3.5" />
              Results &amp; Output
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("stdin")}
              className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                activeTab === "stdin"
                  ? "bg-slate-800 text-white"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Custom Input (stdin)
            </button>
          </div>

          {lastExecution && (
            <div className="flex items-center gap-2 text-[11px] text-slate-400">
              <span className="inline-flex items-center gap-1 font-mono">
                <Clock className="h-3 w-3" />
                {lastExecution.runtime_ms}ms
              </span>
              <span className="font-mono">exit {lastExecution.exit_code}</span>
            </div>
          )}
        </div>

        <div className="flex-1 overflow-y-auto p-3">
          {activeTab === "stdin" ? (
            <div className="flex h-full flex-col gap-1.5">
              <label
                htmlFor="custom-stdin-input"
                className="text-[11px] text-slate-400"
              >
                Provided to <code className="font-mono text-slate-200">stdin</code>{" "}
                when clicking <strong>Run</strong> (scratchpad dry-run).
              </label>
              <textarea
                id="custom-stdin-input"
                value={customStdin}
                onChange={(e) => setCustomStdin(e.target.value)}
                placeholder="Enter custom test input here..."
                className="flex-1 resize-none rounded-lg border border-slate-800 bg-slate-950 p-2.5 font-mono text-xs text-slate-100 placeholder:text-slate-600 focus:border-indigo-500 focus:outline-none"
              />
            </div>
          ) : isRunning || isSubmitting ? (
            <div className="flex h-full items-center justify-center text-xs text-slate-400">
              {isSubmitting
                ? "Running server-side grading suite in isolated sandbox..."
                : "Running scratchpad in isolated sandbox..."}
            </div>
          ) : !lastExecution ? (
            <div className="flex h-full items-center justify-center text-xs text-slate-500">
              {stage === "learn" ? (
                <>
                  Scratchpad buffer active — click{" "}
                  <strong className="mx-1 text-slate-300">Run</strong> to
                  execute examples in the isolated sandbox.
                </>
              ) : (
                <>
                  Click <strong className="mx-1 text-slate-300">Run</strong> for
                  a custom stdin test or{" "}
                  <strong className="mx-1 text-emerald-400">Submit</strong> to
                  grade and update mastery.
                </>
              )}
            </div>
          ) : (
            <div className="space-y-3">
              {/* Summary Banner */}
              <div
                className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs ${
                  lastExecution.passed
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                    : "border-rose-500/30 bg-rose-500/10 text-rose-300"
                }`}
              >
                <div className="flex items-center gap-2 font-medium">
                  {lastExecution.passed ? (
                    <CheckCircle2 className="h-4 w-4" />
                  ) : (
                    <XCircle className="h-4 w-4" />
                  )}
                  <span>
                    {lastExecution.phase === "compile"
                      ? "Compilation Failed"
                      : lastExecution.timed_out
                        ? "Time Limit Exceeded"
                        : lastExecution.passed
                          ? "Passed"
                          : "Test Cases Failed"}
                  </span>
                </div>

                {!lastExecution.passed &&
                  lastEvaluation?.classified_error_tag && (
                    <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 font-mono text-[11px] text-amber-200">
                      <AlertCircle className="h-3 w-3" />
                      {lastEvaluation.classified_error_tag}
                    </span>
                  )}
              </div>

              {/* Per-Test-Case Results */}
              {lastExecution.test_results.length > 0 && (
                <div className="grid gap-2 sm:grid-cols-2">
                  {lastExecution.test_results.map((tc) => (
                    <div
                      key={tc.index}
                      className="rounded-lg border border-slate-800 bg-slate-950/90 p-2.5 text-xs"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-medium text-slate-200">
                          {tc.is_hidden ? (
                            <span className="inline-flex items-center gap-1 text-slate-300">
                              <Lock className="h-3 w-3 text-slate-400" />
                              Hidden Test Case #{tc.index + 1}
                            </span>
                          ) : (
                            `Test Case #${tc.index + 1}`
                          )}
                        </span>
                        <span
                          className={`font-mono text-[11px] font-semibold ${
                            tc.passed ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {tc.passed ? "PASS" : "FAIL"} · {tc.runtime_ms}ms
                        </span>
                      </div>

                      {!tc.is_hidden && !tc.passed && (
                        <div className="mt-2 space-y-1 font-mono text-[11px]">
                          {tc.expected_stdout !== null && (
                            <div className="text-slate-400">
                              Expected:{" "}
                              <span className="text-emerald-300">
                                {JSON.stringify(tc.expected_stdout)}
                              </span>
                            </div>
                          )}
                          {tc.actual_stdout !== null && (
                            <div className="text-slate-400">
                              Actual:{" "}
                              <span className="text-rose-300">
                                {JSON.stringify(tc.actual_stdout)}
                              </span>
                            </div>
                          )}
                          {tc.stderr && (
                            <pre className="mt-1 overflow-x-auto rounded bg-slate-900 p-1.5 text-rose-300">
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
                  <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    stdout
                  </div>
                  <pre className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-950 p-2.5 font-mono text-xs text-slate-200">
                    {lastExecution.stdout}
                  </pre>
                </div>
              )}

              {lastExecution.stderr && (
                <div>
                  <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-rose-400">
                    stderr
                  </div>
                  <pre className="overflow-x-auto rounded-lg border border-rose-500/30 bg-rose-950/20 p-2.5 font-mono text-xs text-rose-200">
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
