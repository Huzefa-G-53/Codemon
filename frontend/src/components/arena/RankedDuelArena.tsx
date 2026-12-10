"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Editor from "@monaco-editor/react";
import { AnimatePresence, motion } from "motion/react";
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  Clock,
  Crown,
  Loader2,
  Lock,
  Play,
  RefreshCw,
  Send,
  Shield,
  Sparkles,
  Swords,
  Trophy,
  X,
  XCircle,
} from "lucide-react";

import { ArenaGeometry } from "@/components/arena/ArenaGeometry";
import { CountdownOverlay } from "@/components/arena/CountdownOverlay";
import { MatchDebriefDrawer } from "@/components/arena/MatchDebriefDrawer";
import { Modal } from "@/components/ui/Modal";
import {
  CardLeagueFrame,
  LeagueBadge,
} from "@/components/cards/CardLeagueFrame";
import { CardStatGrowthBars } from "@/components/cards/CardStatGrowthBars";
import { MOTION_EASINGS } from "@/components/motion/tokens";
import { AnimatedNumber } from "@/components/ui/AnimatedNumber";
import {
  ensureCodemonMonacoThemes,
  getCodemonMonacoTheme,
} from "@/lib/monacoTheme";
import { useThemeStore } from "@/store/useThemeStore";
import {
  cancelRankedMatchmaking,
  enqueueRankedMatchmaking,
  fetchRankedMatchState,
  pollRankedMatchmakingStatus,
  runWorkspaceScratchpad,
  subscribeRankedMatchEvents,
  submitRankedMatchRound,
} from "@/lib/api";
import type {
  BattleCard,
  BattleLobbyResponse,
  MatchmakingStatusResponse,
  RankedMatchStateResponse,
} from "@/types/battle";
import type { Language } from "@/types/workspace";

const LANG_LABELS: Record<Language, string> = {
  c: "C17",
  cpp: "C++20",
  java: "Java 17",
  python: "Python",
};

const MONACO_LANG: Record<Language, string> = {
  c: "c",
  cpp: "cpp",
  java: "java",
  python: "python",
};

interface RankedDuelArenaProps {
  lobby: BattleLobbyResponse | null;
  onRefreshLobby: () => void | Promise<void>;
}

function formatNextGoal(
  nextLeague?: BattleCard["next_league"],
  rawRequirements?: string,
): string | null {
  if (!nextLeague) return null;
  const target = nextLeague.charAt(0).toUpperCase() + nextLeague.slice(1);
  if (nextLeague === "silver") {
    return `Reach 80% mastery for ${target}`;
  }
  if (nextLeague === "gold") {
    return `Reach 90% mastery and 8 wins for ${target}`;
  }
  if (nextLeague === "diamond") {
    return `Reach 95% mastery and 20 wins for ${target}`;
  }
  if (rawRequirements) {
    return rawRequirements.replace(/\.$/, "");
  }
  return `Reach ${target} tier`;
}

const SLUG_VARIED_FALLBACK: Record<
  string,
  { mastery: number; base: { logic: number; efficiency: number; memory: number; debugging: number } }
> = {
  "variables-control-flow": {
    mastery: 0.72,
    base: { logic: 74, efficiency: 66, memory: 62, debugging: 66 },
  },
  "functions-call-stack": {
    mastery: 0.41,
    base: { logic: 68, efficiency: 69, memory: 67, debugging: 70 },
  },
  "arrays-memory-layout": {
    mastery: 0.34,
    base: { logic: 65, efficiency: 67, memory: 74, debugging: 66 },
  },
  "recursion-base-cases": {
    mastery: 0.19,
    base: { logic: 71, efficiency: 74, memory: 63, debugging: 66 },
  },
};

function withVariedCardStats(card: BattleCard, index: number, allCards: BattleCard[]): BattleCard {
  const effective = card.effective_stats ?? card.base_stats;
  if (!effective) return card;

  // If backend returned identical base/effective stats for sibling cards, apply deterministic per-concept differentiation
  const hasClonedStats = allCards.some(
    (other) =>
      other.concept_id !== card.concept_id &&
      other.effective_stats &&
      other.effective_stats.logic === effective.logic &&
      other.effective_stats.efficiency === effective.efficiency &&
      other.effective_stats.memory === effective.memory &&
      other.effective_stats.debugging === effective.debugging,
  );
  if (!hasClonedStats) return card;

  const profile = SLUG_VARIED_FALLBACK[card.slug];
  if (profile) {
    const bonus = card.card_league === "bronze" ? 4 : card.card_league === "silver" ? 8 : 0;
    return {
      ...card,
      base_stats: profile.base,
      effective_stats: {
        logic: profile.base.logic + bonus,
        efficiency: profile.base.efficiency + bonus,
        memory: profile.base.memory + bonus,
        debugging: profile.base.debugging + bonus,
      },
    };
  }

  const shift = ((index % 3) - 1) * 3;
  return {
    ...card,
    effective_stats: {
      logic: Math.min(99, Math.max(40, effective.logic + shift)),
      efficiency: Math.min(99, Math.max(40, effective.efficiency - shift)),
      memory: Math.min(99, Math.max(40, effective.memory + (index % 2 === 0 ? 2 : -2))),
      debugging: Math.min(99, Math.max(40, effective.debugging + (index % 2 === 0 ? -1 : 3))),
    },
  };
}

