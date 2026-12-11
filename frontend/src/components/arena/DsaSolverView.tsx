"use client";

import { useEffect, useState } from "react";
import Editor from "@monaco-editor/react";
import {
  ArrowLeft,
  CheckCircle2,
  Clock,
  Layers,
  Loader2,
  Play,
  RotateCcw,
  Send,
  Sparkles,
  Terminal,
  Trophy,
  XCircle,
} from "lucide-react";
import {
  fetchArenaDsaProblemDetail,
  runArenaDsaCode,
  submitArenaDsaCode,
  type ArenaDsaLanguage,
  type ArenaDsaProblemDetail,
  type ArenaDsaRunResponse,
  type ArenaDsaSubmitResponse,
} from "@/lib/api";
import {
  ensureCodemonMonacoThemes,
  getCodemonMonacoTheme,
} from "@/lib/monacoTheme";
import {
  flushPendingDrafts,
  getDraft,
  removeDraft,
  saveDraft,
} from "@/lib/persistence";
import { useAuthStore } from "@/store/useAuthStore";
import { useThemeStore } from "@/store/useThemeStore";

function dsaDraftKey(slug: string, lang: ArenaDsaLanguage): string {
  return `arena_dsa:${slug}:${lang}`;
}

function difficultyBadgeClass(diff: string): string {
  if (diff === "easy") {
    return "border-[var(--status-ok)]/50 bg-[var(--status-ok)]/12 text-[var(--status-ok)]";
  }
  if (diff === "medium") {
    return "border-[var(--status-warn)]/50 bg-[var(--status-warn)]/12 text-[var(--status-warn)]";
  }
  return "border-[var(--status-err)]/50 bg-[var(--status-err)]/12 text-[var(--status-err)]";
}

interface DsaSolverViewProps {
  slug: string;
  userId: string | null;
  onBack: () => void;
  onSolvedOrSubmitted: () => void | Promise<void>;
}

