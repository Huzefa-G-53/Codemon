"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import Editor, { type OnMount } from "@monaco-editor/react";
import { AnimatePresence, motion } from "motion/react";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  Clock,
  Copy,
  Flag,
  Flame,
  Loader2,
  RotateCcw,
  Shield,
  Sparkles,
  Swords,
  Terminal,
  Trophy,
  Users,
  X,
  Zap,
} from "lucide-react";
import { DsaPracticeSection } from "@/components/arena/DsaPracticeSection";
import { FifaConceptCard } from "@/components/arena/FifaConceptCard";
import { RankedDuelArena } from "@/components/arena/RankedDuelArena";
import { InViewReveal } from "@/components/primitives/InViewReveal";
import { NumberTicker } from "@/components/primitives/NumberTicker";
import { SlidingTabs } from "@/components/primitives/SlidingTabs";
import { AppNavbar } from "@/components/ui/AppNavbar";
import {
  answerPvpChallenge,
  checkHealth,
  createPvpRoom,
  drawBattleCard,
  fetchBattleLeaderboard,
  fetchBattleLobby,
  fetchDemoUser,
  fetchPvpRoom,
  fetchSkillTree,
  joinPvpRoom,
  playPvpCard,
  postPvpSeatStatus,
  resolveBattleTurn,
  startBattle,
  subscribePvpEvents,
} from "@/lib/api";
import type {
  ActiveChallenge,
  BattleCard,
  BattleLobbyResponse,
  BattleState,
  BattleTurnResponse,
  LeaderboardEntry,
  PvpRoomResponse,
  PvpSeatStatus,
  SynergyBonus,
} from "@/types/battle";
import type { ConceptType, Language } from "@/types/workspace";

type ArenaMode = "ranked" | "boss" | "pvp" | "blitz" | "leaderboard";

const ARENA_LANG_LABELS: Record<Language, string> = {
  c: "C17",
  cpp: "C++20",
  java: "Java 17",
  python: "Python",
};

const ARENA_MONACO_LANG: Record<Language, string> = {
  c: "c",
  cpp: "cpp",
  java: "java",
  python: "python",
};

const PVP_ACTIVE_ROOM_KEY = "codemon:pvp:active_room";
const PVP_SEAT_PREFIX = "codemon:pvp:seat:";

const SPECIALTY_TARGET_SLUGS: Record<ConceptType, string[]> = {
  foundational_logic: ["variables-control-flow", "functions-call-stack"],
  memory_and_pointers: ["arrays-memory-layout", "pointers-references"],
  recursive_abstraction: ["recursion-base-cases"],
  pointer_data_structures: ["singly-linked-lists"],
};

function isSpecialtyCounter(
  conceptSlug: string,
  bossSpecialty?: ConceptType,
): boolean {
  if (!bossSpecialty) return false;
  return (SPECIALTY_TARGET_SLUGS[bossSpecialty] ?? []).includes(conceptSlug);
}

const PREREQ_SYNERGY_PAIRS: Array<[string, string]> = [
  ["variables-control-flow", "functions-call-stack"],
  ["functions-call-stack", "recursion-base-cases"],
  ["arrays-memory-layout", "pointers-references"],
  ["pointers-references", "singly-linked-lists"],
];

function computeLoadoutSynergies(slugs: string[]): SynergyBonus[] {
  const set = new Set(slugs);
  const out: SynergyBonus[] = [];
  if (
    set.has("pointers-references") &&
    set.has("arrays-memory-layout") &&
    set.has("singly-linked-lists")
  ) {
    out.push({
      id: "memory_triad",
      name: "Memory Triad",
      description: "Halves boss damage on null_deref or out_of_bounds faults.",
      bonus_type: "shield",
      value: 0.5,
    });
  }
  if (
    set.has("variables-control-flow") &&
    set.has("functions-call-stack") &&
    set.has("recursion-base-cases")
  ) {
    out.push({
      id: "call_stack_architect",
      name: "Call-Stack Architect",
      description: "Upgrades Speed Crit multiplier from 1.35x to 1.50x.",
      bonus_type: "crit",
      value: 1.5,
    });
  }
  if (PREREQ_SYNERGY_PAIRS.some(([a, b]) => set.has(a) && set.has(b))) {
    out.push({
      id: "pointer_chain",
      name: "Pointer Chain",
      description: "+3 flat damage on every passing patch.",
      bonus_type: "flat_damage",
      value: 3,
    });
  }
  return out;
}

function modifierPillClass(mod: string): string {
  if (mod.includes("Specialty")) {
    return "border-[#F59E0B]/50 bg-[#F59E0B]/15 text-[#FCD34D]";
  }
  if (mod.includes("Crit")) {
    return "border-[#E04F33]/50 bg-[#E04F33]/20 text-[#FCA5A5]";
  }
  if (mod.includes("Clean Compile")) {
    return "border-[#22C55E]/50 bg-[#22C55E]/15 text-[#86EFAC]";
  }
  if (mod.includes("Memory Shield")) {
    return "border-[#60A5FA]/50 bg-[#1D4ED8]/25 text-[#BAE6FD]";
  }
  return "border-[#475569] bg-[#1E293B] text-[#E2E8F0]";
}

function savePvpSession(
  roomCode: string,
  seat: "host" | "guest",
  seatToken: string,
): void {
  if (typeof window === "undefined" || !seatToken) return;
  try {
    window.sessionStorage.setItem(PVP_ACTIVE_ROOM_KEY, roomCode);
    window.sessionStorage.setItem(
      `${PVP_SEAT_PREFIX}${roomCode}`,
      JSON.stringify({ seat, seatToken }),
    );
  } catch {
    // Ignore storage errors
  }
}

function readPvpSession(
  roomCode: string,
): { seat: "host" | "guest"; seatToken: string } | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(`${PVP_SEAT_PREFIX}${roomCode}`);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as {
      seat?: "host" | "guest";
      seatToken?: string;
    };
    if (
      (parsed.seat === "host" || parsed.seat === "guest") &&
      typeof parsed.seatToken === "string" &&
      parsed.seatToken.length > 0
    ) {
      return { seat: parsed.seat, seatToken: parsed.seatToken };
    }
    return null;
  } catch {
    return null;
  }
}

function clearPvpSession(roomCode?: string): void {
  if (typeof window === "undefined") return;
  try {
    const target =
      roomCode || window.sessionStorage.getItem(PVP_ACTIVE_ROOM_KEY) || "";
    window.sessionStorage.removeItem(PVP_ACTIVE_ROOM_KEY);
    if (target) {
      window.sessionStorage.removeItem(`${PVP_SEAT_PREFIX}${target}`);
    }
  } catch {
    // Ignore storage errors
  }
}

interface TurnLogEntry {
  turn: number;
  cardTitle: string;
  passed: boolean;
  damageToBoss: number;
  damageToPlayer: number;
  modifiers: string[];
  errorTag: string | null;
}

interface CodePatchModalProps {
  headerLabel: string;
  title: string;
  prompt: string;
  language: Language;
  sampleInput: string;
  expectedOutput: string;
  code: string;
  onChangeCode: (next: string) => void;
  onResetCode: () => void;
  onSubmit: () => void;
  onForfeitTurn: () => void;
  onMinimize: () => void;
  busy: boolean;
  untimed: boolean;
  timeLeft: number;
  timeLimitSeconds: number;
  accentColor: string;
}

