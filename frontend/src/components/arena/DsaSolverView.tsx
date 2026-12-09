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

const DSA_DRAFT_PREFIX = "codemon:dsa:draft:";

function readDraft(slug: string, lang: ArenaDsaLanguage): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(`${DSA_DRAFT_PREFIX}${slug}:${lang}`);
  } catch {
    return null;
  }
}

function writeDraft(slug: string, lang: ArenaDsaLanguage, code: string): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(`${DSA_DRAFT_PREFIX}${slug}:${lang}`, code);
  } catch {
    // Ignore storage quota errors
  }
}

function difficultyBadgeClass(diff: string): string {
  if (diff === "easy") {
    return "border-[#15803D]/50 bg-[#15803D]/15 text-[#4ADE80]";
  }
  if (diff === "medium") {
    return "border-[#F59E0B]/50 bg-[#F59E0B]/15 text-[#FCD34D]";
  }
  return "border-[#E04F33]/50 bg-[#E04F33]/15 text-[#FCA5A5]";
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
  const [detail, setDetail] = useState<ArenaDsaProblemDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [language, setLanguage] = useState<ArenaDsaLanguage>("cpp");
  const [code, setCode] = useState("");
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
        const initLang: ArenaDsaLanguage = "cpp";
        setLanguage(initLang);
        const saved = readDraft(slug, initLang);
        setCode(saved ?? res.starter_code_by_language[initLang] ?? "");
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
    };
  }, [slug, userId]);

  const handleLanguageChange = (nextLang: ArenaDsaLanguage) => {
    if (!detail || nextLang === language) return;
    writeDraft(detail.slug, language, code);
    setLanguage(nextLang);
    const saved = readDraft(detail.slug, nextLang);
    setCode(saved ?? detail.starter_code_by_language[nextLang] ?? "");
  };

  const handleCodeChange = (nextVal: string) => {
    setCode(nextVal);
    if (detail) {
      writeDraft(detail.slug, language, nextVal);
    }
  };

  const handleReset = () => {
    if (!detail) return;
    const starter = detail.starter_code_by_language[language] ?? "";
    setCode(starter);
    writeDraft(detail.slug, language, starter);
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
      <div className="flex h-80 items-center justify-center rounded-3xl border border-[#272E42] bg-[#141822]/90">
        <div className="flex items-center gap-2.5 text-sm font-medium text-[#94A3B8]">
          <Loader2 className="h-4 w-4 animate-spin text-[#E04F33]" />
          Loading DSA Problem...
        </div>
      </div>
    );
  }

  if (loadError || !detail) {
    return (
      <div className="rounded-3xl border border-[#EF4444]/40 bg-[#450A0A]/40 p-6 text-sm text-[#FECACA]">
        <p>{loadError ?? "Problem not found."}</p>
        <button
          type="button"
          onClick={onBack}
          className="mt-4 inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#272E42] bg-[#0C0E14] px-3 py-1.5 text-xs font-semibold text-white"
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
          className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-[#272E42] bg-[#141822] px-3.5 py-2 text-xs font-semibold text-[#E2E8F0] transition-colors hover:border-[#475569] hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Practice Bank
        </button>

        <div className="flex flex-wrap items-center gap-2">
          {detail.solved && (
            <span className="inline-flex items-center gap-1 rounded-full border border-[#15803D]/50 bg-[#15803D]/15 px-3 py-1 font-mono text-[11px] font-bold text-[#4ADE80]">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Solved{detail.best_runtime_ms !== null ? ` · ${detail.best_runtime_ms}ms` : ""}
            </span>
          )}
          <span className="inline-flex items-center gap-1 rounded-full border border-[#F59E0B]/40 bg-[#F59E0B]/10 px-3 py-1 font-mono text-[11px] font-bold text-[#FCD34D]">
            <Sparkles className="h-3 w-3" />+{detail.xp_reward} XP
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* LEFT PANE: Problem Statement + Concept Cards + Unlocked Editorial */}
        <section className="flex max-h-[760px] flex-col overflow-y-auto rounded-3xl border border-[#272E42] bg-[#141822]/95 p-6 lg:col-span-5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-bold text-[#94A3B8]">
              #{detail.question_id}
            </span>
            <h2 className="text-xl font-extrabold tracking-tight text-white">
              {detail.title}
            </h2>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span
              className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-bold uppercase ${difficultyBadgeClass(detail.difficulty)}`}
            >
              {detail.difficulty}
            </span>
            {detail.tags.map((tag) => (
              <span
                key={tag}
                className="rounded-full border border-[#272E42] bg-[#0C0E14] px-2.5 py-0.5 text-[11px] font-medium text-[#CBD5E1]"
              >
                {tag}
              </span>
            ))}
          </div>

          {detail.mapped_concept_slugs.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-[#272E42]/70 pt-3">
              <span className="inline-flex items-center gap-1 font-mono text-[10px] font-bold uppercase tracking-wider text-[#94A3B8]">
                <Layers className="h-3 w-3 text-[#38BDF8]" />
                Concept Cards:
              </span>
              {detail.mapped_concept_slugs.map((slugItem) => (
                <span
                  key={slugItem}
                  className="rounded-md border border-[#38BDF8]/30 bg-[#38BDF8]/10 px-2 py-0.5 font-mono text-[10px] font-semibold text-[#BAE6FD]"
                >
                  {slugItem}
                </span>
              ))}
            </div>
          )}

          <div className="mt-4 whitespace-pre-wrap text-[13.5px] leading-relaxed text-[#E2E8F0]">
            {detail.problem_description}
          </div>

          {detail.sample_cases.length > 0 && (
            <div className="mt-5 space-y-2.5 border-t border-[#272E42] pt-4">
              <div className="font-mono text-[11px] font-bold uppercase tracking-wider text-[#94A3B8]">
                Sample Examples
              </div>
              {detail.sample_cases.map((sc, i) => (
                <div
                  key={i}
                  className="rounded-xl border border-[#272E42] bg-[#0C0E14] p-3 font-mono text-xs"
                >
                  <div className="text-[#94A3B8]">
                    <span className="font-bold text-white">Input:</span> {sc.input}
                  </div>
                  <div className="mt-1 text-[#4ADE80]">
                    <span className="font-bold text-white">Output:</span> {sc.output}
                  </div>
                </div>
              ))}
            </div>
          )}

          {detail.solved && detail.explanation && (
            <div className="mt-5 rounded-2xl border border-[#15803D]/40 bg-[#15803D]/10 p-4">
              <div className="flex items-center gap-1.5 font-mono text-[11px] font-bold uppercase tracking-wider text-[#4ADE80]">
                <Trophy className="h-3.5 w-3.5" />
                Editorial &amp; Complexity (Unlocked)
              </div>
              <div className="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-[#DCFCE7]">
                {detail.explanation}
              </div>
            </div>
          )}
        </section>

        {/* RIGHT PANE: Monaco C++17 Default Editor + Testcase / Verdict Console */}
        <section className="flex flex-col overflow-hidden rounded-3xl border border-[#272E42] bg-[#141822]/95 lg:col-span-7">
          {/* Toolbar */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#272E42] bg-[#0C0E14] px-4 py-2.5">
            <div className="flex items-center gap-1 rounded-lg border border-[#272E42] bg-[#141822] p-0.5">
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
                  className={`cursor-pointer rounded-md px-3 py-1 font-mono text-xs font-semibold transition-colors ${
                    language === opt.id
                      ? "bg-[#E04F33] text-white"
                      : "text-[#94A3B8] hover:text-white"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleReset}
                disabled={running || submitting}
                className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#272E42] bg-[#141822] px-2.5 py-1.5 text-xs font-semibold text-[#CBD5E1] transition-colors hover:border-[#475569] hover:text-white disabled:opacity-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset
              </button>
              <button
                type="button"
                onClick={() => void handleRun()}
                disabled={running || submitting}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#38BDF8]/40 bg-[#38BDF8]/15 px-3 py-1.5 text-xs font-semibold text-[#BAE6FD] transition-colors hover:bg-[#38BDF8]/25 disabled:opacity-50"
              >
                {running ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Play className="h-3.5 w-3.5" />
                )}
                Run
              </button>
              <button
                type="button"
                onClick={() => void handleSubmit()}
                disabled={running || submitting}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border-b-2 border-[#0E5A2B] bg-[#15803D] px-3.5 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#116932] disabled:opacity-50"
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
          <div className="h-[390px] w-full border-b border-[#272E42]">
            <Editor
              height="100%"
              language={language === "cpp" ? "cpp" : "python"}
              theme="vs-dark"
              value={code}
              onChange={(val) => handleCodeChange(val ?? "")}
              options={{
                minimap: { enabled: false },
                fontSize: 13,
                tabSize: language === "python" ? 4 : 2,
                scrollBeyondLastLine: false,
                automaticLayout: true,
                padding: { top: 12 },
              }}
            />
          </div>

          {/* Bottom Console: Testcases / Test Result */}
          <div className="flex min-h-[250px] flex-col bg-[#0C0E14] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#272E42] pb-2.5">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setConsoleTab("testcases")}
                  className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1 font-mono text-xs font-semibold ${
                    consoleTab === "testcases"
                      ? "bg-[#272E42] text-white"
                      : "text-[#94A3B8] hover:text-white"
                  }`}
                >
                  <Terminal className="h-3.5 w-3.5" />
                  Testcases
                </button>
                <button
                  type="button"
                  onClick={() => setConsoleTab("result")}
                  className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1 font-mono text-xs font-semibold ${
                    consoleTab === "result"
                      ? "bg-[#272E42] text-white"
                      : "text-[#94A3B8] hover:text-white"
                  }`}
                >
                  Test Result
                </button>
              </div>

              {consoleTab === "testcases" && (
                <label className="flex cursor-pointer items-center gap-1.5 font-mono text-[11px] text-[#94A3B8]">
                  <input
                    type="checkbox"
                    checked={customInputEnabled}
                    onChange={(e) => setCustomInputEnabled(e.target.checked)}
                    className="accent-[#E04F33]"
                  />
                  Custom Input
                </label>
              )}
            </div>

            {actionError && (
              <div className="mt-3 rounded-xl border border-[#EF4444]/40 bg-[#450A0A]/50 p-3 text-xs text-[#FECACA]">
                {actionError}
              </div>
            )}

            {consoleTab === "testcases" ? (
              customInputEnabled ? (
                <div className="mt-3 space-y-2">
                  <div className="font-mono text-[11px] text-[#94A3B8]">
                    Custom Input (e.g. <code className="text-white">{detail.sample_cases[0]?.input}</code>)
                  </div>
                  <textarea
                    value={customInputText}
                    onChange={(e) => setCustomInputText(e.target.value)}
                    rows={3}
                    className="w-full rounded-xl border border-[#272E42] bg-[#141822] p-3 font-mono text-xs text-white focus:border-[#E04F33] focus:outline-none"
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
                        className={`cursor-pointer rounded-lg border px-2.5 py-1 font-mono text-xs font-semibold ${
                          activeCaseIndex === idx
                            ? "border-[#E04F33] bg-[#E04F33]/15 text-white"
                            : "border-[#272E42] bg-[#141822] text-[#94A3B8]"
                        }`}
                      >
                        Case {idx + 1}
                      </button>
                    ))}
                  </div>
                  {activeSample && (
                    <div className="space-y-2 rounded-xl border border-[#272E42] bg-[#141822] p-3 font-mono text-xs">
                      <div>
                        <div className="text-[10px] uppercase text-[#94A3B8]">Input</div>
                        <div className="mt-0.5 text-white">{activeSample.input}</div>
                      </div>
                      <div>
                        <div className="text-[10px] uppercase text-[#94A3B8]">Expected Output</div>
                        <div className="mt-0.5 text-[#4ADE80]">{activeSample.output}</div>
                      </div>
                    </div>
                  )}
                </div>
              )
            ) : submitResult ? (
              <div className="mt-3 space-y-3">
                <div
                  className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 ${
                    submitResult.passed
                      ? "border-[#15803D]/50 bg-[#15803D]/15 text-[#DCFCE7]"
                      : "border-[#EF4444]/50 bg-[#450A0A]/40 text-[#FECACA]"
                  }`}
                >
                  <div className="flex items-center gap-2">
                    {submitResult.passed ? (
                      <CheckCircle2 className="h-5 w-5 text-[#4ADE80]" />
                    ) : (
                      <XCircle className="h-5 w-5 text-[#F87171]" />
                    )}
                    <div>
                      <div className="text-sm font-extrabold">{submitResult.verdict}</div>
                      <div className="font-mono text-[11px] opacity-85">
                        {submitResult.tests_passed} / {submitResult.tests_total} testcases passed ·{" "}
                        {submitResult.runtime_ms} ms
                      </div>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
                    {submitResult.xp_awarded > 0 && (
                      <span className="rounded-lg border border-[#F59E0B]/40 bg-[#F59E0B]/15 px-2.5 py-1 font-bold text-[#FCD34D]">
                        +{submitResult.xp_awarded} XP
                      </span>
                    )}
                    <span
                      className={`rounded-lg border px-2.5 py-1 font-bold ${
                        submitResult.elo_delta >= 0
                          ? "border-[#4ADE80]/40 bg-[#15803D]/20 text-[#4ADE80]"
                          : "border-[#F87171]/40 bg-[#7F1D1D]/40 text-[#FCA5A5]"
                      }`}
                    >
                      Elo {submitResult.elo_delta >= 0 ? `+${submitResult.elo_delta}` : submitResult.elo_delta}{" "}
                      ({submitResult.new_elo})
                    </span>
                  </div>
                </div>

                {submitResult.failing_detail && (
                  <pre className="max-h-32 overflow-y-auto whitespace-pre-wrap rounded-xl border border-[#272E42] bg-[#141822] p-3 font-mono text-[11px] text-[#FCA5A5]">
                    {submitResult.failing_detail}
                  </pre>
                )}

                {submitResult.stdout && (
                  <div className="rounded-xl border border-[#272E42] bg-[#141822] p-2.5 font-mono text-[11px] text-[#E2E8F0]">
                    <div className="text-[10px] uppercase text-[#94A3B8]">Stdout</div>
                    <pre className="mt-1 whitespace-pre-wrap">{submitResult.stdout}</pre>
                  </div>
                )}

                {submitResult.updated_concept_cards.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#94A3B8]">
                      Concept Card Impact
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {submitResult.updated_concept_cards.map((card) => (
                        <div
                          key={`${card.slug}-${card.role}`}
                          className="rounded-xl border border-[#272E42] bg-[#141822] px-3 py-1.5 text-xs"
                        >
                          <div className="flex items-center gap-1.5 font-semibold text-white">
                            <span>{card.title}</span>
                            <span className="rounded bg-[#272E42] px-1.5 py-0.5 font-mono text-[9px] uppercase text-[#94A3B8]">
                              {card.role === "primary" ? "Primary" : "Code"}
                            </span>
                          </div>
                          <div className="mt-0.5 font-mono text-[11px]">
                            <span className="text-[#94A3B8]">{card.old_score}% → </span>
                            <span className="font-bold text-white">{card.new_score}%</span>{" "}
                            <span
                              className={
                                card.delta >= 0 ? "text-[#4ADE80]" : "text-[#F87171]"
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
                  <pre className="max-h-40 overflow-y-auto whitespace-pre-wrap rounded-xl border border-[#EF4444]/40 bg-[#450A0A]/40 p-3 font-mono text-[11px] text-[#FECACA]">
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
                            className={`inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2.5 py-1 font-mono text-xs font-semibold ${
                              activeCaseIndex === idx
                                ? "border-[#E04F33] bg-[#E04F33]/15 text-white"
                                : "border-[#272E42] bg-[#141822] text-[#94A3B8]"
                            }`}
                          >
                            {c.passed ? (
                              <CheckCircle2 className="h-3 w-3 text-[#4ADE80]" />
                            ) : (
                              <XCircle className="h-3 w-3 text-[#F87171]" />
                            )}
                            Case {idx + 1}
                          </button>
                        ))}
                      </div>
                      {activeRunCase && (
                        <span className="inline-flex items-center gap-1 font-mono text-[11px] text-[#94A3B8]">
                          <Clock className="h-3 w-3" />
                          {activeRunCase.runtime_ms} ms
                        </span>
                      )}
                    </div>

                    {activeRunCase && (
                      <div className="space-y-2 rounded-xl border border-[#272E42] bg-[#141822] p-3 font-mono text-xs">
                        <div>
                          <div className="text-[10px] uppercase text-[#94A3B8]">Input</div>
                          <div className="mt-0.5 text-white">{activeRunCase.input}</div>
                        </div>
                        {activeRunCase.stdout && (
                          <div>
                            <div className="text-[10px] uppercase text-[#94A3B8]">Stdout</div>
                            <pre className="mt-0.5 whitespace-pre-wrap text-[#BAE6FD]">
                              {activeRunCase.stdout}
                            </pre>
                          </div>
                        )}
                        <div>
                          <div className="text-[10px] uppercase text-[#94A3B8]">Output</div>
                          <div
                            className={`mt-0.5 ${
                              activeRunCase.passed ? "text-[#4ADE80]" : "text-[#F87171]"
                            }`}
                          >
                            {activeRunCase.actual_output || activeRunCase.error || "(empty)"}
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] uppercase text-[#94A3B8]">Expected</div>
                          <div className="mt-0.5 text-[#4ADE80]">
                            {activeRunCase.expected_output}
                          </div>
                        </div>
                      </div>
                    )}
                  </>
                )}
              </div>
            ) : (
              <div className="mt-4 text-xs text-[#94A3B8]">
                Click <strong>Run</strong> to test against sample cases or{" "}
                <strong>Submit</strong> for full C++17 / Python grading.
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
