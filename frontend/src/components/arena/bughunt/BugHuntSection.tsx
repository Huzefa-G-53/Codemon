"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  CheckCircle2,
  Loader2,
  RefreshCw,
  Search,
} from "lucide-react";
import {
  fetchBugHuntBootstrap,
  regenerateBugHuntAttempt,
  saveBugHuntSourcePreference,
  startBugHuntAttempt,
} from "@/lib/api";
import type {
  BugHuntAttempt,
  BugHuntChallengeSummary,
  BugHuntLiveStage,
  BugHuntLiveStageEntry,
  BugHuntSourcePref,
} from "@/types/bugHunt";
import { BugHuntBoard } from "@/components/arena/bughunt/BugHuntBoard";
import { BugHuntSourceControl } from "@/components/arena/bughunt/BugHuntSourceControl";
import { LiveGenerationCard } from "@/components/arena/bughunt/LiveGenerationCard";

interface BugHuntSectionProps {
  onTelemetryRefresh?: () => void | Promise<void>;
}

const LANG_LABEL: Record<string, string> = {
  c: "C17 (ASan/UBSan)",
  cpp: "C++20",
  python: "Python 3",
  java: "Java 17",
};

export function BugHuntSection({ onTelemetryRefresh }: BugHuntSectionProps) {
  const [challenges, setChallenges] = useState<BugHuntChallengeSummary[]>([]);
  const [conceptFilter, setConceptFilter] = useState<string>("all");
  const [langFilter, setLangFilter] = useState<string>("all");
  const [activeAttempt, setActiveAttempt] = useState<BugHuntAttempt | null>(
    null,
  );
  const [loading, setLoading] = useState(true);
  const [startingId, setStartingId] = useState<string | null>(null);
  const [regenerating, setRegenerating] = useState(false);
  const [liveStage, setLiveStage] = useState<BugHuntLiveStage | null>(null);
  const [liveStages, setLiveStages] = useState<BugHuntLiveStageEntry[]>([]);
  const [sourcePref, setSourcePref] = useState<BugHuntSourcePref>("auto");
  const [liveEnabled, setLiveEnabled] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadCatalog = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const boot = await fetchBugHuntBootstrap();
      setChallenges(boot.challenges);
      setSourcePref(boot.bug_hunt_source_pref);
      setLiveEnabled(boot.live_enabled);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to load Bug Hunt catalog",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    void fetchBugHuntBootstrap()
      .then((boot) => {
        if (!active) return;
        setChallenges(boot.challenges);
        setSourcePref(boot.bug_hunt_source_pref);
        setLiveEnabled(boot.live_enabled);
        setErrorMsg(null);
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(
          err instanceof Error ? err.message : "Failed to load Bug Hunt catalog",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const conceptOptions = useMemo(() => {
    const map = new Map<string, string>();
    for (const ch of challenges) {
      if (!map.has(ch.concept_slug)) {
        map.set(ch.concept_slug, ch.concept_title);
      }
    }
    return [...map.entries()];
  }, [challenges]);

  const filtered = useMemo(() => {
    return challenges.filter((ch) => {
      if (conceptFilter !== "all" && ch.concept_slug !== conceptFilter) {
        return false;
      }
      if (langFilter !== "all" && ch.language !== langFilter) {
        return false;
      }
      return true;
    });
  }, [challenges, conceptFilter, langFilter]);

  const solvedCount = useMemo(
    () => challenges.filter((c) => c.user_solved).length,
    [challenges],
  );

  const handleStart = async (challengeId: string) => {
    setStartingId(challengeId);
    setErrorMsg(null);
    try {
      const attempt = await startBugHuntAttempt(challengeId);
      setActiveAttempt(attempt);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to start Bug Hunt attempt",
      );
    } finally {
      setStartingId(null);
    }
  };

  const handleChangeSourcePref = (next: BugHuntSourcePref) => {
    setSourcePref(next);
    void saveBugHuntSourcePreference(next).catch(() => {
      // Keep UI responsive; next regenerate still sends explicit source
    });
  };

  const handleRegenerate = async (conceptSlug: string) => {
    setRegenerating(true);
    const effectiveMode: BugHuntSourcePref = liveEnabled ? sourcePref : "pool";
    if (effectiveMode !== "pool") {
      setLiveStage("queued");
    }
    setLiveStages([]);
    setErrorMsg(null);
    try {
      const nextAttempt = await regenerateBugHuntAttempt(conceptSlug, {
        source: effectiveMode,
        onStage: (stage, stages) => {
          setLiveStage(stage);
          setLiveStages(stages);
        },
      });
      setActiveAttempt(nextAttempt);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Failed to regenerate Bug Hunt challenge",
      );
    } finally {
      setRegenerating(false);
      setLiveStage(null);
      setLiveStages([]);
    }
  };

  const filteredPoolConcept = useMemo(() => {
    if (conceptFilter !== "all") {
      const match = challenges.find(
        (c) => c.concept_slug === conceptFilter && c.has_pool,
      );
      return match ? match.concept_slug : null;
    }
    const firstPool = challenges.find((c) => c.has_pool);
    return firstPool ? firstPool.concept_slug : null;
  }, [challenges, conceptFilter]);

  if (activeAttempt) {
    return (
      <BugHuntBoard
        key={activeAttempt.attempt_id}
        attempt={activeAttempt}
        onBackToCatalog={() => {
          setActiveAttempt(null);
          void loadCatalog();
        }}
        onRegenerate={() => void handleRegenerate(activeAttempt.concept_slug)}
        busyRegenerate={regenerating}
        regenerateError={errorMsg}
        liveStage={liveStage}
        liveStages={liveStages}
        sourcePref={sourcePref}
        liveEnabled={liveEnabled}
        onChangeSourcePref={handleChangeSourcePref}
        onCompleted={async () => {
          if (onTelemetryRefresh) {
            await onTelemetryRefresh();
          }
        }}
      />
    );
  }

  return (
    <div className="space-y-6 text-[var(--fg-primary)]">
      {/* Header & Filter Bar */}
      <section className="rounded-lg border border-[var(--border)] bg-[var(--bg-surface)] p-6">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
          <div>
            <div className="text-xs font-medium uppercase tracking-wider text-[var(--accent)]">
              Bug Hunt
            </div>
            <h1 className="mt-1.5 text-2xl font-medium tracking-[-0.03em] text-[var(--fg-primary)] sm:text-3xl">
              Find the flaw in the code.
            </h1>
            <p className="mt-1.5 max-w-2xl text-sm text-[var(--fg-secondary)]">
              Craft an adversarial stdin within 6 probes, mark the faulty line, and classify the defect.
            </p>
          </div>

          <div className="shrink-0 border-t border-[var(--border)] pt-3 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-6 lg:text-right">
            <div className="text-xs font-medium text-[var(--fg-secondary)]">
              Bugs Exposed
            </div>
            <div className="mt-1 text-2xl font-medium tabular-nums text-[var(--fg-primary)]">
              {solvedCount}{" "}
              <span className="text-sm font-normal text-[var(--fg-secondary)]">
                / {challenges.length}
              </span>
            </div>
          </div>
        </div>

        {/* Aligned Filters */}
        <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-[var(--border)] pt-4">
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-[var(--fg-secondary)]" />
            <select
              aria-label="Filter by concept"
              value={conceptFilter}
              onChange={(e) => setConceptFilter(e.target.value)}
              className="h-9 rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] pr-3 pl-8 text-xs font-medium text-[var(--fg-primary)] focus:border-[var(--accent)] focus:outline-none"
            >
              <option value="all">All Concepts ({challenges.length})</option>
              {conceptOptions.map(([slug, title]) => (
                <option key={slug} value={slug}>
                  {title}
                </option>
              ))}
            </select>
          </div>

          <div className="inline-flex h-9 items-center rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] p-0.5">
            {["all", "c", "cpp", "python"].map((lang) => {
              const active = langFilter === lang;
              return (
                <button
                  key={lang}
                  type="button"
                  onClick={() => setLangFilter(lang)}
                  className={`h-full cursor-pointer rounded-[5px] px-3 text-xs font-medium uppercase transition-colors ${
                    active
                      ? "bg-[var(--fg-primary)] text-[var(--bg-canvas)]"
                      : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                  }`}
                >
                  {lang === "all" ? "All" : lang}
                </button>
              );
            })}
          </div>

          <div className="ml-auto flex flex-wrap items-center gap-3">
            <BugHuntSourceControl
              value={sourcePref}
              liveEnabled={liveEnabled}
              onChange={handleChangeSourcePref}
              layoutId="bughunt-catalog-source-tabs"
            />
            {filteredPoolConcept && (
              <button
                type="button"
                disabled={regenerating}
                onClick={() => void handleRegenerate(filteredPoolConcept)}
                className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 text-xs font-medium text-[var(--fg-primary)] transition-colors hover:border-[var(--fg-primary)] disabled:opacity-50"
              >
                {regenerating ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <RefreshCw className="h-3.5 w-3.5" />
                )}
                New
              </button>
            )}
          </div>
        </div>
      </section>

      {regenerating && liveStage && (
        <LiveGenerationCard currentStage={liveStage} stages={liveStages} />
      )}

      {errorMsg && (
        <div
          role="alert"
          className="rounded-lg border border-[var(--danger-border)] bg-[var(--bg-surface)] px-4 py-3 text-xs font-medium text-[var(--danger)]"
        >
          {errorMsg}
        </div>
      )}

      {/* Challenge Grid */}
      {loading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <div
              key={i}
              className="h-44 animate-pulse rounded-lg border border-[var(--border)] bg-[var(--bg-surface)]"
            />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-lg border border-[var(--border)] bg-[var(--bg-surface)] p-8 text-center text-sm text-[var(--fg-secondary)]">
          No Bug Hunt challenges match the selected filters.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {filtered.map((ch) => {
            const isStarting = startingId === ch.challenge_id;
            return (
              <div
                key={ch.challenge_id}
                className="flex flex-col justify-between rounded-lg border border-[var(--border)] bg-[var(--bg-surface)] p-5 transition-colors hover:border-[var(--border-strong)]"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-[var(--fg-secondary)]">
                      {ch.concept_title}
                    </span>
                    {ch.user_solved ? (
                      <span className="inline-flex items-center gap-1 text-xs font-medium tabular-nums text-[var(--accent)]">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        {ch.user_best_score ?? 0} pts
                      </span>
                    ) : (
                      <span className="text-xs text-[var(--fg-muted)]">
                        Unsolved
                      </span>
                    )}
                  </div>

                  <h3 className="mt-2 text-base font-medium tracking-[-0.015em] text-[var(--fg-primary)]">
                    {ch.title}
                  </h3>

                  <div className="mt-3 flex flex-wrap items-center gap-1.5 font-mono text-[11px] text-[var(--fg-secondary)]">
                    <span className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] px-2 py-0.5">
                      {LANG_LABEL[ch.language] ?? ch.language}
                    </span>
                    <span className="rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] px-2 py-0.5">
                      {ch.input_kind}
                    </span>
                  </div>
                </div>

                <div className="mt-5 border-t border-[var(--border)] pt-3.5">
                  <button
                    type="button"
                    disabled={isStarting}
                    onClick={() => void handleStart(ch.challenge_id)}
                    className="inline-flex h-9 w-full cursor-pointer items-center justify-center gap-2 rounded-md bg-[var(--fg-primary)] px-4 text-xs font-medium text-[var(--bg-canvas)] transition-colors hover:bg-[var(--accent)] hover:text-[var(--accent-fg)] disabled:opacity-60"
                  >
                    {isStarting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                    {ch.user_solved ? "Retry" : "Inspect"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