export function DsaSolverView({
  slug,
  userId,
  onBack,
  onSolvedOrSubmitted,
}: DsaSolverViewProps) {
  const themeMode = useThemeStore((s) => s.theme);
  const activeUsername = useAuthStore((s) => s.activeUser?.username ?? null);
  const userDefaultLang = useAuthStore((s) => s.activeUser?.default_language ?? "cpp");
  const [detail, setDetail] = useState<ArenaDsaProblemDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [language, setLanguage] = useState<ArenaDsaLanguage>("cpp");
  const [code, setCode] = useState("");
  const [hasSavedDraft, setHasSavedDraft] = useState(false);
  const [consoleTab, setConsoleTab] = useState<"testcases" | "result">("testcases");
  const [activeCaseIndex, setActiveCaseIndex] = useState(0);
  const [customInputEnabled, setCustomInputEnabled] = useState(false);
  const [customInputText, setCustomInputText] = useState("");

  const [running, setRunning] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [runResult, setRunResult] = useState<ArenaDsaRunResponse | null>(null);
  const [submitResult, setSubmitResult] = useState<ArenaDsaSubmitResponse | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const res = await fetchArenaDsaProblemDetail(slug, userId);
        if (!active) return;
        setDetail(res);
        setLoadError(null);
        const initLang: ArenaDsaLanguage =
          userDefaultLang === "python" ? "python" : "cpp";
        setLanguage(initLang);
        const saved = getDraft(dsaDraftKey(slug, initLang), activeUsername);
        setCode(saved ?? res.starter_code_by_language[initLang] ?? "");
        setHasSavedDraft(saved !== null);
        if (res.sample_cases.length > 0) {
          setCustomInputText(res.sample_cases[0].input);
        }
      } catch (err) {
        if (active) {
          setLoadError(err instanceof Error ? err.message : "Failed to load problem");
        }
      } finally {
        if (active) setLoading(false);
      }
    })();

    return () => {
      active = false;
      flushPendingDrafts();
    };
  }, [slug, userId, activeUsername, userDefaultLang]);

  const handleLanguageChange = (nextLang: ArenaDsaLanguage) => {
    if (!detail || nextLang === language) return;
    saveDraft(dsaDraftKey(detail.slug, language), code, activeUsername, true);
    setLanguage(nextLang);
    const saved = getDraft(dsaDraftKey(detail.slug, nextLang), activeUsername);
    setCode(saved ?? detail.starter_code_by_language[nextLang] ?? "");
    setHasSavedDraft(saved !== null);
  };

  const handleCodeChange = (nextVal: string) => {
    setCode(nextVal);
    if (detail) {
      saveDraft(
        dsaDraftKey(detail.slug, language),
        nextVal,
        activeUsername,
      );
      setHasSavedDraft(true);
    }
  };

  const handleReset = () => {
    if (!detail) return;
    const starter = detail.starter_code_by_language[language] ?? "";
    setCode(starter);
    removeDraft(dsaDraftKey(detail.slug, language), activeUsername);
    setHasSavedDraft(false);
    setRunResult(null);
    setSubmitResult(null);
    setActionError(null);
  };

  const handleRun = async () => {
    if (!detail || running || submitting) return;
    setRunning(true);
    setActionError(null);
    setSubmitResult(null);
    setConsoleTab("result");
    try {
      const customCases =
        customInputEnabled && customInputText.trim()
          ? [{ input: customInputText.trim() }]
          : undefined;
      const res = await runArenaDsaCode(detail.slug, language, code, customCases);
      setRunResult(res);
      setActiveCaseIndex(0);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Run failed");
    } finally {
      setRunning(false);
    }
  };

  const handleSubmit = async () => {
    if (!detail || running || submitting) return;
    setSubmitting(true);
    setActionError(null);
    setRunResult(null);
    setConsoleTab("result");
    try {
      const res = await submitArenaDsaCode(detail.slug, language, code, userId);
      setSubmitResult(res);
      if (res.passed) {
        setDetail((prev) =>
          prev
            ? {
                ...prev,
                solved: true,
                best_runtime_ms:
                  prev.best_runtime_ms === null
                    ? res.runtime_ms
                    : Math.min(prev.best_runtime_ms, res.runtime_ms),
                explanation: res.explanation ?? prev.explanation,
              }
            : prev,
        );
      }
      await onSolvedOrSubmitted();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Submit failed");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="flex h-80 items-center justify-center rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)]">
        <div className="flex items-center gap-2.5 text-sm font-medium text-[var(--fg-secondary)]">
          <Loader2 className="h-4 w-4 animate-spin text-[var(--accent)]" />
          Loading DSA Problem...
        </div>
      </div>
    );
  }

  if (loadError || !detail) {
    return (
      <div className="rounded-[2px] border border-[var(--accent-border)] bg-[var(--accent-soft)] p-6 text-sm text-[var(--fg-primary)]">
        <p>{loadError ?? "Problem not found."}</p>
        <button
          type="button"
          onClick={onBack}
          className="mt-4 inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--fg-primary)]"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Practice Bank
        </button>
      </div>
    );
  }

  const activeSample = detail.sample_cases[activeCaseIndex] ?? detail.sample_cases[0];
  const activeRunCase = runResult?.cases[activeCaseIndex] ?? runResult?.cases[0] ?? null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-3.5 py-2 font-mono text-xs uppercase tracking-[0.06em] text-[var(--text-primary)] transition-colors hover:border-[var(--border-strong)]"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Practice Bank
        </button>

        <div className="flex flex-wrap items-center gap-2">
          {detail.solved && (
            <span className="inline-flex items-center gap-1 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-1 text-xs font-medium text-[var(--fg-primary)]">
              <CheckCircle2 className="h-3.5 w-3.5 text-[var(--accent)]" />
              Solved{detail.best_runtime_ms !== null ? ` · ${detail.best_runtime_ms}ms` : ""}
            </span>
          )}
          <span className="inline-flex items-center gap-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-3 py-1 text-xs font-medium text-[var(--fg-primary)]">
            <Sparkles className="h-3 w-3 text-[var(--accent)]" />+{detail.xp_reward} XP
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* LEFT PANE */}
        <section className="flex max-h-[760px] flex-col overflow-y-auto rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-6 lg:col-span-5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs text-[var(--text-muted)]">
              #{detail.question_id}
            </span>
            <h2 className="font-display text-xl font-medium tracking-[-0.02em] text-[var(--text-primary)]">
              {detail.title}
            </h2>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span
              className={`rounded-[2px] border px-2.5 py-0.5 text-xs font-medium capitalize ${difficultyBadgeClass(detail.difficulty)}`}
            >
              {detail.difficulty}
            </span>
            {detail.tags.map((tag) => (
              <span
                key={tag}
                className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-2.5 py-0.5 text-xs text-[var(--fg-secondary)]"
              >
                {tag}
              </span>
            ))}
          </div>

          {detail.mapped_concept_slugs.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-[var(--border)] pt-3">
              <span className="inline-flex items-center gap-1 text-xs font-medium text-[var(--fg-secondary)]">
                <Layers className="h-3 w-3 text-[var(--accent)]" />
                Concept Cards:
              </span>
              {detail.mapped_concept_slugs.map((slugItem) => (
                <span
                  key={slugItem}
                  className="rounded-[2px] border border-[var(--accent)]/35 bg-[var(--accent-soft)] px-2 py-0.5 text-xs text-[var(--accent)]"
                >
                  {slugItem}
                </span>
              ))}
            </div>
          )}

          <div className="mt-4 whitespace-pre-wrap text-[15px] leading-[1.7] text-[var(--fg-secondary)]">
            {detail.problem_description}
          </div>

          {detail.sample_cases.length > 0 && (
            <div className="mt-5 space-y-2.5 border-t border-[var(--border)] pt-4">
              <div className="text-xs font-medium text-[var(--fg-secondary)]">
                Sample Examples
              </div>
              {detail.sample_cases.map((sc, i) => (
                <div
                  key={i}
                  className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] p-3 font-mono text-[13.5px]"
                >
                  <div className="text-[var(--text-muted)]">
                    <span className="text-[var(--text-primary)]">Input:</span> {sc.input}
                  </div>
                  <div className="mt-1 text-[var(--status-ok)]">
                    <span className="text-[var(--text-primary)]">Output:</span> {sc.output}
                  </div>
                </div>
              ))}
            </div>
          )}

          {detail.solved && detail.explanation && (
            <div className="mt-5 rounded-[2px] border border-[var(--status-ok)]/40 bg-[var(--status-ok)]/10 p-4">
              <div className="flex items-center gap-1.5 font-mono text-xs uppercase tracking-[0.1em] text-[var(--status-ok)]">
                <Trophy className="h-3.5 w-3.5" />
                Editorial &amp; Complexity (Unlocked)
              </div>
              <div className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-[var(--text-primary)]">
                {detail.explanation}
              </div>
            </div>
          )}
        </section>

        {/* RIGHT PANE */}
        <section className="flex flex-col overflow-hidden rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] lg:col-span-7">
          {/* Toolbar */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--bg-canvas)] px-4 py-2.5">
            <div className="flex items-center gap-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-0.5">
              {(
                [
                  { id: "cpp", label: "C++17" },
                  { id: "python", label: "Python 3" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => handleLanguageChange(opt.id)}
                  className={`cursor-pointer rounded-[2px] px-3 py-1 font-mono text-xs uppercase tracking-[0.06em] transition-colors ${
                    language === opt.id
                      ? "bg-[var(--accent)] text-[var(--bg-canvas)]"
                      : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              {hasSavedDraft && (
                <span className="hidden font-mono text-[11px] text-[var(--fg-muted)] sm:inline">
                  Draft saved
                </span>
              )}
              <button
                type="button"
                onClick={handleReset}
                disabled={running || submitting}
                className="inline-flex cursor-pointer items-center gap-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono text-[13px] uppercase tracking-[0.06em] text-[var(--text-secondary)] transition-colors hover:border-[var(--border-strong)] hover:text-[var(--text-primary)] disabled:opacity-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset to Starter
              </button>
              <button
                type="button"
                onClick={() => void handleRun()}
                disabled={running || submitting}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface-2)] px-3 py-1.5 font-mono text-[13px] uppercase tracking-[0.06em] text-[var(--text-primary)] transition-colors hover:border-[var(--accent)] disabled:opacity-50"
              >
                {running ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--accent)]" />
                ) : (
                  <Play className="h-3.5 w-3.5 text-[var(--accent)]" />
                )}
                Run
              </button>
              <button
                type="button"
                onClick={() => void handleSubmit()}
                disabled={running || submitting}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] bg-[var(--accent)] px-3.5 py-1.5 font-mono text-[13px] uppercase tracking-[0.06em] text-[var(--bg-canvas)] transition-opacity hover:opacity-90 disabled:opacity-50"
              >
                {submitting ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Send className="h-3.5 w-3.5" />
                )}
                Submit
              </button>
            </div>
          </div>

          {/* Monaco Editor */}
          <div className="h-[390px] w-full border-b border-[var(--border)]">
            <Editor
              height="100%"
              language={language === "cpp" ? "cpp" : "python"}
              theme={getCodemonMonacoTheme(themeMode)}
              beforeMount={ensureCodemonMonacoThemes}
              value={code}
              onChange={(val) => handleCodeChange(val ?? "")}
              options={{
                minimap: { enabled: false },
                fontSize: 14.5,
                tabSize: language === "python" ? 4 : 2,
                scrollBeyondLastLine: false,
                automaticLayout: true,
                padding: { top: 12 },
              }}
            />
          </div>

          {/* Bottom Console */}
          <div className="flex min-h-[250px] flex-col bg-[var(--bg-canvas)] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-2.5">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setConsoleTab("testcases")}
                  className={`inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] px-2.5 py-1 font-mono text-xs uppercase tracking-[0.06em] ${
                    consoleTab === "testcases"
                      ? "bg-[var(--bg-surface-2)] text-[var(--text-primary)]"
                      : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  <Terminal className="h-3.5 w-3.5" />
                  Testcases
                </button>
                <button
                  type="button"
                  onClick={() => setConsoleTab("result")}
                  className={`inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] px-2.5 py-1 font-mono text-xs uppercase tracking-[0.06em] ${
                    consoleTab === "result"
                      ? "bg-[var(--bg-surface-2)] text-[var(--text-primary)]"
                      : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  Test Result
                </button>
              </div>

              {consoleTab === "testcases" && (
                <label className="flex cursor-pointer items-center gap-1.5 font-mono text-[13px] text-[var(--text-muted)]">
                  <input
                    type="checkbox"
                    checked={customInputEnabled}
                    onChange={(e) => setCustomInputEnabled(e.target.checked)}
                    className="accent-[var(--accent)]"
                  />
                  Custom Input
                </label>
              )}
            </div>

            {actionError && (
              <div className="mt-3 rounded-[2px] border border-[var(--status-err)]/50 bg-[var(--status-err)]/10 p-3 font-mono text-xs text-[var(--status-err)]">
                {actionError}
              </div>
            )}

            {consoleTab === "testcases" ? (
              customInputEnabled ? (
                <div className="mt-3 space-y-2">
                  <div className="font-mono text-[13px] text-[var(--text-muted)]">
                    Custom Input (e.g. <code className="text-[var(--text-primary)]">{detail.sample_cases[0]?.input}</code>)
                  </div>
                  <textarea
                    value={customInputText}
                    onChange={(e) => setCustomInputText(e.target.value)}
                    rows={3}
                    className="w-full rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-3 font-mono text-sm text-[var(--text-primary)] focus:border-[var(--accent)] focus:outline-none"
                  />
                </div>
              ) : (
                <div className="mt-3 space-y-3">
                  <div className="flex flex-wrap gap-1.5">
                    {detail.sample_cases.map((_, idx) => (
                      <button
                        key={idx}
                        type="button"
                        onClick={() => setActiveCaseIndex(idx)}
                        className={`cursor-pointer rounded-[2px] border px-2.5 py-1 font-mono text-xs ${
                          activeCaseIndex === idx
                            ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--text-primary)]"
                            : "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--text-muted)]"
                        }`}
                      >
                        Case {idx + 1}
                      </button>
                    ))}
                  </div>
                  {activeSample && (
                    <div className="space-y-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-3 font-mono text-[13.5px]">
                      <div>
                        <div className="text-xs uppercase tracking-[0.08em] text-[var(--text-muted)]">Input</div>
                        <div className="mt-0.5 text-[var(--text-primary)]">{activeSample.input}</div>
                      </div>
                      <div>
                        <div className="text-xs uppercase tracking-[0.08em] text-[var(--text-muted)]">Expected Output</div>
                        <div className="mt-0.5 text-[var(--status-ok)]">{activeSample.output}</div>
                      </div>
                    </div>
                  )}
                </div>
              )
            ) : submitResult ? (
              <div className="mt-3 space-y-3">
                <div
                  className={`flex flex-wrap items-center justify-between gap-3 rounded-[2px] border p-3.5 ${
                    submitResult.passed
                      ? "border-[var(--status-ok)]/50 bg-[var(--status-ok)]/10 text-[var(--text-primary)]"
                      : "border-[var(--status-err)]/50 bg-[var(--status-err)]/10 text-[var(--text-primary)]"
                  }`}
                >
                  <div className="flex items-center gap-2">
                    {submitResult.passed ? (
                      <CheckCircle2 className="h-5 w-5 text-[var(--status-ok)]" />
                    ) : (
                      <XCircle className="h-5 w-5 text-[var(--status-err)]" />
                    )}
                    <div>
                      <div className="font-mono text-sm uppercase tracking-[0.06em]">{submitResult.verdict}</div>
                      <div className="font-mono text-[13px] tabular-nums text-[var(--text-secondary)]">
                        {submitResult.tests_passed} / {submitResult.tests_total} testcases passed ·{" "}
                        {submitResult.runtime_ms} ms
                      </div>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 font-mono text-xs tabular-nums">
                    {submitResult.xp_awarded > 0 && (
                      <span className="rounded-[2px] border border-[var(--status-warn)]/40 bg-[var(--status-warn)]/12 px-2.5 py-1 text-[var(--status-warn)]">
                        +{submitResult.xp_awarded} XP
                      </span>
                    )}
                    <span
                      className={`rounded-[2px] border px-2.5 py-1 ${
                        submitResult.elo_delta >= 0
                          ? "border-[var(--status-ok)]/40 bg-[var(--status-ok)]/12 text-[var(--status-ok)]"
                          : "border-[var(--status-err)]/40 bg-[var(--status-err)]/12 text-[var(--status-err)]"
                      }`}
                    >
                      Elo {submitResult.elo_delta >= 0 ? `+${submitResult.elo_delta}` : submitResult.elo_delta}{" "}
                      ({submitResult.new_elo})
                    </span>
                  </div>
                </div>

                {submitResult.failing_detail && (
                  <pre className="max-h-32 overflow-y-auto whitespace-pre-wrap rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-3 font-mono text-[13.5px] text-[var(--status-err)]">
                    {submitResult.failing_detail}
                  </pre>
                )}

                {submitResult.stdout && (
                  <div className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-2.5 font-mono text-[13.5px] text-[var(--text-primary)]">
                    <div className="text-xs uppercase tracking-[0.08em] text-[var(--text-muted)]">Stdout</div>
                    <pre className="mt-1 whitespace-pre-wrap">{submitResult.stdout}</pre>
                  </div>
                )}

                {submitResult.updated_concept_cards.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="font-mono text-xs uppercase tracking-[0.12em] text-[var(--text-muted)]">
                      Concept Card Impact
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {submitResult.updated_concept_cards.map((card) => (
                        <div
                          key={`${card.slug}-${card.role}`}
                          className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs"
                        >
                          <div className="flex items-center gap-1.5 font-medium text-[var(--text-primary)]">
                            <span>{card.title}</span>
                            <span className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-xs uppercase text-[var(--text-muted)]">
                              {card.role === "primary" ? "Primary" : "Code"}
                            </span>
                          </div>
                          <div className="mt-0.5 font-mono text-[13px] tabular-nums">
                            <span className="text-[var(--text-muted)]">{card.old_score}% → </span>
                            <span className="text-[var(--text-primary)]">{card.new_score}%</span>{" "}
                            <span
                              className={
                                card.delta >= 0 ? "text-[var(--status-ok)]" : "text-[var(--status-err)]"
                              }
                            >
                              ({card.delta >= 0 ? `+${card.delta}` : card.delta})
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : runResult ? (
              <div className="mt-3 space-y-3">
                {runResult.compile_error ? (
                  <pre className="max-h-40 overflow-y-auto whitespace-pre-wrap rounded-[2px] border border-[var(--status-err)]/40 bg-[var(--status-err)]/10 p-3 font-mono text-[13.5px] text-[var(--status-err)]">
                    {runResult.compile_error}
                  </pre>
                ) : (
                  <>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap gap-1.5">
                        {runResult.cases.map((c, idx) => (
                          <button
                            key={idx}
                            type="button"
                            onClick={() => setActiveCaseIndex(idx)}
                            className={`inline-flex cursor-pointer items-center gap-1 rounded-[2px] border px-2.5 py-1 font-mono text-xs ${
                              activeCaseIndex === idx
                                ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--text-primary)]"
                                : "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--text-muted)]"
                            }`}
                          >
                            {c.passed ? (
                              <CheckCircle2 className="h-3 w-3 text-[var(--status-ok)]" />
                            ) : (
                              <XCircle className="h-3 w-3 text-[var(--status-err)]" />
                            )}
                            Case {idx + 1}
                          </button>
                        ))}
                      </div>
                      {activeRunCase && (
                        <span className="inline-flex items-center gap-1 font-mono text-[13px] tabular-nums text-[var(--text-muted)]">
                          <Clock className="h-3 w-3" />
                          {activeRunCase.runtime_ms} ms
                        </span>
                      )}
                    </div>

                    {activeRunCase && (
                      <div className="space-y-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-3 font-mono text-[13.5px]">
                        <div>
                          <div className="text-xs uppercase tracking-[0.08em] text-[var(--text-muted)]">Input</div>
                          <div className="mt-0.5 text-[var(--text-primary)]">{activeRunCase.input}</div>
                        </div>
                        {activeRunCase.stdout && (
                          <div>
                            <div className="text-xs uppercase tracking-[0.08em] text-[var(--text-muted)]">Stdout</div>
                            <pre className="mt-0.5 whitespace-pre-wrap text-[var(--accent)]">
                              {activeRunCase.stdout}
                            </pre>
                          </div>
                        )}
                        <div>
                          <div className="text-xs uppercase tracking-[0.08em] text-[var(--text-muted)]">Output</div>
                          <div
                            className={`mt-0.5 ${
                              activeRunCase.passed ? "text-[var(--status-ok)]" : "text-[var(--status-err)]"
                            }`}
                          >
                            {activeRunCase.actual_output || activeRunCase.error || "(empty)"}
                          </div>
                        </div>
                        <div>
                          <div className="text-xs uppercase tracking-[0.08em] text-[var(--text-muted)]">Expected</div>
                          <div className="mt-0.5 text-[var(--status-ok)]">
                            {activeRunCase.expected_output}
                          </div>
                        </div>
                      </div>
                    )}
                  </>
                )}
              </div>
            ) : (
              <div className="mt-4 font-mono text-xs text-[var(--text-muted)]">
                Click Run to test against sample cases or Submit for full grading.
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
