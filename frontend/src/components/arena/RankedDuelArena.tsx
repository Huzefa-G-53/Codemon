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
  Radar,
  RefreshCw,
  Send,
  Shield,
  Sparkles,
  Swords,
  Trophy,
  X,
  XCircle,
} from "lucide-react";

import {
  CardLeagueFrame,
  LeagueBadge,
} from "@/components/cards/CardLeagueFrame";
import { CardStatGrowthBars } from "@/components/cards/CardStatGrowthBars";
import { MatchDebriefDrawer } from "@/components/arena/MatchDebriefDrawer";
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

export function RankedDuelArena({
  lobby,
  onRefreshLobby,
}: RankedDuelArenaProps) {
  const userId = lobby?.user_id ?? null;
  const userElo = lobby?.elo_rating ?? 1000;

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
  const [editorLang, setEditorLang] = useState<Language>("python");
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
      <section className="mt-6 space-y-6">
        <div
          className={`rounded-3xl border p-6 sm:p-8 shadow-2xl ${
            iWon
              ? "border-emerald-500/50 bg-gradient-to-br from-emerald-950/60 via-[#141822] to-[#0C0E14]"
              : isDraw
                ? "border-amber-500/40 bg-gradient-to-br from-amber-950/40 via-[#141822] to-[#0C0E14]"
                : "border-rose-500/40 bg-gradient-to-br from-rose-950/50 via-[#141822] to-[#0C0E14]"
          }`}
        >
          <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1 font-mono text-[11px] font-bold uppercase tracking-widest text-slate-200">
                <Trophy className="h-3.5 w-3.5 text-amber-400" />
                {isForfeit
                  ? "Opponent Disconnected — Forfeit"
                  : matchState.is_bot_match
                    ? `Calibrated Bot Duel (${matchState.bot_name ?? "Bot"})`
                    : "Ranked 1v1 Duel Complete"}
              </div>
              <h2 className="mt-3 text-3xl font-extrabold tracking-tight text-white sm:text-4xl">
                {iWon ? "Victory!" : isDraw ? "Draw Match" : "Defeat"}
              </h2>
              <p className="mt-1 text-sm text-slate-300">
                Final Score:{" "}
                <span className="font-mono font-bold text-white">
                  {isPlayer1
                    ? `${matchState.player1_score} – ${matchState.player2_score}`
                    : `${matchState.player2_score} – ${matchState.player1_score}`}
                </span>
              </p>
            </div>

            <div className="rounded-2xl border border-white/10 bg-[#0C0E14]/90 px-5 py-4 text-right">
              <div className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                Ranked Elo Update
              </div>
              <div className="mt-1 flex items-baseline justify-end gap-2 font-mono">
                <span className="text-lg text-slate-400">{eloBefore}</span>
                <ArrowRight className="h-4 w-4 text-slate-500" />
                <span className="text-3xl font-black text-white">
                  {eloAfter}
                </span>
                <span
                  className={`text-sm font-bold ${
                    eloDelta >= 0 ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  ({eloDelta >= 0 ? `+${eloDelta}` : eloDelta})
                </span>
              </div>
            </div>
          </div>

          {/* Animated League Promotion Celebration */}
          {promotedDeltas.length > 0 && (
            <motion.div
              initial={{ opacity: 0, scale: 0.96, y: 8 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              className="mt-6 rounded-2xl border border-amber-400/60 bg-gradient-to-r from-amber-500/20 via-sky-500/15 to-purple-500/20 p-4"
            >
              <div className="flex flex-wrap items-center gap-3">
                <Crown className="h-6 w-6 text-amber-300 shrink-0" />
                <div>
                  <div className="text-sm font-extrabold text-amber-200">
                    Card League Promotion Unlocked!
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-200">
                    {promotedDeltas.map((d) => (
                      <span
                        key={d.round_number}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-slate-950/60 px-2.5 py-1 border border-white/10"
                      >
                        <span className="font-semibold">{d.concept_slug}</span>
                        <LeagueBadge league={d.previous_league} compact />
                        <ArrowRight className="h-3 w-3 text-amber-300" />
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
            <div className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-3">
              {settlement.round_deltas.map((delta) => (
                <CardLeagueFrame
                  key={delta.round_number}
                  league={delta.new_league}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-bold text-slate-400">
                      ROUND {delta.round_number}
                    </span>
                    <LeagueBadge league={delta.new_league} compact />
                  </div>
                  <div className="mt-1.5 text-sm font-bold text-white truncate">
                    {delta.concept_slug}
                  </div>
                  <div className="mt-3 space-y-1.5 text-xs">
                    <div className="flex items-center justify-between text-slate-300">
                      <span>BKT Mastery</span>
                      <span className="font-mono font-semibold text-white">
                        {Math.round(delta.p_mastery_before * 100)}% →{" "}
                        {Math.round(delta.p_mastery_after * 100)}%
                      </span>
                    </div>
                    {delta.stat_increased ? (
                      <div className="inline-flex items-center gap-1.5 rounded-md bg-emerald-500/15 border border-emerald-500/35 px-2 py-0.5 text-[11px] font-bold text-emerald-300">
                        <Sparkles className="h-3 w-3" />
                        +1 {delta.stat_increased.toUpperCase()} Earned
                      </div>
                    ) : delta.bot_cap_reached ? (
                      <div className="inline-flex items-center gap-1 rounded-md bg-sky-500/15 border border-sky-500/30 px-2 py-0.5 text-[10px] font-semibold text-sky-300">
                        Daily bot progression cap reached
                      </div>
                    ) : (
                      <div className="text-[11px] text-slate-400">
                        No stat gain this round
                      </div>
                    )}
                  </div>
                </CardLeagueFrame>
              ))}
            </div>
          )}

          {/* Post-Exam Teacher Debrief (Kokoro Voice + Whiteboard Breakdown) */}
          <MatchDebriefDrawer matchId={matchState.match_id} />

          <div className="mt-6 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => {
                handleResetToLobby();
                void handleEnqueue(Boolean(matchState.is_bot_match));
              }}
              className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-[#E04F33] px-5 py-2.5 text-sm font-bold text-white hover:bg-[#C94126]"
            >
              <RefreshCw className="h-4 w-4" />
              Queue Again
            </button>
            <button
              type="button"
              onClick={handleResetToLobby}
              className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-[#272E42] bg-[#0C0E14] px-5 py-2.5 text-sm font-semibold text-slate-200 hover:bg-[#1B2130]"
            >
              Back to Deck
            </button>
          </div>
        </div>
      </section>
    );
  }

  // =========================================================================
  // VIEW 2: 3-ROUND LIVE DUEL WORKSPACE
  // =========================================================================
  if (matchState && activeRound) {
    const timerUrgent = secondsLeft < 10;
    const timerWarn = secondsLeft >= 10 && secondsLeft < 20;

    return (
      <section className="mt-6 space-y-4">
        {/* 2.5s Round Transition Banner */}
        <AnimatePresence>
          {transitionBanner && (
            <motion.div
              initial={{ opacity: 0, y: -12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -12 }}
              className="rounded-2xl border border-amber-400/60 bg-gradient-to-r from-amber-500/20 via-[#141822] to-sky-500/20 px-5 py-3.5 flex items-center justify-between"
            >
              <div className="flex items-center gap-3">
                <Swords className="h-5 w-5 text-amber-300" />
                <div>
                  <div className="text-xs font-mono uppercase tracking-wider text-amber-300">
                    Round {transitionBanner.completedRound} Resolved
                  </div>
                  <div className="text-sm font-bold text-white">
                    Advancing to Round {transitionBanner.nextRound}:{" "}
                    {transitionBanner.conceptTitle}
                  </div>
                </div>
              </div>
              <span className="font-mono text-xs text-slate-300">
                v{matchState.state_version}
              </span>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Top Match HUD: 3-Round Scoreboard + Server Countdown + Opponent Pill */}
        <div className="rounded-2xl border border-[#272E42] bg-[#141822] p-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-2">
            {matchState.rounds.map((r) => {
              const isCurr = r.round_number === matchState.current_round;
              const won = Boolean(userId && r.round_winner_id === userId);
              const resolved = r.round_winner_id !== null || r.round_number < matchState.current_round;
              return (
                <div
                  key={r.round_number}
                  className={`flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs font-semibold ${
                    isCurr
                      ? "border-amber-400/70 bg-amber-500/15 text-amber-200"
                      : resolved
                        ? won
                          ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                          : "border-rose-500/40 bg-rose-500/10 text-rose-300"
                        : "border-[#272E42] bg-[#0C0E14] text-slate-400"
                  }`}
                >
                  <span className="font-mono">R{r.round_number}</span>
                  <span className="max-w-[130px] truncate">{r.concept_slug}</span>
                  {resolved &&
                    (won ? (
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                    ) : (
                      <XCircle className="h-3.5 w-3.5 text-rose-400" />
                    ))}
                </div>
              );
            })}
          </div>

          <div className="flex items-center gap-3">
            {/* Opponent Status Pill */}
            <div className="inline-flex items-center gap-2 rounded-full border border-sky-500/35 bg-sky-500/10 px-3 py-1 text-xs font-semibold text-sky-200">
              {matchState.is_bot_match ? (
                <Bot className="h-3.5 w-3.5 text-sky-300" />
              ) : (
                <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
              )}
              <span>{matchState.opponent_status}</span>
            </div>

            {/* Server-Calibrated Countdown Timer */}
            <div
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-1.5 font-mono text-sm font-black tabular-nums ${
                timerUrgent
                  ? "border-rose-500 bg-rose-500/20 text-rose-200 animate-pulse"
                  : timerWarn
                    ? "border-amber-400 bg-amber-500/20 text-amber-200"
                    : "border-[#272E42] bg-[#0C0E14] text-white"
              }`}
            >
              <Clock className="h-4 w-4" />
              {secondsLeft}s
            </div>
          </div>
        </div>

        {errorMsg && (
          <div className="flex items-center justify-between rounded-xl border border-rose-500/40 bg-rose-950/60 px-4 py-2.5 text-xs text-rose-200">
            <span className="inline-flex items-center gap-2">
              <AlertTriangle className="h-4 w-4" />
              {errorMsg}
            </span>
            <button
              type="button"
              onClick={() => setErrorMsg(null)}
              className="cursor-pointer text-rose-200 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        )}

        {/* Main Split Duel Workspace */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Problem Brief & Sample I/O */}
          <div className="lg:col-span-5 rounded-2xl border border-[#272E42] bg-[#141822] p-5 flex flex-col justify-between space-y-4">
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="font-mono text-[11px] font-bold uppercase tracking-wider text-amber-300">
                  Round {activeRound.round_number} of 3 · {activeRound.concept_slug}
                </span>
                <span className="font-mono text-xs text-slate-400">
                  Score:{" "}
                  <strong className="text-white">
                    {isPlayer1
                      ? `${matchState.player1_score} - ${matchState.player2_score}`
                      : `${matchState.player2_score} - ${matchState.player1_score}`}
                  </strong>
                </span>
              </div>

              {matchState.is_bot_match && activeRound.calibration_reason && (
                <div className="inline-flex items-center gap-1.5 rounded-full border border-indigo-400/35 bg-indigo-500/15 px-3 py-1 font-mono text-[10px] font-semibold text-indigo-200">
                  <Sparkles className="h-3 w-3 text-indigo-300" />
                  {activeRound.calibration_reason}
                </div>
              )}

              <h3 className="text-xl font-extrabold text-white">
                {activeRound.title}
              </h3>
              <p className="text-sm leading-relaxed text-slate-300 whitespace-pre-line">
                {activeRound.prompt}
              </p>

              <div className="grid grid-cols-1 gap-2.5 pt-2 sm:grid-cols-2">
                <div className="rounded-xl border border-[#272E42] bg-[#0C0E14] p-3">
                  <div className="font-mono text-[10px] font-bold uppercase text-slate-400">
                    Sample Input
                  </div>
                  <pre className="mt-1 font-mono text-xs text-slate-200 whitespace-pre-wrap">
                    {activeRound.sample_input || "(empty)"}
                  </pre>
                </div>
                <div className="rounded-xl border border-[#272E42] bg-[#0C0E14] p-3">
                  <div className="font-mono text-[10px] font-bold uppercase text-slate-400">
                    Expected Output
                  </div>
                  <pre className="mt-1 font-mono text-xs text-emerald-300 whitespace-pre-wrap">
                    {activeRound.expected_output}
                  </pre>
                </div>
              </div>
            </div>

            {/* Sample Test / Submit Feedback */}
            <div className="space-y-2">
              {sampleOutput && (
                <div
                  className={`rounded-xl border p-3 font-mono text-xs ${
                    sampleOutput.passed
                      ? "border-emerald-500/40 bg-emerald-950/40 text-emerald-200"
                      : "border-rose-500/40 bg-rose-950/40 text-rose-200"
                  }`}
                >
                  <div className="font-bold">
                    {sampleOutput.passed
                      ? "Sample Test Passed"
                      : `Sample Test Failed (exit ${sampleOutput.exitCode})`}
                  </div>
                  {sampleOutput.stdout && (
                    <pre className="mt-1 whitespace-pre-wrap text-slate-200">
                      stdout: {sampleOutput.stdout}
                    </pre>
                  )}
                  {sampleOutput.stderr && (
                    <pre className="mt-1 whitespace-pre-wrap text-rose-300">
                      stderr: {sampleOutput.stderr}
                    </pre>
                  )}
                </div>
              )}

              {roundSubmitFeedback && (
                <div className="rounded-xl border border-sky-500/40 bg-sky-950/40 px-3.5 py-2.5 text-xs font-semibold text-sky-200">
                  {roundSubmitFeedback}
                </div>
              )}
            </div>
          </div>

          {/* Monaco Code Editor + Actions */}
          <div className="lg:col-span-7 rounded-2xl border border-[#272E42] bg-[#141822] overflow-hidden flex flex-col">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#272E42] bg-[#0C0E14] px-4 py-2.5">
              <div className="flex items-center gap-2">
                {(["c", "cpp", "java", "python"] as Language[]).map((lang) => (
                  <button
                    key={lang}
                    type="button"
                    disabled={myAlreadySubmitted}
                    onClick={() => setEditorLang(lang)}
                    className={`cursor-pointer rounded-lg px-2.5 py-1 font-mono text-xs font-bold transition-colors ${
                      editorLang === lang
                        ? "bg-[#E04F33] text-white"
                        : "bg-[#141822] text-slate-400 hover:text-white"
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
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#272E42] bg-[#141822] px-3 py-1.5 text-xs font-bold text-slate-200 hover:bg-[#1B2130] disabled:opacity-50"
                >
                  {runningSample ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Play className="h-3.5 w-3.5 text-emerald-400" />
                  )}
                  Run Sample Tests
                </button>
                <button
                  type="button"
                  disabled={submittingRound || myAlreadySubmitted}
                  onClick={() => void handleSubmitRound()}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-1.5 text-xs font-bold text-white hover:bg-emerald-500 disabled:opacity-50"
                >
                  {submittingRound ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Send className="h-3.5 w-3.5" />
                  )}
                  {myAlreadySubmitted
                    ? "Submitted — Waiting..."
                    : "Submit Round Patch"}
                </button>
              </div>
            </div>

            <div className="h-[420px] w-full">
              <Editor
                height="100%"
                language={MONACO_LANG[editorLang]}
                theme="vs-dark"
                value={editorCode}
                onChange={(val) => setEditorCode(val ?? "")}
                options={{
                  readOnly: myAlreadySubmitted,
                  minimap: { enabled: false },
                  fontSize: 13,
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
        <div className="flex items-center justify-between rounded-xl border border-rose-500/40 bg-rose-950/60 px-4 py-3 text-xs text-rose-200">
          <span className="inline-flex items-center gap-2">
            <AlertTriangle className="h-4 w-4" />
            {errorMsg}
          </span>
          <button
            type="button"
            onClick={() => setErrorMsg(null)}
            className="cursor-pointer text-rose-200 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Targeted Bot Drill Banner when deep-linked from Teacher Prescription */}
      {!isQueued && (focusConceptSlug || focusSkillTag) && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-indigo-400/50 bg-indigo-950/50 px-5 py-4">
          <div className="flex items-center gap-3">
            <Bot className="h-5 w-5 shrink-0 text-indigo-300" />
            <div>
              <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-indigo-300">
                Targeted Bot Drill Calibrated
              </div>
              <p className="text-sm font-bold text-white">
                Round 1 locked to{" "}
                <span className="font-mono text-indigo-200">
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
              className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-indigo-500 px-4 py-2 text-xs font-bold text-white hover:bg-indigo-400 disabled:opacity-45"
            >
              <Swords className="h-3.5 w-3.5" />
              Launch Calibrated Bot Drill
            </button>
            <button
              type="button"
              onClick={() => {
                setFocusConceptSlug(null);
                setFocusSkillTag(null);
              }}
              aria-label="Clear targeted bot drill"
              className="cursor-pointer rounded-lg border border-indigo-400/30 p-1.5 text-indigo-200 hover:bg-indigo-500/20"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Matchmaking Control Card or Active Radar */}
      {isQueued ? (
        <div className="rounded-3xl border border-sky-500/40 bg-gradient-to-br from-sky-950/40 via-[#141822] to-[#0C0E14] p-8 text-center">
          <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full border border-sky-400/50 bg-sky-500/15 animate-pulse">
            <Radar className="h-8 w-8 text-sky-300 animate-spin" />
          </div>
          <h2 className="mt-4 text-2xl font-extrabold text-white">
            Searching Ranked Pool (±100 Elo)
          </h2>
          <p className="mt-1.5 text-sm text-slate-300">
            Matching players between{" "}
            <span className="font-mono font-bold text-sky-300">
              {Math.max(100, userElo - 100)} – {userElo + 100} Elo
            </span>{" "}
            sharing at least 3 Bronze+ concepts.
          </p>
          <div className="mt-4 inline-flex items-center gap-3 rounded-xl border border-[#272E42] bg-[#0C0E14] px-4 py-2 font-mono text-xs text-slate-200">
            <span>Elapsed: {queueWaitSec}s</span>
            <span className="text-slate-600">|</span>
            <span className="text-amber-300">
              {queueWaitSec < 10
                ? `Calibrated bot fallback in ${10 - queueWaitSec}s`
                : "Assigning calibrated opponent..."}
            </span>
          </div>
          <div className="mt-6">
            <button
              type="button"
              onClick={() => void handleCancelQueue()}
              className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-rose-500/40 bg-rose-950/50 px-5 py-2.5 text-xs font-bold text-rose-200 hover:bg-rose-900/60"
            >
              <X className="h-4 w-4" />
              Cancel Queue
            </button>
          </div>
        </div>
      ) : (
        <div className="rounded-3xl border border-[#272E42] bg-[#141822] p-6 sm:p-7 flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-amber-400/35 bg-amber-500/10 px-3 py-1 font-mono text-[11px] font-bold uppercase tracking-wider text-amber-300">
              <Shield className="h-3.5 w-3.5" />
              3-Round Ranked Concept Duels
            </div>
            <h2 className="mt-2.5 text-2xl font-extrabold text-white">
              {eligibleCards.length} Arena-Eligible Cards ·{" "}
              <span className="font-mono text-amber-300">{userElo} Elo</span>
            </h2>
            <p className="mt-1 text-sm text-slate-400 max-w-xl">
              Queue into ±100 Elo opponents across 3 drafted Bronze+ concepts.
              Winning rounds grows your card&apos;s Logic, Efficiency, Memory,
              or Debugging stats and advances its League tier.
            </p>
          </div>

          <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center">
            <button
              type="button"
              disabled={neededForRanked > 0 || enqueueBusy || !userId}
              onClick={() => void handleEnqueue(false)}
              className="inline-flex cursor-pointer items-center justify-center gap-2 rounded-xl bg-[#E04F33] px-5 py-3 text-sm font-bold text-white shadow-lg transition-all hover:bg-[#C94126] disabled:cursor-not-allowed disabled:opacity-45"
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
              className="inline-flex cursor-pointer items-center justify-center gap-2 rounded-xl border border-sky-500/40 bg-sky-500/15 px-4 py-3 text-sm font-bold text-sky-200 transition-all hover:bg-sky-500/25 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Bot className="h-4 w-4" />
              Quick Duel vs. Calibrated Bot
            </button>
          </div>
        </div>
      )}

      {neededForRanked > 0 && (
        <div className="rounded-2xl border border-amber-500/40 bg-amber-950/30 px-5 py-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 text-sm text-amber-200">
            <Lock className="h-4 w-4 shrink-0 text-amber-400" />
            <span>
              Unlock <strong>{neededForRanked} more</strong> Bronze+ concept{" "}
              {neededForRanked === 1 ? "card" : "cards"} (solve at least 2
              practice questions with ≥65% BKT mastery) to enter Ranked
              Matchmaking.
            </span>
          </div>
          <Link
            href="/skill-tree"
            className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500/20 border border-amber-400/50 px-3 py-1.5 text-xs font-bold text-amber-200 hover:bg-amber-500/30"
          >
            Open Skill Tree
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      )}

      {/* Eligible Bronze+ Deck */}
      <div>
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-extrabold uppercase tracking-wider text-slate-200">
            Arena-Eligible Deck ({eligibleCards.length})
          </h3>
          <span className="font-mono text-xs text-slate-400">
            Bronze → Silver → Gold → Diamond
          </span>
        </div>

        {eligibleCards.length > 0 ? (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {eligibleCards.map((card: BattleCard) => (
              <CardLeagueFrame key={card.concept_id} league={card.card_league}>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h4 className="text-sm font-extrabold text-white">
                      {card.title}
                    </h4>
                    <p className="font-mono text-[11px] text-slate-400">
                      Mastery {Math.round(card.p_mastery * 100)}%
                    </p>
                  </div>
                  <LeagueBadge league={card.card_league} compact />
                </div>

                <div className="mt-3">
                  <CardStatGrowthBars
                    baseStats={card.base_stats}
                    effectiveStats={card.effective_stats}
                    league={card.card_league}
                    nextLeague={card.next_league}
                    nextLeagueRequirements={card.next_league_requirements}
                    arenaWins={card.arena_wins}
                    arenaLosses={card.arena_losses}
                  />
                </div>
              </CardLeagueFrame>
            ))}
          </div>
        ) : (
          <div className="rounded-2xl border border-[#272E42] bg-[#141822]/60 p-6 text-center text-sm text-slate-400">
            No Bronze+ cards yet. Complete Practice Mode problems to promote
            your first 3 concept cards to Bronze!
          </div>
        )}
      </div>

      {/* Locked Unranked Cards */}
      {lockedCards.length > 0 && (
        <div>
          <h3 className="mb-3 text-sm font-extrabold uppercase tracking-wider text-slate-400">
            Unranked Cards — Practice to Unlock ({lockedCards.length})
          </h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {lockedCards.map((card: BattleCard) => (
              <CardLeagueFrame
                key={card.concept_id}
                league="unranked"
                locked
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h4 className="text-sm font-bold text-slate-200">
                      {card.title}
                    </h4>
                    <p className="mt-0.5 font-mono text-[11px] text-slate-400">
                      Mastery {Math.round(card.p_mastery * 100)}% · Needs Bronze
                    </p>
                  </div>
                  <LeagueBadge league="unranked" compact />
                </div>
                {card.next_league_requirements && (
                  <p className="mt-2 text-[11px] text-slate-400">
                    {card.next_league_requirements}
                  </p>
                )}
                <div className="mt-3">
                  <Link
                    href={`/workspace/${encodeURIComponent(card.slug)}?stage=practice`}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#272E42] bg-[#0C0E14] px-3 py-1.5 text-xs font-bold text-amber-300 hover:border-amber-400/50"
                  >
                    Practice to Unlock
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </CardLeagueFrame>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
