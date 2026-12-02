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
    <section className="flex h-full flex-col overflow-hidden bg-[#16181D]">
      {/* Top 65%: Carbon Syntax Island Monaco Editor */}
      <div className="relative h-[65%] min-h-[220px] w-full border-b border-[#2A2D36]">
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

      {/* Bottom 35%: Tabbed Execution Console */}
      <div className="flex h-[35%] min-h-[160px] flex-col overflow-hidden bg-[#16181D]">
        <div className="flex items-center justify-between border-b border-[#2A2D36] px-3 py-1.5">
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setActiveTab("results")}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                activeTab === "results"
                  ? "bg-[#2A2D36] text-white"
                  : "text-[#8A8D96] hover:text-white"
              }`}
            >
              <Terminal className="h-3.5 w-3.5" />
              Test Results
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("stdin")}
              className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                activeTab === "stdin"
                  ? "bg-[#2A2D36] text-white"
                  : "text-[#8A8D96] hover:text-white"
              }`}
            >
              Custom Stdin
            </button>
          </div>

          {lastExecution && (
            <div className="tabular-metrics flex items-center gap-2.5 text-[11px] text-[#8A8D96]">
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3 w-3" />
                {lastExecution.runtime_ms}ms
              </span>
              <span>exit {lastExecution.exit_code}</span>
            </div>
          )}
        </div>

        <div className="flex-1 overflow-y-auto p-3.5">
          {activeTab === "stdin" ? (
            <div className="flex h-full flex-col gap-1.5">
              <label
                htmlFor="custom-stdin-input"
                className="text-[11px] text-[#8A8D96]"
              >
                Provided to <code className="font-mono text-white">stdin</code>{" "}
                when clicking <strong>Run</strong>.
              </label>
              <textarea
                id="custom-stdin-input"
                value={customStdin}
                onChange={(e) => setCustomStdin(e.target.value)}
                placeholder="Enter custom test input here..."
                className="flex-1 resize-none rounded-lg border border-[#2A2D36] bg-[#111317] p-2.5 font-mono text-xs text-white placeholder:text-[#52555E] focus:border-[#E04F33] focus:outline-none"
              />
            </div>
          ) : isRunning || isSubmitting ? (
            <div className="flex h-full items-center justify-center font-mono text-xs text-[#8A8D96]">
              {isSubmitting
                ? "Running server-side grading suite in isolated sandbox..."
                : "Running code in isolated sandbox..."}
            </div>
          ) : !lastExecution ? (
            <div className="flex h-full items-center justify-center text-xs text-[#8A8D96]">
              Click <strong className="mx-1 text-white">Run</strong> for a
              custom stdin check or{" "}
              <strong className="mx-1 text-[#BBF7D0]">Submit Solution</strong>{" "}
              to grade and update mastery.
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

                {!lastExecution.passed &&
                  lastEvaluation?.classified_error_tag && (
                    <span className="inline-flex items-center gap-1 rounded-full border border-[#FDE68A]/40 bg-[#B45309]/25 px-2.5 py-0.5 font-mono text-[11px] text-[#FDE68A]">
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
                      className="rounded-lg border border-[#2A2D36] bg-[#111317] p-2.5 text-xs"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-medium text-white">
                          {tc.is_hidden ? (
                            <span className="inline-flex items-center gap-1 text-[#8A8D96]">
                              <Lock className="h-3 w-3" />
                              Hidden Test Case #{tc.index + 1}
                            </span>
                          ) : (
                            `Test Case #${tc.index + 1}`
                          )}
                        </span>
                        <span
                          className={`tabular-metrics text-[11px] font-semibold ${
                            tc.passed ? "text-[#BBF7D0]" : "text-[#FECDD3]"
                          }`}
                        >
                          {tc.passed ? "PASS" : "FAIL"} · {tc.runtime_ms}ms
                        </span>
                      </div>

                      {!tc.is_hidden && !tc.passed && (
                        <div className="mt-2 space-y-1 font-mono text-[11px]">
                          {tc.expected_stdout !== null && (
                            <div className="text-[#8A8D96]">
                              Expected:{" "}
                              <span className="text-[#BBF7D0]">
                                {JSON.stringify(tc.expected_stdout)}
                              </span>
                            </div>
                          )}
                          {tc.actual_stdout !== null && (
                            <div className="text-[#8A8D96]">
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
                  <div className="mb-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#8A8D96]">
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
