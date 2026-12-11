"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bug,
  CheckCircle2,
  Loader2,
  Search,
  ShieldAlert,
  Sparkles,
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
    <div className="space-y-6 text-[#F8FAFC]">
      {/* Hero Banner */}
      <section className="rounded-[4px] border border-[#272E42] bg-[#141822] p-6 sm:p-7">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
          <div>
            <div className="inline-flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-[#E04F33]">
              <Bug className="h-4 w-4" />
              Bug Hunt · Break the AI&apos;s Code
            </div>
            <h1 className="mt-2 text-2xl font-extrabold tracking-tight text-[#F8FAFC] sm:text-3xl">
              Read AI output skeptically. Prove it wrong.
            </h1>
            <p className="mt-2 max-w-2xl text-sm leading-relaxed text-[#94A3B8]">
              Every solution below passes its visible sample tests—but hides one
              subtle planted bug. Craft an adversarial stdin input within 6
              probes, mark the faulty line in the editor, and classify the bug.
            </p>
          </div>

          <div className="shrink-0 rounded-[4px] border border-[#272E42] bg-[#0C0E14] px-5 py-3.5 text-left lg:text-right">
            <div className="font-mono text-[11px] uppercase tracking-wider text-[#94A3B8]">
              Bugs Exposed
            </div>
            <div className="mt-1 font-mono text-2xl font-bold tabular-nums text-[#F59E0B]">
              {solvedCount} / {challenges.length}
            </div>
            <div className="mt-0.5 font-mono text-[11px] text-[#94A3B8]">
              Trains <span className="text-[#CBD5E1]">code-review</span> skill
            </div>
          </div>
        </div>

        {/* Filters */}
        <div className="mt-6 flex flex-wrap items-center gap-3 border-t border-[#272E42] pt-4">
          <div className="flex items-center gap-2">
            <Search className="h-3.5 w-3.5 text-[#94A3B8]" />
            <select
              aria-label="Filter by concept"
              value={conceptFilter}
              onChange={(e) => setConceptFilter(e.target.value)}
              className="rounded-[3px] border border-[#272E42] bg-[#0C0E14] px-3 py-1.5 font-mono text-xs text-[#F8FAFC] focus:border-[#E04F33] focus:outline-none"
            >
              <option value="all">All Concepts ({challenges.length})</option>
              {conceptOptions.map(([slug, title]) => (
                <option key={slug} value={slug}>
                  {title}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {["all", "c", "cpp", "python"].map((lang) => (
              <button
                key={lang}
                type="button"
                onClick={() => setLangFilter(lang)}
                className={`cursor-pointer rounded-[3px] border px-2.5 py-1 font-mono text-xs uppercase transition-colors ${
                  langFilter === lang
                    ? "border-[#E04F33] bg-[#E04F33]/20 text-[#FDBA74]"
                    : "border-[#272E42] bg-[#0C0E14] text-[#94A3B8] hover:text-white"
                }`}
              >
                {lang === "all" ? "All Langs" : lang}
              </button>
            ))}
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
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-[3px] border border-[#38BDF8]/40 bg-[#38BDF8]/10 px-3 py-1.5 font-mono text-xs text-[#BAE6FD] transition-colors hover:bg-[#38BDF8]/20 disabled:opacity-50"
              >
                {regenerating && <Loader2 className="h-3 w-3 animate-spin" />}
                New code ↻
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
          className="rounded-[4px] border border-[#EF4444]/50 bg-[#EF4444]/10 px-4 py-3 font-mono text-xs text-[#FCA5A5]"
        >
          {errorMsg}
        </div>
      )}

      {/* Challenge Grid */}
      {loading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="codemon-skeleton h-48 rounded-[4px]" />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-[4px] border border-[#272E42] bg-[#141822] p-8 text-center font-mono text-xs text-[#94A3B8]">
          No Bug Hunt challenges match the selected filters.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {filtered.map((ch) => {
            const isStarting = startingId === ch.challenge_id;
            return (
              <div
                key={ch.challenge_id}
                className="flex flex-col justify-between rounded-[4px] border border-[#272E42] bg-[#141822] p-5 transition-colors hover:border-[#E04F33]/70"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] uppercase tracking-wider text-[#F59E0B]">
                      {ch.concept_title}
                    </span>
                    {ch.user_solved ? (
                      <span className="inline-flex items-center gap-1 rounded-[2px] border border-[#15803D]/60 bg-[#15803D]/15 px-2 py-0.5 font-mono text-[11px] text-[#86EFAC]">
                        <CheckCircle2 className="h-3 w-3" />
                        {ch.user_best_score ?? 0} pts
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-[2px] border border-[#272E42] bg-[#0C0E14] px-2 py-0.5 font-mono text-[11px] text-[#94A3B8]">
                        <ShieldAlert className="h-3 w-3 text-[#E04F33]" />
                        Unbroken
                      </span>
                    )}
                  </div>

                  <h3 className="mt-2.5 text-base font-semibold text-[#F8FAFC]">
                    {ch.title}
                  </h3>

                  <div className="mt-3 flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                    <span className="rounded-[2px] border border-[#272E42] bg-[#1B2130] px-2 py-0.5 text-[#CBD5E1]">
                      {LANG_LABEL[ch.language] ?? ch.language}
                    </span>
                    <span className="rounded-[2px] border border-[#272E42] bg-[#0C0E14] px-2 py-0.5 text-[#94A3B8]">
                      {ch.input_kind}
                    </span>
                  </div>
                </div>

                <div className="mt-5 border-t border-[#272E42] pt-3.5">
                  <button
                    type="button"
                    disabled={isStarting}
                    onClick={() => void handleStart(ch.challenge_id)}
                    className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-[4px] border-b-2 border-[#A8321B] bg-[#E04F33] px-4 py-2 font-mono text-xs font-semibold uppercase tracking-wider text-white transition-all hover:bg-[#C94126] active:translate-y-[1px] disabled:opacity-60"
                  >
                    {isStarting ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Sparkles className="h-3.5 w-3.5" />
                    )}
                    {ch.user_solved ? "Hunt Again" : "Inspect & Break"}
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