function CodePatchModal({
  headerLabel,
  title,
  prompt,
  language,
  sampleInput,
  expectedOutput,
  code,
  onChangeCode,
  onResetCode,
  onSubmit,
  onForfeitTurn,
  onMinimize,
  busy,
  untimed,
  timeLeft,
  timeLimitSeconds,
  accentColor,
}: CodePatchModalProps) {
  const [confirmForfeitTurn, setConfirmForfeitTurn] = useState(false);
  const submitRef = useRef(onSubmit);

  useEffect(() => {
    submitRef.current = onSubmit;
  }, [onSubmit]);

  useEffect(() => {
    if (!confirmForfeitTurn) return;
    const t = window.setTimeout(() => setConfirmForfeitTurn(false), 3000);
    return () => window.clearTimeout(t);
  }, [confirmForfeitTurn]);

  const timerColor =
    timeLeft > 15 ? "#60A5FA" : timeLeft > 7 ? "#F59E0B" : "#EF4444";

  const handleMount: OnMount = (editor, monaco) => {
    editor.addAction({
      id: "codemon-arena-strike",
      label: "Compile & Strike",
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter],
      run: () => {
        submitRef.current();
      },
    });
    editor.focus();
  };

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs"
    >
      <motion.div
        role="dialog"
        aria-modal="true"
        aria-label={`Code-Patch Challenge: ${title}`}
        initial={{ opacity: 0, scale: 0.96, y: 12 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        exit={{ opacity: 0, scale: 0.96, y: 12 }}
        className="flex max-h-[92vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-[#272E42] bg-[#141822] text-white shadow-2xl"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-[#272E42] px-6 py-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className="font-mono text-[10px] font-bold uppercase tracking-wider"
                style={{ color: accentColor }}
              >
                {headerLabel}
              </span>
              <span className="rounded bg-[#0C0E14] px-2 py-0.5 font-mono text-[10px] font-bold uppercase text-[#94A3B8]">
                {ARENA_LANG_LABELS[language] ?? language}
              </span>
            </div>
            <h3 className="mt-1 text-base font-extrabold text-white">
              {title}
            </h3>
            <p className="mt-0.5 text-xs leading-relaxed text-[#CBD5E1]">
              {prompt}
            </p>
          </div>

          <div className="flex shrink-0 items-center gap-3">
            <div
              className="flex items-center gap-1.5 font-mono text-lg font-black tabular-nums"
              style={{ color: untimed ? "#60A5FA" : timerColor }}
            >
              <Clock className="h-4 w-4" />
              {untimed ? "Untimed" : `${timeLeft.toFixed(1)}s`}
            </div>
            <button
              type="button"
              onClick={onMinimize}
              aria-label="Minimize challenge modal"
              className="cursor-pointer rounded-lg border border-[#272E42] bg-[#0C0E14] p-1.5 text-[#94A3B8] hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Countdown Progress Bar */}
        {!untimed && (
          <div className="h-1.5 w-full shrink-0 bg-[#0C0E14]">
            <div
              className="h-full transition-all duration-100"
              style={{
                width: `${Math.max(0, (timeLeft / Math.max(1, timeLimitSeconds)) * 100)}%`,
                backgroundColor: timerColor,
              }}
            />
          </div>
        )}

        {/* Sample Input -> Expected Output Strip */}
        <div className="grid shrink-0 grid-cols-1 gap-2 border-b border-[#272E42] bg-[#0C0E14] px-6 py-2.5 font-mono text-[11px] sm:grid-cols-2">
          <div className="flex items-start gap-2">
            <span className="shrink-0 font-bold uppercase tracking-wider text-[#94A3B8]">
              Sample Input:
            </span>
            <span className="break-all text-[#E2E8F0]">
              {sampleInput.trim() ? JSON.stringify(sampleInput.trim()) : "(none)"}
            </span>
          </div>
          <div className="flex items-start gap-2">
            <span className="shrink-0 font-bold uppercase tracking-wider text-[#4ADE80]">
              Expected Output:
            </span>
            <span className="break-all font-semibold text-[#BBF7D0]">
              {JSON.stringify(expectedOutput.trim())}
            </span>
          </div>
        </div>

        {/* Embedded Monaco Code-Patch Island */}
        <div className="min-h-[260px] flex-1 bg-[#16181D]">
          <Editor
            height="280px"
            theme="vs-dark"
            language={ARENA_MONACO_LANG[language] ?? language}
            value={code}
            onChange={(v) => onChangeCode(v ?? "")}
            onMount={handleMount}
            options={{
              lineNumbers: "on",
              minimap: { enabled: false },
              fontSize: 13,
              automaticLayout: true,
              scrollBeyondLastLine: false,
              tabSize: language === "python" ? 4 : 2,
              padding: { top: 10, bottom: 10 },
            }}
          />
        </div>

        {/* Action Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#272E42] bg-[#141822] px-6 py-3.5">
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={onResetCode}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#272E42] bg-[#0C0E14] px-3 py-2 text-xs font-semibold text-[#CBD5E1] transition-colors hover:border-[#475569] hover:text-white disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset Code
            </button>

            <button
              type="button"
              disabled={busy}
              onClick={() => {
                if (!confirmForfeitTurn) {
                  setConfirmForfeitTurn(true);
                  return;
                }
                setConfirmForfeitTurn(false);
                onForfeitTurn();
              }}
              className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition-colors disabled:opacity-50 ${
                confirmForfeitTurn
                  ? "border-[#EF4444] bg-[#7F1D1D] text-white"
                  : "border-[#272E42] bg-[#0C0E14] text-[#94A3B8] hover:text-[#FECACA]"
              }`}
            >
              <Flag className="h-3.5 w-3.5" />
              {confirmForfeitTurn ? "Confirm Forfeit?" : "Forfeit Turn"}
            </button>
          </div>

          <button
            type="button"
            disabled={busy || !code.trim()}
            onClick={onSubmit}
            className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-[#E04F33] px-5 py-2.5 text-xs font-extrabold text-white transition-colors hover:bg-[#C94126] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Terminal className="h-4 w-4" />
            )}
            Compile &amp; Strike
            <kbd className="rounded bg-black/25 px-1.5 py-0.5 font-mono text-[10px]">
              ⌘↵
            </kbd>
          </button>
        </div>
      </motion.div>
    </motion.div>
  );
}

export default function BossArenaPage() {
  const [arenaSection, setArenaSection] = useState<"duels" | "dsa">("duels");
  const [arenaMode, setArenaMode] = useState<ArenaMode>("ranked");
  const [untimedMode, setUntimedMode] = useState(false);
  const [sandboxReady, setSandboxReady] = useState<boolean | null>(null);
  const [lobby, setLobby] = useState<BattleLobbyResponse | null>(null);
  const [calibrationBySlug, setCalibrationBySlug] = useState<
    Record<string, { needsCalibration: boolean; daysIdle: number | null }>
  >({});
  const [leaderboard, setLeaderboard] = useState<LeaderboardEntry[] | null>(
    null,
  );

  // Solo Boss State
  const [battle, setBattle] = useState<BattleState | null>(null);
  const [activeChallenge, setActiveChallenge] =
    useState<ActiveChallenge | null>(null);
  const [soloCode, setSoloCode] = useState<string>("");
  const [challengeModalOpen, setChallengeModalOpen] = useState(false);
  const [activeCardTitle, setActiveCardTitle] = useState<string>("");
  const [lastTurn, setLastTurn] = useState<BattleTurnResponse | null>(null);
  const [turnLog, setTurnLog] = useState<TurnLogEntry[]>([]);
  const [timeLeft, setTimeLeft] = useState<number>(45);
  const [confirmForfeit, setConfirmForfeit] = useState(false);

  // PvP Friend Room State
  const [pvpRoom, setPvpRoom] = useState<PvpRoomResponse | null>(null);
  const [pvpSeat, setPvpSeat] = useState<"host" | "guest">("host");
  const [pvpSeatToken, setPvpSeatToken] = useState<string>("");
  const [pvpCode, setPvpCode] = useState<string>("");
  const [joinCodeInput, setJoinCodeInput] = useState("");
  const [guestNameInput, setGuestNameInput] = useState("");
  const [pvpTimeLeft, setPvpTimeLeft] = useState<number>(45);
  const [copiedRoomCode, setCopiedRoomCode] = useState(false);
  const [confirmLeavePvp, setConfirmLeavePvp] = useState(false);
  const [pvpModalDismissed, setPvpModalDismissed] = useState(false);
  const [selectedLoadout, setSelectedLoadout] = useState<string[]>([]);
  const [opponentStatus, setOpponentStatus] = useState<PvpSeatStatus | null>(
    null,
  );
  const [pvpRemediationUrl, setPvpRemediationUrl] = useState<string | null>(
    null,
  );

  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const autoSubmittedRef = useRef(false);
  const pvpAutoSubmittedRef = useRef(false);
  const soloCodeRef = useRef("");
  const pvpCodeRef = useRef("");
  const lastPvpChallengeIdRef = useRef<string | null>(null);
  const lastEditPulseRef = useRef<number>(0);

  const effectiveUntimed = arenaMode === "boss" && untimedMode;
  const activeLoadoutSynergies = computeLoadoutSynergies(selectedLoadout);

  const toggleLoadoutCard = useCallback((slug: string) => {
    setSelectedLoadout((prev) => {
      if (prev.includes(slug)) {
        return prev.length > 1 ? prev.filter((s) => s !== slug) : prev;
      }
      if (prev.length >= 3) {
        return [...prev.slice(1), slug];
      }
      return [...prev, slug];
    });
  }, []);

  const updateSoloCode = useCallback((val: string) => {
    soloCodeRef.current = val;
    setSoloCode(val);
  }, []);

  const updatePvpCode = useCallback(
    (val: string) => {
      pvpCodeRef.current = val;
      setPvpCode(val);
      if (
        pvpRoom &&
        pvpRoom.round_phase === "CHALLENGE" &&
        pvpSeatToken &&
        Date.now() - lastEditPulseRef.current > 2500
      ) {
        lastEditPulseRef.current = Date.now();
        void postPvpSeatStatus(
          pvpRoom.room_code,
          pvpSeatToken,
          "editing",
          pvpSeat,
        );
      }
    },
    [pvpRoom, pvpSeat, pvpSeatToken],
  );

  const refreshLobby = useCallback(async () => {
    try {
      const user = await fetchDemoUser();
      const [data, board] = await Promise.all([
        fetchBattleLobby(user.id),
        fetchBattleLeaderboard().catch(() => null),
      ]);
      setLobby(data);
      if (board) setLeaderboard(board);
    } catch {
      // Ignore refresh errors
    }
  }, []);

  // Initial load + restore persisted PvP room session if active
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [healthRes, user] = await Promise.all([
          checkHealth().catch(() => null),
          fetchDemoUser(),
        ]);
        if (!active) return;
        setSandboxReady(
          healthRes
            ? healthRes.status === "ok" &&
                healthRes.postgres === "connected" &&
                healthRes.redis === "connected"
            : false,
        );
        const [data, board, skillTree] = await Promise.all([
          fetchBattleLobby(user.id),
          fetchBattleLeaderboard().catch(() => null),
          fetchSkillTree(user.id).catch(() => null),
        ]);
        if (!active) return;
        setLobby(data);
        setSelectedLoadout((prev) =>
          prev.length > 0 ? prev : data.deck.slice(0, 3).map((c) => c.slug),
        );
        if (board) setLeaderboard(board);
        if (skillTree) {
          const map: Record<
            string,
            { needsCalibration: boolean; daysIdle: number | null }
          > = {};
          for (const node of skillTree.nodes) {
            map[node.slug] = {
              needsCalibration: Boolean(node.needs_calibration),
              daysIdle: node.days_since_last_practice ?? null,
            };
          }
          setCalibrationBySlug(map);
        }

        // Restore active PvP session across page refreshes
        if (typeof window !== "undefined") {
          const savedCode = window.sessionStorage.getItem(PVP_ACTIVE_ROOM_KEY);
          if (savedCode) {
            const savedSeat = readPvpSession(savedCode);
            if (savedSeat) {
              try {
                const restored = await fetchPvpRoom(savedCode);
                if (
                  active &&
                  restored.status !== "WIN" &&
                  restored.status !== "LOSS"
                ) {
                  setPvpSeat(savedSeat.seat);
                  setPvpSeatToken(savedSeat.seatToken);
                  setPvpRoom(restored);
                  if (restored.active_challenge) {
                    lastPvpChallengeIdRef.current =
                      restored.active_challenge.challenge_id;
                    updatePvpCode(restored.active_challenge.buggy_code);
                    setPvpTimeLeft(
                      restored.active_challenge.time_limit_seconds,
                    );
                  }
                } else {
                  clearPvpSession(savedCode);
                }
              } catch {
                clearPvpSession(savedCode);
              }
            }
          }
        }
      } catch (err) {
        if (!active) return;
        setErrorBanner(
          err instanceof Error
            ? err.message
            : "Failed to load Boss Arena lobby",
        );
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [updatePvpCode]);

  const pvpRoomCode = pvpRoom?.room_code ?? null;
  const pvpRoomStatus = pvpRoom?.status ?? null;

  // Subscribe to live PvP SSE stream for opponent pulses and instant room updates
  useEffect(() => {
    if (!pvpRoomCode || pvpRoomStatus === "WIN" || pvpRoomStatus === "LOSS") {
      return;
    }
    let clearTimer: number | null = null;
    const unsubscribe = subscribePvpEvents(pvpRoomCode, (ev) => {
      if (
        ev.type === "opponent_status" &&
        ev.seat &&
        ev.seat !== pvpSeat &&
        ev.status
      ) {
        setOpponentStatus(ev.status);
        if (clearTimer !== null) window.clearTimeout(clearTimer);
        clearTimer = window.setTimeout(() => setOpponentStatus(null), 8000);
      } else if (ev.type === "room_updated") {
        void fetchPvpRoom(pvpRoomCode)
          .then((next) => {
            setPvpRoom(next);
            if (next.round_phase !== "CHALLENGE") {
              setOpponentStatus(null);
            }
          })
          .catch(() => {});
      }
    });
    return () => {
      unsubscribe();
      if (clearTimer !== null) window.clearTimeout(clearTimer);
    };
  }, [pvpRoomCode, pvpRoomStatus, pvpSeat]);

  // Poll PvP Room every 1.5s while active or waiting
  useEffect(() => {
    if (!pvpRoom || pvpRoom.status === "WIN" || pvpRoom.status === "LOSS") {
      return;
    }
    const interval = window.setInterval(async () => {
      try {
        const next = await fetchPvpRoom(pvpRoom.room_code);
        setPvpRoom(next);
        if (
          next.round_phase === "CHALLENGE" &&
          next.active_challenge &&
          next.active_challenge.challenge_id !== lastPvpChallengeIdRef.current
        ) {
          lastPvpChallengeIdRef.current = next.active_challenge.challenge_id;
          updatePvpCode(next.active_challenge.buggy_code);
          setPvpTimeLeft(next.active_challenge.time_limit_seconds);
          setPvpModalDismissed(false);
        }
        if (next.status === "WIN" || next.status === "LOSS") {
          clearPvpSession(next.room_code);
          void refreshLobby();
        }
      } catch {
        // Ignore transient poll failures
      }
    }, 1500);
    return () => window.clearInterval(interval);
  }, [pvpRoom, refreshLobby, updatePvpCode]);

  // Auto-clear 2-step destructive confirmations after 3s
  useEffect(() => {
    if (!confirmForfeit) return;
    const t = window.setTimeout(() => setConfirmForfeit(false), 3000);
    return () => window.clearTimeout(t);
  }, [confirmForfeit]);

  useEffect(() => {
    if (!confirmLeavePvp) return;
    const t = window.setTimeout(() => setConfirmLeavePvp(false), 3000);
    return () => window.clearTimeout(t);
  }, [confirmLeavePvp]);

  const handleResolve = useCallback(
    async (codeOverride?: string) => {
      if (!battle || !activeChallenge || busyAction) return;
      const submitted = (codeOverride ?? soloCodeRef.current).trim();
      const safeCode =
        submitted.length > 0
          ? submitted
          : activeChallenge.language === "python"
            ? "# empty"
            : "/* empty */";

      setBusyAction(true);
      setErrorBanner(null);
      try {
        const res = await resolveBattleTurn(
          battle.battle_id,
          activeChallenge.challenge_id,
          safeCode,
        );
        setBattle(res.battle);
        setLastTurn(res);
        setTurnLog((prev) => [
          {
            turn: battle.turn,
            cardTitle: activeCardTitle || activeChallenge.concept_slug,
            passed: res.passed,
            damageToBoss: res.damage_to_boss,
            damageToPlayer: res.damage_to_player,
            modifiers: res.modifiers_triggered ?? [],
            errorTag: res.classified_error_tag ?? null,
          },
          ...prev.slice(0, 5),
        ]);
        setActiveChallenge(null);
        setChallengeModalOpen(false);
        if (res.battle.status !== "ACTIVE") {
          void refreshLobby();
        }
      } catch (err) {
        setErrorBanner(
          err instanceof Error ? err.message : "Failed to grade code patch",
        );
      } finally {
        setBusyAction(false);
      }
    },
    [battle, activeChallenge, activeCardTitle, busyAction, refreshLobby],
  );

  // Solo Boss countdown timer (paused when effectiveUntimed is enabled)
  useEffect(() => {
    if (!activeChallenge || !challengeModalOpen || effectiveUntimed) return;
    autoSubmittedRef.current = false;

    const interval = window.setInterval(() => {
      setTimeLeft((prev) => {
        const next = Math.max(0, Number((prev - 0.1).toFixed(1)));
        if (next <= 0 && !autoSubmittedRef.current) {
          autoSubmittedRef.current = true;
          window.clearInterval(interval);
          void handleResolve();
        }
        return next;
      });
    }, 100);

    return () => window.clearInterval(interval);
  }, [activeChallenge, challengeModalOpen, effectiveUntimed, handleResolve]);

  const handlePvpAnswer = useCallback(
    async (codeOverride?: string) => {
      if (!pvpRoom || !pvpRoom.active_challenge || busyAction) return;
      const token =
        pvpSeatToken || readPvpSession(pvpRoom.room_code)?.seatToken || "";
      if (!token) {
        setErrorBanner("Missing PvP seat token. Please rejoin or create a new room.");
        return;
      }
      const submitted = (codeOverride ?? pvpCodeRef.current).trim();
      const safeCode =
        submitted.length > 0
          ? submitted
          : pvpRoom.active_challenge.language === "python"
            ? "# empty"
            : "/* empty */";

      setBusyAction(true);
      setErrorBanner(null);
      void postPvpSeatStatus(pvpRoom.room_code, token, "compiling", pvpSeat);
      try {
        const updated = await answerPvpChallenge(
          pvpRoom.room_code,
          pvpSeat,
          token,
          pvpRoom.active_challenge.challenge_id,
          safeCode,
        );
        setPvpRoom(updated);
        const remUrl = updated.remediation_workspace_url ?? null;
        setPvpRemediationUrl(remUrl);
        if (remUrl) {
          void postPvpSeatStatus(pvpRoom.room_code, token, "fault", pvpSeat);
        }
        if (updated.status === "WIN" || updated.status === "LOSS") {
          clearPvpSession(updated.room_code);
          void refreshLobby();
        }
      } catch (err) {
        setErrorBanner(
          err instanceof Error ? err.message : "Failed to submit PvP patch",
        );
      } finally {
        setBusyAction(false);
      }
    },
    [pvpRoom, pvpSeat, pvpSeatToken, busyAction, refreshLobby],
  );

  // PvP countdown timer (always active in PvP)
  useEffect(() => {
    const chal = pvpRoom?.active_challenge;
    const mySeat = pvpSeat === "host" ? pvpRoom?.host : pvpRoom?.guest;
    if (!chal || !mySeat || mySeat.has_answered) return;

    pvpAutoSubmittedRef.current = false;
    const interval = window.setInterval(() => {
      setPvpTimeLeft((prev) => {
        const next = Math.max(0, Number((prev - 0.1).toFixed(1)));
        if (next <= 0 && !pvpAutoSubmittedRef.current) {
          pvpAutoSubmittedRef.current = true;
          window.clearInterval(interval);
          void handlePvpAnswer();
        }
        return next;
      });
    }, 100);

    return () => window.clearInterval(interval);
  }, [
    pvpRoom?.active_challenge,
    pvpRoom?.host,
    pvpRoom?.guest,
    pvpSeat,
    handlePvpAnswer,
  ]);

  // Safe global shortcuts: Esc minimizes modal; ignores INPUT, TEXTAREA, and .monaco-editor
  useEffect(() => {
    const isSoloOpen = Boolean(activeChallenge && challengeModalOpen);
    const isPvpOpen = Boolean(
      !pvpModalDismissed &&
        pvpRoom?.active_challenge &&
        (pvpSeat === "host"
          ? !pvpRoom.host.has_answered
          : !pvpRoom.guest?.has_answered),
    );
    if (!isSoloOpen && !isPvpOpen) return;

    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable ||
          Boolean(target.closest(".monaco-editor")))
      ) {
        return;
      }

      if (e.key === "Escape") {
        e.preventDefault();
        if (isSoloOpen) setChallengeModalOpen(false);
        if (isPvpOpen) setPvpModalDismissed(true);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeChallenge, challengeModalOpen, pvpModalDismissed, pvpRoom, pvpSeat]);

  const handleStartBattle = async (bossSlug: string) => {
    if (!lobby || busyAction) return;
    setBusyAction(true);
    setErrorBanner(null);
    try {
      const nextBattle = await startBattle(
        lobby.user_id,
        bossSlug,
        selectedLoadout,
      );
      setBattle(nextBattle);
      setLastTurn(null);
      setTurnLog([]);
      setActiveChallenge(null);
      setChallengeModalOpen(false);
      setConfirmForfeit(false);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to start boss battle",
      );
    } finally {
      setBusyAction(false);
    }
  };

  const handleDrawCard = async (card: BattleCard) => {
    if (!battle || busyAction || battle.status !== "ACTIVE") return;
    if (activeChallenge) {
      setChallengeModalOpen(true);
      return;
    }
    setBusyAction(true);
    setErrorBanner(null);
    try {
      const chal = await drawBattleCard(
        battle.battle_id,
        card.slug,
        effectiveUntimed,
      );
      setActiveChallenge(chal);
      setActiveCardTitle(card.title);
      updateSoloCode(chal.buggy_code);
      setTimeLeft(chal.time_limit_seconds);
      setChallengeModalOpen(true);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to draw concept card",
      );
    } finally {
      setBusyAction(false);
    }
  };

  const handleCreatePvpRoom = async () => {
    if (!lobby || busyAction) return;
    setBusyAction(true);
    setErrorBanner(null);
    try {
      const room = await createPvpRoom(lobby.user_id, selectedLoadout);
      const token = room.seat_token ?? "";
      setPvpSeat("host");
      setPvpSeatToken(token);
      setPvpRemediationUrl(null);
      savePvpSession(room.room_code, "host", token);
      lastPvpChallengeIdRef.current = null;
      setPvpRoom(room);
      setConfirmLeavePvp(false);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to create PvP room",
      );
    } finally {
      setBusyAction(false);
    }
  };

  const handleJoinPvpRoom = async () => {
    const code = joinCodeInput.trim().toUpperCase();
    if (!code || busyAction) return;
    setBusyAction(true);
    setErrorBanner(null);
    try {
      const room = await joinPvpRoom(
        code,
        guestNameInput.trim() || "Challenger",
        undefined,
        selectedLoadout,
      );
      const token = room.seat_token ?? "";
      setPvpSeat("guest");
      setPvpSeatToken(token);
      setPvpRemediationUrl(null);
      savePvpSession(room.room_code, "guest", token);
      lastPvpChallengeIdRef.current = null;
      setPvpRoom(room);
      setConfirmLeavePvp(false);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to join PvP room",
      );
    } finally {
      setBusyAction(false);
    }
  };

  const handlePlayPvpCard = async (card: BattleCard) => {
    if (!pvpRoom || busyAction || pvpRoom.round_phase !== "PICK") return;
    const token =
      pvpSeatToken || readPvpSession(pvpRoom.room_code)?.seatToken || "";
    if (!token) {
      setErrorBanner("Missing PvP seat token. Please rejoin the room.");
      return;
    }
    setBusyAction(true);
    setErrorBanner(null);
    try {
      const updated = await playPvpCard(
        pvpRoom.room_code,
        pvpSeat,
        token,
        card.slug,
      );
      setPvpRoom(updated);
      if (updated.active_challenge) {
        lastPvpChallengeIdRef.current = updated.active_challenge.challenge_id;
        updatePvpCode(updated.active_challenge.buggy_code);
        setPvpTimeLeft(updated.active_challenge.time_limit_seconds);
        setPvpModalDismissed(false);
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to play PvP card",
      );
    } finally {
      setBusyAction(false);
    }
  };

  const handleCopyRoomCode = async () => {
    if (!pvpRoom) return;
    try {
      await navigator.clipboard.writeText(pvpRoom.room_code);
      setCopiedRoomCode(true);
      window.setTimeout(() => setCopiedRoomCode(false), 1500);
    } catch {
      // Ignore clipboard failure
    }
  };

  const handleResetArena = () => {
    if (!confirmForfeit) {
      setConfirmForfeit(true);
      return;
    }
    setBattle(null);
    setActiveChallenge(null);
    setChallengeModalOpen(false);
    setLastTurn(null);
    setTurnLog([]);
    setConfirmForfeit(false);
    void refreshLobby();
  };

  const handleLeavePvp = () => {
    if (!confirmLeavePvp) {
      setConfirmLeavePvp(true);
      return;
    }
    clearPvpSession(pvpRoom?.room_code);
    setPvpRoom(null);
    setPvpSeatToken("");
    lastPvpChallengeIdRef.current = null;
    setConfirmLeavePvp(false);
    void refreshLobby();
  };

  const pvpMySeatObj = pvpSeat === "host" ? pvpRoom?.host : pvpRoom?.guest;
  const pvpOppSeatObj = pvpSeat === "host" ? pvpRoom?.guest : pvpRoom?.host;
  const pvpWaitingForOtherAnswer = Boolean(
    pvpRoom?.round_phase === "CHALLENGE" && pvpMySeatObj?.has_answered,
  );
  const pvpChallengeOpen = Boolean(
    !pvpModalDismissed &&
      pvpRoom?.round_phase === "CHALLENGE" &&
      pvpRoom.active_challenge &&
      !pvpMySeatObj?.has_answered,
  );
  const pvpDidWin =
    pvpRoom !== null &&
    ((pvpSeat === "host" && pvpRoom.status === "WIN") ||
      (pvpSeat === "guest" && pvpRoom.status === "LOSS"));

  return (
    <div className="relative min-h-screen overflow-x-hidden bg-[#0C0E14] text-[#F8FAFC]">
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 bg-[radial-gradient(circle_at_50%_0%,rgba(224,79,51,0.14),transparent_48%),radial-gradient(circle_at_85%_20%,rgba(245,158,11,0.08),transparent_40%)]"
      />

      <AppNavbar
        sandboxReady={sandboxReady}
        username={lobby?.username ?? null}
        eloRating={lobby?.elo_rating ?? null}
      />

      <main className="relative z-10 mx-auto max-w-[1220px] px-4 py-8 sm:px-6">
        {errorBanner && (
          <div
            role="alert"
            className="mb-6 flex items-center justify-between gap-3 rounded-xl border border-[#EF4444]/40 bg-[#450A0A]/70 px-4 py-3 text-xs text-[#FECACA]"
          >
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0 text-[#F87171]" />
              <span>{errorBanner}</span>
            </div>
            <button
              type="button"
              onClick={() => setErrorBanner(null)}
              aria-label="Dismiss alert"
              className="cursor-pointer rounded border border-[#EF4444]/40 bg-[#0C0E14] px-2 py-0.5 text-[11px] font-semibold text-[#FECACA]"
            >
              Dismiss
            </button>
          </div>
        )}

        {/* ================================================================
            STAGE 1: DARK OBSIDIAN ARENA LOBBY
            ================================================================ */}
        {!battle && !pvpRoom ? (
          <>
            <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
              <div className="inline-flex rounded-2xl border border-[#272E42] bg-[#141822] p-1">
                <button
                  type="button"
                  onClick={() => setArenaSection("duels")}
                  className={`inline-flex cursor-pointer items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition-colors ${
                    arenaSection === "duels"
                      ? "bg-[#E04F33] text-white"
                      : "text-[#94A3B8] hover:text-white"
                  }`}
                >
                  <Swords className="h-3.5 w-3.5" />
                  Duels &amp; Bosses
                </button>
                <button
                  type="button"
                  onClick={() => setArenaSection("dsa")}
                  className={`inline-flex cursor-pointer items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition-colors ${
                    arenaSection === "dsa"
                      ? "bg-[#15803D] text-white"
                      : "text-[#94A3B8] hover:text-white"
                  }`}
                >
                  <Terminal className="h-3.5 w-3.5" />
                  DSA Practice
                  <span className="rounded-full bg-black/25 px-2 py-0.5 font-mono text-[10px]">
                    250
                  </span>
                </button>
              </div>
              {lobby && (
                <div className="flex items-center gap-2 rounded-xl border border-[#272E42] bg-[#141822] px-3.5 py-2 font-mono text-xs text-[#94A3B8]">
                  <Trophy className="h-3.5 w-3.5 text-[#F59E0B]" />
                  <span>Live Elo:</span>
                  <span className="font-extrabold text-white">{lobby.elo_rating}</span>
                </div>
              )}
            </div>

            {arenaSection === "dsa" ? (
              <DsaPracticeSection
                userId={lobby?.user_id ?? null}
                onTelemetryRefresh={refreshLobby}
              />
            ) : (
              <>
                <InViewReveal>
              <section className="rounded-3xl border border-[#272E42] bg-[#141822]/90 p-6 shadow-2xl sm:p-8">
                <div className="flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
                  <div>
                    <div className="inline-flex items-center gap-2 rounded-full border border-[#F59E0B]/30 bg-[#F59E0B]/10 px-3 py-1 font-mono text-[11px] font-bold uppercase tracking-widest text-[#F59E0B]">
                      <Sparkles className="h-3 w-3" />
                      Sandbox-Graded Code-Patch Arena
                    </div>
                    <h1 className="mt-3 text-3xl font-extrabold tracking-tight text-white sm:text-4xl">
                      Patch Live Bugs to Deal Damage
                    </h1>
                    <p className="mt-2 max-w-2xl text-sm leading-relaxed text-[#94A3B8]">
                      Your BKT mastery powers your FIFA Concept Cards. Draw a
                      card, fix real C17 &amp; Python bugs in Monaco, and
                      trigger Specialty Counters, Speed Crits, Clean Compile
                      bonuses, and Memory Shields.
                    </p>

                    <div className="mt-5 flex flex-wrap items-center gap-3">
                      <SlidingTabs<ArenaMode>
                        layoutId="arena-mode-tabs"
                        activeId={arenaMode}
                        onChange={(m) => {
                          setArenaMode(m);
                          if (m !== "boss") setUntimedMode(false);
                        }}
                        className="border-[#272E42] bg-[#0C0E14]"
                        items={[
                          {
                            id: "ranked",
                            label: "Ranked 3-Round Duel",
                            activeTextClass: "text-[#38BDF8]",
                          },
                          {
                            id: "boss",
                            label: "Boss Raid",
                            activeTextClass: "text-[#F59E0B]",
                          },
                          {
                            id: "pvp",
                            label: "1v1 Friend Duel",
                            activeTextClass: "text-[#60A5FA]",
                          },
                          {
                            id: "blitz",
                            label: "Speed Patch Blitz",
                            activeTextClass: "text-[#E04F33]",
                          },
                          {
                            id: "leaderboard",
                            label: "Leaderboard",
                            activeTextClass: "text-[#F59E0B]",
                          },
                        ]}
                      />

                      {arenaMode === "boss" ? (
                        <button
                          type="button"
                          aria-pressed={untimedMode}
                          onClick={() => setUntimedMode((prev) => !prev)}
                          className={`inline-flex cursor-pointer items-center gap-1.5 rounded-xl border px-3.5 py-2 text-xs font-semibold transition-colors ${
                            untimedMode
                              ? "border-[#60A5FA] bg-[#1D4ED8]/20 text-[#93C5FD]"
                              : "border-[#272E42] bg-[#0C0E14] text-[#94A3B8] hover:text-white"
                          }`}
                        >
                          <Clock className="h-3.5 w-3.5" />
                          {untimedMode
                            ? "Untimed Study Pace: ON"
                            : "45s Code-Patch Clock"}
                        </button>
                      ) : arenaMode === "leaderboard" ? (
                        <span className="inline-flex items-center gap-1.5 rounded-xl border border-[#F59E0B]/30 bg-[#F59E0B]/10 px-3 py-2 font-mono text-[11px] font-semibold text-[#F59E0B]">
                          <Trophy className="h-3.5 w-3.5" />
                          Live Elo &amp; Mastery Standings
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 rounded-xl border border-[#272E42] bg-[#0C0E14] px-3 py-2 font-mono text-[11px] text-[#94A3B8]">
                          <Zap className="h-3.5 w-3.5 text-[#F59E0B]" />
                          45s Live Patch Clock Locked
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Elo & Deck Metrics */}
                  <div className="flex flex-wrap items-center gap-3">
                    <div className="rounded-2xl border border-[#272E42] bg-[#0C0E14] px-5 py-3.5">
                      <div className="flex items-center gap-1.5 font-mono text-[11px] font-medium text-[#94A3B8]">
                        <Trophy className="h-3.5 w-3.5 text-[#F59E0B]" />
                        Elo Rating
                      </div>
                      <div className="mt-1">
                        {lobby ? (
                          <NumberTicker
                            value={lobby.elo_rating}
                            className="text-2xl font-black text-white"
                          />
                        ) : (
                          <div className="h-7 w-16 animate-pulse rounded bg-[#272E42]" />
                        )}
                      </div>
                    </div>

                    <div className="rounded-2xl border border-[#272E42] bg-[#0C0E14] px-5 py-3.5">
                      <div className="flex items-center gap-1.5 font-mono text-[11px] font-medium text-[#94A3B8]">
                        <Swords className="h-3.5 w-3.5 text-[#E04F33]" />
                        Concept Deck
                      </div>
                      <div className="mt-1">
                        {lobby ? (
                          <NumberTicker
                            value={lobby.deck.length}
                            className="text-2xl font-black text-white"
                          />
                        ) : (
                          <div className="h-7 w-10 animate-pulse rounded bg-[#272E42]" />
                        )}
                      </div>
                    </div>
                  </div>
                </div>
              </section>
            </InViewReveal>

            {arenaMode === "ranked" ? (
              <RankedDuelArena
                lobby={lobby}
                onRefreshLobby={refreshLobby}
              />
            ) : arenaMode === "leaderboard" ? (
              <section className="mt-10 rounded-3xl border border-[#272E42] bg-[#141822]/90 p-6 shadow-2xl sm:p-8">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#272E42] pb-4">
                  <div>
                    <div className="font-mono text-[11px] font-bold uppercase tracking-widest text-[#F59E0B]">
                      Arena Standings · Top 10
                    </div>
                    <h2 className="mt-1 text-xl font-extrabold text-white">
                      Elo &amp; Mastery Leaderboard
                    </h2>
                  </div>
                  <span className="font-mono text-xs text-[#94A3B8]">
                    Ranked by Live Elo Rating
                  </span>
                </div>

                {loading && !leaderboard ? (
                  <div className="mt-5 space-y-2.5">
                    {Array.from({ length: 4 }).map((_, i) => (
                      <div
                        key={i}
                        className="h-14 animate-pulse rounded-xl border border-[#272E42] bg-[#0C0E14]"
                      />
                    ))}
                  </div>
                ) : !leaderboard || leaderboard.length === 0 ? (
                  <div className="mt-6 rounded-2xl border border-[#272E42] bg-[#0C0E14] p-6 text-center text-sm text-[#94A3B8]">
                    No ranked learners found yet. Complete a Boss Raid to claim
                    #1!
                  </div>
                ) : (
                  <div className="mt-5 space-y-2.5">
                    {leaderboard.map((entry) => {
                      const isCurrentUser =
                        lobby?.username !== undefined &&
                        entry.username === lobby.username;
                      const rankBadgeClass =
                        entry.rank === 1
                          ? "border-[#F59E0B]/50 bg-[#F59E0B]/15 text-[#F59E0B]"
                          : entry.rank === 2
                            ? "border-[#94A3B8]/50 bg-[#94A3B8]/15 text-[#E2E8F0]"
                            : entry.rank === 3
                              ? "border-[#D97706]/50 bg-[#D97706]/15 text-[#FDBA74]"
                              : "border-[#272E42] bg-[#141822] text-[#94A3B8]";

                      return (
                        <div
                          key={entry.user_id}
                          className={`flex flex-wrap items-center justify-between gap-4 rounded-2xl border px-4 py-3.5 transition-colors ${
                            isCurrentUser
                              ? "border-[#F59E0B]/70 bg-[#F59E0B]/10"
                              : "border-[#272E42] bg-[#0C0E14]"
                          }`}
                        >
                          <div className="flex items-center gap-3.5">
                            <span
                              className={`inline-flex h-8 w-10 items-center justify-center rounded-lg border font-mono text-xs font-extrabold tabular-nums ${rankBadgeClass}`}
                            >
                              #{entry.rank}
                            </span>
                            <div>
                              <div className="flex items-center gap-2">
                                <span className="font-mono text-sm font-bold text-white">
                                  @{entry.username}
                                </span>
                                {isCurrentUser && (
                                  <span className="rounded-full bg-[#F59E0B] px-2 py-0.5 font-mono text-[10px] font-black text-[#0C0E14]">
                                    YOU
                                  </span>
                                )}
                              </div>
                              <div className="mt-0.5 font-mono text-[11px] text-[#94A3B8]">
                                {entry.mastered_concepts}/6 mastered concepts
                              </div>
                            </div>
                          </div>

                          <div className="flex items-center gap-6 font-mono tabular-nums">
                            <div className="text-right">
                              <div className="text-[10px] uppercase tracking-wider text-[#94A3B8]">
                                Wins
                              </div>
                              <div className="text-sm font-bold text-[#4ADE80]">
                                {entry.total_wins}W / {entry.total_matches}M
                              </div>
                            </div>
                            <div className="text-right">
                              <div className="text-[10px] uppercase tracking-wider text-[#94A3B8]">
                                Elo
                              </div>
                              <div className="text-lg font-black text-white">
                                {entry.elo_rating}
                              </div>
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>
            ) : (
              <>
                {/* 3-Card Battle Loadout & Domain Synergy Strip */}
                {lobby && lobby.deck.length > 0 && (
                  <section className="mt-8 rounded-2xl border border-[#272E42] bg-[#141822] p-5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-mono text-[11px] font-bold uppercase tracking-widest text-[#94A3B8]">
                          3-Card Battle Loadout ({selectedLoadout.length}/3)
                        </span>
                        <p className="mt-0.5 text-xs text-[#94A3B8]">
                          Toggle up to 3 unlocked cards to activate Domain
                          Synergies for Boss Raids and 1v1 Duels.
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {activeLoadoutSynergies.length > 0 ? (
                          activeLoadoutSynergies.map((syn) => (
                            <span
                              key={syn.id}
                              title={syn.description}
                              className="inline-flex items-center gap-1 rounded-full border border-[#F59E0B]/50 bg-[#F59E0B]/15 px-2.5 py-1 font-mono text-[10px] font-bold text-[#FCD34D]"
                            >
                              <Sparkles className="h-3 w-3" />
                              {syn.name}
                            </span>
                          ))
                        ) : (
                          <span className="rounded-full border border-[#272E42] bg-[#0C0E14] px-2.5 py-1 font-mono text-[10px] text-[#64748B]">
                            No Synergy Active
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="mt-3.5 flex flex-wrap gap-2">
                      {lobby.deck.map((card) => {
                        const active = selectedLoadout.includes(card.slug);
                        return (
                          <button
                            key={card.slug}
                            type="button"
                            onClick={() => toggleLoadoutCard(card.slug)}
                            className={`inline-flex cursor-pointer items-center gap-2 rounded-xl border px-3 py-1.5 text-xs font-semibold transition-all ${
                              active
                                ? "border-[#60A5FA] bg-[#1D4ED8]/25 text-white shadow-sm"
                                : "border-[#272E42] bg-[#0C0E14] text-[#94A3B8] hover:border-[#475569] hover:text-white"
                            }`}
                          >
                            <span
                              className={`h-2 w-2 rounded-full ${
                                active ? "bg-[#60A5FA]" : "bg-[#334155]"
                              }`}
                            />
                            <span>{card.title}</span>
                            <span className="font-mono text-[10px] opacity-80">
                              OVR {card.ovr}
                            </span>
                          </button>
                        );
                      })}
                    </div>

                    {activeLoadoutSynergies.length > 0 && (
                      <div className="mt-3 flex flex-wrap gap-3 border-t border-[#272E42] pt-2.5 text-[11px] text-[#CBD5E1]">
                        {activeLoadoutSynergies.map((syn) => (
                          <span key={syn.id}>
                            <strong className="text-[#FCD34D]">
                              {syn.name}:
                            </strong>{" "}
                            {syn.description}
                          </span>
                        ))}
                      </div>
                    )}
                  </section>
                )}

                {arenaMode !== "pvp" ? (
                  <section className="mt-8">
                <div className="flex items-center justify-between">
                  <h2 className="font-mono text-xs font-bold uppercase tracking-widest text-[#94A3B8]">
                    Select Boss Altar
                  </h2>
                  <span className="font-mono text-xs text-[#94A3B8]">
                    {arenaMode === "blitz"
                      ? "Speed Patch Blitz: 45s turns · Fast patches trigger 1.35x Speed Crits"
                      : "Counter Boss Specialty for 1.3x Bonus Damage"}
                  </span>
                </div>

                {loading ? (
                  <div className="mt-4 grid grid-cols-1 gap-5 md:grid-cols-3">
                    {Array.from({ length: 3 }).map((_, i) => (
                      <div
                        key={i}
                        className="h-60 animate-pulse rounded-2xl border border-[#272E42] bg-[#141822]"
                      />
                    ))}
                  </div>
                ) : (
                  <div className="mt-4 grid grid-cols-1 gap-5 md:grid-cols-3">
                    {lobby?.bosses.map((boss, idx) => (
                      <InViewReveal key={boss.slug} delay={idx * 0.06}>
                        <div className="group flex h-full flex-col justify-between rounded-2xl border border-[#272E42] bg-gradient-to-b from-[#1B2130] to-[#141822] p-6 transition-all hover:-translate-y-1 hover:border-[#E04F33]/70">
                          <div>
                            <div className="flex items-center justify-between">
                              <span className="rounded-full border border-[#F59E0B]/30 bg-[#F59E0B]/10 px-2.5 py-0.5 font-mono text-[10px] font-bold text-[#F59E0B]">
                                TIER {boss.tier} BOSS
                              </span>
                              <span className="font-mono text-xs font-bold text-[#CBD5E1]">
                                Elo {boss.boss_elo}
                              </span>
                            </div>

                            <h3 className="mt-3 text-xl font-extrabold tracking-tight text-white">
                              {boss.name}
                            </h3>
                            <p className="mt-2 text-xs leading-relaxed text-[#94A3B8]">
                              {boss.description}
                            </p>
                            <div className="mt-3 inline-flex items-center rounded-md border border-[#E04F33]/30 bg-[#E04F33]/10 px-2 py-0.5 font-mono text-[10px] font-semibold text-[#FCA5A5]">
                              Weak to: {boss.specialty.replace(/_/g, " ")}
                            </div>
                          </div>

                          <div className="mt-6 space-y-3 border-t border-[#272E42] pt-4">
                            <div className="flex items-center justify-between font-mono text-xs text-[#CBD5E1]">
                              <span className="inline-flex items-center gap-1">
                                <Shield className="h-3.5 w-3.5 text-[#EF4444]" />
                                {boss.max_hp} HP
                              </span>
                              <span className="inline-flex items-center gap-1">
                                <Flame className="h-3.5 w-3.5 text-[#F59E0B]" />
                                {boss.attack_power} ATK
                              </span>
                            </div>

                            <button
                              type="button"
                              disabled={busyAction}
                              onClick={() => void handleStartBattle(boss.slug)}
                              className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-[#E04F33] px-4 py-2.5 text-xs font-bold text-white transition-all hover:bg-[#C94126] active:translate-y-[1px] disabled:cursor-not-allowed disabled:opacity-50"
                            >
                              {busyAction ? (
                                <Loader2 className="h-4 w-4 animate-spin" />
                              ) : (
                                <Swords className="h-4 w-4" />
                              )}
                              Challenge Boss
                            </button>
                          </div>
                        </div>
                      </InViewReveal>
                    ))}
                  </div>
                )}
              </section>
            ) : (
              /* 1v1 Friend Room Lobby */
              <section className="mt-10 grid grid-cols-1 gap-6 md:grid-cols-2">
                <div className="flex flex-col justify-between rounded-2xl border border-[#272E42] bg-[#141822] p-6">
                  <div>
                    <div className="inline-flex items-center gap-1.5 rounded-full border border-[#60A5FA]/30 bg-[#1D4ED8]/20 px-2.5 py-0.5 font-mono text-[10px] font-bold text-[#93C5FD]">
                      <Users className="h-3 w-3" />
                      HOST A DUEL
                    </div>
                    <h2 className="mt-3 text-xl font-extrabold text-white">
                      Create 1v1 Friend Room
                    </h2>
                    <p className="mt-2 text-xs leading-relaxed text-[#94A3B8]">
                      Generates a token-secured 6-character Redis duel room.
                      Round topics alternate between Host (odd rounds) and Guest
                      (even rounds) on live 45s code-patch challenges.
                    </p>
                  </div>

                  <button
                    type="button"
                    disabled={busyAction || loading}
                    onClick={() => void handleCreatePvpRoom()}
                    className="mt-6 inline-flex cursor-pointer items-center justify-center gap-2 rounded-xl bg-[#1D4ED8] px-5 py-3 text-xs font-bold text-white transition-all hover:bg-[#1E40AF] active:translate-y-[1px] disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {busyAction ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Users className="h-4 w-4" />
                    )}
                    Create Duel Room
                  </button>
                </div>

                <div className="flex flex-col justify-between rounded-2xl border border-[#272E42] bg-[#141822] p-6">
                  <div>
                    <div className="inline-flex items-center gap-1.5 rounded-full border border-[#15803D]/40 bg-[#15803D]/20 px-2.5 py-0.5 font-mono text-[10px] font-bold text-[#86EFAC]">
                      <Swords className="h-3 w-3" />
                      JOIN A DUEL
                    </div>
                    <h2 className="mt-3 text-xl font-extrabold text-white">
                      Enter Friend Room Code
                    </h2>

                    <div className="mt-4 space-y-3">
                      <div>
                        <label
                          htmlFor="pvp-room-code-input"
                          className="block font-mono text-[11px] font-semibold uppercase tracking-wider text-[#94A3B8]"
                        >
                          Room Code
                        </label>
                        <input
                          id="pvp-room-code-input"
                          type="text"
                          maxLength={6}
                          value={joinCodeInput}
                          onChange={(e) =>
                            setJoinCodeInput(e.target.value.toUpperCase())
                          }
                          placeholder="e.g. A7K2Q9"
                          className="mt-1 w-full rounded-xl border border-[#272E42] bg-[#0C0E14] px-3.5 py-2.5 font-mono text-sm font-bold tracking-widest text-white placeholder:text-[#64748B] focus:border-[#60A5FA] focus:outline-none"
                        />
                      </div>

                      <div>
                        <label
                          htmlFor="pvp-guest-name-input"
                          className="block font-mono text-[11px] font-semibold uppercase tracking-wider text-[#94A3B8]"
                        >
                          Your Display Name
                        </label>
                        <input
                          id="pvp-guest-name-input"
                          type="text"
                          maxLength={32}
                          value={guestNameInput}
                          onChange={(e) => setGuestNameInput(e.target.value)}
                          placeholder="Challenger"
                          className="mt-1 w-full rounded-xl border border-[#272E42] bg-[#0C0E14] px-3.5 py-2.5 text-sm text-white placeholder:text-[#64748B] focus:border-[#60A5FA] focus:outline-none"
                        />
                      </div>
                    </div>
                  </div>

                  <button
                    type="button"
                    disabled={busyAction || !joinCodeInput.trim()}
                    onClick={() => void handleJoinPvpRoom()}
                    className="mt-6 inline-flex cursor-pointer items-center justify-center gap-2 rounded-xl bg-[#15803D] px-5 py-3 text-xs font-bold text-white transition-all hover:bg-[#116932] active:translate-y-[1px] disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Join Friend Duel
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </div>
              </section>
                )}
              </>
            )}

            {/* FIFA Concept Card Deck Preview */}
            <section className="mt-12">
              <div className="flex items-center justify-between">
                <h2 className="font-mono text-xs font-bold uppercase tracking-widest text-[#94A3B8]">
                  Your BKT Concept Card Deck
                </h2>
                <Link
                  href="/skill-tree"
                  className="text-xs font-semibold text-[#60A5FA] hover:underline"
                >
                  Level up cards in Skill Tree →
                </Link>
              </div>

              <div className="mt-4 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
                {lobby?.deck.map((card, idx) => {
                  const cal = calibrationBySlug[card.slug];
                  return (
                    <InViewReveal key={card.slug} delay={idx * 0.04}>
                      <div className="space-y-2">
                        {cal?.needsCalibration && (
                          <div className="flex items-center justify-between rounded-lg border border-[#F59E0B]/40 bg-[#F59E0B]/10 px-3 py-1.5 text-xs text-[#FCD34D]">
                            <span className="font-mono text-[11px] font-bold">
                              Needs Calibration
                              {cal.daysIdle !== null
                                ? ` · ${cal.daysIdle}d idle`
                                : ""}
                            </span>
                            <Link
                              href={`/workspace/${card.slug}?stage=practice`}
                              className="font-semibold text-[#FDE68A] hover:underline"
                            >
                              Recalibrate →
                            </Link>
                          </div>
                        )}
                        <FifaConceptCard card={card} />
                      </div>
                    </InViewReveal>
                  );
                })}
              </div>
            </section>
              </>
            )}
          </>
        ) : pvpRoom ? (
          /* ================================================================
             STAGE 2B: ACTIVE 1v1 FRIEND DUEL TABLE
             ================================================================ */
          <section className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#272E42] bg-[#141822] px-5 py-4">
              <div className="flex flex-wrap items-center gap-3">
                <span className="rounded-full border border-[#60A5FA]/30 bg-[#1D4ED8]/20 px-3 py-1 font-mono text-xs font-bold text-[#93C5FD]">
                  1v1 ROOM · {pvpRoom.room_code}
                </span>
                {pvpRoom.ranked === false ? (
                  <span className="rounded-full border border-[#F59E0B]/40 bg-[#F59E0B]/10 px-2.5 py-1 font-mono text-[11px] font-bold text-[#FCD34D]">
                    Unranked Practice Duel
                  </span>
                ) : (
                  <span className="rounded-full border border-[#22C55E]/40 bg-[#22C55E]/15 px-2.5 py-1 font-mono text-[11px] font-bold text-[#86EFAC]">
                    Ranked Match
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => void handleCopyRoomCode()}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#272E42] bg-[#0C0E14] px-2.5 py-1 text-xs font-semibold text-[#CBD5E1] hover:border-[#60A5FA] hover:text-white"
                >
                  {copiedRoomCode ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-[#4ADE80]" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      Copy Code
                    </>
                  )}
                </button>
                <span className="font-mono text-xs text-[#94A3B8]">
                  Round {pvpRoom.round_number} (
                  {pvpRoom.round_number % 2 === 1 ? "Host" : "Guest"} Topic) ·{" "}
                  {pvpRoom.round_phase}
                </span>
              </div>

              <button
                type="button"
                onClick={handleLeavePvp}
                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
                  confirmLeavePvp
                    ? "border-[#EF4444] bg-[#7F1D1D] text-white"
                    : "border-[#272E42] bg-[#0C0E14] text-[#CBD5E1] hover:text-white"
                }`}
              >
                <Flag className="h-3.5 w-3.5" />
                {confirmLeavePvp ? "Confirm Leave?" : "Leave Room"}
              </button>
            </div>

            {pvpRoom.status === "WAITING" ? (
              <div className="rounded-3xl border border-[#272E42] bg-[#141822] p-10 text-center">
                <Loader2 className="mx-auto h-8 w-8 animate-spin text-[#60A5FA]" />
                <h2 className="mt-4 text-2xl font-extrabold text-white">
                  Waiting for Friend to Join...
                </h2>
                <p className="mt-2 text-sm text-[#94A3B8]">
                  Share room code{" "}
                  <span className="rounded bg-[#0C0E14] px-2 py-0.5 font-mono font-bold text-[#F59E0B]">
                    {pvpRoom.room_code}
                  </span>{" "}
                  so your opponent can enter Seat 2.
                </p>
              </div>
            ) : pvpRoom.status === "WIN" || pvpRoom.status === "LOSS" ? (
              <div className="rounded-3xl border border-[#272E42] bg-[#141822] p-8 text-center">
                <Trophy
                  className={`mx-auto h-12 w-12 ${
                    pvpDidWin ? "text-[#4ADE80]" : "text-[#EF4444]"
                  }`}
                />
                <h2
                  className={`mt-4 text-4xl font-black tracking-tight ${
                    pvpDidWin ? "text-[#4ADE80]" : "text-[#EF4444]"
                  }`}
                >
                  {pvpDidWin ? "VICTORY" : "DEFEAT"}
                </h2>
                <p className="mt-2 text-sm text-[#94A3B8]">
                  Completed in {pvpRoom.round_number} rounds as{" "}
                  {pvpSeat.toUpperCase()}
                  {pvpRoom.ranked === false
                    ? " · Unranked Practice Duel (0 Elo)"
                    : ""}
                  .
                </p>
                <div className="mt-6 flex justify-center gap-3">
                  <button
                    type="button"
                    onClick={() => {
                      clearPvpSession(pvpRoom.room_code);
                      setPvpRoom(null);
                      setPvpSeatToken("");
                      void refreshLobby();
                    }}
                    className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-[#E04F33] px-5 py-2.5 text-sm font-bold text-white hover:bg-[#C94126]"
                  >
                    <RotateCcw className="h-4 w-4" />
                    Back to Arena Lobby
                  </button>
                </div>
              </div>
            ) : (
              <>
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  {[
                    { seat: pvpRoom.host, tag: "HOST", isMe: pvpSeat === "host" },
                    {
                      seat: pvpRoom.guest,
                      tag: "GUEST",
                      isMe: pvpSeat === "guest",
                    },
                  ].map(
                    ({ seat, tag, isMe }) =>
                      seat && (
                        <div
                          key={tag}
                          className={`rounded-2xl border p-5 ${
                            isMe
                              ? "border-[#60A5FA]/60 bg-[#141822]"
                              : "border-[#272E42] bg-[#141822]/70"
                          }`}
                        >
                          <div className="flex items-center justify-between">
                            <div>
                              <div className="flex items-center gap-2 font-mono text-[10px] font-bold text-[#94A3B8]">
                                <span>
                                  {tag} {isMe ? "(YOU)" : ""}
                                </span>
                                {!isMe && opponentStatus && (
                                  <span
                                    className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold ${
                                      opponentStatus === "fault"
                                        ? "border-[#EF4444]/50 bg-[#7F1D1D]/60 text-[#FECACA]"
                                        : opponentStatus === "compiling"
                                          ? "border-[#F59E0B]/50 bg-[#F59E0B]/15 text-[#FCD34D]"
                                          : "border-[#60A5FA]/50 bg-[#1D4ED8]/25 text-[#BAE6FD]"
                                    }`}
                                  >
                                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />
                                    {opponentStatus === "editing"
                                      ? "Opponent editing code…"
                                      : opponentStatus === "compiling"
                                        ? "Opponent compiling in sandbox…"
                                        : pvpRoom.last_round_result
                                              ?.classified_error_tag
                                          ? `Opponent hit ${pvpRoom.last_round_result.classified_error_tag}!`
                                          : "Opponent hit a fault!"}
                                  </span>
                                )}
                              </div>
                              <div className="text-base font-extrabold text-white">
                                {seat.name} · Elo {seat.elo}
                              </div>
                            </div>
                            <span className="font-mono text-sm font-bold text-white">
                              <NumberTicker value={seat.hp} /> / {seat.max_hp}{" "}
                              HP
                            </span>
                          </div>
                          <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full bg-[#0C0E14]">
                            <motion.div
                              className={`h-full rounded-full ${
                                isMe ? "bg-[#4ADE80]" : "bg-[#EF4444]"
                              }`}
                              animate={{
                                width: `${Math.max(0, (seat.hp / seat.max_hp) * 100)}%`,
                              }}
                              transition={{ duration: 0.35 }}
                            />
                          </div>
                        </div>
                      ),
                  )}
                </div>

                {pvpRoom.last_round_result && (
                  <div className="rounded-2xl border border-[#272E42] bg-[#141822] px-5 py-3.5 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-bold text-white">
                        Last Round: Host dealt{" "}
                        <span className="text-[#4ADE80]">
                          {pvpRoom.last_round_result.host_damage_dealt} DMG
                        </span>{" "}
                        · Guest dealt{" "}
                        <span className="text-[#60A5FA]">
                          {pvpRoom.last_round_result.guest_damage_dealt} DMG
                        </span>
                      </span>
                      {pvpRoom.last_round_result.modifiers_triggered?.length >
                        0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {pvpRoom.last_round_result.modifiers_triggered.map(
                            (m) => (
                              <span
                                key={m}
                                className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-bold ${modifierPillClass(m)}`}
                              >
                                {m}
                              </span>
                            ),
                          )}
                        </div>
                      )}
                    </div>
                    <p className="mt-1.5 text-[#CBD5E1]">
                      {pvpRoom.last_round_result.explanation}
                    </p>
                    {pvpRoom.last_round_result.feedback && (
                      <div className="mt-2 rounded-lg border border-[#EF4444]/40 bg-[#0C0E14] p-2.5 font-mono text-[11px] text-[#FECACA]">
                        {pvpRoom.last_round_result.classified_error_tag && (
                          <span className="mr-2 rounded bg-[#EF4444]/20 px-1.5 py-0.5 text-[10px] font-bold text-[#FCA5A5]">
                            {pvpRoom.last_round_result.classified_error_tag}
                          </span>
                        )}
                        {pvpRoom.last_round_result.feedback}
                      </div>
                    )}
                    {pvpRemediationUrl && (
                      <div className="mt-2.5">
                        <Link
                          href={pvpRemediationUrl}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[#F59E0B]/50 bg-[#F59E0B]/15 px-3 py-1.5 text-xs font-bold text-[#FDE68A] transition-colors hover:bg-[#F59E0B]/25"
                        >
                          Practice This Bug in Workspace →
                        </Link>
                      </div>
                    )}
                  </div>
                )}

                {pvpWaitingForOtherAnswer && (
                  <div className="flex items-center justify-center gap-2 rounded-2xl border border-[#272E42] bg-[#141822] p-5 text-sm font-semibold text-[#93C5FD]">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Patch graded — waiting for{" "}
                    {pvpOppSeatObj?.name ?? "opponent"}...
                  </div>
                )}

                {pvpModalDismissed &&
                  pvpRoom.round_phase === "CHALLENGE" &&
                  !pvpMySeatObj?.has_answered && (
                    <div className="flex items-center justify-between rounded-2xl border border-[#F59E0B]/40 bg-[#141822] px-5 py-4">
                      <span className="text-sm font-semibold text-[#F59E0B]">
                        Round {pvpRoom.round_number} code-patch challenge is
                        active!
                      </span>
                      <button
                        type="button"
                        onClick={() => setPvpModalDismissed(false)}
                        className="cursor-pointer rounded-xl bg-[#F59E0B] px-4 py-2 text-xs font-bold text-[#0C0E14]"
                      >
                        Resume Patch
                      </button>
                    </div>
                  )}

                {pvpRoom.round_phase === "PICK" && pvpMySeatObj && (
                  <div>
                    <div className="mb-3 font-mono text-xs font-bold uppercase tracking-widest text-[#94A3B8]">
                      {pvpMySeatObj.picked_slug
                        ? "Card locked — waiting for opponent pick..."
                        : "Pick a Concept Card for this Round"}
                    </div>
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                      {pvpMySeatObj.deck.map((card) => (
                        <FifaConceptCard
                          key={card.slug}
                          card={card}
                          compact
                          selected={pvpMySeatObj.picked_slug === card.slug}
                          disabled={
                            busyAction || Boolean(pvpMySeatObj.picked_slug)
                          }
                          actionLabel={
                            pvpMySeatObj.picked_slug === card.slug
                              ? "Locked In"
                              : "Play Card"
                          }
                          onSelect={(c) => void handlePlayPvpCard(c)}
                        />
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </section>
        ) : battle && battle.status !== "ACTIVE" ? (
          /* ================================================================
             STAGE 3: POST-DUEL ELO SUMMARY
             ================================================================ */
          <motion.section
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            className="mx-auto max-w-xl rounded-3xl border border-[#272E42] bg-[#141822] p-8 text-center shadow-2xl"
          >
            <Trophy
              className={`mx-auto h-12 w-12 ${
                battle.status === "WIN" ? "text-[#4ADE80]" : "text-[#EF4444]"
              }`}
            />
            <h2
              className={`mt-4 text-4xl font-black tracking-tight ${
                battle.status === "WIN" ? "text-[#4ADE80]" : "text-[#EF4444]"
              }`}
            >
              {battle.status === "WIN" ? "VICTORY" : "DEFEAT"}
            </h2>
            <p className="mt-2 text-sm text-[#94A3B8]">
              vs {battle.boss.name} · {battle.turn} turns
            </p>

            {lastTurn && lastTurn.elo_after !== null && (
              <div className="mt-6 grid grid-cols-2 gap-4 rounded-2xl border border-[#272E42] bg-[#0C0E14] p-4">
                <div>
                  <div className="font-mono text-[10px] uppercase text-[#94A3B8]">
                    New Elo
                  </div>
                  <div className="mt-1 text-2xl font-black text-white">
                    <NumberTicker value={lastTurn.elo_after} />
                  </div>
                </div>
                <div>
                  <div className="font-mono text-[10px] uppercase text-[#94A3B8]">
                    Elo Delta
                  </div>
                  <div
                    className={`mt-1 font-mono text-2xl font-black ${
                      (lastTurn.elo_delta ?? 0) >= 0
                        ? "text-[#4ADE80]"
                        : "text-[#EF4444]"
                    }`}
                  >
                    {(lastTurn.elo_delta ?? 0) >= 0 ? "+" : ""}
                    {lastTurn.elo_delta}
                  </div>
                </div>
              </div>
            )}

            <div className="mt-6 flex flex-wrap justify-center gap-3">
              <button
                type="button"
                onClick={() => {
                  setBattle(null);
                  setLastTurn(null);
                  setTurnLog([]);
                  void refreshLobby();
                }}
                className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-[#E04F33] px-5 py-2.5 text-sm font-bold text-white hover:bg-[#C94126]"
              >
                <RotateCcw className="h-4 w-4" />
                Return to Arena
              </button>
              <Link
                href="/"
                className="inline-flex items-center gap-2 rounded-xl border border-[#272E42] bg-[#0C0E14] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#1B2130]"
              >
                Train in Studio
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </motion.section>
        ) : battle ? (
          /* ================================================================
             STAGE 2A: ACTIVE DARK OBSIDIAN BOSS DUEL TABLE
             ================================================================ */
          <section className="space-y-6">
            {/* Boss & Player Combatant Altars */}
            <div className="grid grid-cols-1 items-center gap-4 md:grid-cols-12">
              <motion.div
                key={`player-${battle.turn}-${battle.player_hp}`}
                animate={
                  lastTurn && lastTurn.damage_to_player > 0
                    ? { x: [0, -7, 7, -4, 4, 0] }
                    : { x: 0 }
                }
                transition={{ duration: 0.32 }}
                className="relative rounded-2xl border border-[#272E42] bg-[#141822] p-5 md:col-span-5"
              >
                <div className="flex items-center justify-between">
                  <div>
                    <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#4ADE80]">
                      CHALLENGER
                    </div>
                    <div className="text-base font-extrabold text-white">
                      @{lobby?.username ?? "player"} · Elo{" "}
                      {lobby?.elo_rating ?? "—"}
                    </div>
                  </div>
                  <span className="font-mono text-sm font-bold tabular-nums text-white">
                    <NumberTicker value={battle.player_hp} /> /{" "}
                    {battle.player_max_hp} HP
                  </span>
                </div>
                <div className="mt-3 h-3 w-full overflow-hidden rounded-full bg-[#0C0E14]">
                  <motion.div
                    className="h-full rounded-full"
                    animate={{
                      width: `${Math.max(0, (battle.player_hp / battle.player_max_hp) * 100)}%`,
                      backgroundColor:
                        battle.player_hp > 40 ? "#22C55E" : "#F59E0B",
                    }}
                    transition={{ duration: 0.35 }}
                  />
                </div>
                {lastTurn && lastTurn.damage_to_player > 0 && (
                  <motion.span
                    key={`p-dmg-${battle.turn}`}
                    initial={{ opacity: 0, y: 10, scale: 0.85 }}
                    animate={{ opacity: 1, y: -4, scale: 1 }}
                    className="absolute -top-3 right-4 rounded-full bg-[#EF4444] px-2.5 py-0.5 font-mono text-xs font-black text-white shadow-lg"
                  >
                    -{lastTurn.damage_to_player} HIT!
                  </motion.span>
                )}
              </motion.div>

              {/* Center Clash Zone */}
              <div className="flex flex-col items-center justify-center gap-2 text-center md:col-span-2">
                <div className="rounded-full border border-[#F59E0B]/40 bg-[#F59E0B]/10 px-3 py-1 font-mono text-[11px] font-bold text-[#F59E0B]">
                  TURN {battle.turn}
                </div>
                <div className="font-mono text-xs font-bold text-[#94A3B8]">
                  VS
                </div>
                <button
                  type="button"
                  onClick={handleResetArena}
                  className={`inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                    confirmForfeit
                      ? "border-[#EF4444] bg-[#7F1D1D] text-white"
                      : "border-[#272E42] bg-[#141822] text-[#94A3B8] hover:text-white"
                  }`}
                >
                  <Flag className="h-3 w-3" />
                  {confirmForfeit ? "Confirm?" : "Forfeit"}
                </button>
              </div>

              {/* Boss Altar */}
              <motion.div
                key={`boss-${battle.turn}-${battle.boss.hp}`}
                animate={
                  lastTurn && lastTurn.damage_to_boss > 0
                    ? { x: [0, 7, -7, 4, -4, 0] }
                    : { x: 0 }
                }
                transition={{ duration: 0.32 }}
                className="relative rounded-2xl border border-[#E04F33]/40 bg-[#141822] p-5 md:col-span-5"
              >
                <div className="flex items-center justify-between">
                  <div>
                    <div className="font-mono text-[10px] font-bold uppercase tracking-wider text-[#F87171]">
                      BOSS ALTAR · ELO {battle.boss.boss_elo}
                    </div>
                    <div className="text-base font-extrabold text-white">
                      {battle.boss.name}
                    </div>
                  </div>
                  <span className="font-mono text-sm font-bold tabular-nums text-white">
                    <NumberTicker value={battle.boss.hp} /> /{" "}
                    {battle.boss.max_hp} HP
                  </span>
                </div>
                <div className="mt-3 h-3 w-full overflow-hidden rounded-full bg-[#0C0E14]">
                  <motion.div
                    className="h-full rounded-full bg-gradient-to-r from-[#E04F33] to-[#EF4444]"
                    animate={{
                      width: `${Math.max(0, (battle.boss.hp / battle.boss.max_hp) * 100)}%`,
                    }}
                    transition={{ duration: 0.35 }}
                  />
                </div>
                {lastTurn && lastTurn.damage_to_boss > 0 && (
                  <motion.span
                    key={`b-dmg-${battle.turn}`}
                    initial={{ opacity: 0, y: 10, scale: 0.85 }}
                    animate={{ opacity: 1, y: -4, scale: 1 }}
                    className="absolute -top-3 right-4 rounded-full bg-[#F59E0B] px-2.5 py-0.5 font-mono text-xs font-black text-[#0C0E14] shadow-lg"
                  >
                    -{lastTurn.damage_to_boss}
                    {lastTurn.speed_bonus > 0 ? " CRIT!" : " DMG"}
                  </motion.span>
                )}
              </motion.div>
            </div>

            {/* Resume Minimized Challenge Banner */}
            {activeChallenge && !challengeModalOpen && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#F59E0B]/50 bg-[#141822] px-5 py-3.5">
                <span className="text-sm font-semibold text-[#F59E0B]">
                  Code-patch in progress for {activeCardTitle}.
                </span>
                <button
                  type="button"
                  onClick={() => setChallengeModalOpen(true)}
                  className="cursor-pointer rounded-xl bg-[#F59E0B] px-4 py-2 text-xs font-bold text-[#0C0E14]"
                >
                  Resume Patch
                </button>
              </div>
            )}

            {/* Last Turn Combat Telemetry, Modifier Badges & Failure Feedback */}
            {lastTurn && (
              <div
                className={`rounded-2xl border px-5 py-4 text-xs ${
                  lastTurn.passed
                    ? "border-[#22C55E]/40 bg-[#052E16]/60 text-[#BBF7D0]"
                    : "border-[#EF4444]/40 bg-[#450A0A]/60 text-[#FECACA]"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold">
                    {lastTurn.passed
                      ? `Patch Verified! Dealt ${lastTurn.damage_to_boss} DMG`
                      : lastTurn.timed_out
                        ? `Time Expired! Took ${lastTurn.damage_to_player} DMG`
                        : `Patch Failed — Counterattacked for ${lastTurn.damage_to_player} DMG`}
                  </span>

                  <div className="flex flex-wrap items-center gap-1.5">
                    {lastTurn.classified_error_tag && (
                      <span className="rounded-full border border-[#EF4444]/50 bg-[#7F1D1D]/70 px-2.5 py-0.5 font-mono text-[10px] font-bold text-[#FECACA]">
                        {lastTurn.classified_error_tag}
                      </span>
                    )}
                    {lastTurn.modifiers_triggered?.map((mod) => (
                      <span
                        key={mod}
                        className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-bold ${modifierPillClass(mod)}`}
                      >
                        {mod}
                      </span>
                    ))}
                  </div>
                </div>

                <p className="mt-1.5 opacity-95">{lastTurn.explanation}</p>

                {!lastTurn.passed && lastTurn.feedback && (
                  <pre className="mt-2.5 max-h-28 overflow-auto rounded-lg border border-[#EF4444]/40 bg-[#16181D] p-2.5 font-mono text-[11px] leading-relaxed text-[#FECDD3]">
                    {lastTurn.feedback}
                  </pre>
                )}

                {!lastTurn.passed && lastTurn.remediation_workspace_url && (
                  <div className="mt-3">
                    <Link
                      href={lastTurn.remediation_workspace_url}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-[#F59E0B]/50 bg-[#F59E0B]/15 px-3 py-1.5 text-xs font-bold text-[#FDE68A] transition-colors hover:bg-[#F59E0B]/25"
                    >
                      Practice This Bug in Workspace →
                    </Link>
                  </div>
                )}
              </div>
            )}

            {/* Curved Playable Card Hand with 1.3x COUNTER indicators */}
            <div className="pt-2">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-xs font-bold uppercase tracking-widest text-[#94A3B8]">
                  Playable Concept Hand · Draw a Card to Patch &amp; Strike
                </span>
                <span className="font-mono text-xs text-[#94A3B8]">
                  {effectiveUntimed
                    ? "Untimed Study Pace (No Timeout · No Speed Crit)"
                    : "45s Live Patch · Fast Fix = 1.35x Speed Crit"}
                </span>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {battle.deck.map((card, idx) => (
                  <motion.div
                    key={card.slug}
                    whileHover={{ y: -8 }}
                    transition={{ type: "spring", stiffness: 360, damping: 24 }}
                    style={{
                      transform:
                        idx % 3 === 0
                          ? "rotate(-0.8deg)"
                          : idx % 3 === 2
                            ? "rotate(0.8deg)"
                            : undefined,
                    }}
                  >
                    <FifaConceptCard
                      card={card}
                      compact
                      counterBadge={isSpecialtyCounter(
                        card.slug,
                        battle.boss.specialty,
                      )}
                      disabled={busyAction}
                      actionLabel="Draw & Patch"
                      onSelect={(c) => void handleDrawCard(c)}
                    />
                  </motion.div>
                ))}
              </div>
            </div>

            {/* Compact Battle Log */}
            {turnLog.length > 0 && (
              <div className="rounded-2xl border border-[#272E42] bg-[#141822]/80 p-4">
                <div className="font-mono text-[10px] font-bold uppercase tracking-widest text-[#94A3B8]">
                  Battle Log
                </div>
                <div className="mt-2.5 space-y-2">
                  {turnLog.map((entry) => (
                    <div
                      key={`${entry.turn}-${entry.cardTitle}`}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#272E42] bg-[#0C0E14] px-3 py-2 font-mono text-[11px]"
                    >
                      <div className="flex items-center gap-2">
                        <span className="text-[#94A3B8]">T{entry.turn}</span>
                        <span className="font-semibold text-white">
                          {entry.cardTitle}
                        </span>
                        <span
                          className={
                            entry.passed ? "text-[#4ADE80]" : "text-[#F87171]"
                          }
                        >
                          {entry.passed
                            ? `-${entry.damageToBoss} Boss HP`
                            : `-${entry.damageToPlayer} Self HP`}
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {entry.errorTag && (
                          <span className="rounded bg-[#EF4444]/20 px-1.5 py-0.5 text-[10px] text-[#FCA5A5]">
                            {entry.errorTag}
                          </span>
                        )}
                        {entry.modifiers.map((mod) => (
                          <span
                            key={mod}
                            className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${modifierPillClass(mod)}`}
                          >
                            {mod}
                          </span>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>
        ) : null}
      </main>

      {/* ====================================================================
          SOLO BOSS MONACO CODE-PATCH MODAL
          ==================================================================== */}
      <AnimatePresence>
        {activeChallenge && challengeModalOpen && (
          <CodePatchModal
            headerLabel={`${activeCardTitle} · ${activeChallenge.concept_slug}`}
            title={activeChallenge.title}
            prompt={activeChallenge.prompt}
            language={activeChallenge.language}
            sampleInput={activeChallenge.sample_input}
            expectedOutput={activeChallenge.expected_output}
            code={soloCode}
            onChangeCode={updateSoloCode}
            onResetCode={() => updateSoloCode(activeChallenge.buggy_code)}
            onSubmit={() => void handleResolve()}
            onForfeitTurn={() =>
              void handleResolve(
                activeChallenge.language === "python"
                  ? "# forfeited"
                  : "/* forfeited */",
              )
            }
            onMinimize={() => setChallengeModalOpen(false)}
            busy={busyAction}
            untimed={effectiveUntimed}
            timeLeft={timeLeft}
            timeLimitSeconds={activeChallenge.time_limit_seconds}
            accentColor="#F59E0B"
          />
        )}
      </AnimatePresence>

      {/* ====================================================================
          PVP MONACO CODE-PATCH MODAL
          ==================================================================== */}
      <AnimatePresence>
        {pvpChallengeOpen && pvpRoom?.active_challenge && (
          <CodePatchModal
            headerLabel={`PvP Round ${pvpRoom.round_number} · ${pvpSeat.toUpperCase()} · ${pvpRoom.active_challenge.concept_slug}`}
            title={pvpRoom.active_challenge.title}
            prompt={pvpRoom.active_challenge.prompt}
            language={pvpRoom.active_challenge.language}
            sampleInput={pvpRoom.active_challenge.sample_input}
            expectedOutput={pvpRoom.active_challenge.expected_output}
            code={pvpCode}
            onChangeCode={updatePvpCode}
            onResetCode={() =>
              updatePvpCode(pvpRoom.active_challenge?.buggy_code ?? "")
            }
            onSubmit={() => void handlePvpAnswer()}
            onForfeitTurn={() =>
              void handlePvpAnswer(
                pvpRoom.active_challenge?.language === "python"
                  ? "# forfeited"
                  : "/* forfeited */",
              )
            }
            onMinimize={() => setPvpModalDismissed(true)}
            busy={busyAction}
            untimed={false}
            timeLeft={pvpTimeLeft}
            timeLimitSeconds={pvpRoom.active_challenge.time_limit_seconds}
            accentColor="#60A5FA"
          />
        )}
      </AnimatePresence>
    </div>
  );
}
