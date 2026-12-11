"use client";

import dynamic from "next/dynamic";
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
} from "lucide-react";
import { ArenaGeometry } from "@/components/arena/ArenaGeometry";
import { CountdownOverlay } from "@/components/arena/CountdownOverlay";
import { FifaConceptCard } from "@/components/arena/FifaConceptCard";
import { MOTION_EASINGS } from "@/components/motion/tokens";
import { AnimatedNumber } from "@/components/ui/AnimatedNumber";
import { AppNavbar } from "@/components/ui/AppNavbar";
import { Modal } from "@/components/ui/Modal";
import { ScrollFlow } from "@/components/motion/ScrollFlow";
import { Button, EditorialLabel } from "@/components/ui/ds";
import { Reveal } from "@/components/ui/Reveal";
import {
  ensureCodemonMonacoThemes,
  getCodemonMonacoTheme,
} from "@/lib/monacoTheme";
import {
  getDraft,
  readUserUiState,
  removeDraft,
  saveDraft,
  writeUserUiState,
} from "@/lib/persistence";
import { useAuthStore } from "@/store/useAuthStore";
import { useThemeStore } from "@/store/useThemeStore";

const DsaPracticeSection = dynamic(
  () =>
    import("@/components/arena/DsaPracticeSection").then(
      (m) => m.DsaPracticeSection,
    ),
  { ssr: false },
);

const BugHuntSection = dynamic(
  () =>
    import("@/components/arena/bughunt/BugHuntSection").then(
      (m) => m.BugHuntSection,
    ),
  { ssr: false },
);

