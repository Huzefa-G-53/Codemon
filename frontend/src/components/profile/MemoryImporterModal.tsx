"use client";

import { useEffect, useState } from "react";
import {
  Check,
  Copy,
  ExternalLink,
  Loader2,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import {
  commitImportedMemory,
  fetchMemoryExportPrompt,
  previewImportedMemory,
} from "@/lib/api";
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

const CATEGORY_BADGES: Record<string, { label: string; badgeClass: string }> = {
  learning_style: {
    label: "Learning Style",
    badgeClass: "bg-[#EEF3FE] text-[#1D4ED8] border-[#C7D7FE]",
  },
  strengths: {
    label: "Strengths",
    badgeClass: "bg-[#ECFDF5] text-[#047857] border-[#A7F3D0]",
  },
  focus_areas: {
    label: "Focus Areas",
    badgeClass: "bg-[#FFFBEB] text-[#B45309] border-[#FDE68A]",
  },
  coding_habits: {
    label: "Coding Habits",
    badgeClass: "bg-[#FDF1EE] text-[#C2410C] border-[#FED7AA]",
  },
};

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
        if (active) {
          setPromptData(res);
        }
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
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="memory-importer-title"
    >
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-[#E2DFD7] bg-white shadow-xl">
        {/* Header */}
        <div className="flex items-start justify-between border-b border-[#ECE9E1] px-6 py-4">
          <div>
            <h2
              id="memory-importer-title"
              className="flex items-center gap-2 text-base font-extrabold text-[#141518]"
            >
              <Upload className="h-4 w-4 text-[#E04F33]" />
              Import AI Memory from ChatGPT / Gemini
            </h2>
            <p className="mt-0.5 text-xs text-[#52555E]">
              Bring your coding strengths, recurring blind spots, and preferred explanations into CodeMon.
            </p>
          </div>
          <button
            type="button"
            aria-label="Close memory importer"
            onClick={onClose}
            className="cursor-pointer rounded-lg p-1.5 text-[#7A7E87] transition-colors hover:bg-[#F7F6F2] hover:text-[#141518]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Step Indicator */}
        <div className="flex items-center gap-2 border-b border-[#ECE9E1] bg-[#FAF9F6] px-6 py-2.5 text-xs font-bold">
          {[
            { num: 1 as const, label: "1. Copy This Prompt" },
            { num: 2 as const, label: "2. Paste Their Response" },
            { num: 3 as const, label: "3. Review & Save" },
          ].map((s) => {
            const active = step === s.num;
            const clickable = s.num < 3 || previewMeta !== null;
            return (
              <button
                key={s.num}
                type="button"
                disabled={!clickable}
                onClick={() => clickable && setStep(s.num)}
                className={`rounded-lg px-2.5 py-1 transition-colors ${
                  active
                    ? "bg-[#141518] text-white"
                    : clickable
                      ? "cursor-pointer text-[#52555E] hover:bg-[#ECE9E1]"
                      : "cursor-not-allowed text-[#9CA3AF]"
                }`}
              >
                {s.label}
              </button>
            );
          })}
        </div>

        {/* Body */}
        <div className="flex-1 space-y-4 overflow-y-auto px-6 py-5">
          {errorMsg && (
            <div className="rounded-xl border border-[#FECDD3] bg-[#FFF1F2] px-4 py-2.5 text-xs font-semibold text-[#BE123C]">
              {errorMsg}
            </div>
          )}

          {/* Source AI selector */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="text-xs font-bold text-[#52555E]">Source AI:</span>
              <div className="flex flex-wrap gap-1.5">
                {SOURCE_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setSourceAi(opt.id)}
                    className={`cursor-pointer rounded-lg border px-2.5 py-1 font-mono text-[11px] font-bold transition-colors ${
                      sourceAi === opt.id
                        ? "border-[#141518] bg-[#141518] text-white"
                        : "border-[#E2DFD7] bg-[#F7F6F2] text-[#374151] hover:bg-[#ECE9E1]"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex items-center gap-2">
              <a
                href="https://chatgpt.com"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] px-2.5 py-1 text-[11px] font-bold text-[#141518] hover:bg-[#ECE9E1]"
              >
                Open ChatGPT
                <ExternalLink className="h-3 w-3" />
              </a>
              <a
                href="https://gemini.google.com"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] px-2.5 py-1 text-[11px] font-bold text-[#141518] hover:bg-[#ECE9E1]"
              >
                Open Gemini
                <ExternalLink className="h-3 w-3" />
              </a>
            </div>
          </div>

          {step === 1 && (
            <div className="space-y-4">
              {loadingPrompt ? (
                <div className="flex items-center gap-2 py-8 text-xs text-[#5F626B]">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Loading canonical export prompt...
                </div>
              ) : (
                <>
                  {promptData?.instructions && (
                    <ol className="list-inside list-decimal space-y-1 rounded-xl border border-[#ECE9E1] bg-[#FAF9F6] px-4 py-3 text-xs text-[#374151]">
                      {promptData.instructions.map((ins, i) => (
                        <li key={i}>{ins}</li>
                      ))}
                    </ol>
                  )}

                  <div className="rounded-xl border border-[#E2DFD7] bg-[#F7F6F2]">
                    <div className="flex items-center justify-between border-b border-[#E2DFD7] px-3.5 py-2">
                      <span className="font-mono text-[11px] font-bold text-[#52555E]">
                        EXPORT PROMPT (READ-ONLY)
                      </span>
                      <button
                        type="button"
                        onClick={() => void handleCopyPrompt()}
                        className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#141518] px-3 py-1 text-xs font-bold text-white transition-colors hover:bg-[#272A34]"
                      >
                        {copied ? (
                          <>
                            <Check className="h-3.5 w-3.5 text-[#34D399]" />
                            Copied!
                          </>
                        ) : (
                          <>
                            <Copy className="h-3.5 w-3.5" />
                            Copy Prompt
                          </>
                        )}
                      </button>
                    </div>
                    <pre className="max-h-60 overflow-y-auto whitespace-pre-wrap px-4 py-3 font-mono text-[11px] leading-relaxed text-[#141518]">
                      {promptData?.prompt_text ?? ""}
                    </pre>
                  </div>
                </>
              )}
            </div>
          )}

          {step === 2 && (
            <div className="space-y-3">
              <div className="flex items-center justify-between text-xs">
                <label htmlFor="external-brief-input" className="font-bold text-[#141518]">
                  Paste the Learner Profile Brief
                </label>
                <span
                  className={`font-mono text-[11px] ${
                    rawText.length > 20000 ? "font-bold text-[#BE123C]" : "text-[#5F626B]"
                  }`}
                >
                  {rawText.length.toLocaleString()} / 20,000
                </span>
              </div>
              <textarea
                id="external-brief-input"
                rows={10}
                value={rawText}
                onChange={(e) => setRawText(e.target.value)}
                placeholder="Paste the Learner Profile Brief from ChatGPT or Gemini here..."
                className="w-full rounded-xl border border-[#E2DFD7] bg-[#FAF9F6] p-3.5 text-xs leading-relaxed text-[#141518] placeholder:text-[#7A7E87] focus:border-[#1D4ED8] focus:bg-white focus:outline-none"
              />
              <p className="text-[11px] text-[#5F626B]">
                CodeMon distills long paragraphs into crisp memory takeaways and filters near-duplicates automatically.
              </p>
            </div>
          )}

          {step === 3 && previewMeta && (
            <div className="space-y-4">
              <div className="rounded-xl border border-[#E2DFD7] bg-[#F7F6F2] px-4 py-3 text-xs leading-relaxed text-[#374151]">
                <span className="font-bold text-[#141518]">Distilled Summary: </span>
                {previewMeta.summary_blurb}
              </div>

              {previewMeta.duplicate_skipped_count > 0 && (
                <div className="rounded-lg border border-[#C7D7FE] bg-[#EEF3FE] px-3 py-2 text-[11px] font-semibold text-[#1D4ED8]">
                  Skipped {previewMeta.duplicate_skipped_count} near-duplicate item(s) already covered in your CodeMon memory.
                </div>
              )}

              {rows.length === 0 ? (
                <div className="rounded-xl border border-dashed border-[#E2DFD7] px-4 py-6 text-center text-xs text-[#5F626B]">
                  All distilled takeaways from this brief already match your saved CodeMon memories.
                </div>
              ) : (
                <ul className="space-y-2.5">
                  {rows.map((row, idx) => {
                    const meta = CATEGORY_BADGES[row.category] ?? {
                      label: row.category,
                      badgeClass: "bg-[#F7F6F2] text-[#52555E] border-[#E2DFD7]",
                    };
                    return (
                      <li
                        key={idx}
                        className="flex items-start gap-3 rounded-xl border border-[#ECE9E1] bg-[#FAF9F6] px-3.5 py-2.5"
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
                          className="mt-1.5 h-4 w-4 cursor-pointer accent-[#141518]"
                        />
                        <div className="min-w-0 flex-1 space-y-1.5">
                          <span
                            className={`inline-block rounded-md border px-2 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wider ${meta.badgeClass}`}
                          >
                            {meta.label}
                          </span>
                          <input
                            type="text"
                            maxLength={160}
                            value={row.content}
                            onChange={(e) =>
                              setRows((prev) =>
                                prev.map((r, i) =>
                                  i === idx ? { ...r, content: e.target.value } : r,
                                ),
                              )
                            }
                            className="w-full rounded-lg border border-[#E2DFD7] bg-white px-2.5 py-1.5 text-xs text-[#141518] focus:border-[#1D4ED8] focus:outline-none"
                          />
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}

              <p className="rounded-xl border border-[#ECE9E1] bg-[#FAF9F6] px-3.5 py-2 text-[11px] font-medium text-[#52555E]">
                Personalizes your AI Mentor immediately — verified Mastery, XP, and Elo remain earned through code.
              </p>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between border-t border-[#ECE9E1] bg-[#FAF9F6] px-6 py-3.5">
          <div>
            {step > 1 && (
              <button
                type="button"
                onClick={() => setStep(step === 3 ? 2 : 1)}
                className="cursor-pointer rounded-xl border border-[#E2DFD7] bg-white px-3.5 py-2 text-xs font-bold text-[#141518] hover:bg-[#F7F6F2]"
              >
                Back
              </button>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="cursor-pointer rounded-xl border border-[#E2DFD7] bg-white px-3.5 py-2 text-xs font-bold text-[#52555E] hover:bg-[#F7F6F2]"
            >
              Cancel
            </button>

            {step === 1 && (
              <button
                type="button"
                onClick={() => setStep(2)}
                className="cursor-pointer rounded-xl bg-[#141518] px-4 py-2 text-xs font-bold text-white transition-colors hover:bg-[#272A34]"
              >
                Next: Paste Response
              </button>
            )}

            {step === 2 && (
              <button
                type="button"
                disabled={analyzing || rawText.trim().length < 12 || rawText.length > 20000}
                onClick={() => void handleAnalyze()}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-[#E04F33] px-4 py-2 text-xs font-bold text-white transition-colors hover:bg-[#C94328] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {analyzing ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Analyzing...
                  </>
                ) : (
                  <>
                    <Sparkles className="h-3.5 w-3.5" />
                    Analyze &amp; Preview
                  </>
                )}
              </button>
            )}

            {step === 3 && (
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleSave()}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-[#047857] px-4 py-2 text-xs font-bold text-white transition-colors hover:bg-[#065F46] disabled:opacity-50"
              >
                {saving ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Saving...
                  </>
                ) : (
                  <>
                    <Check className="h-3.5 w-3.5" />
                    Save Selected to Memory ({selectedItems.length})
                  </>
                )}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
