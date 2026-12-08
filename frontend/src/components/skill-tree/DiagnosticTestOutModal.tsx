"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Editor, { type OnMount } from "@monaco-editor/react";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Loader2,
  Send,
  Sparkles,
  X,
} from "lucide-react";
import {
  startDiagnosticTestOut,
  submitDiagnosticTestOut,
} from "@/lib/api";
import type {
  TestOutStartResponse,
  TestOutSubmitResponse,
} from "@/types/skillTree";

interface DiagnosticTestOutModalProps {
  slug: string;
  chapterTitle: string;
  onClose: () => void;
  onPassed: (unlockedChildren: string[]) => void;
}

export function DiagnosticTestOutModal({
  slug,
  chapterTitle,
  onClose,
  onPassed,
}: DiagnosticTestOutModalProps) {
  const [challenge, setChallenge] = useState<TestOutStartResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [secondsLeft, setSecondsLeft] = useState(180);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<TestOutSubmitResponse | null>(null);

  const codeRef = useRef("");
  const totalInsertedRef = useRef(0);
  const burstInsertedRef = useRef(0);

  useEffect(() => {
    let active = true;
    startDiagnosticTestOut(slug)
      .then((res) => {
        if (!active) return;
        setChallenge(res);
        setCode(res.starter_code);
        codeRef.current = res.starter_code;
        setSecondsLeft(res.time_limit_seconds);
        setLoading(false);
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(
          err instanceof Error ? err.message : "Failed to start Diagnostic Test-Out",
        );
        setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [slug]);

  useEffect(() => {
    if (!challenge || result?.passed || secondsLeft <= 0) return;
    const timer = window.setInterval(() => {
      setSecondsLeft((prev) => Math.max(0, prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [challenge, result?.passed, secondsLeft]);

  const handleSubmit = useCallback(async () => {
    if (!challenge || submitting || result?.passed) return;
    setSubmitting(true);
    try {
      const ratio =
        totalInsertedRef.current > 0
          ? Math.min(1, burstInsertedRef.current / totalInsertedRef.current)
          : 0;
      const res = await submitDiagnosticTestOut(slug, {
        test_out_token: challenge.test_out_token,
        submitted_code: codeRef.current,
        paste_burst_ratio: Number(ratio.toFixed(4)),
        language: challenge.language,
      });
      setResult(res);
      if (res.passed) {
        onPassed(res.unlocked_children);
      }
    } catch (err) {
      setResult({
        passed: false,
        unlocked_children: [],
        feedback:
          err instanceof Error ? err.message : "Test-Out submission failed",
      });
    } finally {
      setSubmitting(false);
    }
  }, [challenge, onPassed, result?.passed, slug, submitting]);

  const handleEditorMount: OnMount = (editor, monaco) => {
    editor.addAction({
      id: "codemon-testout-submit",
      label: "Submit Test-Out",
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter],
      run: () => {
        void handleSubmit();
      },
    });
    editor.onDidChangeModelContent((e) => {
      if (e.isFlush) return;
      for (const ch of e.changes) {
        totalInsertedRef.current += ch.text.length;
        if (ch.text.replace(/\s+/g, "").length >= 40) {
          burstInsertedRef.current += ch.text.length;
        }
      }
    });
  };

  const mins = Math.floor(secondsLeft / 60);
  const secs = String(secondsLeft % 60).padStart(2, "0");

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-xs"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Diagnostic Test-Out: ${chapterTitle}`}
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-[#2A2D36] bg-[#16181D] text-white shadow-2xl"
      >
        {/* Header */}
        <div className="flex items-center justify-between gap-3 border-b border-[#2A2D36] bg-[#111317] px-5 py-3.5">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-[#E04F33]" />
            <div>
              <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#E04F33]">
                Diagnostic Test-Out · Q4 Challenge
              </div>
              <h2 className="text-sm font-extrabold text-white">
                {challenge?.title ?? chapterTitle}
              </h2>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {challenge && (
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-xs font-bold tabular-nums ${
                  secondsLeft <= 30
                    ? "border-[#E04F33]/60 bg-[#E04F33]/20 text-[#FCA5A5]"
                    : "border-[#2A2D36] bg-[#16181D] text-[#E2E8F0]"
                }`}
              >
                <Clock className="h-3.5 w-3.5" />
                {mins}:{secs}
              </span>
            )}
            <button
              type="button"
              onClick={onClose}
              aria-label="Close Diagnostic Test-Out"
              className="cursor-pointer rounded-md p-1 text-[#94A3B8] hover:bg-[#272A34] hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-16 text-xs text-[#A1A5B0]">
            <Loader2 className="h-4 w-4 animate-spin text-[#E04F33]" />
            Preparing timed Q4 diagnostic challenge...
          </div>
        ) : loadError ? (
          <div className="p-6 text-xs text-[#FECDD3]">{loadError}</div>
        ) : challenge ? (
          <div className="flex flex-1 flex-col overflow-y-auto p-5 space-y-4">
            <p className="whitespace-pre-line text-xs leading-relaxed text-[#CBD5E1]">
              {challenge.prompt}
            </p>

            {(challenge.sample_input || challenge.expected_output) && (
              <div className="grid grid-cols-1 gap-2 rounded-lg border border-[#2A2D36] bg-[#111317] p-3 font-mono text-[11px] sm:grid-cols-2">
                <div>
                  <span className="text-[#94A3B8]">Sample Input: </span>
                  <span className="text-white">
                    {JSON.stringify(challenge.sample_input)}
                  </span>
                </div>
                <div>
                  <span className="text-[#94A3B8]">Expected Output: </span>
                  <span className="text-[#BBF7D0]">
                    {JSON.stringify(challenge.expected_output)}
                  </span>
                </div>
              </div>
            )}

            <div className="h-64 overflow-hidden rounded-lg border border-[#2A2D36]">
              <Editor
                height="100%"
                theme="vs-dark"
                language={challenge.language}
                value={code}
                onChange={(val) => {
                  const next = val ?? "";
                  codeRef.current = next;
                  setCode(next);
                }}
                onMount={handleEditorMount}
                options={{
                  minimap: { enabled: false },
                  fontSize: 13,
                  automaticLayout: true,
                  scrollBeyondLastLine: false,
                }}
              />
            </div>

            {result && (
              <div
                className={`rounded-lg border px-3.5 py-2.5 text-xs ${
                  result.passed
                    ? "border-[#15803D]/60 bg-[#15803D]/20 text-[#BBF7D0]"
                    : "border-[#E04F33]/60 bg-[#E04F33]/15 text-[#FECDD3]"
                }`}
              >
                <div className="flex items-center gap-2 font-bold">
                  {result.passed ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                  ) : (
                    <AlertCircle className="h-4 w-4 shrink-0" />
                  )}
                  <span>
                    {result.passed
                      ? "Diagnostic Test-Out Passed — Chapter Promoted to MASTERED!"
                      : `Test-Out Failed${result.error_tag ? ` (${result.error_tag})` : ""}`}
                  </span>
                </div>
                {result.feedback && (
                  <p className="mt-1 font-mono text-[11px]">{result.feedback}</p>
                )}
                {result.passed && result.unlocked_children.length > 0 && (
                  <p className="mt-1.5 text-[11px] text-[#86EFAC]">
                    Unlocked downstream chapters:{" "}
                    <strong>{result.unlocked_children.join(", ")}</strong>
                  </p>
                )}
              </div>
            )}
          </div>
        ) : null}

        {/* Footer */}
        <div className="flex items-center justify-between border-t border-[#2A2D36] bg-[#111317] px-5 py-3">
          <span className="font-mono text-[10px] text-[#94A3B8]">
            Unassisted · Ctrl/Cmd + Enter to submit
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="cursor-pointer rounded-lg border border-[#2A2D36] bg-[#16181D] px-3 py-1.5 text-xs font-semibold text-[#CBD5E1] hover:bg-[#272A34]"
            >
              {result?.passed ? "Done" : "Cancel"}
            </button>
            {challenge && !result?.passed && (
              <button
                type="button"
                disabled={submitting || secondsLeft === 0}
                onClick={() => void handleSubmit()}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#E04F33] px-4 py-1.5 text-xs font-bold text-white hover:bg-[#C94126] disabled:opacity-50"
              >
                {submitting ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Send className="h-3.5 w-3.5" />
                )}
                Submit Test-Out
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
