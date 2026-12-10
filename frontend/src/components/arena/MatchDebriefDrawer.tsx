"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Lightbulb,
  Loader2,
  Pause,
  Play,
  RotateCcw,
  Sparkles,
  Volume2,
  XCircle,
} from "lucide-react";
import {
  fetchMatchDebrief,
  fetchMentorTtsAudio,
  type DiagnosisType,
  type MatchDebriefResponse,
} from "@/lib/api";
import { PERSONA_META, type MentorPersonaId } from "@/types/workspace";

const PERSONA_OPTIONS = Object.values(PERSONA_META);

const DIAGNOSIS_BADGE: Record<
  DiagnosisType,
  { label: string; className: string }
> = {
  pressure_fragile: {
    label: "Pressure Fragile",
    className: "border-[var(--border-strong)] bg-[var(--bg-surface-2)] text-[var(--fg-primary)]",
  },
  conceptual_gap: {
    label: "Conceptual Gap",
    className: "border-[var(--danger-border)] bg-[var(--danger-soft)] text-[var(--danger)]",
  },
  edge_case_trap: {
    label: "Edge-Case Trap",
    className: "border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)]",
  },
  clean_mastery: {
    label: "Clean Mastery",
    className: "border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--fg-primary)]",
  },
};

interface MatchDebriefDrawerProps {
  matchId: string;
  initialPersona?: MentorPersonaId;
}

