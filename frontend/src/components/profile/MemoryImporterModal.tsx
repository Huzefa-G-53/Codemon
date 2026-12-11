"use client";

import { useEffect, useState } from "react";
import {
  Check,
  Copy,
  ExternalLink,
  Loader2,
  X,
} from "lucide-react";
import {
  commitImportedMemory,
  fetchMemoryExportPrompt,
  previewImportedMemory,
} from "@/lib/api";
import { Button } from "@/components/ui/Button";
import type {
  MemoryExportPromptResponse,
  MemoryImportCommitResponse,
  MemoryImportItemInput,
  MemoryImportPreviewResponse,
  MemoryImportSource,
} from "@/types/workspace";

const SOURCE_OPTIONS: Array<{ id: MemoryImportSource; label: string }> = [
  { id: "chatgpt", label: "ChatGPT" },
  { id: "gemini", label: "Gemini" },
  { id: "claude", label: "Claude" },
  { id: "other", label: "Other" },
];

const CATEGORY_OPTIONS: Array<{ id: MemoryImportItemInput["category"]; label: string }> = [
  { id: "learning_style", label: "Learning Style" },
  { id: "strengths", label: "Strengths" },
  { id: "focus_areas", label: "Focus Areas" },
  { id: "coding_habits", label: "Coding Habits" },
];

interface EditablePreviewRow extends MemoryImportItemInput {
  selected: boolean;
}

interface MemoryImporterModalProps {
  onClose: () => void;
  onCommitted: (result: MemoryImportCommitResponse) => void;
}