const RankedDuelArena = dynamic(
  () =>
    import("@/components/arena/RankedDuelArena").then(
      (m) => m.RankedDuelArena,
    ),
  { ssr: false },
);
import {
  answerPvpChallenge,
  checkHealth,
  createPvpRoom,
  drawBattleCard,
  fetchBattleLeaderboard,
  fetchBattleLobby,
  fetchDemoUser,
  fetchDsaBankStatus,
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
  if (mod.includes("Crit") || mod.includes("Specialty")) {
    return "border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)]";
  }
  if (mod.includes("Clean Compile") || mod.includes("Memory Shield")) {
    return "border-[var(--border-strong)] bg-[var(--bg-surface-2)] text-[var(--fg-primary)]";
  }
  return "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--fg-secondary)]";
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
  const themeMode = useThemeStore((s) => s.theme);

  useEffect(() => {
    submitRef.current = onSubmit;
  }, [onSubmit]);

  useEffect(() => {
    if (!confirmForfeitTurn) return;
    const t = window.setTimeout(() => setConfirmForfeitTurn(false), 3000);
    return () => window.clearTimeout(t);
  }, [confirmForfeitTurn]);

  const timerColor =
    timeLeft > 15
      ? "var(--text-primary)"
      : timeLeft > 7
        ? "var(--status-warn)"
        : "var(--status-err)";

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
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-[2px]"
    >
      <motion.div
        role="dialog"
        aria-modal="true"
        aria-label={`Code-Patch Challenge: ${title}`}
        initial={{ opacity: 0, scale: 0.98, y: 10 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        exit={{ opacity: 0, scale: 0.98, y: 10 }}
        transition={{ duration: 0.25, ease: MOTION_EASINGS.expoOut }}
        className="flex max-h-[92vh] w-full max-w-3xl flex-col overflow-hidden rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--text-primary)]"
      >
        {/* Top-Edge Depleting Timer Line */}
        {!untimed && (
          <div className="h-[2px] w-full shrink-0 bg-[var(--border)]">
            <div
              className="h-full origin-left transition-transform duration-150 linear"
              style={{
                transform: `scaleX(${Math.max(0, Math.min(1, timeLeft / Math.max(1, timeLimitSeconds)))})`,
                backgroundColor: timeLeft <= 7 ? "var(--status-err)" : "var(--accent)",
              }}
            />
          </div>
        )}

        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-[var(--border)] px-6 py-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className="font-mono text-xs uppercase tracking-[0.12em]"
                style={{ color: accentColor }}
              >
                — {headerLabel}
              </span>
              <span className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-2 py-0.5 font-mono text-xs uppercase text-[var(--text-muted)]">
                {ARENA_LANG_LABELS[language] ?? language}
              </span>
            </div>
            <h3 className="mt-1 font-display text-lg font-medium tracking-[-0.02em] text-[var(--text-primary)]">
              {title}
            </h3>
            <p className="mt-0.5 text-sm leading-relaxed text-[var(--text-secondary)]">
              {prompt}
            </p>
          </div>

          <div className="flex shrink-0 items-center gap-3">
            <div className="relative flex h-12 w-12 items-center justify-center">
              <svg className="h-12 w-12 -rotate-90" viewBox="0 0 48 48">
                <circle
                  cx="24"
                  cy="24"
                  r="20"
                  fill="none"
                  stroke="var(--border)"
                  strokeWidth="2.5"
                />
                <circle
                  cx="24"
                  cy="24"
                  r="20"
                  fill="none"
                  stroke={untimed ? "var(--accent)" : timerColor}
                  strokeWidth="2.5"
                  strokeDasharray={2 * Math.PI * 20}
                  strokeDashoffset={
                    untimed
                      ? 0
                      : (1 -
                          Math.max(
                            0,
                            timeLeft / Math.max(1, timeLimitSeconds),
                          )) *
                        (2 * Math.PI * 20)
                  }
                />
              </svg>
              <span
                className="absolute font-mono text-xs tabular-nums"
                style={{ color: untimed ? "var(--accent)" : timerColor }}
              >
                {untimed ? "∞" : `${Math.ceil(timeLeft)}s`}
              </span>
            </div>
            <button
              type="button"
              onClick={onMinimize}
              aria-label="Minimize challenge modal"
              className="cursor-pointer rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] p-1.5 text-[var(--text-muted)] hover:text-[var(--text-primary)]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Sample Input -> Expected Output Strip */}
        <div className="grid shrink-0 grid-cols-1 gap-2 border-b border-[var(--border)] bg-[var(--bg-canvas)] px-6 py-2.5 font-mono text-[13.5px] sm:grid-cols-2">
          <div className="flex items-start gap-2">
            <span className="shrink-0 uppercase tracking-[0.08em] text-[var(--text-muted)]">
              Input:
            </span>
            <span className="break-all text-[var(--text-primary)]">
              {sampleInput.trim() ? JSON.stringify(sampleInput.trim()) : "(none)"}
            </span>
          </div>
          <div className="flex items-start gap-2">
            <span className="shrink-0 uppercase tracking-[0.08em] text-[var(--status-ok)]">
              Expected:
            </span>
            <span className="break-all text-[var(--status-ok)]">
              {JSON.stringify(expectedOutput.trim())}
            </span>
          </div>
        </div>

        {/* Embedded Monaco Code-Patch Island */}
        <div className="min-h-[260px] flex-1 bg-[var(--bg-code)]">
          <Editor
            height="280px"
            theme={getCodemonMonacoTheme(themeMode)}
            beforeMount={ensureCodemonMonacoThemes}
            language={ARENA_MONACO_LANG[language] ?? language}
            value={code}
            onChange={(v) => onChangeCode(v ?? "")}
            onMount={handleMount}
            options={{
              lineNumbers: "on",
              minimap: { enabled: false },
              fontSize: 14.5,
              automaticLayout: true,
              scrollBeyondLastLine: false,
              tabSize: language === "python" ? 4 : 2,
              padding: { top: 10, bottom: 10 },
            }}
          />
        </div>

        {/* Action Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] bg-[var(--bg-surface)] px-6 py-3.5">
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={onResetCode}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] uppercase tracking-[0.06em] text-[var(--text-secondary)] transition-colors hover:border-[var(--border-strong)] hover:text-[var(--text-primary)] disabled:opacity-50"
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
              className={`inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] border px-3 py-2 font-mono text-[13px] uppercase tracking-[0.06em] transition-colors disabled:opacity-50 ${
                confirmForfeitTurn
                  ? "border-[var(--status-err)] bg-[var(--status-err)] text-[var(--bg-canvas)]"
                  : "border-[var(--border)] bg-[var(--bg-canvas)] text-[var(--text-muted)] hover:text-[var(--status-err)]"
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
            className="inline-flex cursor-pointer items-center gap-2 rounded-[2px] bg-[var(--accent)] px-5 py-2.5 font-mono text-xs uppercase tracking-[0.08em] text-[var(--bg-canvas)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Terminal className="h-4 w-4" />
            )}
            Compile &amp; Strike
            <kbd className="rounded-[2px] border border-current/25 px-1.5 py-0.5 font-mono text-xs">
              ⌘↵
            </kbd>
          </button>
        </div>
      </motion.div>
    </motion.div>
  );
}

export default function BossArenaPage() {
  const activeUsername = useAuthStore((s) => s.activeUser?.username ?? null);
  return (
    <BossArenaContent
      key={activeUsername ?? "__anon__"}
      activeUsername={activeUsername}
    />
  );
}

function BossArenaContent({ activeUsername }: { activeUsername: string | null }) {
  const [arenaSection, setArenaSection] = useState<"duels" | "bughunt" | "dsa">(
    () => readUserUiState(activeUsername).arenaSection ?? "duels",
  );
  const [dsaAvailable, setDsaAvailable] = useState<boolean>(true);
  const [arenaMode, setArenaMode] = useState<ArenaMode>(
    () => readUserUiState(activeUsername).arenaMode ?? "ranked",
  );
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
  const [loadoutModalOpen, setLoadoutModalOpen] = useState(false);
  const [deckModalOpen, setDeckModalOpen] = useState(false);
  const [rulesModalOpen, setRulesModalOpen] = useState(false);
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

  useEffect(() => {
    if (!activeUsername) return;
    writeUserUiState({ arenaSection, arenaMode }, activeUsername);
  }, [activeUsername, arenaSection, arenaMode]);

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

  const updateSoloCode = useCallback(
    (val: string) => {
      soloCodeRef.current = val;
      setSoloCode(val);
      if (activeChallenge) {
        saveDraft(
          `arena_battle:${activeChallenge.challenge_id}:${activeChallenge.language}`,
          val,
          activeUsername,
        );
      }
    },
    [activeChallenge, activeUsername],
  );

  const updatePvpCode = useCallback(
    (val: string) => {
      pvpCodeRef.current = val;
      setPvpCode(val);
      if (pvpRoom?.active_challenge) {
        saveDraft(
          `arena_battle:${pvpRoom.active_challenge.challenge_id}:${pvpRoom.active_challenge.language}`,
          val,
          activeUsername,
        );
      }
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
    [activeUsername, pvpRoom, pvpSeat, pvpSeatToken],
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
        const [healthRes, dsaRes, user] = await Promise.all([
          checkHealth().catch(() => null),
          fetchDsaBankStatus().catch(() => ({ available: false })),
          fetchDemoUser(),
        ]);
        if (!active) return;
        setDsaAvailable(Boolean(dsaRes?.available));
        if (!dsaRes?.available) {
          setArenaSection("duels");
        }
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
          const savedPvp = getDraft(
            `arena_battle:${next.active_challenge.challenge_id}:${next.active_challenge.language}`,
            activeUsername,
          );
          updatePvpCode(savedPvp ?? next.active_challenge.buggy_code);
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
  }, [pvpRoom, refreshLobby, updatePvpCode, activeUsername]);

  // Auto-clear 2-step destructive confirmations after 5s
  useEffect(() => {
    if (!confirmForfeit) return;
    const t = window.setTimeout(() => setConfirmForfeit(false), 5000);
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
      const savedSolo = getDraft(
        `arena_battle:${chal.challenge_id}:${chal.language}`,
        activeUsername,
      );
      soloCodeRef.current = savedSolo ?? chal.buggy_code;
      setSoloCode(savedSolo ?? chal.buggy_code);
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
    <div className="relative min-h-screen overflow-x-hidden bg-[var(--bg-canvas)] pb-20 text-[var(--fg-primary)] md:pb-12">
      <AppNavbar
        sandboxReady={sandboxReady}
        username={lobby?.username ?? null}
        eloRating={lobby?.elo_rating ?? null}
      />

      <main
        className={`relative z-10 mx-auto px-4 pt-24 pb-12 ${
          arenaSection === "bughunt" && !battle && !pvpRoom
            ? "max-w-[1800px] sm:px-6 lg:px-8"
            : "max-w-[1440px] sm:px-8 lg:px-12"
        }`}
      >
        {errorBanner && (
          <div
            role="alert"
            className="mb-6 flex items-center justify-between gap-3 rounded-[2px] border border-[var(--status-err)]/50 bg-[var(--status-err)]/10 px-4 py-3 font-mono text-xs text-[var(--status-err)]"
          >
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{errorBanner}</span>
            </div>
            <button
              type="button"
              onClick={() => setErrorBanner(null)}
              aria-label="Dismiss alert"
              className="cursor-pointer rounded-[2px] border border-[var(--status-err)]/40 bg-[var(--bg-canvas)] px-2 py-0.5 text-[13px]"
            >
              Dismiss
            </button>
          </div>
        )}

        {/* STAGE 1: ARENA LOBBY */}
        {!battle && !pvpRoom ? (
          <>
            <div className="mb-6 flex flex-wrap items-center justify-between gap-4 border-b border-[var(--border)] pb-4">
              <div className="flex flex-wrap items-center gap-6">
                {(
                  [
                    { id: "duels", label: "01 · Duels & Bosses" },
                    { id: "bughunt", label: "02 · Bug Hunt" },
                    ...(dsaAvailable
                      ? [{ id: "dsa", label: "03 · DSA Practice (250)" } as const]
                      : []),
                  ] as const
                ).map((item) => {
                  const active = arenaSection === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setArenaSection(item.id)}
                      className={`relative cursor-pointer pb-2 text-xs font-medium transition-colors ${
                        active
                          ? "text-[var(--fg-primary)]"
                          : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                      }`}
                    >
                      {item.label}
                      {active && (
                        <motion.span
                          layoutId="arena-section-line"
                          className="absolute right-0 -bottom-[17px] left-0 h-[2px] bg-[var(--accent)]"
                        />
                      )}
                    </button>
                  );
                })}
              </div>
              {lobby && (
                <div className="flex items-center gap-3 text-xs tabular-nums">
                  <span className="font-medium text-[var(--fg-secondary)]">
                    Live Elo
                  </span>
                  <span className="text-base font-medium text-[var(--accent)]">
                    {lobby.elo_rating}
                  </span>
                </div>
              )}
            </div>

            {arenaSection === "bughunt" ? (
              <BugHuntSection onTelemetryRefresh={refreshLobby} />
            ) : arenaSection === "dsa" ? (
              <DsaPracticeSection
                userId={lobby?.user_id ?? null}
                onTelemetryRefresh={refreshLobby}
              />
            ) : (
              <>
                <Reveal>
                  <section className="relative overflow-hidden rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-6 sm:p-8">
                    <div className="flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
                      <div className="flex flex-col items-start gap-5 sm:flex-row sm:items-center">
                        <ArenaGeometry
                          seed="arena-combat-core"
                          variant="boss"
                          active
                          className="h-20 w-20 shrink-0 text-[var(--fg-primary)] sm:h-24 sm:w-24"
                        />
                        <div>
                          <EditorialLabel>Arena</EditorialLabel>
                          <h1 className="mt-2 text-[clamp(2rem,4.4vw,3.8rem)] font-medium leading-[0.98] tracking-[-0.04em] text-[var(--fg-primary)]">
                            Patch under the clock.
                          </h1>
                          <p className="mt-2 text-sm text-[var(--fg-secondary)]">
                            {untimedMode ? "Untimed pace" : "45s / turn"} · +14 to +28 Elo on win
                          </p>
                        </div>
                      </div>

                      {/* Rating */}
                      <div className="shrink-0 border-l border-[var(--border)] pl-6 lg:text-right">
                        <div className="text-xs font-medium text-[var(--fg-secondary)]">
                          Current Rating
                        </div>
                        <div className="mt-1 text-[clamp(2.4rem,4vw,3.6rem)] font-medium leading-none tracking-[-0.04em] tabular-nums text-[var(--fg-primary)]">
                          {lobby ? (
                            <AnimatedNumber value={lobby.elo_rating} />
                          ) : (
                            "—"
                          )}
                        </div>
                        <div className="mt-2 text-xs font-medium text-[var(--fg-secondary)]">
                          {lobby?.deck.length ?? 0} Cards · {lobby?.bosses.length ?? 0} Bosses
                        </div>
                      </div>
                    </div>

                    {/* Hairline Mode Selector + Popup Triggers */}
                    <div className="mt-7 flex flex-wrap items-center justify-between gap-4 border-t border-[var(--border)] pt-5">
                      <div className="flex flex-wrap items-center gap-6">
                        {(
                          [
                            { id: "ranked", label: "Ranked Duel" },
                            { id: "boss", label: "Boss Raid" },
                            { id: "pvp", label: "1v1 Friend" },
                            { id: "blitz", label: "Speed Blitz" },
                            { id: "leaderboard", label: "Standings" },
                          ] as const
                        ).map((tab) => {
                          const isCurrent = arenaMode === tab.id;
                          return (
                            <button
                              key={tab.id}
                              type="button"
                              onClick={() => {
                                setArenaMode(tab.id);
                                if (tab.id !== "boss") setUntimedMode(false);
                              }}
                              className={`relative cursor-pointer pb-1.5 text-xs font-medium transition-colors ${
                                isCurrent
                                  ? "text-[var(--accent)]"
                                  : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                              }`}
                            >
                              {tab.label}
                              {isCurrent && (
                                <motion.span
                                  layoutId="arena-mode-line"
                                  className="absolute right-0 bottom-0 left-0 h-[1.5px] bg-[var(--accent)]"
                                />
                              )}
                            </button>
                          );
                        })}

                        {arenaMode === "boss" && (
                          <button
                            type="button"
                            aria-pressed={untimedMode}
                            onClick={() => setUntimedMode((prev) => !prev)}
                            className={`inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] border px-3 py-1 text-xs font-medium transition-colors ${
                              untimedMode
                                ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                                : "border-[var(--border)] bg-[var(--bg-canvas)] text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                            }`}
                          >
                            <Clock className="h-3 w-3" />
                            {untimedMode ? "Untimed: ON" : "45s Clock"}
                          </button>
                        )}
                      </div>

                      {lobby && (
                        <div className="flex flex-wrap items-center gap-2.5">
                          <button
                            type="button"
                            onClick={() => setLoadoutModalOpen(true)}
                            className="inline-flex cursor-pointer items-center gap-2 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--fg-primary)] transition-colors hover:border-[var(--accent)]"
                          >
                            <span>Loadout ({selectedLoadout.length}/3)</span>
                            {activeLoadoutSynergies.length > 0 && (
                              <span className="text-[var(--accent)]">
                                · {activeLoadoutSynergies.length} Synergy
                              </span>
                            )}
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeckModalOpen(true)}
                            className="inline-flex cursor-pointer items-center gap-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--fg-secondary)] transition-colors hover:border-[var(--border-strong)] hover:text-[var(--fg-primary)]"
                          >
                            Concept Deck ({lobby.deck.length})
                          </button>
                          <button
                            type="button"
                            onClick={() => setRulesModalOpen(true)}
                            className="inline-flex cursor-pointer items-center gap-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--fg-secondary)] transition-colors hover:border-[var(--border-strong)] hover:text-[var(--fg-primary)]"
                          >
                            Rules
                          </button>
                        </div>
                      )}
                    </div>
                  </section>
                </Reveal>

            {arenaMode === "ranked" ? (
              <RankedDuelArena
                lobby={lobby}
                onRefreshLobby={refreshLobby}
              />
            ) : arenaMode === "leaderboard" ? (
              <section className="mt-8 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-6 sm:p-8">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] pb-4">
                  <div>
                    <div className="text-xs font-medium text-[var(--accent)]">
                      Arena Standings · Top 10
                    </div>
                    <h2 className="mt-1 text-2xl font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
                      Elo &amp; Mastery Leaderboard
                    </h2>
                  </div>
                  <span className="text-xs text-[var(--fg-secondary)]">
                    Ranked by Live Elo Rating
                  </span>
                </div>

                {loading && !leaderboard ? (
                  <div className="mt-5 space-y-2.5">
                    {Array.from({ length: 4 }).map((_, i) => (
                      <div key={i} className="codemon-skeleton h-14" />
                    ))}
                  </div>
                ) : !leaderboard || leaderboard.length === 0 ? (
                  <div className="mt-6 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] p-6 text-center text-xs text-[var(--fg-secondary)]">
                    No ranked learners found yet. Complete a Boss Raid to claim #1.
                  </div>
                ) : (
                  <div className="mt-5 divide-y divide-[var(--border)] border border-[var(--border)]">
                    {leaderboard.map((entry) => {
                      const isCurrentUser =
                        lobby?.username !== undefined &&
                        entry.username === lobby.username;

                      return (
                        <div
                          key={`${entry.rank}-${entry.username}`}
                          className={`editorial-row flex flex-wrap items-center justify-between gap-4 px-5 py-4 ${
                            isCurrentUser
                              ? "bg-[var(--accent-soft)]"
                              : "bg-[var(--bg-canvas)]"
                          }`}
                        >
                          <div className="flex items-center gap-3.5">
                            <span
                              className={`inline-flex h-8 w-10 items-center justify-center rounded-[2px] border text-xs font-medium tabular-nums ${
                                entry.rank === 1
                                  ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                                  : "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--fg-secondary)]"
                              }`}
                            >
                              #{entry.rank}
                            </span>
                            <div>
                              <div className="flex items-center gap-2">
                                <span className="text-sm font-medium text-[var(--fg-primary)]">
                                  @{entry.username}
                                </span>
                                {isCurrentUser && (
                                  <span className="rounded-[2px] bg-[var(--accent)] px-1.5 py-0.5 text-xs font-medium text-[var(--accent-fg)]">
                                    You
                                  </span>
                                )}
                              </div>
                              <div className="mt-0.5 text-xs text-[var(--fg-secondary)]">
                                {entry.mastered_concepts}/6 mastered concepts
                              </div>
                            </div>
                          </div>

                          <div className="flex items-center gap-6 tabular-nums">
                            <div className="text-right">
                              <div className="text-xs text-[var(--fg-muted)]">
                                Wins
                              </div>
                              <div className="text-sm font-medium text-[var(--fg-primary)]">
                                {entry.total_wins}W / {entry.total_matches}M
                              </div>
                            </div>
                            <div className="text-right">
                              <div className="text-xs text-[var(--fg-muted)]">
                                Elo
                              </div>
                              <div className="text-lg font-medium text-[var(--fg-primary)]">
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
                {arenaMode !== "pvp" ? (
                  <section className="mt-8">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2 className="text-base font-medium text-[var(--fg-primary)]">
                        Select Boss Encounter
                      </h2>
                      <span className="text-sm text-[var(--fg-secondary)]">
                        {arenaMode === "blitz"
                          ? "Speed Patch Blitz: 45s turns · Fast patches trigger 1.35x Speed Crits"
                          : "Counter Boss Specialty for 1.3x Bonus Damage"}
                      </span>
                    </div>

                    {loading ? (
                      <div className="mt-4 grid grid-cols-1 gap-5 md:grid-cols-3">
                        {Array.from({ length: 3 }).map((_, i) => (
                          <div key={i} className="codemon-skeleton h-64" />
                        ))}
                      </div>
                    ) : (
                      <div className="mt-6 grid grid-cols-1 gap-6 md:grid-cols-3">
                        {lobby?.bosses.map((boss, idx) => (
                          <ScrollFlow
                            key={boss.slug}
                            variant={idx === 1 ? "column-down" : "column-up"}
                            intensity={0.45}
                          >
                            <Reveal delay={idx * 0.06}>
                              <div className="group flex h-full flex-col justify-between rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-7 transition-colors hover:border-[var(--accent)]">
                                <div>
                                  <div className="flex items-center justify-between">
                                    <span className="text-sm font-medium text-[var(--accent)]">
                                      Tier 0{boss.tier}
                                    </span>
                                    <span className="text-sm font-medium tabular-nums text-[var(--fg-secondary)]">
                                      Elo {boss.boss_elo}
                                    </span>
                                  </div>

                                  <div className="my-4 flex items-center justify-center border-y border-[var(--border)] py-3">
                                    <ArenaGeometry
                                      seed={boss.slug}
                                      variant="boss"
                                      active
                                      className="h-24 w-24 text-[var(--fg-primary)]"
                                    />
                                  </div>

                                  <h3 className="text-xl font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
                                    {boss.name}
                                  </h3>
                                  <p className="mt-2 text-sm leading-relaxed text-[var(--fg-secondary)]">
                                    {boss.description}
                                  </p>
                                  <div className="mt-3 inline-flex items-center rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-2.5 py-0.5 text-sm text-[var(--fg-secondary)]">
                                    Weak to: {boss.specialty.replace(/_/g, " ")}
                                  </div>
                                </div>

                                <div className="mt-6 space-y-3 border-t border-[var(--border)] pt-4">
                                  <div className="flex items-center justify-between text-sm font-medium tabular-nums text-[var(--fg-secondary)]">
                                    <span className="inline-flex items-center gap-1">
                                      <Shield className="h-3.5 w-3.5 text-[var(--fg-primary)]" />
                                      {boss.max_hp} HP
                                    </span>
                                    <span className="inline-flex items-center gap-1">
                                      <Flame className="h-3.5 w-3.5 text-[var(--accent)]" />
                                      {boss.attack_power} ATK
                                    </span>
                                  </div>

                                  <Button
                                    type="button"
                                    variant="primary"
                                    size="md"
                                    disabled={busyAction}
                                    onClick={() => void handleStartBattle(boss.slug)}
                                    className="w-full"
                                  >
                                    Enter Arena →
                                  </Button>
                                </div>
                              </div>
                            </Reveal>
                          </ScrollFlow>
                        ))}
                      </div>
                    )}
                  </section>
                ) : (
                  /* 1v1 Friend Room Lobby */
                  <section className="mt-8 grid grid-cols-1 gap-6 md:grid-cols-2">
                    <div className="flex flex-col justify-between rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-6">
                      <div>
                        <div className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--accent)]">
                          <Users className="h-3.5 w-3.5" />
                          Host a Duel
                        </div>
                        <h2 className="mt-3 text-2xl font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
                          Create 1v1 Friend Room
                        </h2>
                        <p className="mt-2 text-sm leading-relaxed text-[var(--fg-secondary)]">
                          Creates a 6-character duel room with alternating 45s code-patch rounds.
                        </p>
                      </div>

                      <button
                        type="button"
                        disabled={busyAction || loading}
                        onClick={() => void handleCreatePvpRoom()}
                        className="mt-6 inline-flex cursor-pointer items-center justify-center gap-2 rounded-[2px] bg-[var(--accent)] px-5 py-3 text-sm font-medium text-[var(--accent-fg)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {busyAction ? (
                          <Loader2 className="h-4 w-4 animate-spin" />
                        ) : (
                          <Users className="h-4 w-4" />
                        )}
                        Create Duel Room
                      </button>
                    </div>

                    <div className="flex flex-col justify-between rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-6">
                      <div>
                        <div className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--fg-primary)]">
                          <Swords className="h-3.5 w-3.5 text-[var(--accent)]" />
                          Join a Duel
                        </div>
                        <h2 className="mt-3 text-2xl font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
                          Enter Friend Room Code
                        </h2>

                        <div className="mt-4 space-y-3">
                          <div>
                            <label
                              htmlFor="pvp-room-code-input"
                              className="block text-xs font-medium text-[var(--fg-secondary)]"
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
                              className="mt-1 w-full rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-3.5 py-2.5 font-mono text-sm tracking-[0.18em] text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
                            />
                          </div>

                          <div>
                            <label
                              htmlFor="pvp-guest-name-input"
                              className="block text-xs font-medium text-[var(--fg-secondary)]"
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
                              className="mt-1 w-full rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-3.5 py-2.5 text-sm text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
                            />
                          </div>
                        </div>
                      </div>

                      <button
                        type="button"
                        disabled={busyAction || !joinCodeInput.trim()}
                        onClick={() => void handleJoinPvpRoom()}
                        className="mt-6 inline-flex cursor-pointer items-center justify-center gap-2 rounded-[2px] border border-[var(--border-strong)] bg-[var(--fg-primary)] px-5 py-3 text-xs font-medium text-[var(--bg-canvas)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        Join Friend Duel
                        <ArrowRight className="h-4 w-4" />
                      </button>
                    </div>
                  </section>
                )}
              </>
            )}
          </>
            )}

            {/* Loadout Picker Popup (shared across all Arena modes) */}
            <Modal
              open={loadoutModalOpen && Boolean(lobby && lobby.deck.length > 0)}
              onClose={() => setLoadoutModalOpen(false)}
              title={`3-Card Battle Loadout (${selectedLoadout.length}/3)`}
              subtitle="Toggle up to 3 unlocked cards to activate Domain Synergies for Boss Raids and 1v1 Duels."
              maxWidthClass="max-w-3xl"
            >
              {lobby && (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center gap-2">
                    {activeLoadoutSynergies.length > 0 ? (
                      activeLoadoutSynergies.map((syn) => (
                        <span
                          key={syn.id}
                          title={syn.description}
                          className="inline-flex items-center gap-1 rounded-[2px] border border-[var(--accent-border)] bg-[var(--accent-soft)] px-2.5 py-1 text-xs font-medium text-[var(--accent)]"
                        >
                          <Sparkles className="h-3 w-3" />
                          {syn.name}: {syn.description}
                        </span>
                      ))
                    ) : (
                      <span className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-2.5 py-1 text-xs text-[var(--fg-secondary)]">
                        No Synergy Active
                      </span>
                    )}
                  </div>

                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {lobby.deck.map((card) => {
                      const active = selectedLoadout.includes(card.slug);
                      return (
                        <button
                          key={card.slug}
                          type="button"
                          onClick={() => toggleLoadoutCard(card.slug)}
                          className={`flex cursor-pointer items-center justify-between gap-2 rounded-[2px] border px-3 py-2 text-left text-xs font-medium transition-colors ${
                            active
                              ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--fg-primary)]"
                              : "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--fg-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--fg-primary)]"
                          }`}
                        >
                          <span className="flex items-center gap-2">
                            <span
                              className={`h-2 w-2 rounded-full ${
                                active ? "bg-[var(--accent)]" : "bg-[var(--border-strong)]"
                              }`}
                            />
                            <span>{card.title}</span>
                          </span>
                          <span className="tabular-nums text-[var(--fg-secondary)]">
                            OVR {card.ovr}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </Modal>

            {/* Arena Rules Popup (shared across all Arena modes) */}
            <Modal
              open={rulesModalOpen}
              onClose={() => setRulesModalOpen(false)}
              title="Arena Rules & Elo"
              subtitle="Scoring, timers, and loadout bonuses."
              maxWidthClass="max-w-lg"
            >
              <div className="divide-y divide-[var(--border)] border-y border-[var(--border)] text-sm">
                <div className="flex justify-between py-3">
                  <span className="text-[var(--fg-secondary)]">Turn Clock</span>
                  <span className="font-medium text-[var(--fg-primary)]">
                    {untimedMode ? "Untimed" : "45s per turn (90s Ranked)"}
                  </span>
                </div>
                <div className="flex justify-between py-3">
                  <span className="text-[var(--fg-secondary)]">Format</span>
                  <span className="font-medium text-[var(--fg-primary)]">HP Clash / Best of 3</span>
                </div>
                <div className="flex justify-between py-3">
                  <span className="text-[var(--fg-secondary)]">Win Reward</span>
                  <span className="font-medium tabular-nums text-[var(--fg-primary)]">+14 to +28 Elo</span>
                </div>
                <div className="flex justify-between py-3">
                  <span className="text-[var(--fg-secondary)]">Loss Risk</span>
                  <span className="font-medium tabular-nums text-[var(--accent)]">-10 to -22 Elo</span>
                </div>
                <div className="flex justify-between py-3">
                  <span className="text-[var(--fg-secondary)]">Speed Crit</span>
                  <span className="font-medium text-[var(--fg-primary)]">1.35x damage on fast fixes</span>
                </div>
              </div>
            </Modal>

            {/* Concept Card Deck Popup (shared across all Arena modes) */}
            <Modal
              open={deckModalOpen && Boolean(lobby)}
              onClose={() => setDeckModalOpen(false)}
              title="BKT Concept Card Deck"
              subtitle="Level up chapter mastery in Skill Tree to seal cards with a 1.25x attack multiplier."
              maxWidthClass="max-w-5xl"
            >
              <div className="mb-4 flex items-center justify-end">
                <Link
                  href="/skill-tree"
                  className="text-xs font-medium text-[var(--accent)] hover:underline"
                >
                  Level up in Skill Tree →
                </Link>
              </div>
              <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
                {lobby?.deck.map((card) => {
                  const cal = calibrationBySlug[card.slug];
                  return (
                    <div key={card.slug} className="space-y-2">
                      {cal?.needsCalibration && (
                        <div className="flex items-center justify-between rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs text-[var(--fg-primary)]">
                          <span>
                            Needs Calibration
                            {cal.daysIdle !== null
                              ? ` · ${cal.daysIdle}d idle`
                              : ""}
                          </span>
                          <Link
                            href={`/workspace/${card.slug}?stage=practice`}
                            className="font-medium text-[var(--accent)] underline"
                          >
                            Recalibrate →
                          </Link>
                        </div>
                      )}
                      <FifaConceptCard card={card} />
                    </div>
                  );
                })}
              </div>
            </Modal>
          </>
        ) : pvpRoom ? (
          /* STAGE 2B: ACTIVE 1v1 FRIEND DUEL TABLE */
          <section className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-4 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-5 py-4">
              <div className="flex flex-wrap items-center gap-3">
                <span className="rounded-[2px] border border-[var(--accent)]/40 bg-[var(--accent-soft)] px-3 py-1 font-mono text-xs text-[var(--accent)]">
                  1v1 ROOM · {pvpRoom.room_code}
                </span>
                {pvpRoom.ranked === false ? (
                  <span className="rounded-[2px] border border-[var(--status-warn)]/40 bg-[var(--status-warn)]/10 px-2.5 py-1 font-mono text-xs text-[var(--status-warn)]">
                    Unranked Practice Duel
                  </span>
                ) : (
                  <span className="rounded-[2px] border border-[var(--status-ok)]/40 bg-[var(--status-ok)]/10 px-2.5 py-1 font-mono text-xs text-[var(--status-ok)]">
                    Ranked Match
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => void handleCopyRoomCode()}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-2.5 py-1 font-mono text-xs text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--text-primary)]"
                >
                  {copiedRoomCode ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-[var(--status-ok)]" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      Copy Code
                    </>
                  )}
                </button>
                <span className="font-mono text-xs text-[var(--text-muted)]">
                  Round {pvpRoom.round_number} (
                  {pvpRoom.round_number % 2 === 1 ? "Host" : "Guest"} Topic) ·{" "}
                  {pvpRoom.round_phase}
                </span>
              </div>

              <button
                type="button"
                onClick={handleLeavePvp}
                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-[2px] border px-3 py-1.5 font-mono text-xs transition-colors ${
                  confirmLeavePvp
                    ? "border-[var(--status-err)] bg-[var(--status-err)] text-[var(--bg-canvas)]"
                    : "border-[var(--border)] bg-[var(--bg-canvas)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                <Flag className="h-3.5 w-3.5" />
                {confirmLeavePvp ? "Confirm Leave?" : "Leave Room"}
              </button>
            </div>

            {pvpRoom.status === "WAITING" ? (
              <div className="flex flex-col items-center rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-10 text-center">
                <ArenaGeometry
                  seed={pvpRoom.room_code}
                  variant="radar"
                  active
                  className="h-28 w-28 text-[var(--text-primary)]"
                />
                <h2 className="mt-4 font-display text-2xl font-medium text-[var(--text-primary)]">
                  Waiting for Challenger...
                </h2>
                <p className="mt-2 text-sm text-[var(--text-secondary)]">
                  Share room code{" "}
                  <span className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-2 py-0.5 font-mono text-[var(--accent)]">
                    {pvpRoom.room_code}
                  </span>{" "}
                  so your opponent can enter Seat 2.
                </p>
              </div>
            ) : pvpRoom.status === "WIN" || pvpRoom.status === "LOSS" ? (
              <motion.div
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                className="rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] p-10 text-center"
              >
                <Trophy
                  className={`mx-auto h-10 w-10 ${
                    pvpDidWin ? "text-[var(--status-ok)]" : "text-[var(--status-err)]"
                  }`}
                />
                <h2
                  className={`mt-4 font-display text-5xl font-medium tracking-[-0.04em] ${
                    pvpDidWin ? "text-[var(--status-ok)]" : "text-[var(--status-err)]"
                  }`}
                >
                  {pvpDidWin ? "VICTORY." : "DEFEAT."}
                </h2>
                <p className="mt-2 font-mono text-xs text-[var(--text-secondary)]">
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
                    className="inline-flex cursor-pointer items-center gap-2 rounded-[2px] bg-[var(--accent)] px-5 py-2.5 font-mono text-xs uppercase tracking-[0.08em] text-[var(--bg-canvas)] hover:opacity-90"
                  >
                    <RotateCcw className="h-4 w-4" />
                    Back to Arena Lobby
                  </button>
                </div>
              </motion.div>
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
                          className={`rounded-[2px] border p-5 ${
                            isMe
                              ? "border-[var(--accent)] bg-[var(--bg-surface)]"
                              : "border-[var(--border)] bg-[var(--bg-surface)]"
                          }`}
                        >
                          <div className="flex items-center justify-between">
                            <div>
                              <div className="flex items-center gap-2 font-mono text-xs uppercase tracking-[0.1em] text-[var(--text-muted)]">
                                <span>
                                  {tag} {isMe ? "(YOU)" : ""}
                                </span>
                                {!isMe && opponentStatus && (
                                  <span
                                    className={`inline-flex items-center gap-1 rounded-[2px] border px-2 py-0.5 text-xs ${
                                      opponentStatus === "fault"
                                        ? "border-[var(--status-err)]/50 bg-[var(--status-err)]/15 text-[var(--status-err)]"
                                        : opponentStatus === "compiling"
                                          ? "border-[var(--status-warn)]/50 bg-[var(--status-warn)]/15 text-[var(--status-warn)]"
                                          : "border-[var(--border-strong)] bg-[var(--bg-canvas)] text-[var(--text-primary)]"
                                    }`}
                                  >
                                    {opponentStatus === "editing"
                                      ? "Editing…"
                                      : opponentStatus === "compiling"
                                        ? "Compiling…"
                                        : pvpRoom.last_round_result
                                              ?.classified_error_tag
                                          ? `Hit ${pvpRoom.last_round_result.classified_error_tag}`
                                          : "Hit a fault"}
                                  </span>
                                )}
                              </div>
                              <div className="mt-1 font-display text-lg font-medium text-[var(--text-primary)]">
                                {seat.name} · <span className="font-mono text-sm">Elo {seat.elo}</span>
                              </div>
                            </div>
                            <span className="font-mono text-sm tabular-nums text-[var(--text-primary)]">
                              <AnimatedNumber value={seat.hp} /> / {seat.max_hp}{" "}
                              HP
                            </span>
                          </div>
                          <div className="mt-3 h-[4px] w-full overflow-hidden bg-[var(--bg-canvas)]">
                            <motion.div
                              className={`h-full ${
                                isMe ? "bg-[var(--status-ok)]" : "bg-[var(--status-err)]"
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
                  <div className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-5 py-3.5 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-xs text-[var(--text-primary)]">
                        Last Round: Host{" "}
                        <span className="text-[var(--status-ok)]">
                          {pvpRoom.last_round_result.host_damage_dealt} DMG
                        </span>{" "}
                        · Guest{" "}
                        <span className="text-[var(--accent)]">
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
                                className={`rounded-[2px] border px-2 py-0.5 font-mono text-xs ${modifierPillClass(m)}`}
                              >
                                {m}
                              </span>
                            ),
                          )}
                        </div>
                      )}
                    </div>
                    <p className="mt-1.5 text-sm text-[var(--text-secondary)]">
                      {pvpRoom.last_round_result.explanation}
                    </p>
                    {pvpRoom.last_round_result.feedback && (
                      <div className="mt-2 rounded-[2px] border border-[var(--status-err)]/40 bg-[var(--bg-canvas)] p-2.5 font-mono text-[13.5px] text-[var(--status-err)]">
                        {pvpRoom.last_round_result.classified_error_tag && (
                          <span className="mr-2 rounded-[2px] bg-[var(--status-err)]/15 px-1.5 py-0.5 text-xs">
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
                          className="inline-flex items-center gap-1.5 rounded-[2px] border border-[var(--status-warn)]/50 bg-[var(--status-warn)]/12 px-3 py-1.5 font-mono text-xs text-[var(--status-warn)]"
                        >
                          Practice This Bug in Workspace →
                        </Link>
                      </div>
                    )}
                  </div>
                )}

                {pvpWaitingForOtherAnswer && (
                  <div className="flex items-center justify-center gap-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-5 font-mono text-xs text-[var(--accent)]">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Patch graded — waiting for{" "}
                    {pvpOppSeatObj?.name ?? "opponent"}...
                  </div>
                )}

                {pvpModalDismissed &&
                  pvpRoom.round_phase === "CHALLENGE" &&
                  !pvpMySeatObj?.has_answered && (
                    <div className="flex items-center justify-between rounded-[2px] border border-[var(--status-warn)]/50 bg-[var(--bg-surface)] px-5 py-4">
                      <span className="font-mono text-xs text-[var(--status-warn)]">
                        Round {pvpRoom.round_number} code-patch challenge active.
                      </span>
                      <button
                        type="button"
                        onClick={() => setPvpModalDismissed(false)}
                        className="cursor-pointer rounded-[2px] bg-[var(--accent)] px-4 py-2 font-mono text-xs uppercase text-[var(--bg-canvas)]"
                      >
                        Resume Patch
                      </button>
                    </div>
                  )}

                {pvpRoom.round_phase === "PICK" && pvpMySeatObj && (
                  <div className="space-y-4">
                    <div className="text-[14px] font-medium text-[var(--fg-secondary)]">
                      {pvpMySeatObj.picked_slug
                        ? "Card locked — waiting for opponent pick"
                        : "Pick a concept card for this round"}
                    </div>
                    <div className="flex flex-nowrap gap-6 overflow-x-auto pb-2 snap-x snap-mandatory">
                      {pvpMySeatObj.deck.map((card) => (
                        <div key={card.slug} className="min-w-[240px] flex-1 snap-start">
                          <FifaConceptCard
                            card={card}
                            compact
                            selected={pvpMySeatObj.picked_slug === card.slug}
                            disabled={
                              busyAction || Boolean(pvpMySeatObj.picked_slug)
                            }
                            onSelect={(c) => void handlePlayPvpCard(c)}
                          />
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </section>
        ) : battle && battle.status !== "ACTIVE" ? (
          /* STAGE 3: STAGED POST-DUEL ELO SUMMARY */
          <motion.section
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45, ease: MOTION_EASINGS.expoOut }}
            className="mx-auto max-w-2xl rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] p-8 text-center sm:p-12"
          >
            <div className="font-mono text-xs uppercase tracking-[0.18em] text-[var(--text-muted)]">
              — Encounter Resolved · vs {battle.boss.name}
            </div>
            <motion.h2
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5, delay: 0.08, ease: MOTION_EASINGS.expoOut }}
              className={`mt-4 font-display text-[clamp(3rem,8vw,5.5rem)] font-medium leading-[0.9] tracking-[-0.05em] ${
                battle.status === "WIN"
                  ? "text-[var(--status-ok)]"
                  : "text-[var(--status-err)]"
              }`}
            >
              {battle.status === "WIN" ? "VICTORY." : "DEFEAT."}
            </motion.h2>
            <p className="mt-3 font-mono text-xs text-[var(--text-secondary)]">
              {battle.turn} turns · {turnLog.filter((t) => t.passed).length} verified patches
            </p>

            {lastTurn && lastTurn.elo_after !== null && (
              <motion.div
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.45, delay: 0.18, ease: MOTION_EASINGS.expoOut }}
                className="mt-8 grid grid-cols-2 divide-x divide-[var(--border)] rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] p-6"
              >
                <div>
                  <div className="font-mono text-xs uppercase tracking-[0.14em] text-[var(--text-muted)]">
                    New Elo
                  </div>
                  <div className="mt-2 font-display text-4xl font-medium tabular-nums text-[var(--text-primary)]">
                    <AnimatedNumber value={lastTurn.elo_after} />
                  </div>
                </div>
                <div>
                  <div className="font-mono text-xs uppercase tracking-[0.14em] text-[var(--text-muted)]">
                    Elo Delta
                  </div>
                  <motion.div
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.45, delay: 0.3, ease: MOTION_EASINGS.expoOut }}
                    className={`mt-2 font-mono text-3xl font-medium tabular-nums ${
                      (lastTurn.elo_delta ?? 0) >= 0
                        ? "text-[var(--status-ok)]"
                        : "text-[var(--status-err)]"
                    }`}
                  >
                    {(lastTurn.elo_delta ?? 0) >= 0 ? "+" : ""}
                    {lastTurn.elo_delta}
                  </motion.div>
                </div>
              </motion.div>
            )}

            <div className="mt-8 flex flex-wrap justify-center gap-3">
              <button
                type="button"
                onClick={() => {
                  setBattle(null);
                  setLastTurn(null);
                  setTurnLog([]);
                  void refreshLobby();
                }}
                className="inline-flex cursor-pointer items-center gap-2 rounded-[2px] bg-[var(--accent)] px-5 py-2.5 font-mono text-xs uppercase tracking-[0.08em] text-[var(--bg-canvas)] hover:opacity-90"
              >
                <RotateCcw className="h-4 w-4" />
                Return to Arena
              </button>
              <Link
                href="/studio"
                className="inline-flex items-center gap-2 rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-5 py-2.5 font-mono text-xs uppercase tracking-[0.08em] text-[var(--text-primary)] hover:border-[var(--accent)]"
              >
                Train in Studio
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </motion.section>
        ) : battle ? (
          /* STAGE 2A: ACTIVE BOSS DUEL TABLE */
          <section className="space-y-12">
            <CountdownOverlay
              triggerKey={battle.battle_id}
              subtitle={`${battle.boss.name} · Elo ${battle.boss.boss_elo}`}
            />

            {/* Hero Battlefield: Challenger vs Boss */}
            <div className="rounded-[8px] bg-[var(--bg-surface)] p-6">
              <div className="grid grid-cols-1 items-center gap-6 md:grid-cols-12">
                {/* Challenger */}
                <motion.div
                  key={`player-${battle.turn}-${battle.player_hp}`}
                  animate={
                    lastTurn && lastTurn.damage_to_player > 0
                      ? { x: [0, -5, 5, -3, 3, 0] }
                      : { x: 0 }
                  }
                  transition={{ duration: 0.28 }}
                  className="relative rounded-[8px] bg-[var(--bg-elevated)] p-6 md:col-span-5"
                >
                  <div className="flex items-baseline justify-between gap-3">
                    <div>
                      <span className="text-[12px] text-[var(--fg-muted)]">
                        Challenger
                      </span>
                      <div className="mt-1 flex items-baseline gap-2.5">
                        <span className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--fg-primary)]">
                          @{lobby?.username ?? "player"}
                        </span>
                        <span className="font-mono text-[14px] tabular-nums text-[var(--fg-secondary)]">
                          {lobby?.elo_rating ?? "—"} Elo
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="mt-5 flex items-center gap-3">
                    <div className="h-5 flex-1 overflow-hidden rounded-[6px] bg-[var(--bg-canvas)]">
                      <motion.div
                        className="h-full rounded-[6px] transition-colors duration-300"
                        style={{
                          backgroundColor:
                            battle.player_hp > 40 ? "var(--success)" : "var(--danger)",
                        }}
                        animate={{
                          width: `${Math.max(0, (battle.player_hp / battle.player_max_hp) * 100)}%`,
                        }}
                        transition={{ duration: 0.35 }}
                      />
                    </div>
                    <span className="shrink-0 font-mono text-[14px] font-medium tabular-nums text-[var(--fg-primary)]">
                      <AnimatedNumber value={battle.player_hp} /> / {battle.player_max_hp}
                    </span>
                  </div>

                  {lastTurn && lastTurn.damage_to_player > 0 && (
                    <motion.span
                      key={`p-dmg-${battle.turn}`}
                      initial={{ opacity: 0, y: 10 }}
                      animate={{ opacity: 1, y: -4 }}
                      className="absolute -top-3 right-4 rounded-[4px] bg-[var(--danger)] px-2.5 py-0.5 font-mono text-[12px] font-medium text-[var(--accent-fg)]"
                    >
                      -{lastTurn.damage_to_player} HP
                    </motion.span>
                  )}
                </motion.div>

                {/* Center Turn & Quiet Forfeit */}
                <div className="flex flex-col items-center justify-center gap-2 text-center md:col-span-2">
                  <div className="font-mono text-[14px] font-medium tabular-nums text-[var(--fg-primary)]">
                    Turn {battle.turn}
                  </div>
                  <button
                    type="button"
                    onClick={handleResetArena}
                    className={`cursor-pointer rounded-[4px] px-2.5 py-1 text-[12px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)] ${
                      confirmForfeit
                        ? "bg-[var(--danger-soft)] font-medium text-[var(--danger)]"
                        : "text-[var(--fg-muted)] hover:text-[var(--danger)]"
                    }`}
                  >
                    {confirmForfeit ? "Confirm forfeit?" : "Forfeit"}
                  </button>
                </div>

                {/* Boss with Distinct Sigil Area */}
                <motion.div
                  key={`boss-${battle.turn}-${battle.boss.hp}`}
                  animate={
                    lastTurn && lastTurn.damage_to_boss > 0
                      ? { x: [0, 5, -5, 3, -3, 0] }
                      : { x: 0 }
                  }
                  transition={{ duration: 0.28 }}
                  className="relative rounded-[8px] bg-[var(--bg-elevated)] p-6 md:col-span-5"
                >
                  <div className="flex items-center gap-4">
                    <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-[8px] bg-[var(--bg-canvas)]">
                      <ArenaGeometry
                        seed={battle.boss.slug}
                        variant="boss"
                        active
                        className="h-14 w-14 text-[var(--fg-secondary)]"
                      />
                    </div>
                    <div className="min-w-0 flex-1">
                      <span className="text-[12px] text-[var(--fg-muted)]">
                        Boss
                      </span>
                      <div className="mt-1 flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
                        <span className="truncate text-[20px] font-semibold tracking-[-0.02em] text-[var(--fg-primary)]">
                          {battle.boss.name}
                        </span>
                        <span className="font-mono text-[14px] tabular-nums text-[var(--fg-secondary)]">
                          {battle.boss.boss_elo} Elo
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="mt-5 flex items-center gap-3">
                    <div className="h-5 flex-1 overflow-hidden rounded-[6px] bg-[var(--bg-canvas)]">
                      <motion.div
                        className="h-full rounded-[6px] bg-[var(--danger)]"
                        animate={{
                          width: `${Math.max(0, (battle.boss.hp / battle.boss.max_hp) * 100)}%`,
                        }}
                        transition={{ duration: 0.35 }}
                      />
                    </div>
                    <span className="shrink-0 font-mono text-[14px] font-medium tabular-nums text-[var(--fg-primary)]">
                      <AnimatedNumber value={battle.boss.hp} /> / {battle.boss.max_hp}
                    </span>
                  </div>

                  {lastTurn && lastTurn.damage_to_boss > 0 && (
                    <motion.span
                      key={`b-dmg-${battle.turn}`}
                      initial={{ opacity: 0, y: 10 }}
                      animate={{ opacity: 1, y: -4 }}
                      className="absolute -top-3 right-4 rounded-[4px] bg-[var(--danger)] px-2.5 py-0.5 font-mono text-[12px] font-medium text-[var(--accent-fg)]"
                    >
                      -{lastTurn.damage_to_boss}
                      {lastTurn.speed_bonus > 0 ? " crit" : " dmg"}
                    </motion.span>
                  )}
                </motion.div>
              </div>
            </div>

            {/* Last Turn Combat Telemetry */}
            {lastTurn && (
              <div className="rounded-[8px] bg-[var(--bg-surface)] p-6 text-[14px]">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span
                    className={`font-medium ${
                      lastTurn.passed ? "text-[var(--success)]" : "text-[var(--danger)]"
                    }`}
                  >
                    {lastTurn.passed
                      ? `Patch passed · Dealt ${lastTurn.damage_to_boss} damage`
                      : lastTurn.timed_out
                        ? `Time expired · Took ${lastTurn.damage_to_player} damage`
                        : `Patch failed · Took ${lastTurn.damage_to_player} damage`}
                  </span>

                  <div className="flex flex-wrap items-center gap-2">
                    {lastTurn.classified_error_tag && (
                      <span className="rounded-full bg-[var(--danger-soft)] px-2.5 py-0.5 font-mono text-[12px] text-[var(--danger)]">
                        {lastTurn.classified_error_tag}
                      </span>
                    )}
                    {lastTurn.modifiers_triggered?.map((mod) => (
                      <span
                        key={mod}
                        className="rounded-full bg-[var(--bg-elevated)] px-2.5 py-0.5 text-[12px] text-[var(--fg-secondary)]"
                      >
                        {mod}
                      </span>
                    ))}
                  </div>
                </div>

                <p className="mt-2 text-[14px] text-[var(--fg-secondary)]">
                  {lastTurn.explanation}
                </p>

                {!lastTurn.passed && lastTurn.feedback && (
                  <pre className="mt-3 max-h-28 overflow-auto rounded-[6px] bg-[var(--bg-canvas)] p-3 font-mono text-[13px] leading-relaxed text-[var(--danger)]">
                    {lastTurn.feedback}
                  </pre>
                )}

                {!lastTurn.passed && lastTurn.remediation_workspace_url && (
                  <div className="mt-3">
                    <Link
                      href={lastTurn.remediation_workspace_url}
                      className="inline-flex items-center gap-1.5 text-[13px] font-medium text-[var(--fg-primary)] underline-offset-4 hover:underline"
                    >
                      Practice this bug in workspace →
                    </Link>
                  </div>
                )}
              </div>
            )}

            {/* Hand Area (Slim Inline Resume Bar + Single Horizontal Row) */}
            <div className="space-y-4">
              {activeChallenge && !challengeModalOpen && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-[8px] bg-[var(--bg-surface)] px-4 py-2.5">
                  <div className="flex items-center gap-2.5 text-[14px] text-[var(--fg-secondary)]">
                    <span className="h-2 w-2 rounded-full bg-[var(--accent)]" />
                    <span>
                      Code patch in progress ·{" "}
                      <span className="font-medium text-[var(--fg-primary)]">
                        {activeCardTitle}
                      </span>
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setChallengeModalOpen(true)}
                    className="cursor-pointer rounded-[6px] bg-[var(--accent)] px-4 py-1.5 text-[14px] font-medium text-[var(--accent-fg)] transition-colors hover:bg-[var(--accent-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
                  >
                    Resume
                  </button>
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-[16px] font-medium text-[var(--fg-primary)]">
                  Your hand
                </h2>
                <span
                  title={
                    effectiveUntimed
                      ? "No turn clock in untimed study mode"
                      : "Fix the bug before the 45s timer runs out; fast fixes trigger a 1.35x Speed Crit"
                  }
                  className="inline-flex items-center gap-1.5 rounded-full bg-[var(--bg-surface)] px-3 py-1 text-[12px] text-[var(--fg-secondary)]"
                >
                  <Clock className="h-3.5 w-3.5 text-[var(--fg-muted)]" />
                  {effectiveUntimed
                    ? "Untimed pace"
                    : "45s timer · Fast fix = 1.35x crit"}
                </span>
              </div>

              <div className="flex flex-nowrap gap-6 overflow-x-auto pb-2 snap-x snap-mandatory">
                {battle.deck.map((card) => (
                  <div
                    key={card.slug}
                    className="min-w-[230px] flex-1 snap-start transition-transform duration-150 hover:-translate-y-1"
                  >
                    <FifaConceptCard
                      card={card}
                      compact
                      counterBadge={isSpecialtyCounter(
                        card.slug,
                        battle.boss.specialty,
                      )}
                      disabled={busyAction}
                      onSelect={(c) => void handleDrawCard(c)}
                    />
                  </div>
                ))}
              </div>
            </div>

            {/* Compact Battle Log */}
            {turnLog.length > 0 && (
              <div className="rounded-[8px] bg-[var(--bg-surface)] p-6">
                <h3 className="text-[14px] font-medium text-[var(--fg-secondary)]">
                  Battle log
                </h3>
                <div className="mt-4 space-y-2">
                  {turnLog.map((entry) => (
                    <div
                      key={`${entry.turn}-${entry.cardTitle}`}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-[6px] bg-[var(--bg-elevated)] px-4 py-2.5 text-[14px]"
                    >
                      <div className="flex items-center gap-3">
                        <span className="font-mono text-[12px] tabular-nums text-[var(--fg-muted)]">
                          T{entry.turn}
                        </span>
                        <span className="font-medium text-[var(--fg-primary)]">
                          {entry.cardTitle}
                        </span>
                        <span
                          className={`font-mono text-[12px] tabular-nums ${
                            entry.passed ? "text-[var(--success)]" : "text-[var(--danger)]"
                          }`}
                        >
                          {entry.passed
                            ? `-${entry.damageToBoss} boss HP`
                            : `-${entry.damageToPlayer} self HP`}
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {entry.errorTag && (
                          <span className="rounded-full bg-[var(--danger-soft)] px-2.5 py-0.5 font-mono text-[12px] text-[var(--danger)]">
                            {entry.errorTag}
                          </span>
                        )}
                        {entry.modifiers.map((mod) => (
                          <span
                            key={mod}
                            className="rounded-full bg-[var(--bg-surface)] px-2.5 py-0.5 text-[12px] text-[var(--fg-secondary)]"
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
            onResetCode={() => {
              removeDraft(
                `arena_battle:${activeChallenge.challenge_id}:${activeChallenge.language}`,
                activeUsername,
              );
              soloCodeRef.current = activeChallenge.buggy_code;
              setSoloCode(activeChallenge.buggy_code);
            }}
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
            accentColor="var(--accent)"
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
            onResetCode={() => {
              const chal = pvpRoom.active_challenge;
              if (chal) {
                removeDraft(
                  `arena_battle:${chal.challenge_id}:${chal.language}`,
                  activeUsername,
                );
              }
              const starter = chal?.buggy_code ?? "";
              pvpCodeRef.current = starter;
              setPvpCode(starter);
            }}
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
            accentColor="var(--accent)"
          />
        )}
      </AnimatePresence>
    </div>
  );
}