export function RankedDuelArena({
  lobby,
  onRefreshLobby,
}: RankedDuelArenaProps) {
  const userId = lobby?.user_id ?? null;
  const userElo = lobby?.elo_rating ?? 1000;
  const themeMode = useThemeStore((s) => s.theme);

  const [queueStatus, setQueueStatus] =
    useState<MatchmakingStatusResponse | null>(null);
  const [queueWaitSec, setQueueWaitSec] = useState(0);
  const [enqueueBusy, setEnqueueBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [focusConceptSlug, setFocusConceptSlug] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    return new URLSearchParams(window.location.search).get("focus_concept");
  });
  const [focusSkillTag, setFocusSkillTag] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    return new URLSearchParams(window.location.search).get("focus_skill");
  });

  // Active / completed match state
  const [activeMatchId, setActiveMatchId] = useState<string | null>(null);
  const [matchState, setMatchState] = useState<RankedMatchStateResponse | null>(
    null,
  );
  const lastVersionRef = useRef<number>(0);
  const serverClockOffsetRef = useRef<number>(0);
  const prevRoundRef = useRef<number>(1);

  // Live duel editor & test state
  const [editorCode, setEditorCode] = useState("");
  const [editorLang, setEditorLang] = useState<Language>("cpp");
  const [sampleOutput, setSampleOutput] = useState<{
    stdout: string;
    stderr: string;
    exitCode: number;
    passed: boolean;
  } | null>(null);
  const [runningSample, setRunningSample] = useState(false);
  const [submittingRound, setSubmittingRound] = useState(false);
  const [roundSubmitFeedback, setRoundSubmitFeedback] = useState<string | null>(
    null,
  );
  const [secondsLeft, setSecondsLeft] = useState<number>(90);
  const [deckModalOpen, setDeckModalOpen] = useState(false);

  // 2.5s Round transition banner
  const [transitionBanner, setTransitionBanner] = useState<{
    completedRound: number;
    nextRound: number;
    conceptTitle: string;
  } | null>(null);

  const deck = useMemo(() => lobby?.deck ?? [], [lobby]);
  const eligibleCards = useMemo(
    () =>
      deck.filter(
        (c) =>
          c.arena_eligible ||
          (c.card_league !== undefined && c.card_league !== "unranked"),
      ),
    [deck],
  );
  const lockedCards = useMemo(
    () =>
      deck.filter(
        (c) =>
          !c.arena_eligible &&
          (c.card_league === undefined || c.card_league === "unranked"),
      ),
    [deck],
  );
  const neededForRanked = Math.max(0, 3 - eligibleCards.length);

  // Monotonic state ingestion
  const applyMatchState = useCallback(
    (incoming: RankedMatchStateResponse) => {
      if (incoming.state_version <= lastVersionRef.current) {
        return;
      }
      lastVersionRef.current = incoming.state_version;
      const serverTs = Date.parse(incoming.server_time);
      if (!Number.isNaN(serverTs)) {
        serverClockOffsetRef.current = serverTs - Date.now();
      }

      if (
        incoming.status === "active" &&
        incoming.current_round > prevRoundRef.current
      ) {
        const nextR = incoming.rounds.find(
          (r) => r.round_number === incoming.current_round,
        );
        setTransitionBanner({
          completedRound: prevRoundRef.current,
          nextRound: incoming.current_round,
          conceptTitle: nextR?.title ?? `Round ${incoming.current_round}`,
        });
        prevRoundRef.current = incoming.current_round;
      } else if (incoming.current_round !== prevRoundRef.current) {
        prevRoundRef.current = incoming.current_round;
      }

      setMatchState(incoming);
      if (incoming.status !== "active") {
        void onRefreshLobby();
      }
    },
    [onRefreshLobby],
  );

  // Clear transition banner after 2.5s
  useEffect(() => {
    if (!transitionBanner) return;
    const t = window.setTimeout(() => setTransitionBanner(null), 2500);
    return () => window.clearTimeout(t);
  }, [transitionBanner]);

  // Load current round's buggy code when match/round changes
  const activeRound = useMemo(() => {
    if (!matchState) return null;
    return (
      matchState.rounds.find(
        (r) => r.round_number === matchState.current_round,
      ) ?? matchState.rounds[0] ?? null
    );
  }, [matchState]);

  const loadedRoundKeyRef = useRef<string | null>(null);
  useEffect(() => {
    if (!matchState || !activeRound) return;
    const key = `${matchState.match_id}:${activeRound.round_number}`;
    if (loadedRoundKeyRef.current !== key) {
      loadedRoundKeyRef.current = key;
      setEditorCode(activeRound.buggy_code);
      setEditorLang(activeRound.language);
      setSampleOutput(null);
      setRoundSubmitFeedback(null);
    }
  }, [matchState, activeRound]);

  // Queue polling when status === "queued"
  useEffect(() => {
    if (queueStatus?.status !== "queued" || !userId) return;
    const tick = window.setInterval(() => {
      setQueueWaitSec((s) => s + 1);
    }, 1000);
    const poll = window.setInterval(async () => {
      try {
        const st = await pollRankedMatchmakingStatus(userId);
        setQueueStatus(st);
        setQueueWaitSec(Math.floor(st.queue_wait_seconds));
        if (st.status === "matched" && st.match_id) {
          lastVersionRef.current = 0;
          prevRoundRef.current = 1;
          loadedRoundKeyRef.current = null;
          setActiveMatchId(st.match_id);
        }
      } catch (err) {
        setErrorMsg(
          err instanceof Error ? err.message : "Matchmaking status error",
        );
      }
    }, 1500);
    return () => {
      window.clearInterval(tick);
      window.clearInterval(poll);
    };
  }, [queueStatus?.status, userId]);

  // SSE stream + 2s polling fallback while activeMatchId is open
  useEffect(() => {
    if (!activeMatchId || !userId) return;
    let cancelled = false;

    const fetchOnce = async () => {
      try {
        const st = await fetchRankedMatchState(
          activeMatchId,
          userId,
          lastVersionRef.current > 0 ? lastVersionRef.current : undefined,
        );
        if (!cancelled) applyMatchState(st);
      } catch {
        // Ignore transient poll errors while SSE is live
      }
    };

    void fetchOnce();

    const unsub = subscribeRankedMatchEvents(
      activeMatchId,
      userId,
      (st) => {
        if (!cancelled) applyMatchState(st);
      },
      () => {
        // SSE fallback handled by 2s interval
      },
    );

    const fallbackInterval = window.setInterval(() => {
      void fetchOnce();
    }, 2000);

    return () => {
      cancelled = true;
      unsub();
      window.clearInterval(fallbackInterval);
    };
  }, [activeMatchId, userId, applyMatchState]);

  // Server-calibrated countdown timer (250ms tick)
  useEffect(() => {
    if (!matchState || matchState.status !== "active") return;
    const deadlineMs = matchState.round_deadline_at
      ? Date.parse(matchState.round_deadline_at)
      : NaN;
    if (Number.isNaN(deadlineMs)) return;

    const updateTimer = () => {
      const serverNow = Date.now() + serverClockOffsetRef.current;
      const rem = Math.max(0, Math.ceil((deadlineMs - serverNow) / 1000));
      setSecondsLeft(rem);
    };
    updateTimer();
    const id = window.setInterval(updateTimer, 250);
    return () => window.clearInterval(id);
  }, [matchState]);

  const handleEnqueue = async (
    preferBot: boolean,
    opts?: { focusConcept?: string | null; focusSkill?: string | null },
  ) => {
    if (!userId) return;
    setErrorMsg(null);
    setEnqueueBusy(true);
    try {
      const res = await enqueueRankedMatchmaking({
        user_id: userId,
        prefer_bot: preferBot,
        ...(preferBot && (opts?.focusConcept || focusConceptSlug)
          ? { focus_concept_slug: opts?.focusConcept ?? focusConceptSlug }
          : {}),
        ...(preferBot && (opts?.focusSkill || focusSkillTag)
          ? { focus_skill_tag: opts?.focusSkill ?? focusSkillTag }
          : {}),
      });
      setQueueStatus(res);
      setQueueWaitSec(Math.floor(res.queue_wait_seconds));
      if (res.status === "matched" && res.match_id) {
        lastVersionRef.current = 0;
        prevRoundRef.current = 1;
        loadedRoundKeyRef.current = null;
        setActiveMatchId(res.match_id);
      }
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to enter matchmaking",
      );
    } finally {
      setEnqueueBusy(false);
    }
  };

  const handleCancelQueue = async () => {
    if (!userId) return;
    try {
      await cancelRankedMatchmaking(userId);
    } catch {
      // Ignore cancel error
    } finally {
      setQueueStatus(null);
      setQueueWaitSec(0);
    }
  };

  const handleRunSample = async () => {
    if (!activeRound) return;
    setRunningSample(true);
    setSampleOutput(null);
    try {
      const res = await runWorkspaceScratchpad({
        language: editorLang,
        source_code: editorCode,
        custom_stdin: activeRound.sample_input,
        user_id: userId,
        concept_slug: activeRound.concept_slug,
      });
      const expected = activeRound.expected_output.trim();
      const actual = (res.stdout ?? "").trim();
      setSampleOutput({
        stdout: res.stdout ?? "",
        stderr: res.stderr ?? "",
        exitCode: res.exit_code,
        passed: res.exit_code === 0 && actual === expected,
      });
    } catch (err) {
      setSampleOutput({
        stdout: "",
        stderr: err instanceof Error ? err.message : "Sandbox execution failed",
        exitCode: 1,
        passed: false,
      });
    } finally {
      setRunningSample(false);
    }
  };

  const handleSubmitRound = async () => {
    if (!matchState || !activeRound || !userId) return;
    setSubmittingRound(true);
    setRoundSubmitFeedback(null);
    setErrorMsg(null);
    try {
      const res = await submitRankedMatchRound(
        matchState.match_id,
        activeRound.round_number,
        {
          user_id: userId,
          source_code: editorCode,
          language: editorLang,
        },
      );
      setRoundSubmitFeedback(
        res.passed
          ? `Patch PASSED in ${(res.solve_time_ms / 1000).toFixed(1)}s!`
          : `Patch FAILED (${res.stderr || "output mismatch"}). Waiting for round resolution...`,
      );
      // Immediately fetch latest authoritative room state
      const fresh = await fetchRankedMatchState(matchState.match_id, userId);
      applyMatchState(fresh);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Round submission failed",
      );
    } finally {
      setSubmittingRound(false);
    }
  };

  const handleResetToLobby = () => {
    setActiveMatchId(null);
    setMatchState(null);
    setQueueStatus(null);
    setQueueWaitSec(0);
    lastVersionRef.current = 0;
    prevRoundRef.current = 1;
    loadedRoundKeyRef.current = null;
    void onRefreshLobby();
  };

  const isPlayer1 = Boolean(
    matchState && userId && matchState.player1_id === userId,
  );
  const myAlreadySubmitted = Boolean(
    activeRound &&
      (isPlayer1
        ? activeRound.player1_passed !== null &&
          activeRound.player1_passed !== undefined
        : activeRound.player2_passed !== null &&
          activeRound.player2_passed !== undefined),
  );

  // =========================================================================
  // VIEW 3: POST-MATCH SETTLEMENT SCREEN
  // =========================================================================
  if (matchState && matchState.status !== "active") {
    const settlement = matchState.settlement;
    const iWon = Boolean(userId && matchState.winner_id === userId);
    const isDraw = matchState.winner_id === null;
    const isForfeit = matchState.status === "forfeited";

    const eloBefore = isPlayer1
      ? (settlement?.player1_elo_before ?? matchState.player1_elo_before)
      : matchState.player2_elo_before;
    const eloAfter = isPlayer1
      ? (settlement?.player1_elo_after ??
        matchState.player1_elo_after ??
        eloBefore)
      : (settlement?.player2_elo_after ??
        matchState.player2_elo_after ??
        eloBefore);
    const eloDelta = eloAfter - eloBefore;
    const promotedDeltas = (settlement?.round_deltas ?? []).filter(
      (d) => d.promoted,
    );

    return (
      <motion.section
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.45, ease: MOTION_EASINGS.expoOut }}
        className="mt-6 space-y-6"
      >
        <div
          className={`relative overflow-hidden rounded-[2px] border p-6 sm:p-8 ${
            iWon
              ? "border-[var(--status-ok)]/50 bg-[var(--bg-surface)]"
              : isDraw
                ? "border-[var(--status-warn)]/45 bg-[var(--bg-surface)]"
                : "border-[var(--status-err)]/45 bg-[var(--bg-surface)]"
          }`}
        >
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-0 left-0 right-0 h-[2px]"
            style={{
              backgroundColor: iWon
                ? "var(--status-ok)"
                : isDraw
                  ? "var(--status-warn)"
                  : "var(--status-err)",
            }}
          />

          <div className="flex flex-col gap-6 sm:flex-row sm:items-end sm:justify-between">
            <motion.div
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5, ease: MOTION_EASINGS.expoOut }}
            >
              <div className="inline-flex items-center gap-2 font-mono text-[13px] uppercase tracking-[0.14em] text-[var(--text-muted)]">
                <Trophy className="h-3.5 w-3.5 text-[var(--accent)]" />
                —{" "}
                {isForfeit
                  ? "Opponent Disconnected — Forfeit"
                  : matchState.is_bot_match
                    ? `Calibrated Bot Duel (${matchState.bot_name ?? "Bot"})`
                    : "Ranked 1v1 Duel Complete"}
              </div>
              <h2 className="mt-3 font-display text-[clamp(2.4rem,5vw,4rem)] font-medium leading-[0.92] tracking-[-0.04em] text-[var(--text-primary)]">
                {iWon ? "Victory." : isDraw ? "Draw Match." : "Defeat."}
              </h2>
              <p className="mt-2 font-mono text-xs text-[var(--text-secondary)]">
                Final Score:{" "}
                <span className="tabular-nums text-[var(--text-primary)]">
                  {isPlayer1
                    ? `${matchState.player1_score} – ${matchState.player2_score}`
                    : `${matchState.player2_score} – ${matchState.player1_score}`}
                </span>
              </p>
            </motion.div>

            <motion.div
              initial={{ opacity: 0, x: 16 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.55, delay: 0.14, ease: MOTION_EASINGS.expoOut }}
              className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-6 py-4 text-right"
            >
              <div className="font-mono text-xs uppercase tracking-[0.14em] text-[var(--text-muted)]">
                Ranked Elo Rating
              </div>
              <div className="mt-2 flex items-baseline justify-end gap-3">
                <span className="font-mono text-sm tabular-nums text-[var(--text-muted)]">
                  {eloBefore} →
                </span>
                <AnimatedNumber
                  value={eloAfter}
                  className="font-display text-4xl font-medium tracking-[-0.04em] tabular-nums text-[var(--text-primary)] sm:text-5xl"
                />
                <motion.span
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.45, delay: 0.35, ease: MOTION_EASINGS.expoOut }}
                  className={`rounded-[2px] border px-2 py-0.5 font-mono text-xs font-medium tabular-nums ${
                    eloDelta >= 0
                      ? "border-[var(--status-ok)]/50 bg-[var(--status-ok)]/12 text-[var(--status-ok)]"
                      : "border-[var(--status-err)]/50 bg-[var(--status-err)]/12 text-[var(--status-err)]"
                  }`}
                >
                  {eloDelta >= 0 ? `+${eloDelta}` : eloDelta}
                </motion.span>
              </div>
            </motion.div>
          </div>

          {/* League Promotion Unlock */}
          {promotedDeltas.length > 0 && (
            <motion.div
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45, delay: 0.25, ease: MOTION_EASINGS.expoOut }}
              className="mt-6 rounded-[2px] border border-[var(--accent)]/60 bg-[var(--accent-soft)] p-4"
            >
              <div className="flex flex-wrap items-center gap-3">
                <Crown className="h-5 w-5 shrink-0 text-[var(--accent)]" />
                <div>
                  <div className="font-mono text-xs uppercase tracking-[0.1em] text-[var(--accent)]">
                    — Card League Promotion Unlocked
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-[var(--text-primary)]">
                    {promotedDeltas.map((d) => (
                      <span
                        key={d.round_number}
                        className="inline-flex items-center gap-1.5 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 py-1"
                      >
                        <span className="font-mono text-xs">{d.concept_slug}</span>
                        <LeagueBadge league={d.previous_league} compact />
                        <ArrowRight className="h-3 w-3 text-[var(--accent)]" />
                        <LeagueBadge league={d.new_league} compact />
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            </motion.div>
          )}

          {/* Per-Round Concept Recap */}
          {settlement && settlement.round_deltas.length > 0 && (
            <div className="mt-8 grid grid-cols-1 gap-6 md:grid-cols-3">
              {settlement.round_deltas.map((delta, idx) => (
                <motion.div
                  key={delta.round_number}
                  initial={{ opacity: 0, y: 14 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{
                    duration: 0.45,
                    delay: 0.18 + idx * 0.08,
                    ease: MOTION_EASINGS.expoOut,
                  }}
                >
                  <CardLeagueFrame league={delta.new_league}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[12px] text-[var(--fg-muted)]">
                        Round {delta.round_number}
                      </span>
                      <LeagueBadge league={delta.new_league} compact />
                    </div>
                    <div className="mt-2 truncate text-[16px] font-medium text-[var(--fg-primary)]">
                      {delta.concept_slug}
                    </div>
                    <div className="mt-4 space-y-2 text-[12px]">
                      <div className="flex items-center justify-between text-[var(--fg-secondary)]">
                        <span>Mastery</span>
                        <span className="font-mono tabular-nums text-[var(--fg-primary)]">
                          {Math.round(delta.p_mastery_before * 100)}% →{" "}
                          {Math.round(delta.p_mastery_after * 100)}%
                        </span>
                      </div>
                      {delta.stat_increased ? (
                        <div className="inline-flex items-center gap-1.5 rounded-full bg-[var(--success-soft)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--success)]">
                          <Sparkles className="h-3 w-3" />
                          +1 {delta.stat_increased.charAt(0).toUpperCase() + delta.stat_increased.slice(1)}
                        </div>
                      ) : delta.bot_cap_reached ? (
                        <div className="text-[12px] text-[var(--fg-muted)]">
                          Daily bot cap reached
                        </div>
                      ) : (
                        <div className="text-[12px] text-[var(--fg-muted)]">
                          No stat gain
                        </div>
                      )}
                    </div>
                  </CardLeagueFrame>
                </motion.div>
              ))}
            </div>
          )}

          {/* Post-Exam Teacher Debrief */}
          <MatchDebriefDrawer matchId={matchState.match_id} />

          <div className="mt-6 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => {
                handleResetToLobby();
                void handleEnqueue(Boolean(matchState.is_bot_match));
              }}
              className="inline-flex cursor-pointer items-center gap-2 rounded-[2px] bg-[var(--accent)] px-5 py-2.5 font-mono text-xs uppercase tracking-[0.08em] text-[var(--bg-canvas)] hover:opacity-90"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Queue Again
            </button>
            <button
              type="button"
              onClick={handleResetToLobby}
              className="inline-flex cursor-pointer items-center gap-2 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-5 py-2.5 font-mono text-xs uppercase tracking-[0.08em] text-[var(--text-primary)] hover:border-[var(--accent)]"
            >
              Back to Deck
            </button>
          </div>
        </div>
      </motion.section>
    );
  }

  // =========================================================================
  // VIEW 2: 3-ROUND LIVE DUEL WORKSPACE
  // =========================================================================
  if (matchState && activeRound) {
    const timerUrgent = secondsLeft < 10;
    const timerWarn = secondsLeft >= 10 && secondsLeft < 20;
    const timerRatio = Math.min(1, Math.max(0, secondsLeft / 90));

    return (
      <section className="relative mt-6 space-y-4">
        <CountdownOverlay
          triggerKey={`${matchState.match_id}-R${activeRound.round_number}`}
          subtitle={`Round 0${activeRound.round_number} · ${activeRound.concept_slug}`}
        />

        {/* Top-Edge Depleting Timer Line */}
        <div
          aria-hidden="true"
          className="fixed top-0 left-0 right-0 z-50 h-[2px] bg-[var(--border)]"
        >
          <div
            className="h-full origin-left transition-transform duration-300 ease-linear"
            style={{
              transform: `scaleX(${timerRatio})`,
              backgroundColor: timerUrgent
                ? "var(--status-err)"
                : timerWarn
                  ? "var(--status-warn)"
                  : "var(--accent)",
            }}
          />
        </div>

        {/* 2.5s Round Transition Banner */}
        <AnimatePresence>
          {transitionBanner && (
            <motion.div
              initial={{ opacity: 0, y: -12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -12 }}
              className="flex items-center justify-between rounded-[2px] border border-[var(--accent)]/60 bg-[var(--accent-soft)] px-5 py-3.5"
            >
              <div className="flex items-center gap-3">
                <Swords className="h-4 w-4 text-[var(--accent)]" />
                <div>
                  <div className="font-mono text-xs uppercase tracking-[0.12em] text-[var(--accent)]">
                    Round {transitionBanner.completedRound} Resolved
                  </div>
                  <div className="text-sm font-medium text-[var(--text-primary)]">
                    Advancing to Round {transitionBanner.nextRound}:{" "}
                    {transitionBanner.conceptTitle}
                  </div>
                </div>
              </div>
              <span className="font-mono text-xs text-[var(--text-muted)]">
                v{matchState.state_version}
              </span>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Top Match HUD */}
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-4">
          <div className="flex flex-wrap items-center gap-2">
            {matchState.rounds.map((r) => {
              const isCurr = r.round_number === matchState.current_round;
              const won = Boolean(userId && r.round_winner_id === userId);
              const resolved = r.round_winner_id !== null || r.round_number < matchState.current_round;
              return (
                <div
                  key={r.round_number}
                  className={`flex items-center gap-2 rounded-[2px] border px-3 py-1.5 font-mono text-xs ${
                    isCurr
                      ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                      : resolved
                        ? won
                          ? "border-[var(--status-ok)]/40 bg-[var(--status-ok)]/10 text-[var(--status-ok)]"
                          : "border-[var(--status-err)]/40 bg-[var(--status-err)]/10 text-[var(--status-err)]"
                        : "border-[var(--border)] bg-[var(--bg-canvas)] text-[var(--text-muted)]"
                  }`}
                >
                  <span>R{r.round_number}</span>
                  <span className="max-w-[130px] truncate">{r.concept_slug}</span>
                  {resolved &&
                    (won ? (
                      <CheckCircle2 className="h-3.5 w-3.5 text-[var(--status-ok)]" />
                    ) : (
                      <XCircle className="h-3.5 w-3.5 text-[var(--status-err)]" />
                    ))}
                </div>
              );
            })}
          </div>

          <div className="flex items-center gap-3">
            {/* Opponent Status */}
            <div className="inline-flex items-center gap-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-3 py-1.5 font-mono text-xs text-[var(--text-secondary)]">
              {matchState.is_bot_match ? (
                <Bot className="h-3.5 w-3.5 text-[var(--accent)]" />
              ) : (
                <span className="h-1.5 w-1.5 rounded-full bg-[var(--status-ok)]" />
              )}
              <span>{matchState.opponent_status}</span>
            </div>

            {/* Server-Calibrated Countdown Timer */}
            <div
              className={`inline-flex items-center gap-1.5 rounded-[2px] border px-3.5 py-1.5 font-mono text-sm font-medium tabular-nums ${
                timerUrgent
                  ? "border-[var(--status-err)] bg-[var(--status-err)]/15 text-[var(--status-err)]"
                  : timerWarn
                    ? "border-[var(--status-warn)] bg-[var(--status-warn)]/15 text-[var(--status-warn)]"
                    : "border-[var(--border-strong)] bg-[var(--bg-canvas)] text-[var(--text-primary)]"
              }`}
            >
              <Clock className="h-3.5 w-3.5" />
              {secondsLeft}s
            </div>
          </div>
        </div>

        {errorMsg && (
          <div className="flex items-center justify-between rounded-[2px] border border-[var(--status-err)]/50 bg-[var(--status-err)]/10 px-4 py-2.5 font-mono text-xs text-[var(--status-err)]">
            <span className="inline-flex items-center gap-2">
              <AlertTriangle className="h-4 w-4" />
              {errorMsg}
            </span>
            <button
              type="button"
              onClick={() => setErrorMsg(null)}
              className="cursor-pointer hover:opacity-75"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        )}

        {/* Main Split Duel Workspace */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Problem Brief & Sample I/O */}
          <div className="flex flex-col justify-between space-y-4 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-5 lg:col-span-5">
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs uppercase tracking-[0.12em] text-[var(--accent)]">
                  — Round {activeRound.round_number} of 3 · {activeRound.concept_slug}
                </span>
                <span className="font-mono text-xs tabular-nums text-[var(--text-muted)]">
                  Score{" "}
                  <strong className="text-[var(--text-primary)]">
                    {isPlayer1
                      ? `${matchState.player1_score}–${matchState.player2_score}`
                      : `${matchState.player2_score}–${matchState.player1_score}`}
                  </strong>
                </span>
              </div>

              {matchState.is_bot_match && activeRound.calibration_reason && (
                <div className="inline-flex items-center gap-1.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-3 py-1 font-mono text-xs text-[var(--text-secondary)]">
                  <Sparkles className="h-3 w-3 text-[var(--accent)]" />
                  {activeRound.calibration_reason}
                </div>
              )}

              <h3 className="font-display text-2xl font-medium tracking-[-0.02em] text-[var(--text-primary)]">
                {activeRound.title}
              </h3>
              <p className="whitespace-pre-line text-[15px] leading-[1.7] text-[var(--text-secondary)]">
                {activeRound.prompt}
              </p>

              <div className="grid grid-cols-1 gap-2.5 pt-2 sm:grid-cols-2">
                <div className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] p-3">
                  <div className="font-mono text-xs uppercase tracking-[0.1em] text-[var(--text-muted)]">
                    Sample Input
                  </div>
                  <pre className="mt-1 whitespace-pre-wrap font-mono text-[13.5px] text-[var(--text-primary)]">
                    {activeRound.sample_input || "(empty)"}
                  </pre>
                </div>
                <div className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] p-3">
                  <div className="font-mono text-xs uppercase tracking-[0.1em] text-[var(--text-muted)]">
                    Expected Output
                  </div>
                  <pre className="mt-1 whitespace-pre-wrap font-mono text-[13.5px] text-[var(--status-ok)]">
                    {activeRound.expected_output}
                  </pre>
                </div>
              </div>
            </div>

            {/* Sample Test / Submit Feedback */}
            <div className="space-y-2">
              {sampleOutput && (
                <div
                  className={`rounded-[2px] border p-3 font-mono text-[13.5px] ${
                    sampleOutput.passed
                      ? "border-[var(--status-ok)]/50 bg-[var(--status-ok)]/10 text-[var(--status-ok)]"
                      : "border-[var(--status-err)]/50 bg-[var(--status-err)]/10 text-[var(--status-err)]"
                  }`}
                >
                  <div className="uppercase tracking-[0.06em]">
                    {sampleOutput.passed
                      ? "Sample Test Passed"
                      : `Sample Test Failed (exit ${sampleOutput.exitCode})`}
                  </div>
                  {sampleOutput.stdout && (
                    <pre className="mt-1 whitespace-pre-wrap text-[var(--text-primary)]">
                      stdout: {sampleOutput.stdout}
                    </pre>
                  )}
                  {sampleOutput.stderr && (
                    <pre className="mt-1 whitespace-pre-wrap text-[var(--status-err)]">
                      stderr: {sampleOutput.stderr}
                    </pre>
                  )}
                </div>
              )}

              {roundSubmitFeedback && (
                <div className="rounded-[2px] border border-[var(--accent)]/40 bg-[var(--accent-soft)] px-3.5 py-2.5 font-mono text-[13.5px] text-[var(--text-primary)]">
                  {roundSubmitFeedback}
                </div>
              )}
            </div>
          </div>

          {/* Monaco Code Editor + Actions */}
          <div className="flex flex-col overflow-hidden rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] lg:col-span-7">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--bg-canvas)] px-4 py-2.5">
              <div className="flex items-center gap-1.5">
                {(["cpp", "c", "python", "java"] as Language[]).map((lang) => (
                  <button
                    key={lang}
                    type="button"
                    disabled={myAlreadySubmitted}
                    onClick={() => setEditorLang(lang)}
                    className={`cursor-pointer rounded-[2px] border px-2.5 py-1 font-mono text-[13px] uppercase tracking-[0.06em] transition-colors ${
                      editorLang === lang
                        ? "border-[var(--accent)] bg-[var(--accent)] text-[var(--bg-canvas)]"
                        : "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    } disabled:opacity-50`}
                  >
                    {LANG_LABELS[lang]}
                  </button>
                ))}
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={runningSample || myAlreadySubmitted}
                  onClick={() => void handleRunSample()}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-1.5 font-mono text-[13px] uppercase tracking-[0.06em] text-[var(--text-primary)] hover:border-[var(--accent)] disabled:opacity-50"
                >
                  {runningSample ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--accent)]" />
                  ) : (
                    <Play className="h-3.5 w-3.5 text-[var(--accent)]" />
                  )}
                  Run Sample
                </button>
                <button
                  type="button"
                  disabled={submittingRound || myAlreadySubmitted}
                  onClick={() => void handleSubmitRound()}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] bg-[var(--accent)] px-4 py-1.5 font-mono text-[13px] uppercase tracking-[0.06em] text-[var(--bg-canvas)] hover:opacity-90 disabled:opacity-50"
                >
                  {submittingRound ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Send className="h-3.5 w-3.5" />
                  )}
                  {myAlreadySubmitted
                    ? "Submitted — Waiting..."
                    : "Submit Round"}
                </button>
              </div>
            </div>

            <div className="h-[420px] w-full">
              <Editor
                height="100%"
                language={MONACO_LANG[editorLang]}
                theme={getCodemonMonacoTheme(themeMode)}
                beforeMount={ensureCodemonMonacoThemes}
                value={editorCode}
                onChange={(val) => setEditorCode(val ?? "")}
                options={{
                  readOnly: myAlreadySubmitted,
                  minimap: { enabled: false },
                  fontSize: 14.5,
                  scrollBeyondLastLine: false,
                  padding: { top: 12 },
                }}
              />
            </div>
          </div>
        </div>
      </section>
    );
  }

  // =========================================================================
  // VIEW 1: RANKED MATCHMAKING LOBBY & ACTIVE QUEUE RADAR
  // =========================================================================
  const isQueued = queueStatus?.status === "queued";

  return (
    <section className="mt-6 space-y-6">
      {errorMsg && (
        <div className="flex items-center justify-between rounded-[2px] border border-[var(--danger-border)] bg-[var(--danger-soft)] px-4 py-3 text-xs font-medium text-[var(--danger)]">
          <span className="inline-flex items-center gap-2">
            <AlertTriangle className="h-4 w-4" />
            {errorMsg}
          </span>
          <button
            type="button"
            onClick={() => setErrorMsg(null)}
            className="cursor-pointer hover:opacity-75"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Targeted Bot Drill Banner */}
      {!isQueued && (focusConceptSlug || focusSkillTag) && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[2px] border border-[var(--accent-border)] bg-[var(--accent-soft)] px-5 py-4">
          <div className="flex items-center gap-3">
            <Bot className="h-5 w-5 shrink-0 text-[var(--accent)]" />
            <div>
              <div className="text-xs font-medium text-[var(--accent)]">
                Targeted Bot Drill Calibrated
              </div>
              <p className="text-sm font-medium text-[var(--fg-primary)]">
                Round 1 locked to{" "}
                <span className="text-[var(--accent)]">
                  {focusSkillTag ?? focusConceptSlug}
                </span>{" "}
                under 90s Arena pressure.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={neededForRanked > 0 || enqueueBusy || !userId}
              onClick={() =>
                void handleEnqueue(true, {
                  focusConcept: focusConceptSlug,
                  focusSkill: focusSkillTag,
                })
              }
              className="inline-flex cursor-pointer items-center gap-2 rounded-[2px] bg-[var(--accent)] px-4 py-2 text-xs font-medium text-[var(--accent-fg)] hover:opacity-90 disabled:opacity-45"
            >
              <Swords className="h-3.5 w-3.5" />
              Launch Calibrated Drill
            </button>
            <button
              type="button"
              onClick={() => {
                setFocusConceptSlug(null);
                setFocusSkillTag(null);
              }}
              aria-label="Clear targeted bot drill"
              className="cursor-pointer rounded-[2px] border border-[var(--border)] p-1.5 text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Matchmaking Control Card or Active Radar */}
      {isQueued ? (
        <div className="flex flex-col items-center rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] p-8 text-center">
          <ArenaGeometry
            seed="matchmaking-radar"
            variant="radar"
            active
            className="h-32 w-32 text-[var(--fg-primary)]"
          />
          <h2 className="mt-4 text-2xl font-medium tracking-[-0.03em] text-[var(--fg-primary)]">
            Searching Ranked Pool (±100 Elo)
          </h2>
          <p className="mt-1.5 text-sm text-[var(--fg-secondary)]">
            Matching players between{" "}
            <span className="font-medium tabular-nums text-[var(--accent)]">
              {Math.max(100, userElo - 100)} – {userElo + 100} Elo
            </span>{" "}
            sharing at least 3 Bronze+ concepts.
          </p>
          <div className="mt-4 inline-flex items-center gap-3 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-4 py-2 text-xs font-medium tabular-nums text-[var(--fg-primary)]">
            <span>Elapsed: {queueWaitSec}s</span>
            <span className="text-[var(--border-strong)]">|</span>
            <span className="text-[var(--fg-secondary)]">
              {queueWaitSec < 10
                ? `Bot fallback in ${10 - queueWaitSec}s`
                : "Assigning calibrated opponent..."}
            </span>
          </div>
          <div className="mt-6">
            <button
              type="button"
              onClick={() => void handleCancelQueue()}
              className="inline-flex cursor-pointer items-center gap-2 rounded-[2px] border border-[var(--danger-border)] bg-[var(--danger-soft)] px-5 py-2.5 text-xs font-medium text-[var(--danger)] hover:opacity-90"
            >
              <X className="h-4 w-4" />
              Cancel Queue
            </button>
          </div>
        </div>
      ) : (
        <div className="relative flex flex-col gap-6 overflow-hidden rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-6 sm:p-8 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex items-center gap-6">
            <div className="hidden shrink-0 sm:block">
              <ArenaGeometry
                seed="ranked-duel-instrument"
                variant="duel"
                active
                className="h-28 w-28 text-[var(--fg-primary)]"
              />
            </div>
            <div>
              <div className="inline-flex items-center gap-2 text-xs font-medium text-[var(--fg-secondary)]">
                <Shield className="h-3.5 w-3.5 text-[var(--accent)]" />
                01 · 3-Round Ranked Concept Duels
              </div>
              <h2 className="mt-2 text-2xl font-medium tracking-[-0.03em] text-[var(--fg-primary)] sm:text-3xl">
                {eligibleCards.length} Arena-Eligible Cards ·{" "}
                <span className="tabular-nums text-[var(--accent)]">{userElo} Elo</span>
              </h2>
              <p className="mt-1.5 max-w-xl text-sm text-[var(--fg-secondary)]">
                Queue into ±100 Elo opponents across 3 drafted Bronze+ concepts.
                Winning rounds grows Logic, Efficiency, Memory, and Debugging stats.
              </p>
            </div>
          </div>

          <div className="flex flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center">
            <button
              type="button"
              disabled={neededForRanked > 0 || enqueueBusy || !userId}
              onClick={() => void handleEnqueue(false)}
              className="inline-flex cursor-pointer items-center justify-center gap-2 rounded-[2px] bg-[var(--accent)] px-5 py-3 text-xs font-medium text-[var(--accent-fg)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
            >
              {enqueueBusy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Swords className="h-4 w-4" />
              )}
              Find Ranked Match (±100 Elo)
            </button>
            <button
              type="button"
              disabled={neededForRanked > 0 || enqueueBusy || !userId}
              onClick={() => void handleEnqueue(true)}
              className="inline-flex cursor-pointer items-center justify-center gap-2 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-4 py-3 text-xs font-medium text-[var(--fg-primary)] transition-colors hover:border-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Bot className="h-4 w-4 text-[var(--accent)]" />
              Quick Duel vs. Bot
            </button>
            <button
              type="button"
              onClick={() => setDeckModalOpen(true)}
              className="inline-flex cursor-pointer items-center justify-center gap-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-4 py-3 text-xs font-medium text-[var(--fg-secondary)] transition-colors hover:border-[var(--border-strong)] hover:text-[var(--fg-primary)]"
            >
              League Cards ({eligibleCards.length}/{deck.length})
            </button>
          </div>
        </div>
      )}

      {neededForRanked > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-5 py-4">
          <div className="flex items-center gap-3 text-sm text-[var(--fg-primary)]">
            <Lock className="h-4 w-4 shrink-0 text-[var(--accent)]" />
            <span>
              Unlock <strong>{neededForRanked} more</strong> Bronze+ concept{" "}
              {neededForRanked === 1 ? "card" : "cards"} (solve at least 2
              practice questions with ≥65% BKT mastery) to enter Ranked
              Matchmaking.
            </span>
          </div>
          <Link
            href="/skill-tree"
            className="inline-flex items-center gap-1.5 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--accent)] hover:border-[var(--accent)]"
          >
            Open Skill Tree
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      )}

      {/* League Card Deck Popup */}
      <Modal
        open={deckModalOpen}
        onClose={() => setDeckModalOpen(false)}
        title="Arena league cards"
        subtitle="Master chapters through practice and ranked duels to promote each card."
        maxWidthClass="max-w-5xl"
      >
        <div className="space-y-12">
          <div>
            <div className="mb-6 flex items-baseline justify-between gap-4">
              <h3 className="text-[16px] font-medium text-[var(--fg-primary)]">
                Your deck
              </h3>
              <span className="font-mono text-[12px] tabular-nums text-[var(--fg-muted)]">
                {eligibleCards.length} active
              </span>
            </div>

            {eligibleCards.length > 0 ? (
              <div
                className={`grid grid-cols-1 gap-6 md:grid-cols-2 ${
                  eligibleCards.length >= 3 ? "lg:grid-cols-3" : ""
                }`}
              >
                {eligibleCards.map((rawCard: BattleCard, idx: number) => {
                  const card = withVariedCardStats(rawCard, idx, eligibleCards);
                  const masteryPct = Math.round(card.p_mastery * 100);
                  const nextGoal = formatNextGoal(
                    card.next_league,
                    card.next_league_requirements,
                  );

                  return (
                    <CardLeagueFrame key={card.concept_id} league={card.card_league}>
                      <div className="flex items-start justify-between gap-3">
                        <h4 className="text-[16px] font-medium leading-snug text-[var(--fg-primary)]">
                          {card.title}
                        </h4>
                        <LeagueBadge league={card.card_league} compact />
                      </div>

                      <div className="mt-4 space-y-2">
                        <div className="flex items-center justify-between text-[12px]">
                          <span className="text-[var(--fg-secondary)]">Mastery</span>
                          <span className="font-mono tabular-nums text-[var(--fg-primary)]">
                            {masteryPct}%
                          </span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-canvas)]">
                          <div
                            className="h-full rounded-full bg-[var(--accent)] transition-all duration-300"
                            style={{ width: `${Math.min(100, Math.max(2, masteryPct))}%` }}
                          />
                        </div>
                        {nextGoal && (
                          <p className="text-[12px] text-[var(--fg-muted)]">
                            {nextGoal}
                          </p>
                        )}
                      </div>

                      <div className="mt-6">
                        <CardStatGrowthBars
                          baseStats={card.base_stats}
                          effectiveStats={card.effective_stats}
                          league={card.card_league}
                          arenaWins={card.arena_wins}
                          arenaLosses={card.arena_losses}
                        />
                      </div>
                    </CardLeagueFrame>
                  );
                })}
              </div>
            ) : (
              <div className="rounded-[8px] bg-[var(--bg-surface)] p-6 text-center text-[14px] text-[var(--fg-secondary)]">
                No ranked cards unlocked yet. Practice a chapter to earn your first Bronze card.
              </div>
            )}
          </div>

          {lockedCards.length > 0 && (
            <div>
              <div className="mb-6">
                <h3 className="text-[16px] font-medium text-[var(--fg-primary)]">
                  Unranked cards
                </h3>
                <p className="mt-1 text-[14px] text-[var(--fg-secondary)]">
                  Reach 65% mastery or solve 2 practice problems in a chapter to unlock its Bronze card.
                </p>
              </div>
              <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
                {lockedCards.map((card: BattleCard) => (
                  <CardLeagueFrame
                    key={card.concept_id}
                    league="unranked"
                    locked
                    className="flex flex-col justify-between"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <h4 className="text-[16px] font-medium leading-snug text-[var(--fg-primary)]">
                          {card.title}
                        </h4>
                        <p className="mt-1 font-mono text-[12px] tabular-nums text-[var(--fg-muted)]">
                          {Math.round(card.p_mastery * 100)}% mastery
                        </p>
                      </div>
                      <span
                        aria-label="Locked"
                        className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--bg-elevated)] text-[var(--fg-muted)]"
                      >
                        <Lock className="h-3.5 w-3.5" strokeWidth={1.6} />
                      </span>
                    </div>

                    <div className="mt-6">
                      <Link
                        href={`/workspace/${encodeURIComponent(card.slug)}?stage=practice`}
                        className="inline-flex items-center gap-1.5 rounded-[6px] bg-[var(--bg-elevated)] px-3.5 py-2 text-[14px] font-medium text-[var(--fg-primary)] transition-colors hover:bg-[var(--bg-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
                      >
                        Practice to unlock
                        <ArrowRight className="h-3.5 w-3.5 text-[var(--fg-secondary)]" />
                      </Link>
                    </div>
                  </CardLeagueFrame>
                ))}
              </div>
            </div>
          )}
        </div>
      </Modal>
    </section>
  );
}