export function MemoryImporterModal({
  onClose,
  onCommitted,
}: MemoryImporterModalProps) {
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [sourceAi, setSourceAi] = useState<MemoryImportSource>("chatgpt");
  const [promptData, setPromptData] = useState<MemoryExportPromptResponse | null>(null);
  const [copied, setCopied] = useState(false);

  const [rawText, setRawText] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [previewMeta, setPreviewMeta] = useState<MemoryImportPreviewResponse | null>(null);
  const [rows, setRows] = useState<EditablePreviewRow[]>([]);

  useEffect(() => {
    let active = true;
    fetchMemoryExportPrompt()
      .then((res) => {
        if (active) setPromptData(res);
      })
      .catch((err: unknown) => {
        if (active) {
          setErrorMsg(
            err instanceof Error ? err.message : "Could not load export prompt",
          );
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const loadingPrompt = promptData === null && errorMsg === null;

  const handleCopyPrompt = async () => {
    if (!promptData?.prompt_text) return;
    try {
      await navigator.clipboard.writeText(promptData.prompt_text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setErrorMsg("Clipboard access denied — copy the prompt directly from the box.");
    }
  };

  const handleAnalyze = async () => {
    if (analyzing) return;
    const trimmed = rawText.trim();
    if (trimmed.length < 12) {
      setErrorMsg("Paste the Learner Profile Brief from ChatGPT or Gemini first.");
      return;
    }
    setErrorMsg(null);
    setAnalyzing(true);
    try {
      const res = await previewImportedMemory(sourceAi, trimmed);
      setPreviewMeta(res);
      setRows(
        res.preview_items.map((item) => ({
          category: item.category,
          content: item.content,
          selected: true,
        })),
      );
      setStep(3);
    } catch (err: unknown) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to analyze Learner Profile Brief",
      );
    } finally {
      setAnalyzing(false);
    }
  };

  const selectedItems: MemoryImportItemInput[] = rows
    .filter((r) => r.selected && r.content.trim().length > 0)
    .map((r) => ({ category: r.category, content: r.content.trim() }));

  const handleSave = async () => {
    if (saving) return;
    if (selectedItems.length === 0 && (previewMeta?.duplicate_skipped_count ?? 0) === 0) {
      setErrorMsg("Select at least one memory item to save.");
      return;
    }
    setErrorMsg(null);
    setSaving(true);
    try {
      const res = await commitImportedMemory(sourceAi, rawText.trim(), selectedItems);
      onCommitted(res);
      onClose();
    } catch (err: unknown) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to save imported memories",
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="memory-importer-title"
    >
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden border border-[var(--border-strong)] bg-[var(--bg-canvas)] text-[var(--fg-primary)]">
        {/* Header */}
        <div className="flex items-start justify-between border-b border-[var(--border)] px-6 py-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.14em] text-[var(--fg-muted)]">
              — External Context Import
            </p>
            <h2
              id="memory-importer-title"
              className="mt-1 text-base font-medium tracking-[-0.02em]"
            >
              Import AI Memory
            </h2>
          </div>
          <button
            type="button"
            aria-label="Close memory importer"
            onClick={onClose}
            className="flex h-8 w-8 cursor-pointer items-center justify-center border border-[var(--border)] text-[var(--fg-muted)] transition-colors hover:border-[var(--border-strong)] hover:text-[var(--fg-primary)]"
          >
            <X className="h-4 w-4" strokeWidth={1.5} />
          </button>
        </div>

        {/* Step Indicator */}
        <div className="flex items-center gap-1 border-b border-[var(--border)] bg-[var(--bg-surface)] px-6 py-2.5 font-mono text-[13px] uppercase tracking-[0.08em]">
          {[
            { num: 1 as const, label: "01 Copy Prompt" },
            { num: 2 as const, label: "02 Paste Brief" },
            { num: 3 as const, label: "03 Review" },
          ].map((s) => {
            const active = step === s.num;
            const clickable = s.num < 3 || previewMeta !== null;
            return (
              <button
                key={s.num}
                type="button"
                disabled={!clickable}
                onClick={() => clickable && setStep(s.num)}
                className={`px-3 py-1.5 transition-colors ${
                  active
                    ? "bg-[var(--fg-primary)] text-[var(--bg-canvas)]"
                    : clickable
                      ? "cursor-pointer text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                      : "cursor-not-allowed text-[var(--fg-muted)] opacity-50"
                }`}
              >
                {s.label}
              </button>
            );
          })}
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {errorMsg && (
            <div className="border border-[var(--danger-border)] bg-[var(--danger-soft)] px-4 py-2.5 font-mono text-xs text-[var(--danger)]">
              {errorMsg}
            </div>
          )}

          {/* Source AI selector */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="font-mono text-xs uppercase tracking-[0.12em] text-[var(--fg-muted)]">
                Source:
              </span>
              <div className="flex border border-[var(--border)]">
                {SOURCE_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setSourceAi(opt.id)}
                    className={`cursor-pointer px-2.5 py-1 font-mono text-[13px] uppercase tracking-[0.08em] transition-colors ${
                      sourceAi === opt.id
                        ? "bg-[var(--fg-primary)] text-[var(--bg-canvas)]"
                        : "bg-[var(--bg-surface)] text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex items-center gap-4 font-mono text-[13px] uppercase tracking-[0.08em]">
              <a
                href="https://chatgpt.com"
                target="_blank"
                rel="noopener noreferrer"
                className="editorial-link text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
              >
                ChatGPT
                <ExternalLink className="h-3 w-3" strokeWidth={1.5} />
              </a>
              <a
                href="https://gemini.google.com"
                target="_blank"
                rel="noopener noreferrer"
                className="editorial-link text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
              >
                Gemini
                <ExternalLink className="h-3 w-3" strokeWidth={1.5} />
              </a>
            </div>
          </div>

          {step === 1 && (
            <div className="space-y-4">
              {loadingPrompt ? (
                <div className="flex items-center gap-2 py-8 font-mono text-xs text-[var(--fg-muted)]">
                  <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.5} />
                  Loading canonical export prompt...
                </div>
              ) : (
                <>
                  {promptData?.instructions && (
                    <ol className="list-inside list-decimal space-y-1 border border-[var(--border)] bg-[var(--bg-surface)] px-4 py-3 text-sm text-[var(--fg-secondary)]">
                      {promptData.instructions.map((ins, i) => (
                        <li key={i}>{ins}</li>
                      ))}
                    </ol>
                  )}

                  <div className="border border-[var(--border)] bg-[var(--bg-surface)]">
                    <div className="flex items-center justify-between border-b border-[var(--border)] px-3.5 py-2">
                      <span className="font-mono text-xs uppercase tracking-[0.12em] text-[var(--fg-muted)]">
                        Export Prompt (Read-Only)
                      </span>
                      <button
                        type="button"
                        onClick={() => void handleCopyPrompt()}
                        className="inline-flex cursor-pointer items-center gap-1.5 border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 py-1 font-mono text-[13px] text-[var(--fg-primary)] hover:border-[var(--accent)]"
                      >
                        {copied ? (
                          <>
                            <Check className="h-3 w-3 text-[var(--success)]" strokeWidth={1.5} />
                            Copied
                          </>
                        ) : (
                          <>
                            <Copy className="h-3 w-3" strokeWidth={1.5} />
                            Copy
                          </>
                        )}
                      </button>
                    </div>
                    <pre className="max-h-60 overflow-y-auto whitespace-pre-wrap px-4 py-3 font-mono text-[13.5px] leading-relaxed text-[var(--fg-primary)]">
                      {promptData?.prompt_text ?? ""}
                    </pre>
                  </div>
                </>
              )}
            </div>
          )}

          {step === 2 && (
            <div className="space-y-3">
              <div className="flex items-center justify-between font-mono text-[13px]">
                <label htmlFor="external-brief-input" className="uppercase tracking-[0.08em] text-[var(--fg-secondary)]">
                  Learner Profile Brief
                </label>
                <span
                  className={
                    rawText.length > 20000
                      ? "text-[var(--danger)]"
                      : "text-[var(--fg-muted)]"
                  }
                >
                  {rawText.length.toLocaleString()} / 20,000
                </span>
              </div>
              <textarea
                id="external-brief-input"
                name="external_brief"
                rows={10}
                value={rawText}
                onChange={(e) => setRawText(e.target.value)}
                placeholder="Paste the Learner Profile Brief from ChatGPT or Gemini here..."
                className="w-full border border-[var(--border-strong)] bg-[var(--bg-surface)] p-3.5 text-sm leading-relaxed text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
              />
            </div>
          )}

          {step === 3 && previewMeta && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span
                  className={`inline-flex items-center gap-1.5 border px-2.5 py-1 font-mono text-xs ${
                    previewMeta.distillation_mode === "llm"
                      ? "border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)]"
                      : "border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--fg-secondary)]"
                  }`}
                >
                  {previewMeta.distillation_mode === "llm"
                    ? "Distilled by AI"
                    : "Structured Offline Parser (AI unavailable)"}
                </span>

                {previewMeta.distillation_mode !== "llm" && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    loading={analyzing}
                    disabled={analyzing}
                    onClick={() => void handleAnalyze()}
                  >
                    Retry AI Distillation
                  </Button>
                )}
              </div>

              <div className="border border-[var(--border)] bg-[var(--bg-surface)] px-4 py-3 text-sm leading-relaxed text-[var(--fg-secondary)]">
                <span className="font-mono uppercase tracking-[0.08em] text-[var(--fg-primary)]">
                  Summary:{" "}
                </span>
                {previewMeta.summary_blurb}
              </div>

              {previewMeta.duplicate_skipped_count > 0 && (
                <div className="border border-[var(--accent-border)] bg-[var(--accent-soft)] px-3 py-2 font-mono text-[13px] text-[var(--accent)]">
                  Skipped {previewMeta.duplicate_skipped_count} near-duplicate item(s).
                </div>
              )}

              {rows.length === 0 ? (
                <div className="border border-dashed border-[var(--border)] px-4 py-6 text-center font-mono text-xs text-[var(--fg-muted)]">
                  — All takeaways already covered in your saved memory.
                </div>
              ) : (
                <ul className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
                  {rows.map((row, idx) => (
                    <li
                      key={idx}
                      className="flex items-start gap-3 py-3"
                    >
                      <input
                        type="checkbox"
                        checked={row.selected}
                        aria-label={`Toggle memory item ${idx + 1}`}
                        onChange={(e) =>
                          setRows((prev) =>
                            prev.map((r, i) =>
                              i === idx ? { ...r, selected: e.target.checked } : r,
                            ),
                          )
                        }
                        className="mt-1.5 h-4 w-4 cursor-pointer accent-[var(--accent)]"
                      />
                      <div className="min-w-0 flex-1 space-y-1.5">
                        <select
                          aria-label={`Category for memory item ${idx + 1}`}
                          value={row.category}
                          onChange={(e) => {
                            const nextCat = e.target.value as MemoryImportItemInput["category"];
                            setRows((prev) =>
                              prev.map((r, i) =>
                                i === idx ? { ...r, category: nextCat } : r,
                              ),
                            );
                          }}
                          className="cursor-pointer border border-[var(--border)] bg-[var(--bg-surface)] px-2 py-0.5 font-mono text-xs uppercase tracking-[0.08em] text-[var(--fg-secondary)] focus:border-[var(--accent)] focus:outline-none"
                        >
                          {CATEGORY_OPTIONS.map((opt) => (
                            <option key={opt.id} value={opt.id}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                        <input
                          type="text"
                          maxLength={180}
                          value={row.content}
                          onChange={(e) =>
                            setRows((prev) =>
                              prev.map((r, i) =>
                                i === idx ? { ...r, content: e.target.value } : r,
                              ),
                            )
                          }
                          className="w-full border border-[var(--border)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-sm text-[var(--fg-primary)] focus:border-[var(--accent)] focus:outline-none"
                        />
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between border-t border-[var(--border)] bg-[var(--bg-surface)] px-6 py-3.5">
          <div>
            {step > 1 && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => setStep(step === 3 ? 2 : 1)}
              >
                Back
              </Button>
            )}
          </div>

          <div className="flex items-center gap-2">
            <Button type="button" variant="ghost" size="sm" onClick={onClose}>
              Cancel
            </Button>

            {step === 1 && (
              <Button type="button" variant="primary" size="sm" onClick={() => setStep(2)}>
                Next: Paste Brief
              </Button>
            )}

            {step === 2 && (
              <Button
                type="button"
                variant="primary"
                size="sm"
                loading={analyzing}
                disabled={analyzing || rawText.trim().length < 12 || rawText.length > 20000}
                onClick={() => void handleAnalyze()}
              >
                Analyze Brief
              </Button>
            )}

            {step === 3 && (
              <Button
                type="button"
                variant="primary"
                size="sm"
                loading={saving}
                disabled={saving}
                onClick={() => void handleSave()}
              >
                Save ({selectedItems.length})
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
