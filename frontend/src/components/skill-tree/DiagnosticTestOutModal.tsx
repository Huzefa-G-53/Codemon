"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Editor, { type OnMount } from "@monaco-editor/react";
import { Loader2, Send, X } from "lucide-react";
import {
  startDiagnosticTestOut,
  submitDiagnosticTestOut,
} from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { ensureCodemonMonacoThemes, getCodemonMonacoTheme } from "@/lib/monacoTheme";
import { useThemeStore } from "@/store/useThemeStore";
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
  const theme = useThemeStore((s) => s.theme);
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
    ensureCodemonMonacoThemes(monaco);
    monaco.editor.setTheme(getCodemonMonacoTheme(theme));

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
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/72 p-4 backdrop-blur-[2px]"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Diagnostic Test-Out: ${chapterTitle}`}
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden border border-[var(--border-strong)] bg-[var(--bg-canvas)] text-[var(--fg-primary)]"
      >
        {/* Top edge depleting hairline timer */}
        {challenge && (
          <div className="h-[2px] w-full bg-[var(--border)]">
            <div
              className="h-full transition-all duration-500"
              style={{
                width: `${(secondsLeft / Math.max(1, challenge.time_limit_seconds)) * 100}%`,
                backgroundColor:
                  secondsLeft <= 30 ? "var(--danger)" : "var(--accent)",
              }}
            />
          </div>
        )}

        {/* Header */}
        <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--bg-surface)] px-6 py-4">
          <div>
            <p className="text-xs font-medium text-[var(--accent)]">
              Diagnostic Test-Out · Q4 Challenge
            </p>
            <h2 className="mt-1 text-base font-medium tracking-[-0.02em]">
              {challenge?.title ?? chapterTitle}
            </h2>
          </div>

          <div className="flex items-center gap-3">
            {challenge && (
              <span
                className={`border px-2.5 py-1 text-xs font-medium tabular-nums ${
                  secondsLeft <= 30
                    ? "border-[var(--danger-border)] text-[var(--danger)]"
                    : "border-[var(--border)] text-[var(--fg-primary)]"
                }`}
              >
                {mins}:{secs}
              </span>
            )}
            <button
              type="button"
              onClick={onClose}
              aria-label="Close Diagnostic Test-Out"
              className="flex h-8 w-8 cursor-pointer items-center justify-center border border-[var(--border)] text-[var(--fg-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--fg-primary)]"
            >
              <X className="h-4 w-4" strokeWidth={1.5} />
            </button>
          </div>
        </div>

        {/* Body */}
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-16 text-xs font-medium text-[var(--fg-secondary)]">
            <Loader2 className="h-4 w-4 animate-spin text-[var(--accent)]" strokeWidth={1.5} />
            Preparing timed diagnostic challenge...
          </div>
        ) : loadError ? (
          <div className="p-6 text-sm text-[var(--danger)]">{loadError}</div>
        ) : challenge ? (
          <div className="flex flex-1 flex-col space-y-4 overflow-y-auto p-6">
            <p className="whitespace-pre-line text-sm leading-relaxed text-[var(--fg-secondary)]">
              {challenge.prompt}
            </p>

            {(challenge.sample_input || challenge.expected_output) && (
              <div className="grid grid-cols-1 gap-2 border border-[var(--border)] bg-[var(--bg-surface)] p-3 font-mono text-[13.5px] sm:grid-cols-2">
                <div>
                  <span className="text-[var(--fg-secondary)]">Input: </span>
                  <span className="text-[var(--fg-primary)]">
                    {JSON.stringify(challenge.sample_input)}
                  </span>
                </div>
                <div>
                  <span className="text-[var(--fg-secondary)]">Expected: </span>
                  <span className="text-[var(--accent)]">
                    {JSON.stringify(challenge.expected_output)}
                  </span>
                </div>
              </div>
            )}

            <div className="h-64 overflow-hidden border border-[var(--border)]">
              <Editor
                height="100%"
                theme={getCodemonMonacoTheme(theme)}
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
                  fontSize: 14.5,
                  automaticLayout: true,
                  scrollBeyondLastLine: false,
                }}
              />
            </div>

            {result && (
              <div
                className={`border px-4 py-3 text-sm ${
                  result.passed
                    ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--fg-primary)]"
                    : "border-[var(--danger-border)] bg-[var(--danger-soft)] text-[var(--danger)]"
                }`}
              >
                <p className="font-medium">
                  {result.passed
                    ? "Diagnostic Passed — Chapter Promoted to Mastered"
                    : `Test-Out Failed${result.error_tag ? ` (${result.error_tag})` : ""}`}
                </p>
                {result.feedback && (
                  <p className="mt-1 text-sm text-[var(--fg-secondary)]">
                    {result.feedback}
                  </p>
                )}
              </div>
            )}
          </div>
        ) : null}

        {/* Footer */}
        <div className="flex items-center justify-between border-t border-[var(--border)] bg-[var(--bg-surface)] px-6 py-3.5">
          <span className="text-xs text-[var(--fg-secondary)]">
            Unassisted · ⌘↵ Submit
          </span>
          <div className="flex items-center gap-2">
            <Button type="button" variant="ghost" size="sm" onClick={onClose}>
              {result?.passed ? "Done" : "Cancel"}
            </Button>
            {challenge && !result?.passed && (
              <Button
                type="button"
                variant="primary"
                size="sm"
                loading={submitting}
                disabled={submitting || secondsLeft === 0}
                onClick={() => void handleSubmit()}
                iconLeft={<Send className="h-3.5 w-3.5" strokeWidth={1.5} />}
              >
                Submit Test-Out
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