export function MatchDebriefDrawer({
  matchId,
  initialPersona = "study_buddy",
}: MatchDebriefDrawerProps) {
  const router = useRouter();
  const [expanded, setExpanded] = useState(true);
  const [persona, setPersona] = useState<MentorPersonaId>(initialPersona);
  const [debrief, setDebrief] = useState<MatchDebriefResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Pocket TTS audio state (strictly local; never window.speechSynthesis)
  const [audioLoading, setAudioLoading] = useState(false);
  const [isPlaying, setIsPlaying] = useState(false);
  const [hasAudio, setHasAudio] = useState(false);
  const [audioError, setAudioError] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const blobUrlRef = useRef<string | null>(null);
  const ttsAbortRef = useRef<AbortController | null>(null);

  const stopExternalAudio = useCallback(() => {
    if (ttsAbortRef.current) {
      ttsAbortRef.current.abort();
      ttsAbortRef.current = null;
    }
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.onended = null;
      audioRef.current.onerror = null;
      audioRef.current = null;
    }
    if (blobUrlRef.current) {
      URL.revokeObjectURL(blobUrlRef.current);
      blobUrlRef.current = null;
    }
  }, []);

  const cleanupAudio = useCallback(() => {
    stopExternalAudio();
    setIsPlaying(false);
    setHasAudio(false);
    setAudioLoading(false);
  }, [stopExternalAudio]);

  // Stop & revoke audio on unmount
  useEffect(() => {
    return () => {
      stopExternalAudio();
    };
  }, [stopExternalAudio]);

  // Fetch debrief on matchId or persona change
  useEffect(() => {
    let active = true;
    fetchMatchDebrief(matchId, persona)
      .then((res) => {
        if (active) {
          setDebrief(res);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setError(
            err instanceof Error ? err.message : "Failed to load post-exam debrief",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      stopExternalAudio();
    };
  }, [matchId, persona, stopExternalAudio]);

  const handleToggleExpanded = useCallback(() => {
    setExpanded((prev) => {
      if (prev) {
        cleanupAudio();
      }
      return !prev;
    });
  }, [cleanupAudio]);

  const handlePersonaChange = useCallback(
    (nextPersona: MentorPersonaId) => {
      cleanupAudio();
      setAudioError(null);
      setLoading(true);
      setError(null);
      setPersona(nextPersona);
    },
    [cleanupAudio],
  );

  const startVoicePlayback = useCallback(
    async (forceRestart = false) => {
      if (!debrief?.spoken_debrief_script) return;
      setAudioError(null);

      // Resume/pause existing Audio instance if already synthesized
      if (audioRef.current && !forceRestart) {
        if (isPlaying) {
          audioRef.current.pause();
          setIsPlaying(false);
        } else {
          try {
            await audioRef.current.play();
            setIsPlaying(true);
          } catch {
            setAudioError("Audio playback blocked by browser.");
          }
        }
        return;
      }

      if (audioRef.current && forceRestart) {
        audioRef.current.currentTime = 0;
        try {
          await audioRef.current.play();
          setIsPlaying(true);
        } catch {
          setAudioError("Audio playback blocked by browser.");
        }
        return;
      }

      // Synthesize via local Pocket TTS endpoint
      cleanupAudio();
      setAudioLoading(true);
      const controller = new AbortController();
      ttsAbortRef.current = controller;
      try {
        const res = await fetchMentorTtsAudio(
          debrief.spoken_debrief_script,
          persona,
          controller.signal,
        );
        if (controller.signal.aborted) return;
        if (!res.ok) {
          setAudioError(res.error.message || "Local Pocket TTS is currently unavailable.");
          return;
        }
        const url = URL.createObjectURL(res.blob);
        blobUrlRef.current = url;
        const audio = new Audio(url);
        audioRef.current = audio;
        setHasAudio(true);
        audio.onended = () => setIsPlaying(false);
        audio.onerror = () => {
          setIsPlaying(false);
          setAudioError("Failed to play synthesized Pocket TTS audio.");
        };
        await audio.play();
        setIsPlaying(true);
      } catch {
        if (!controller.signal.aborted) {
          setAudioError("Local Pocket TTS could not be played.");
        }
      } finally {
        setAudioLoading(false);
      }
    },
    [debrief, persona, isPlaying, cleanupAudio],
  );

  const handleNextAction = useCallback(() => {
    const next = debrief?.whiteboard_debrief.prescribed_next_action;
    if (!next) return;
    cleanupAudio();
    if (next.action_type === "timed_bot_drill") {
      router.push(
        `/arena?mode=bot&focus_concept=${encodeURIComponent(next.concept_slug)}&focus_skill=${encodeURIComponent(next.target_skill_tag)}`,
      );
      return;
    }
    router.push(next.target_route);
  }, [debrief, router, cleanupAudio]);

  const badge = debrief
    ? DIAGNOSIS_BADGE[debrief.diagnosis_type] ?? DIAGNOSIS_BADGE.conceptual_gap
    : null;

  return (
    <div className="mt-6 overflow-hidden rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)]">
      {/* Drawer Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--bg-surface)] px-4 py-3">
        <button
          type="button"
          onClick={handleToggleExpanded}
          className="inline-flex cursor-pointer items-center gap-2 text-left"
        >
          <Sparkles className="h-4 w-4 text-[var(--accent)]" />
          <span className="font-mono text-xs uppercase tracking-[0.08em] text-[var(--text-primary)]">
            — Post-Exam Debrief
          </span>
          {badge && (
            <span
              className={`inline-flex items-center rounded-[2px] border px-2 py-0.5 font-mono text-xs uppercase tracking-[0.08em] ${badge.className}`}
            >
              {badge.label}
            </span>
          )}
          {expanded ? (
            <ChevronUp className="h-4 w-4 text-[var(--text-muted)]" />
          ) : (
            <ChevronDown className="h-4 w-4 text-[var(--text-muted)]" />
          )}
        </button>

        {/* Kokoro Voice Controls + Persona Selector */}
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Debrief Mentor Voice"
            value={persona}
            onChange={(e) =>
              handlePersonaChange(e.target.value as MentorPersonaId)
            }
            className="cursor-pointer rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono text-xs text-[var(--text-primary)] focus:border-[var(--accent)] focus:outline-none"
          >
            {PERSONA_OPTIONS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>

          <button
            type="button"
            disabled={loading || !debrief || audioLoading}
            onClick={() => void startVoicePlayback(false)}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] bg-[var(--accent)] px-3 py-1.5 font-mono text-[13px] uppercase tracking-[0.08em] text-[var(--bg-canvas)] hover:opacity-90 disabled:opacity-50"
          >
            {audioLoading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : isPlaying ? (
              <Pause className="h-3.5 w-3.5" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            {audioLoading
              ? "Synthesizing..."
              : isPlaying
                ? "Pause Debrief"
                : "Play Debrief"}
          </button>

          {hasAudio && (
            <button
              type="button"
              onClick={() => void startVoicePlayback(true)}
              aria-label="Replay voice debrief"
              className="inline-flex cursor-pointer items-center gap-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-2.5 py-1.5 font-mono text-[13px] uppercase tracking-[0.06em] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Replay
            </button>
          )}
        </div>
      </div>

      {expanded && (
        <div className="p-4 sm:p-5">
          {loading ? (
            <div className="space-y-3">
              <div className="codemon-skeleton h-5 w-2/3" />
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                <div className="codemon-skeleton h-24" />
                <div className="codemon-skeleton h-24" />
                <div className="codemon-skeleton h-24" />
              </div>
            </div>
          ) : error ? (
            <p className="font-mono text-xs text-[var(--status-err)]">{error}</p>
          ) : debrief ? (
            <div className="space-y-4">
              {/* Headline & Spoken Indicator */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-display text-lg font-medium tracking-[-0.02em] text-[var(--text-primary)]">
                  {debrief.whiteboard_debrief.headline}
                </h3>
                {isPlaying && (
                  <span className="inline-flex items-center gap-1.5 rounded-[2px] border border-[var(--accent)]/40 bg-[var(--accent-soft)] px-2.5 py-0.5 font-mono text-xs uppercase tracking-[0.08em] text-[var(--accent)]">
                    <Volume2 className="h-3 w-3" />
                    Speaking ({PERSONA_META[persona].label})
                  </span>
                )}
              </div>

              {audioError && (
                <p className="font-mono text-xs text-[var(--status-warn)]">{audioError}</p>
              )}

              {/* 3-Round Diagnostic List */}
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                {debrief.whiteboard_debrief.round_breakdowns.map((rnd) => (
                  <div
                    key={rnd.round_number}
                    className="flex flex-col justify-between rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-3.5"
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-medium text-[var(--fg-secondary)]">
                          R{rnd.round_number} · {rnd.concept_slug}
                        </span>
                        {rnd.passed ? (
                          <span className="inline-flex items-center gap-1 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2 py-0.5 text-xs font-medium text-[var(--fg-primary)]">
                            <CheckCircle2 className="h-3 w-3 text-[var(--accent)]" />
                            Pass
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 rounded-[2px] border border-[var(--danger-border)] bg-[var(--danger-soft)] px-2 py-0.5 text-xs font-medium text-[var(--danger)]">
                            <XCircle className="h-3 w-3" />
                            Miss
                          </span>
                        )}
                      </div>

                      <div className="mt-2 flex flex-wrap items-center gap-1.5">
                        {rnd.skill_tags.map((tag) => (
                          <span
                            key={tag}
                            className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-2 py-0.5 text-xs text-[var(--fg-secondary)]"
                          >
                            {tag}
                          </span>
                        ))}
                        {rnd.time_ms !== null && (
                          <span className="inline-flex items-center gap-1 text-xs tabular-nums text-[var(--fg-secondary)]">
                            <Clock className="h-3 w-3" />
                            {(rnd.time_ms / 1000).toFixed(1)}s
                          </span>
                        )}
                      </div>

                      {rnd.error_category && (
                        <div className="mt-2 text-xs font-medium text-[var(--accent)]">
                          {rnd.error_category.replace(/_/g, " ")}
                        </div>
                      )}
                      <p className="mt-1 text-sm leading-relaxed text-[var(--fg-secondary)]">
                        {rnd.misconception_summary}
                      </p>
                    </div>

                    <div className="mt-3 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-2.5 py-2 text-[13.5px] text-[var(--fg-primary)]">
                      <span className="inline-flex items-center gap-1 font-medium text-[var(--accent)]">
                        <Lightbulb className="h-3 w-3" />
                        Fix Tip:
                      </span>{" "}
                      {rnd.fix_tip}
                    </div>
                  </div>
                ))}
              </div>

              {/* Key Takeaway & Prescribed Next Action Footer */}
              <div className="flex flex-col gap-3 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-3.5 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <div className="text-xs font-medium text-[var(--fg-secondary)]">
                    Key Takeaway
                  </div>
                  <p className="mt-0.5 text-sm font-medium text-[var(--fg-primary)]">
                    {debrief.whiteboard_debrief.key_takeaway}
                  </p>
                </div>
                {debrief.whiteboard_debrief.prescribed_next_action && (
                  <button
                    type="button"
                    onClick={handleNextAction}
                    className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-[2px] border border-[var(--border-strong)] bg-[var(--fg-primary)] px-4 py-2 text-xs font-medium text-[var(--bg-canvas)] hover:opacity-90"
                  >
                    {debrief.whiteboard_debrief.prescribed_next_action.cta_label}
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
