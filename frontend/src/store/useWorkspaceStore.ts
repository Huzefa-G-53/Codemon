"use client";

import { create } from "zustand";
import {
  ConceptLockedError,
  fetchBattleLobby,
  fetchCognitiveState,
  fetchConceptWorkspace,
  fetchCurrentUser,
  fetchDemoUser,
  fetchMentorSpeechScript,
  runWorkspaceScratchpad,
  streamMentorChat,
  streamSpeechPcm,
  submitDefensePrediction as submitDefensePredictionApi,
  submitTracePrediction,
  submitWorkspaceSolution,
  traceWorkspaceCode,
  updateConceptYoutubeVideo,
  updateMentorPersona,
  uploadConceptVideoFile,
  type SpeechDirectionMeta,
  type SpeechErrorCode,
  type SpeechErrorInfo,
} from "@/lib/api";
import {
  flushPendingDrafts,
  getDraft,
  onActiveUserSwitch,
  readCachedChatThread,
  readUserUiState,
  removeDraft,
  saveDraft,
  writeCachedChatThread,
  writeUserUiState,
} from "@/lib/persistence";
import { getStoredActiveUsername } from "@/lib/authStorage";
import {
  extractCompleteSentences,
  sanitizeForSpeech,
} from "@/lib/speechSanitizer";
import {
  unlockAudioContext,
  WebAudioStreamPlayer,
} from "@/lib/audio/WebAudioStreamPlayer";
import type { BattleCard, CardRarity } from "@/types/battle";
import type {
  ChatHistoryTurn,
  ChatMessage,
  CognitiveStateResponse,
  ConceptLockedDetail,
  ConceptWorkspaceData,
  CoordinatedLessonPlan,
  DemoUser,
  EvaluateAttemptResponse,
  Language,
  LessonVerificationSummary,
  MentorMode,
  MentorPersonaId,
  PublicExecutionResponse,
  QuestionSummary,
  WorkspaceStage,
  WorkspaceTraceResponse,
} from "@/types/workspace";

const RARITY_RANK: Record<CardRarity, number> = {
  BRONZE: 0,
  SILVER: 1,
  GOLD: 2,
  FOIL: 3,
};

const TIER_PASSIVE_LABEL: Record<CardRarity, string> = {
  BRONZE: "Foundational Strike",
  SILVER: "Clean Compile Readiness (+4 DMG at SYN ≥ 80)",
  GOLD: "Memory Shield Unlocked (-35% Counterattack at MEM ≥ 80)",
  FOIL: "Prism Foil Mastery Seal (1.25× Sealed Attack Multiplier)",
};

function estimateOvrAndRarity(
  pMastery: number,
  validAttempts: number,
): { ovr: number; rarity: CardRarity } {
  const ovr = Math.max(
    40,
    Math.min(99, Math.round(45 + 42 * pMastery + Math.min(12, validAttempts * 2.5))),
  );
  const rarity: CardRarity =
    ovr >= 90 ? "FOIL" : ovr >= 80 ? "GOLD" : ovr >= 65 ? "SILVER" : "BRONZE";
  return { ovr, rarity };
}

export interface CardEvolutionEvent {
  previousRarity: CardRarity;
  newRarity: CardRarity;
  previousOvr: number;
  newOvr: number;
  card: BattleCard;
  unlockedPassive: string;
}

const SOLVED_STORAGE_KEY = "codemon:solved_questions";

function currentPersistenceUsername(user?: { username?: string | null } | null): string | null {
  const fromUser = user?.username?.trim();
  if (fromUser) return fromUser;
  return getStoredActiveUsername();
}

function isValidLanguage(raw: string | null | undefined): raw is Language {
  return raw === "c" || raw === "cpp" || raw === "java" || raw === "python";
}

function getLangContextKey(
  conceptSlug: string,
  stage: WorkspaceStage,
  questionId: string,
): string {
  return stage === "learn"
    ? `${conceptSlug}:learn`
    : `${conceptSlug}:practice:${questionId}`;
}

function readPersistedLanguage(
  conceptSlug: string,
  stage: WorkspaceStage,
  questionId: string,
  username?: string | null,
): Language | null {
  const ui = readUserUiState(username);
  const raw = ui.langByContext?.[getLangContextKey(conceptSlug, stage, questionId)];
  return isValidLanguage(raw) ? raw : null;
}

function writePersistedLanguage(
  conceptSlug: string,
  stage: WorkspaceStage,
  questionId: string,
  lang: Language,
  username?: string | null,
): void {
  writeUserUiState(
    {
      language: lang,
      langByContext: {
        [getLangContextKey(conceptSlug, stage, questionId)]: lang,
      },
    },
    username,
  );
}

function isValidPersona(raw: string | null | undefined): raw is MentorPersonaId {
  return (
    raw === "study_buddy" ||
    raw === "oversmart_rival" ||
    raw === "storyteller_prof" ||
    raw === "systems_architect"
  );
}

function readStoredPersona(username?: string | null): MentorPersonaId {
  const raw = readUserUiState(username).persona;
  return isValidPersona(raw) ? raw : "study_buddy";
}

function writeStoredPersona(persona: MentorPersonaId, username?: string | null): void {
  writeUserUiState({ persona }, username);
}

export type SpeechStatus =
  | "idle"
  | "fetching_script"
  | "synthesizing"
  | "speaking"
  | "paused"
  | "autoplay_blocked"
  | "error";

export interface SpeechQueueProgress {
  current: number;
  total: number;
  skippedCount: number;
}

export interface PendingReplayScript {
  messageId: string;
  text: string;
  persona: MentorPersonaId;
}

const RETRYABLE_SPEECH_CODES = new Set<SpeechErrorCode>([
  "TTS_WARMING_UP",
  "TTS_BUSY",
  "TTS_TIMEOUT",
  "TTS_QUEUE_TIMEOUT",
  "TTS_FIRST_CHUNK_TIMEOUT",
  "TTS_MIDSTREAM_TIMEOUT",
  "TTS_MIDSTREAM_ERROR",
  "TTS_STREAM_TRUNCATED",
  "NETWORK_ERROR",
  "EMPTY_AUDIO",
]);

function waitForRetry(ms: number, sessionId: number): Promise<boolean> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      resolve(sessionId === speechSessionId);
    }, ms);
    const signal = speechAbortController?.signal;
    if (signal) {
      if (signal.aborted) {
        clearTimeout(timer);
        resolve(false);
        return;
      }
      signal.addEventListener(
        "abort",
        () => {
          clearTimeout(timer);
          resolve(false);
        },
        { once: true },
      );
    }
  });
}

function persistActiveChatThread(state: {
  user: DemoUser | null;
  conceptSlug: string;
  stageByConcept: Record<string, WorkspaceStage>;
  messages: ChatMessage[];
  speechScriptsByMessageId: Record<string, string>;
}): void {
  if (!state.conceptSlug) return;
  const stage: WorkspaceStage = state.stageByConcept[state.conceptSlug] ?? "learn";
  const mode: MentorMode = stage === "learn" ? "teach" : "coach";
  const uname = currentPersistenceUsername(state.user);
  writeCachedChatThread(
    `${mode}:${state.conceptSlug}`,
    state.messages,
    state.speechScriptsByMessageId,
    uname,
  );
}

function loadCachedChatThreadForStage(
  slug: string,
  stage: WorkspaceStage,
  username?: string | null,
): { messages: ChatMessage[]; speechScriptsByMessageId: Record<string, string> } {
  const mode: MentorMode = stage === "learn" ? "teach" : "coach";
  const cached = readCachedChatThread<ChatMessage>(`${mode}:${slug}`, username);
  if (cached && cached.messages.length > 0) {
    return {
      messages: cached.messages,
      speechScriptsByMessageId: cached.speechScriptsByMessageId,
    };
  }
  if (stage === "practice") {
    return {
      messages: [
        {
          id: `notice-${Date.now()}`,
          role: "assistant",
          mode: "coach",
          isNotice: true,
          content:
            "Switched to Practice Mode — Mentor is now in Socratic Coach mode and won't give away Q1–Q4 solutions.",
          timestamp: new Date().toISOString(),
        },
      ],
      speechScriptsByMessageId: {},
    };
  }
  return { messages: [], speechScriptsByMessageId: {} };
}

// Persistent singleton Web Audio PCM stream player (survives panel minimize; zero OS speechSynthesis)
interface PendingTurnSlot {
  messageId: string;
  text: string;
  persona: MentorPersonaId;
  segmentIndex: number;
  emotion?: string;
  pace?: string;
}

const COHERENT_TURN_MAX_CHARS = 650;
const pendingSlots: PendingTurnSlot[] = [];
let pendingTtsCount = 0;
let speechSessionId = 0;
let isDrainingSlots = false;
let streamPlayer: WebAudioStreamPlayer | null = null;
let streamPlayerSessionId = -1;
let speechAbortController: AbortController | null = null;
let nextSegmentIndex = 0;
let consecutiveTtsFailures = 0;
let hasStartedAudiblePlayback = false;
let currentInFlightMessageId: string | null = null;
let beatAdvanceTimer: ReturnType<typeof setTimeout> | null = null;
const suppressedMessageIds = new Set<string>();

function splitIntoCoherentTurns(rawText: string, maxChars = COHERENT_TURN_MAX_CHARS): string[] {
  const cleaned = sanitizeForSpeech(rawText);
  if (!cleaned) return [];
  if (cleaned.length <= maxChars) return [cleaned];

  const { sentences, remainder } = extractCompleteSentences(cleaned);
  const allSentences = [
    ...sentences,
    ...(remainder.trim() ? [remainder.trim()] : []),
  ];
  const turns: string[] = [];
  let buf = "";
  for (const sent of allSentences) {
    const s = sent.trim();
    if (!s) continue;
    if (!buf) {
      buf = s;
    } else if (buf.length + 1 + s.length <= maxChars) {
      buf = `${buf} ${s}`;
    } else {
      turns.push(buf);
      buf = s;
    }
  }
  if (buf) turns.push(buf);
  return turns;
}

function getOrCreateStreamPlayer(sessionId: number): WebAudioStreamPlayer {
  if (!streamPlayer || streamPlayerSessionId !== sessionId) {
    if (streamPlayer) {
      streamPlayer.stop();
    }
    streamPlayerSessionId = sessionId;
    streamPlayer = new WebAudioStreamPlayer({
      onAudibleStart: () => {
        if (sessionId !== speechSessionId) return;
        hasStartedAudiblePlayback = true;
        useWorkspaceStore.setState({
          speechStatus: "speaking",
          speechError: null,
        });
      },
      onRebuffering: () => {
        if (sessionId !== speechSessionId) return;
        useWorkspaceStore.setState({
          speechStatus: "synthesizing",
        });
      },
      onAutoplayBlocked: () => {
        if (sessionId !== speechSessionId) return;
        useWorkspaceStore.setState({
          speechStatus: "autoplay_blocked",
          speechError: {
            code: "AUTOPLAY_BLOCKED",
            message: "Browser paused mentor audio. Click Play to enable voice.",
            retryable: true,
          },
        });
      },
      onPlaybackComplete: () => {
        if (sessionId !== speechSessionId) return;
        if (pendingSlots.length === 0 && pendingTtsCount === 0) {
          const st = useWorkspaceStore.getState();
          const activeBeatMsg = st.activeBeatMessageId
            ? st.messages.find((m) => m.id === st.activeBeatMessageId)
            : undefined;
          const totalBeats = activeBeatMsg?.lessonPlan?.beats?.length ?? 0;
          if (
            activeBeatMsg &&
            st.autoAdvanceBeats &&
            st.isVoiceAutoSpeak &&
            st.activeBeatIndex + 1 < totalBeats
          ) {
            const targetMsgId = activeBeatMsg.id;
            const nextIdx = st.activeBeatIndex + 1;
            useWorkspaceStore.setState({ speechStatus: "idle" });
            beatAdvanceTimer = setTimeout(() => {
              beatAdvanceTimer = null;
              if (sessionId !== speechSessionId) return;
              const cur = useWorkspaceStore.getState();
              if (
                !cur.autoAdvanceBeats ||
                !cur.isVoiceAutoSpeak ||
                cur.activeBeatMessageId !== targetMsgId
              ) {
                return;
              }
              cur.selectLessonBeat(targetMsgId, nextIdx, { autoPlay: true });
            }, 600);
            return;
          }
          useWorkspaceStore.setState({
            speechStatus: "idle",
            activeSpeechMessageId: null,
            activeSpeechDirection: null,
          });
        }
      },
    });
  }
  return streamPlayer;
}

function syncIdleIfFinished(): void {
  const st = useWorkspaceStore.getState();
  if (
    st.speechStatus === "error" ||
    st.speechStatus === "autoplay_blocked" ||
    st.speechStatus === "paused"
  ) {
    return;
  }
  const dbg = streamPlayer?.getDebugState();
  const playerBusy =
    Boolean(dbg && (dbg.activeSourceCount > 0 || dbg.pendingBufferCount > 0));
  if (
    !st.isFetchingSpeechScript &&
    pendingTtsCount === 0 &&
    pendingSlots.length === 0 &&
    !playerBusy
  ) {
    useWorkspaceStore.setState({
      speechStatus: "idle",
      activeSpeechMessageId: null,
      activeSpeechDirection: null,
    });
  }
}

async function drainPendingSlots(currentSession: number): Promise<void> {
  if (isDrainingSlots) return;
  isDrainingSlots = true;
  let player: WebAudioStreamPlayer | null = null;
  let anyTurnSucceeded = false;
  try {
    player = getOrCreateStreamPlayer(currentSession);
    while (pendingSlots.length > 0 && currentSession === speechSessionId) {
      const slot = pendingSlots.shift();
      if (!slot) break;
      if (!speechAbortController) {
        speechAbortController = new AbortController();
      }
      const stBefore = useWorkspaceStore.getState();
      if (
        stBefore.speechStatus !== "speaking" &&
        stBefore.speechStatus !== "paused" &&
        stBefore.speechStatus !== "autoplay_blocked"
      ) {
        useWorkspaceStore.setState({
          speechStatus: "synthesizing",
          activeSpeechMessageId: slot.messageId,
        });
      }

      const activePlayer = player;
      const wordCount = slot.text.trim().split(/\s+/).filter(Boolean).length;
      activePlayer.startSession({ textWordCount: wordCount, sampleRate: 24000 });
      pendingTtsCount += 1;
      let res = await streamSpeechPcm({
        text: slot.text,
        persona: slot.persona,
        emotion: slot.emotion,
        pace: slot.pace,
        clientSessionId: `session-${currentSession}`,
        signal: speechAbortController.signal,
        onChunk: (chunk) => {
          if (currentSession === speechSessionId) {
            activePlayer.pushPcmChunk(chunk);
          }
        },
      });
      if (currentSession === speechSessionId) {
        pendingTtsCount = Math.max(0, pendingTtsCount - 1);
      }
      if (currentSession !== speechSessionId) return;

      if (!res.ok && res.error.code === "ABORTED") {
        return;
      }

      // Duplicate-narration prevention: auto-retry once ONLY before audible playback starts
      if (
        !res.ok &&
        !hasStartedAudiblePlayback &&
        (res.error.retryable || RETRYABLE_SPEECH_CODES.has(res.error.code))
      ) {
        const stillActive = await waitForRetry(800, currentSession);
        if (!stillActive || currentSession !== speechSessionId) return;
        activePlayer.resetForRetry();
        if (!speechAbortController) {
          speechAbortController = new AbortController();
        }
        pendingTtsCount += 1;
        res = await streamSpeechPcm({
          text: slot.text,
          persona: slot.persona,
          emotion: slot.emotion,
          pace: slot.pace,
          clientSessionId: `session-${currentSession}`,
          signal: speechAbortController.signal,
          onChunk: (chunk) => {
            if (currentSession === speechSessionId) {
              activePlayer.pushPcmChunk(chunk);
            }
          },
        });
        if (currentSession === speechSessionId) {
          pendingTtsCount = Math.max(0, pendingTtsCount - 1);
        }
        if (currentSession !== speechSessionId) return;
        if (!res.ok && res.error.code === "ABORTED") {
          return;
        }
      }

      if (res.ok) {
        anyTurnSucceeded = true;
        consecutiveTtsFailures = 0;
        useWorkspaceStore.setState((state) => ({
          speechQueueProgress: {
            ...state.speechQueueProgress,
            current: state.speechQueueProgress.current + 1,
          },
        }));
      } else {
        consecutiveTtsFailures += 1;
        const isFatal =
          res.error.code === "TTS_UNAVAILABLE" ||
          res.error.code === "INVALID_SPEECH_TEXT";
        const hasRemaining = pendingSlots.length > 0 || anyTurnSucceeded;

        console.warn("[Mentor TTS] Turn stream failed", {
          code: res.error.code,
          httpStatus: res.error.httpStatus,
          segmentIndex: slot.segmentIndex,
          consecutiveTtsFailures,
          hasRemaining,
        });

        if (hasStartedAudiblePlayback) {
          pendingSlots.length = 0;
          activePlayer.stop();
          useWorkspaceStore.setState({
            isFetchingSpeechScript: false,
            speechStatus: "error",
            speechError: {
              ...res.error,
              message: "Voice stream interrupted mid-reply.",
              segmentIndex: slot.segmentIndex,
            },
          });
          return;
        }

        if (isFatal || consecutiveTtsFailures >= 2 || !hasRemaining) {
          pendingSlots.length = 0;
          if (!anyTurnSucceeded) {
            activePlayer.stop();
          }
          useWorkspaceStore.setState({
            isFetchingSpeechScript: false,
            speechStatus: "error",
            speechError: {
              ...res.error,
              segmentIndex: slot.segmentIndex,
            },
          });
          return;
        }

        useWorkspaceStore.setState((state) => ({
          speechQueueProgress: {
            ...state.speechQueueProgress,
            skippedCount: state.speechQueueProgress.skippedCount + 1,
          },
        }));
      }
    }

    if (currentSession === speechSessionId && player && anyTurnSucceeded) {
      player.markStreamEnd();
    }
  } finally {
    if (currentSession === speechSessionId) {
      isDrainingSlots = false;
      if (pendingSlots.length > 0) {
        void drainPendingSlots(currentSession);
      } else {
        syncIdleIfFinished();
      }
    }
  }
}

function enqueueSpokenScript(
  messageId: string,
  fullScript: string,
  personaOverride?: MentorPersonaId,
  direction?: SpeechDirectionMeta | null,
): void {
  if (typeof window === "undefined") return;
  const turns = splitIntoCoherentTurns(fullScript, COHERENT_TURN_MAX_CHARS);
  if (turns.length === 0) return;
  const persona = personaOverride ?? useWorkspaceStore.getState().activePersona;
  const currentSession = speechSessionId;
  for (const turn of turns) {
    const segmentIndex = nextSegmentIndex;
    nextSegmentIndex += 1;
    pendingSlots.push({
      messageId,
      text: turn,
      persona,
      segmentIndex,
      emotion: direction?.emotion,
      pace: direction?.pace,
    });
  }
  useWorkspaceStore.setState((state) => ({
    speechQueueProgress: {
      ...state.speechQueueProgress,
      total: state.speechQueueProgress.total + turns.length,
    },
    ...(state.speechStatus === "idle" || state.speechStatus === "fetching_script"
      ? {
        speechStatus: "synthesizing" as const,
        activeSpeechMessageId: messageId,
        speechError: null,
      }
      : {}),
  }));
  void drainPendingSlots(currentSession);
}

function cancelSpeechQueue(reason = "cancelled"): void {
  void reason;
  if (beatAdvanceTimer) {
    clearTimeout(beatAdvanceTimer);
    beatAdvanceTimer = null;
  }
  if (currentInFlightMessageId) {
    suppressedMessageIds.add(currentInFlightMessageId);
  }
  speechSessionId += 1;
  hasStartedAudiblePlayback = false;
  if (speechAbortController) {
    speechAbortController.abort();
    speechAbortController = null;
  }
  if (streamPlayer) {
    streamPlayer.stop();
  }
  pendingSlots.length = 0;
  pendingTtsCount = 0;
  isDrainingSlots = false;
  nextSegmentIndex = 0;
  consecutiveTtsFailures = 0;
}

function readSolvedQuestions(): Record<string, boolean> {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(SOLVED_STORAGE_KEY);
    if (!raw) return {};
    return JSON.parse(raw) as Record<string, boolean>;
  } catch {
    return {};
  }
}

function writeSolvedQuestions(map: Record<string, boolean>): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(SOLVED_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // Ignore storage errors
  }
}

const LEARN_TEMPLATES: Record<Language, string> = {
  c: '#include <stdio.h>\n\nint main(void) {\n    // Scratchpad: run examples or experiment here\n    return 0;\n}\n',
  cpp: '#include <iostream>\n\nint main() {\n    // Scratchpad: run C++20 examples or experiment here\n    return 0;\n}\n',
  java: 'public class Main {\n    public static void main(String[] args) {\n        // Scratchpad: run Java 17 examples or experiment here\n    }\n}\n',
  python:
    'def main():\n    # Scratchpad: run examples or experiment here\n    pass\n\nif __name__ == "__main__":\n    main()\n',
};

export function formatMMSS(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function getActiveCodeKey(
  stage: WorkspaceStage,
  conceptSlug: string,
  activeQuestionId: string,
  language: Language,
): string {
  if (stage === "learn") {
    return `learn:${conceptSlug}:${language}`;
  }
  return `practice:${conceptSlug}:${activeQuestionId || "default"}:${language}`;
}

function readPersistedCode(key: string, username?: string | null): string | null {
  return getDraft(key, username);
}

function writePersistedCode(
  key: string,
  code: string,
  username?: string | null,
  immediate = false,
): number | null {
  return saveDraft(key, code, username, immediate);
}

function resolveLearnCode(
  conceptSlug: string,
  lang: Language,
  existingMap: Record<string, string>,
  username?: string | null,
): { key: string; code: string } {
  const key = getActiveCodeKey("learn", conceptSlug, "", lang);
  if (existingMap[key] !== undefined) {
    return { key, code: existingMap[key] };
  }
  const saved = readPersistedCode(key, username);
  if (saved !== null) {
    return { key, code: saved };
  }
  return { key, code: LEARN_TEMPLATES[lang] };
}

function pickPreferredLanguage(
  supported: Language[] | undefined,
  fallback: Language = "cpp",
): Language {
  if (!supported || supported.length === 0) return fallback;
  if (supported.includes(fallback)) return fallback;
  return supported.includes("cpp") ? "cpp" : supported[0];
}

function resolveQuestionCode(
  conceptSlug: string,
  question: QuestionSummary,
  lang: Language,
  existingMap: Record<string, string>,
  username?: string | null,
): { key: string; code: string } {
  const key = getActiveCodeKey("practice", conceptSlug, question.id, lang);
  if (existingMap[key] !== undefined) {
    return { key, code: existingMap[key] };
  }
  const saved = readPersistedCode(key, username);
  if (saved !== null) {
    return { key, code: saved };
  }
  return {
    key,
    code: question.starter_code_json[lang] ?? LEARN_TEMPLATES[lang] ?? "",
  };
}

let activeChatAbort: AbortController | null = null;

interface WorkspaceState {
  user: DemoUser | null;
  conceptSlug: string;
  conceptData: ConceptWorkspaceData | null;
  stageByConcept: Record<string, WorkspaceStage>;
  activeQuestionId: string;
  language: Language;
  activeLanguage: Language;
  codeByKey: Record<string, string>;
  draftSavedAt: number | null;
  solvedQuestionIds: Record<string, boolean>;
  selectedOptionIndex: number | null;
  optionFeedbackByQuestion: Record<
    string,
    {
      selectedIndex: number;
      correctIndex: number;
      passed: boolean;
      explanation: string | null;
    }
  >;
  customStdin: string;
  videoTimestampSec: number;
  isLoadingConcept: boolean;
  isUpdatingVideo: boolean;
  isScratchpadOpen: boolean;
  isMemoryTraceOpen: boolean;
  isTraceOpen: boolean;
  traceByConcept: Record<
    string,
    {
      result: WorkspaceTraceResponse;
      codeSnapshot: string;
      activeStepIndex: number;
    }
  >;
  traceResult: WorkspaceTraceResponse | null;
  tracedCodeSnapshot: string | null;
  traceLoading: boolean;
  activeTraceStepIndex: number;
  predictModeEnabled: boolean;
  answeredCheckpoints: Record<
    string,
    {
      selected: string;
      correct: boolean;
      expected: string;
      explanation: string;
    }
  >;
  predictSubmitting: boolean;
  isVideoPipOpen: boolean;
  isProblemSidebarCollapsed: boolean;
  isRunning: boolean;
  isSubmitting: boolean;
  defenseSubmitting: boolean;
  defenseResultsByToken: Record<
    string,
    import("@/types/workspace").WorkspaceDefendResponse
  >;
  lastExecution: PublicExecutionResponse | null;
  cognitiveState: CognitiveStateResponse | null;
  lastEvaluation: EvaluateAttemptResponse | null;
  questionOpenedAt: number | null;
  keystrokeCount: number;
  totalInsertedChars: number;
  burstInsertedChars: number;
  pasteBurstRatio: number;
  lastSubmissionIntegrity: {
    is_suspicious_paste: boolean;
    transfer_passes_count: number;
    effective_mastery: number;
    needs_calibration: boolean;
  } | null;
  messages: ChatMessage[];
  isStreamingChat: boolean;
  streamingBuffer: string;
  mentorError: string | null;
  lastFailedPrompt: string | null;
  errorBanner: string | null;
  lockedConceptDetail: ConceptLockedDetail | null;
  cardEvolution: CardEvolutionEvent | null;
  isMentorMinimized: boolean;
  isVoiceAutoSpeak: boolean;
  activePersona: MentorPersonaId;
  speechStatus: SpeechStatus;
  speechError: SpeechErrorInfo | null;
  speechQueueProgress: SpeechQueueProgress;
  pendingReplayScript: PendingReplayScript | null;
  activeSpeechMessageId: string | null;
  isFetchingSpeechScript: boolean;
  lastSpokenScript: string | null;
  speechScriptsByMessageId: Record<string, string>;
  activeSpeechDirection: SpeechDirectionMeta | null;
  speechDirectionByMessageId: Record<string, SpeechDirectionMeta>;
  activeBeatMessageId: string | null;
  activeBeatIndex: number;
  autoAdvanceBeats: boolean;
  hasUnreadCrashAlert: boolean;

  resetForUserSwitch: () => void;
  initWorkspace: (
    slug: string,
    options?: { stage?: WorkspaceStage; questionId?: string },
  ) => Promise<void>;
  setStage: (stage: WorkspaceStage) => void;
  selectQuestion: (questionId: string) => void;
  setSelectedOptionIndex: (index: number | null) => void;
  submitOptionAnswer: () => Promise<void>;
  setLanguage: (lang: Language) => void;
  updateCode: (code: string) => void;
  recordEditorEdit: (
    insertedChars: number,
    removedChars: number,
    nonWhitespaceInserted: number,
  ) => void;
  recordEditorPaste: (
    pastedChars: number,
    nonWhitespacePasted: number,
  ) => void;
  resetQuestionTelemetry: () => void;
  resetStarterCode: () => void;
  loadExampleIntoEditor: (code: string, detectedLang?: Language) => void;
  setCustomStdin: (stdin: string) => void;
  setScratchpadOpen: (open: boolean) => void;
  toggleScratchpad: () => void;
  setMemoryTraceOpen: (open: boolean) => void;
  toggleMemoryTrace: () => void;
  setTraceOpen: (open: boolean) => void;
  toggleTrace: () => void;
  setActiveTraceStepIndex: (index: number) => void;
  setPredictModeEnabled: (enabled: boolean) => void;
  answerTraceCheckpoint: (
    conceptSlug: string,
    checkpointId: string,
    selectedAnswer: string,
  ) => Promise<void>;
  runCodeTrace: (conceptSlug?: string) => Promise<void>;
  inspectCounterexampleInVisualizer: (stdin: string) => Promise<void>;
  submitDefensePrediction: (
    defenseToken: string,
    predictedOutput: string,
  ) => Promise<import("@/types/workspace").WorkspaceDefendResponse | null>;
  setVideoPipOpen: (open: boolean) => void;
  toggleVideoPip: () => void;
  toggleProblemSidebar: () => void;
  setVideoTimestampSec: (seconds: number) => void;
  attachYoutubeVideo: (youtubeUrl: string, title?: string) => Promise<boolean>;
  uploadVideoFile: (file: File, title?: string) => Promise<boolean>;
  clearConceptVideo: () => Promise<void>;
  clearErrorBanner: () => void;
  clearMentorError: () => void;
  retryLastMentorMessage: () => Promise<void>;
  dismissCardEvolution: () => void;
  setMentorMinimized: (minimized: boolean) => void;
  setVoiceAutoSpeak: (enabled: boolean) => void;
  setMentorPersona: (persona: MentorPersonaId) => void;
  speakMessage: (messageId: string, content: string) => void;
  pauseSpeech: () => void;
  resumeSpeech: () => void;
  resumeBlockedPlayback: () => void;
  retrySpeech: () => void;
  dismissSpeechError: () => void;
  stopSpeech: () => void;
  setAutoAdvanceBeats: (enabled: boolean) => void;
  selectLessonBeat: (
    messageId: string,
    index: number,
    options?: { autoPlay?: boolean },
  ) => void;
  playActiveLessonBeat: (messageId: string, index?: number) => void;
  runScratchpad: () => Promise<void>;
  submitSolution: () => Promise<void>;
  sendMentorMessage: (text: string) => Promise<void>;
}

export const useWorkspaceStore = create<WorkspaceState>((set, get) => ({
  user: null,
  conceptSlug: "",
  conceptData: null,
  stageByConcept: {},
  activeQuestionId: "",
  language: "cpp",
  activeLanguage: "cpp",
  codeByKey: {},
  draftSavedAt: null,
  solvedQuestionIds: {},
  selectedOptionIndex: null,
  optionFeedbackByQuestion: {},
  customStdin: "",
  videoTimestampSec: 0,
  isLoadingConcept: false,
  isUpdatingVideo: false,
  isScratchpadOpen: false,
  isMemoryTraceOpen: false,
  isTraceOpen: false,
  traceByConcept: {},
  traceResult: null,
  tracedCodeSnapshot: null,
  traceLoading: false,
  activeTraceStepIndex: 0,
  predictModeEnabled: true,
  answeredCheckpoints: {},
  predictSubmitting: false,
  isVideoPipOpen: false,
  isProblemSidebarCollapsed: false,
  isRunning: false,
  isSubmitting: false,
  defenseSubmitting: false,
  defenseResultsByToken: {},
  lastExecution: null,
  cognitiveState: null,
  lastEvaluation: null,
  questionOpenedAt: null,
  keystrokeCount: 0,
  totalInsertedChars: 0,
  burstInsertedChars: 0,
  pasteBurstRatio: 0,
  lastSubmissionIntegrity: null,
  messages: [],
  isStreamingChat: false,
  streamingBuffer: "",
  mentorError: null,
  lastFailedPrompt: null,
  errorBanner: null,
  lockedConceptDetail: null,
  cardEvolution: null,
  isMentorMinimized: false,
  isVoiceAutoSpeak: true,
  activePersona: "study_buddy",
  speechStatus: "idle",
  speechError: null,
  speechQueueProgress: { current: 0, total: 0, skippedCount: 0 },
  pendingReplayScript: null,
  activeSpeechMessageId: null,
  isFetchingSpeechScript: false,
  lastSpokenScript: null,
  speechScriptsByMessageId: {},
  activeSpeechDirection: null,
  speechDirectionByMessageId: {},
  activeBeatMessageId: null,
  activeBeatIndex: 0,
  autoAdvanceBeats: true,
  hasUnreadCrashAlert: false,

  resetForUserSwitch: () => {
    if (activeChatAbort) {
      activeChatAbort.abort();
      activeChatAbort = null;
    }
    cancelSpeechQueue();
    set({
      user: null,
      conceptSlug: "",
      conceptData: null,
      stageByConcept: {},
      activeQuestionId: "",
      solvedQuestionIds: {},
      draftSavedAt: null,
      cognitiveState: null,
      lastExecution: null,
      lastEvaluation: null,
      traceByConcept: {},
      traceResult: null,
      tracedCodeSnapshot: null,
      messages: [],
      isStreamingChat: false,
      streamingBuffer: "",
      mentorError: null,
      lastFailedPrompt: null,
      errorBanner: null,
      lockedConceptDetail: null,
      cardEvolution: null,
      speechStatus: "idle",
      speechError: null,
      speechQueueProgress: { current: 0, total: 0, skippedCount: 0 },
      pendingReplayScript: null,
      activeSpeechMessageId: null,
      isFetchingSpeechScript: false,
      lastSpokenScript: null,
      speechScriptsByMessageId: {},
      activeSpeechDirection: null,
      speechDirectionByMessageId: {},
      activeBeatMessageId: null,
      activeBeatIndex: 0,
      hasUnreadCrashAlert: false,
    });
  },

  initWorkspace: async (
    slug: string,
    options?: { stage?: WorkspaceStage; questionId?: string },
  ) => {
    flushPendingDrafts();
    if (activeChatAbort) {
      activeChatAbort.abort();
      activeChatAbort = null;
    }
    cancelSpeechQueue();

    const preUname = getStoredActiveUsername();
    const uiState = readUserUiState(preUname);
    const initialStage: WorkspaceStage =
      options?.stage === "practice" || options?.stage === "learn"
        ? options.stage
        : (uiState.stageByConcept?.[slug] ?? "learn");
    const restoredChat = loadCachedChatThreadForStage(slug, initialStage, preUname);

    set((state) => {
      const cachedTrace = state.traceByConcept[slug];
      return {
        isLoadingConcept: true,
        conceptSlug: slug,
        stageByConcept: {
          ...state.stageByConcept,
          [slug]: initialStage,
        },
        solvedQuestionIds: readSolvedQuestions(),
        selectedOptionIndex: null,
        isMentorMinimized: uiState.isMentorMinimized ?? false,
        isVoiceAutoSpeak: uiState.isVoiceAutoSpeak ?? true,
        activePersona: readStoredPersona(preUname),
        speechStatus: "idle",
        speechError: null,
        speechQueueProgress: { current: 0, total: 0, skippedCount: 0 },
        pendingReplayScript: null,
        activeSpeechMessageId: null,
        isFetchingSpeechScript: false,
        lastSpokenScript: null,
        speechScriptsByMessageId: restoredChat.speechScriptsByMessageId,
        activeBeatMessageId: null,
        activeBeatIndex: 0,
        errorBanner: null,
        mentorError: null,
        lastFailedPrompt: null,
        lockedConceptDetail: null,
        isScratchpadOpen: false,
        isMemoryTraceOpen: false,
        isTraceOpen: false,
        traceResult: cachedTrace?.result ?? null,
        tracedCodeSnapshot: cachedTrace?.codeSnapshot ?? null,
        traceLoading: false,
        activeTraceStepIndex: cachedTrace?.activeStepIndex ?? 0,
        isVideoPipOpen: false,
        isProblemSidebarCollapsed: false,
        lastExecution: null,
        lastEvaluation: null,
        draftSavedAt: null,
        messages: restoredChat.messages,
        streamingBuffer: "",
        isStreamingChat: false,
      };
    });

    try {
      const [user, conceptData, currentAuthUser] = await Promise.all([
        fetchDemoUser(),
        fetchConceptWorkspace(slug),
        fetchCurrentUser().catch(() => null),
      ]);
      const activeUname = currentPersistenceUsername(currentAuthUser ?? user);
      const userUi = readUserUiState(activeUname);
      if (isValidPersona(currentAuthUser?.mentor_persona)) {
        writeStoredPersona(currentAuthUser.mentor_persona, activeUname);
        set({ activePersona: currentAuthUser.mentor_persona });
      }
      const cognitiveState = await fetchCognitiveState(user.id, slug);

      const requestedQuestion = options?.questionId
        ? conceptData.questions.find((q) => q.id === options.questionId)
        : undefined;
      const savedExerciseId = userUi.activeExerciseByConcept?.[slug];
      const savedQuestion = savedExerciseId
        ? conceptData.questions.find((q) => q.id === savedExerciseId)
        : undefined;
      const targetQuestion =
        requestedQuestion ?? savedQuestion ?? conceptData.questions[0];
      const activeQuestionId = targetQuestion ? targetQuestion.id : "";
      const storedLang = readPersistedLanguage(
        slug,
        initialStage,
        activeQuestionId,
        activeUname,
      );
      const preferredUserLang: Language = isValidLanguage(
        currentAuthUser?.default_language ?? user.default_language,
      )
        ? ((currentAuthUser?.default_language ?? user.default_language) as Language)
        : "cpp";
      const defaultLang: Language =
        initialStage === "learn"
          ? preferredUserLang
          : pickPreferredLanguage(targetQuestion?.supported_languages, preferredUserLang);
      const language: Language =
        storedLang &&
          (initialStage === "learn" ||
            !targetQuestion ||
            targetQuestion.supported_languages.includes(storedLang))
          ? storedLang
          : defaultLang;

      const nextCodeByKey: Record<string, string> = { ...get().codeByKey };
      const learnResolved = resolveLearnCode(slug, language, nextCodeByKey, activeUname);
      nextCodeByKey[learnResolved.key] = learnResolved.code;

      if (targetQuestion) {
        const qResolved = resolveQuestionCode(
          slug,
          targetQuestion,
          language,
          nextCodeByKey,
          activeUname,
        );
        nextCodeByKey[qResolved.key] = qResolved.code;
      }

      writeUserUiState(
        {
          activeConceptSlug: slug,
          activeStage: initialStage,
          stageByConcept: { [slug]: initialStage },
          ...(activeQuestionId
            ? { activeExerciseByConcept: { [slug]: activeQuestionId } }
            : {}),
          language,
        },
        activeUname,
      );

      set({
        user,
        conceptData,
        cognitiveState,
        activeQuestionId,
        language,
        activeLanguage: language,
        codeByKey: nextCodeByKey,
        isLoadingConcept: false,
        questionOpenedAt: Date.now(),
        keystrokeCount: 0,
        totalInsertedChars: 0,
        burstInsertedChars: 0,
        pasteBurstRatio: 0,
        lastSubmissionIntegrity: null,
      });
    } catch (err) {
      if (err instanceof ConceptLockedError) {
        set({
          isLoadingConcept: false,
          lockedConceptDetail: err.detail,
          errorBanner: null,
        });
        return;
      }
      const message =
        err instanceof Error ? err.message : "Failed to initialize workspace";
      set({
        isLoadingConcept: false,
        errorBanner: message,
      });
    }
  },

  setStage: (stage: WorkspaceStage) => {
    const state = get();
    const {
      user,
      conceptSlug,
      conceptData,
      stageByConcept,
      activeQuestionId,
      language,
      codeByKey,
    } = state;
    if (!conceptSlug) return;

    const prevStage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
    if (prevStage === stage) return;

    flushPendingDrafts();
    persistActiveChatThread(state);

    if (activeChatAbort) {
      activeChatAbort.abort();
      activeChatAbort = null;
    }
    cancelSpeechQueue();

    const uname = currentPersistenceUsername(user);
    const nextCodeByKey = { ...codeByKey };
    const storedForStage = readPersistedLanguage(
      conceptSlug,
      stage,
      activeQuestionId,
      uname,
    );
    let nextLanguage: Language = storedForStage ?? language;
    const restoredTargetChat = loadCachedChatThreadForStage(conceptSlug, stage, uname);

    if (stage === "practice") {
      const activeQuestion = conceptData?.questions.find(
        (q) => q.id === activeQuestionId,
      );
      if (activeQuestion) {
        nextLanguage = activeQuestion.supported_languages.includes(nextLanguage)
          ? nextLanguage
          : pickPreferredLanguage(activeQuestion.supported_languages, "cpp");
        const resolved = resolveQuestionCode(
          conceptSlug,
          activeQuestion,
          nextLanguage,
          nextCodeByKey,
          uname,
        );
        nextCodeByKey[resolved.key] = resolved.code;
      }
    } else {
      const resolved = resolveLearnCode(
        conceptSlug,
        nextLanguage,
        nextCodeByKey,
        uname,
      );
      nextCodeByKey[resolved.key] = resolved.code;
    }

    writeUserUiState(
      {
        activeStage: stage,
        stageByConcept: { [conceptSlug]: stage },
        language: nextLanguage,
      },
      uname,
    );

    set({
      stageByConcept: {
        ...stageByConcept,
        [conceptSlug]: stage,
      },
      language: nextLanguage,
      activeLanguage: nextLanguage,
      codeByKey: nextCodeByKey,
      messages: restoredTargetChat.messages,
      speechScriptsByMessageId: restoredTargetChat.speechScriptsByMessageId,
      lastExecution: null,
      draftSavedAt: null,
      isTraceOpen: false,
      isMemoryTraceOpen: false,
      isStreamingChat: false,
      streamingBuffer: "",
    });
  },

  selectQuestion: (questionId: string) => {
    const {
      user,
      conceptData,
      conceptSlug,
      stageByConcept,
      activeQuestionId,
      language,
      codeByKey,
    } = get();
    if (!conceptData) return;

    const target = conceptData.questions.find((q) => q.id === questionId);
    if (!target) return;

    flushPendingDrafts();
    const uname = currentPersistenceUsername(user);

    const questionChanged = activeQuestionId !== questionId;
    if (questionChanged) {
      if (activeChatAbort) {
        activeChatAbort.abort();
        activeChatAbort = null;
      }
      cancelSpeechQueue("question_switch");
    }

    const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
    const storedForQ = readPersistedLanguage(conceptSlug, stage, questionId, uname);
    const preferredLang = storedForQ ?? language;
    const nextLang: Language =
      stage === "practice" && !target.supported_languages.includes(preferredLang)
        ? pickPreferredLanguage(target.supported_languages, "cpp")
        : preferredLang;

    const nextCodeByKey = { ...codeByKey };
    if (stage === "practice") {
      const resolved = resolveQuestionCode(
        conceptSlug,
        target,
        nextLang,
        nextCodeByKey,
        uname,
      );
      nextCodeByKey[resolved.key] = resolved.code;
    }

    writeUserUiState(
      {
        activeExerciseByConcept: { [conceptSlug]: questionId },
        language: nextLang,
      },
      uname,
    );

    set({
      activeQuestionId: questionId,
      selectedOptionIndex: null,
      language: nextLang,
      activeLanguage: nextLang,
      lastExecution: null,
      draftSavedAt: null,
      codeByKey: nextCodeByKey,
      questionOpenedAt: Date.now(),
      keystrokeCount: 0,
      totalInsertedChars: 0,
      burstInsertedChars: 0,
      pasteBurstRatio: 0,
      lastSubmissionIntegrity: null,
      ...(questionChanged
        ? {
          isStreamingChat: false,
          streamingBuffer: "",
          isFetchingSpeechScript: false,
          speechStatus: "idle" as const,
          speechError: null,
          speechQueueProgress: { current: 0, total: 0, skippedCount: 0 },
          activeSpeechMessageId: null,
          activeSpeechDirection: null,
        }
        : {}),
    });
  },

  setSelectedOptionIndex: (index: number | null) =>
    set({ selectedOptionIndex: index }),

  submitOptionAnswer: async () => {
    const {
      user,
      conceptSlug,
      activeQuestionId,
      language,
      selectedOptionIndex,
      questionOpenedAt,
      cognitiveState,
      isSubmitting,
    } = get();

    if (!user || !conceptSlug || !activeQuestionId || isSubmitting) return;
    if (selectedOptionIndex === null) {
      set({ errorBanner: "Select an answer choice before submitting." });
      return;
    }

    set({ isSubmitting: true, errorBanner: null });
    try {
      const elapsedSeconds = questionOpenedAt
        ? Math.max(0, Math.round((Date.now() - questionOpenedAt) / 1000))
        : null;
      const res = await submitWorkspaceSolution({
        user_id: user.id,
        concept_slug: conceptSlug,
        question_id: activeQuestionId,
        language,
        selected_option_index: selectedOptionIndex,
        elapsed_seconds: elapsedSeconds,
      });

      const nextCognitive: CognitiveStateResponse | null = cognitiveState
        ? {
          ...cognitiveState,
          p_mastery: res.cognitive.p_mastery_after,
          raw_mastery:
            res.cognitive.raw_mastery ?? res.cognitive.p_mastery_after,
          effective_mastery:
            res.cognitive.effective_mastery ?? res.cognitive.p_mastery_after,
          transfer_passes_count:
            res.cognitive.transfer_passes_count ??
            cognitiveState.transfer_passes_count ??
            0,
          needs_calibration: res.cognitive.needs_calibration ?? false,
          days_since_last_practice:
            res.cognitive.days_since_last_practice ?? 0,
          is_suspicious_last_attempt: false,
          is_mastered: res.cognitive.is_mastered,
          preferred_pedagogy: res.cognitive.preferred_pedagogy,
          consecutive_failures: res.cognitive.consecutive_failures,
          valid_attempts_count: res.cognitive.valid_attempts_count,
          error_taxonomy_counts: res.cognitive.error_taxonomy_counts,
          last_error_tag: res.execution.passed
            ? null
            : res.cognitive.classified_error_tag,
        }
        : null;

      const nextSolved = { ...get().solvedQuestionIds };
      if (res.execution.passed) {
        nextSolved[activeQuestionId] = true;
        writeSolvedQuestions(nextSolved);
      }

      set((state) => ({
        lastExecution: {
          ...res.execution,
          minimal_counterexample: res.minimal_counterexample ?? null,
          suspected_pitfall: res.suspected_pitfall ?? null,
          defense_challenge: res.defense_challenge ?? null,
        },
        lastEvaluation: res.cognitive,
        cognitiveState: nextCognitive,
        solvedQuestionIds: nextSolved,
        optionFeedbackByQuestion: {
          ...state.optionFeedbackByQuestion,
          [activeQuestionId]: {
            selectedIndex: selectedOptionIndex,
            correctIndex:
              res.correct_option_index ?? selectedOptionIndex,
            passed: res.execution.passed,
            explanation: res.explanation ?? null,
          },
        },
        isSubmitting: false,
      }));
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Failed to submit answer";
      set({ isSubmitting: false, errorBanner: message });
    }
  },

  setLanguage: (lang: Language) => {
    const {
      user,
      conceptSlug,
      conceptData,
      stageByConcept,
      activeQuestionId,
      codeByKey,
    } = get();
    if (!conceptData || !conceptSlug) return;

    flushPendingDrafts();
    const uname = currentPersistenceUsername(user);
    const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
    if (stage === "practice") {
      const activeQuestion = conceptData.questions.find(
        (q) => q.id === activeQuestionId,
      );
      if (
        !activeQuestion ||
        !activeQuestion.supported_languages.includes(lang)
      ) {
        return;
      }
      const resolved = resolveQuestionCode(
        conceptSlug,
        activeQuestion,
        lang,
        codeByKey,
        uname,
      );
      writePersistedLanguage(conceptSlug, stage, activeQuestionId, lang, uname);
      set({
        language: lang,
        activeLanguage: lang,
        draftSavedAt: null,
        codeByKey: {
          ...codeByKey,
          [resolved.key]: resolved.code,
        },
      });
      return;
    }

    const resolved = resolveLearnCode(conceptSlug, lang, codeByKey, uname);
    writePersistedLanguage(conceptSlug, stage, activeQuestionId, lang, uname);
    set({
      language: lang,
      activeLanguage: lang,
      draftSavedAt: null,
      codeByKey: {
        ...codeByKey,
        [resolved.key]: resolved.code,
      },
    });
  },

  updateCode: (code: string) => {
    const { user, conceptSlug, stageByConcept, activeQuestionId, language, codeByKey } =
      get();
    if (!conceptSlug) return;
    const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
    if (stage === "practice" && !activeQuestionId) return;

    const key = getActiveCodeKey(stage, conceptSlug, activeQuestionId, language);
    const savedAt = writePersistedCode(
      key,
      code,
      currentPersistenceUsername(user),
    );
    set({
      draftSavedAt: savedAt,
      codeByKey: {
        ...codeByKey,
        [key]: code,
      },
    });
  },

  recordEditorEdit: (
    insertedChars: number,
    removedChars: number,
    nonWhitespaceInserted: number,
  ) => {
    set((state) => {
      const nextKeystrokes =
        state.keystrokeCount +
        (insertedChars >= 1 && insertedChars <= 12 && removedChars <= 12
          ? 1
          : 0);
      const nextTotal = state.totalInsertedChars + Math.max(0, insertedChars);
      const nextBurst =
        state.burstInsertedChars +
        (nonWhitespaceInserted >= 40 ? Math.max(0, insertedChars) : 0);
      const nextRatio =
        nextTotal > 0 ? Math.min(1, nextBurst / nextTotal) : 0;
      return {
        keystrokeCount: nextKeystrokes,
        totalInsertedChars: nextTotal,
        burstInsertedChars: nextBurst,
        pasteBurstRatio: nextRatio,
      };
    });
  },

  recordEditorPaste: (pastedChars: number, nonWhitespacePasted: number) => {
    if (nonWhitespacePasted <= 0 || nonWhitespacePasted >= 40) {
      return;
    }
    set((state) => {
      const nextBurst = Math.min(
        state.totalInsertedChars,
        state.burstInsertedChars + Math.max(0, pastedChars),
      );
      const nextRatio =
        state.totalInsertedChars > 0
          ? Math.min(1, nextBurst / state.totalInsertedChars)
          : 0;
      return {
        burstInsertedChars: nextBurst,
        pasteBurstRatio: nextRatio,
      };
    });
  },

  resetQuestionTelemetry: () =>
    set({
      questionOpenedAt: Date.now(),
      keystrokeCount: 0,
      totalInsertedChars: 0,
      burstInsertedChars: 0,
      pasteBurstRatio: 0,
    }),

  resetStarterCode: () => {
    const {
      user,
      conceptSlug,
      conceptData,
      stageByConcept,
      activeQuestionId,
      language,
      codeByKey,
    } = get();
    if (!conceptSlug) return;

    const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
    const key = getActiveCodeKey(stage, conceptSlug, activeQuestionId, language);

    let starter = "";
    if (stage === "learn") {
      starter = LEARN_TEMPLATES[language];
    } else {
      const activeQuestion = conceptData?.questions.find(
        (q) => q.id === activeQuestionId,
      );
      if (!activeQuestion) return;
      starter = activeQuestion.starter_code_json[language] ?? LEARN_TEMPLATES[language] ?? "";
    }

    removeDraft(key, currentPersistenceUsername(user));
    set({
      draftSavedAt: null,
      codeByKey: {
        ...codeByKey,
        [key]: starter,
      },
      questionOpenedAt: Date.now(),
      keystrokeCount: 0,
      totalInsertedChars: 0,
      burstInsertedChars: 0,
      pasteBurstRatio: 0,
    });
  },

  loadExampleIntoEditor: (code: string, detectedLang?: Language) => {
    const { user, conceptSlug, stageByConcept, language, codeByKey } = get();
    if (!conceptSlug) return;

    const uname = currentPersistenceUsername(user);
    const targetLang: Language = isValidLanguage(detectedLang)
      ? detectedLang
      : language;
    const key = getActiveCodeKey("learn", conceptSlug, "", targetLang);
    const savedAt = writePersistedCode(key, code, uname, true);
    writePersistedLanguage(conceptSlug, "learn", "", targetLang, uname);

    set({
      stageByConcept: {
        ...stageByConcept,
        [conceptSlug]: "learn",
      },
      language: targetLang,
      activeLanguage: targetLang,
      draftSavedAt: savedAt,
      isScratchpadOpen: true,
      lastExecution: null,
      codeByKey: {
        ...codeByKey,
        [key]: code,
      },
    });
  },

  setCustomStdin: (stdin: string) => set({ customStdin: stdin }),

  setScratchpadOpen: (open: boolean) => set({ isScratchpadOpen: open }),

  toggleScratchpad: () =>
    set((state) => ({ isScratchpadOpen: !state.isScratchpadOpen })),

  setMemoryTraceOpen: (open: boolean) =>
    set({ isMemoryTraceOpen: open, isTraceOpen: open }),

  toggleMemoryTrace: () =>
    set((state) => {
      const next = !state.isTraceOpen;
      return { isMemoryTraceOpen: next, isTraceOpen: next };
    }),

  setTraceOpen: (open: boolean) =>
    set({ isTraceOpen: open, isMemoryTraceOpen: open }),

  toggleTrace: () =>
    set((state) => {
      const next = !state.isTraceOpen;
      return { isTraceOpen: next, isMemoryTraceOpen: next };
    }),

  setActiveTraceStepIndex: (index: number) =>
    set((state) => {
      const maxIdx = Math.max(0, (state.traceResult?.steps.length ?? 1) - 1);
      const clamped = Math.max(0, Math.min(index, maxIdx));
      const slug = state.conceptSlug;
      const existing = slug ? state.traceByConcept[slug] : undefined;
      return {
        activeTraceStepIndex: clamped,
        traceByConcept:
          slug && existing
            ? {
              ...state.traceByConcept,
              [slug]: { ...existing, activeStepIndex: clamped },
            }
            : state.traceByConcept,
      };
    }),

  runCodeTrace: async (slugOverride?: string) => {
    const {
      user,
      conceptSlug,
      conceptData,
      stageByConcept,
      activeQuestionId,
      language,
      codeByKey,
      customStdin,
      traceLoading,
      isRunning,
      isSubmitting,
    } = get();

    const targetSlug = slugOverride || conceptSlug;
    if (!targetSlug || traceLoading || isRunning || isSubmitting) return;

    const stage: WorkspaceStage = stageByConcept[targetSlug] ?? "learn";
    const key = getActiveCodeKey(stage, targetSlug, activeQuestionId, language);
    const sourceCode = codeByKey[key] ?? "";
    if (!sourceCode.trim()) {
      set({ errorBanner: "Editor is empty. Write some code before tracing." });
      return;
    }

    const activeQuestion = conceptData?.questions.find(
      (q) => q.id === activeQuestionId,
    );
    const effectiveStdin =
      customStdin !== ""
        ? customStdin
        : stage === "practice"
          ? (activeQuestion?.sample_test_cases[0]?.stdin ?? "")
          : "";

    set({
      traceLoading: true,
      isTraceOpen: true,
      isMemoryTraceOpen: true,
      errorBanner: null,
    });

    try {
      const res = await traceWorkspaceCode({
        concept_slug: targetSlug,
        language,
        code: sourceCode,
        stdin: effectiveStdin,
        max_steps: 150,
        user_id: user?.id ?? null,
        question_id: stage === "practice" ? activeQuestionId || null : null,
      });

      const nextStepIdx =
        res.status === "runtime_error" && res.steps.length > 0
          ? res.steps.length - 1
          : 0;

      set((state) => ({
        traceResult: res,
        tracedCodeSnapshot: sourceCode,
        activeTraceStepIndex: nextStepIdx,
        traceLoading: false,
        isTraceOpen: true,
        isMemoryTraceOpen: true,
        hasUnreadCrashAlert:
          state.isMentorMinimized && (res.status !== "ok" || Boolean(res.heap_error))
            ? true
            : state.hasUnreadCrashAlert,
        traceByConcept: {
          ...state.traceByConcept,
          [targetSlug]: {
            result: res,
            codeSnapshot: sourceCode,
            activeStepIndex: nextStepIdx,
          },
        },
      }));
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Execution trace failed";
      set({ traceLoading: false, errorBanner: message });
    }
  },

  inspectCounterexampleInVisualizer: async (stdin: string) => {
    const { conceptSlug, runCodeTrace } = get();
    set({
      customStdin: stdin,
      isTraceOpen: true,
      isMemoryTraceOpen: true,
    });
    if (conceptSlug) {
      await runCodeTrace(conceptSlug);
    }
  },

  submitDefensePrediction: async (
    defenseToken: string,
    predictedOutput: string,
  ) => {
    if (get().defenseSubmitting) return null;
    set({ defenseSubmitting: true, errorBanner: null });
    try {
      const res = await submitDefensePredictionApi(defenseToken, predictedOutput);
      set((state) => {
        const nextCog =
          state.cognitiveState && res.defended && res.mastery_delta > 0
            ? {
              ...state.cognitiveState,
              p_mastery: Math.min(
                0.99,
                Number(
                  (state.cognitiveState.p_mastery + res.mastery_delta).toFixed(4),
                ),
              ),
              effective_mastery: Math.min(
                0.99,
                Number(
                  (
                    (state.cognitiveState.effective_mastery ??
                      state.cognitiveState.p_mastery) + res.mastery_delta
                  ).toFixed(4),
                ),
              ),
            }
            : state.cognitiveState;
        return {
          defenseSubmitting: false,
          defenseResultsByToken: {
            ...state.defenseResultsByToken,
            [defenseToken]: res,
          },
          cognitiveState: nextCog,
        };
      });
      return res;
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Failed to verify defense output";
      set({ defenseSubmitting: false, errorBanner: message });
      return null;
    }
  },

  setVideoPipOpen: (open: boolean) => set({ isVideoPipOpen: open }),

  setPredictModeEnabled: (enabled: boolean) =>
    set({ predictModeEnabled: enabled }),

  answerTraceCheckpoint: async (
    slug: string,
    checkpointId: string,
    selectedAnswer: string,
  ) => {
    const { user, cognitiveState, predictSubmitting } = get();
    if (predictSubmitting) return;
    set({ predictSubmitting: true, errorBanner: null });
    try {
      const res = await submitTracePrediction({
        checkpoint_id: checkpointId,
        selected_answer: selectedAnswer,
        user_id: user?.id ?? null,
        concept_slug: slug,
      });
      set((state) => ({
        predictSubmitting: false,
        answeredCheckpoints: {
          ...state.answeredCheckpoints,
          [checkpointId]: {
            selected: selectedAnswer,
            correct: res.correct,
            expected: res.expected_answer,
            explanation: res.explanation,
          },
        },
        cognitiveState: cognitiveState
          ? {
            ...cognitiveState,
            p_mastery: res.effective_mastery,
            effective_mastery: res.effective_mastery,
          }
          : state.cognitiveState,
      }));
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Failed to verify prediction";
      set({ predictSubmitting: false, errorBanner: message });
    }
  },

  toggleVideoPip: () =>
    set((state) => ({ isVideoPipOpen: !state.isVideoPipOpen })),

  toggleProblemSidebar: () =>
    set((state) => ({
      isProblemSidebarCollapsed: !state.isProblemSidebarCollapsed,
    })),

  setVideoTimestampSec: (seconds: number) =>
    set({ videoTimestampSec: Math.max(0, Math.floor(seconds)) }),

  attachYoutubeVideo: async (youtubeUrl: string, title?: string) => {
    const { conceptSlug, conceptData } = get();
    if (!conceptSlug || !conceptData) return false;
    set({ isUpdatingVideo: true, errorBanner: null });
    try {
      const updated = await updateConceptYoutubeVideo(
        conceptSlug,
        youtubeUrl,
        title,
      );
      set({
        conceptData: {
          ...conceptData,
          youtube_video_id: updated.youtube_video_id,
          local_video_url: updated.local_video_url,
          video_title: updated.video_title,
        },
        videoTimestampSec: 0,
        isUpdatingVideo: false,
      });
      return true;
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Failed to attach YouTube video";
      set({ isUpdatingVideo: false, errorBanner: message });
      return false;
    }
  },

  uploadVideoFile: async (file: File, title?: string) => {
    const { conceptSlug, conceptData } = get();
    if (!conceptSlug || !conceptData) return false;
    set({ isUpdatingVideo: true, errorBanner: null });
    try {
      const updated = await uploadConceptVideoFile(conceptSlug, file, title);
      set({
        conceptData: {
          ...conceptData,
          youtube_video_id: updated.youtube_video_id,
          local_video_url: updated.local_video_url,
          video_title: updated.video_title,
        },
        videoTimestampSec: 0,
        isUpdatingVideo: false,
      });
      return true;
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Failed to upload video file";
      set({ isUpdatingVideo: false, errorBanner: message });
      return false;
    }
  },

  clearConceptVideo: async () => {
    await get().attachYoutubeVideo("");
  },

  clearErrorBanner: () => set({ errorBanner: null }),
  clearMentorError: () => set({ mentorError: null, lastFailedPrompt: null }),
  retryLastMentorMessage: async () => {
    const prompt = get().lastFailedPrompt;
    set({ mentorError: null, lastFailedPrompt: null, errorBanner: null });
    if (prompt) {
      await get().sendMentorMessage(prompt);
    }
  },

  dismissCardEvolution: () => set({ cardEvolution: null }),

  setMentorMinimized: (minimized: boolean) => {
    writeUserUiState({ isMentorMinimized: minimized }, currentPersistenceUsername(get().user));
    set((state) => ({
      isMentorMinimized: minimized,
      hasUnreadCrashAlert: minimized ? state.hasUnreadCrashAlert : false,
    }));
  },

  setVoiceAutoSpeak: (enabled: boolean) => {
    writeUserUiState({ isVoiceAutoSpeak: enabled }, currentPersistenceUsername(get().user));
    if (!enabled) {
      cancelSpeechQueue("muted");
      set({
        isVoiceAutoSpeak: false,
        isFetchingSpeechScript: false,
        speechStatus: "idle",
        speechError: null,
        activeSpeechMessageId: null,
        activeSpeechDirection: null,
      });
      return;
    }
    unlockAudioContext();
    set({ isVoiceAutoSpeak: true });
  },

  setMentorPersona: (persona: MentorPersonaId) => {
    cancelSpeechQueue("persona_switch");
    writeStoredPersona(persona, currentPersistenceUsername(get().user));
    set({
      activePersona: persona,
      speechStatus: "idle",
      speechError: null,
      speechQueueProgress: { current: 0, total: 0, skippedCount: 0 },
      activeSpeechMessageId: null,
      activeSpeechDirection: null,
      isFetchingSpeechScript: false,
    });
    void updateMentorPersona(persona).catch(() => { });
  },

  speakMessage: (messageId: string, content: string) => {
    unlockAudioContext();
    cancelSpeechQueue("speak_message");
    const {
      user,
      conceptSlug,
      stageByConcept,
      activeQuestionId,
      language,
      codeByKey,
      activePersona,
    } = get();

    const currentSession = speechSessionId;
    speechAbortController = new AbortController();
    const signal = speechAbortController.signal;

    set({
      isFetchingSpeechScript: true,
      speechStatus: "fetching_script",
      speechError: null,
      speechQueueProgress: { current: 0, total: 0, skippedCount: 0 },
      pendingReplayScript: { messageId, text: content, persona: activePersona },
      activeSpeechMessageId: messageId,
    });

    const cachedScript = get().speechScriptsByMessageId[messageId];
    const cachedDirection = get().speechDirectionByMessageId[messageId] ?? null;
    if (
      cachedScript &&
      !cachedScript.startsWith("[fallback:")
    ) {
      set({
        isFetchingSpeechScript: false,
        activeSpeechDirection: cachedDirection,
        pendingReplayScript: { messageId, text: cachedScript, persona: activePersona },
      });
      enqueueSpokenScript(messageId, cachedScript, activePersona, cachedDirection);
      syncIdleIfFinished();
      return;
    }

    if (!conceptSlug) {
      set({ isFetchingSpeechScript: false });
      enqueueSpokenScript(messageId, content, activePersona);
      syncIdleIfFinished();
      return;
    }

    const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
    const activeMode: MentorMode = stage === "learn" ? "teach" : "coach";
    const activeKey = getActiveCodeKey(stage, conceptSlug, activeQuestionId, language);
    const editorCode = codeByKey[activeKey] ?? "";

    void fetchMentorSpeechScript(
      {
        concept_slug: conceptSlug,
        stage,
        mode: activeMode,
        persona: activePersona,
        user_message: "Read and teach this explanation aloud naturally.",
        assistant_reply: content,
        editor_code: editorCode,
        language,
        question_id: stage === "practice" ? activeQuestionId || null : null,
        user_id: user?.id ?? null,
      },
      signal,
    )
      .then((res) => {
        if (currentSession !== speechSessionId) return;
        if (res && res.sentences.length > 0) {
          const fullScript = res.full_script || res.sentences.join(" ");
          console.debug("[Mentor Speech Script]", fullScript);
          set((state) => ({
            lastSpokenScript: fullScript,
            isFetchingSpeechScript: false,
            speechScriptsByMessageId: {
              ...state.speechScriptsByMessageId,
              [messageId]: fullScript,
            },
          }));
          enqueueSpokenScript(messageId, fullScript, res.persona ?? activePersona);
        } else {
          // Graceful fallback to Pocket TTS on sanitized message text (never OS speechSynthesis)
          const fallbackScript = sanitizeForSpeech(content);
          console.debug(
            "[Mentor Speech Script]",
            `[fallback:markdown-strip] ${fallbackScript}`,
          );
          set((state) => ({
            isFetchingSpeechScript: false,
            speechScriptsByMessageId: fallbackScript
              ? {
                ...state.speechScriptsByMessageId,
                [messageId]: `[fallback:markdown-strip] ${fallbackScript}`,
              }
              : state.speechScriptsByMessageId,
          }));
          if (fallbackScript) {
            enqueueSpokenScript(messageId, fallbackScript, activePersona);
          }
        }
        syncIdleIfFinished();
      })
      .catch(() => {
        if (currentSession !== speechSessionId) return;
        set({ isFetchingSpeechScript: false });
        syncIdleIfFinished();
      });
  },

  pauseSpeech: () => {
    if (typeof window === "undefined") return;
    if (get().speechStatus === "speaking") {
      void streamPlayer?.pause();
      set({ speechStatus: "paused" });
    }
  },

  resumeSpeech: () => {
    if (typeof window === "undefined") return;
    unlockAudioContext();
    if (get().speechStatus === "paused") {
      set({ speechStatus: "speaking" });
      void streamPlayer?.resume().then((ok) => {
        if (!ok && get().speechStatus === "speaking") {
          syncIdleIfFinished();
        }
      });
    }
  },

  resumeBlockedPlayback: () => {
    if (typeof window === "undefined") return;
    unlockAudioContext();
    if (get().speechStatus !== "autoplay_blocked") return;
    const currentSession = speechSessionId;
    if (!streamPlayer) {
      set({ speechStatus: "idle", speechError: null });
      return;
    }
    void streamPlayer.resume().then((ok) => {
      if (currentSession !== speechSessionId) return;
      if (ok) {
        set({ speechStatus: "speaking", speechError: null });
      } else {
        set({
          speechStatus: "autoplay_blocked",
          speechError: {
            code: "AUTOPLAY_BLOCKED",
            message: "Browser paused mentor audio. Click Play to enable voice.",
            retryable: true,
          },
        });
      }
    });
  },

  retrySpeech: () => {
    const pending = get().pendingReplayScript;
    if (!pending) return;
    get().speakMessage(pending.messageId, pending.text);
  },

  dismissSpeechError: () => {
    set((state) => ({
      speechError: null,
      speechStatus: state.speechStatus === "error" ? "idle" : state.speechStatus,
      activeSpeechMessageId:
        state.speechStatus === "error" ? null : state.activeSpeechMessageId,
    }));
  },

  stopSpeech: () => {
    cancelSpeechQueue();
    set({
      isFetchingSpeechScript: false,
      speechStatus: "idle",
      speechError: null,
      speechQueueProgress: { current: 0, total: 0, skippedCount: 0 },
      activeSpeechMessageId: null,
      activeSpeechDirection: null,
    });
  },

  setAutoAdvanceBeats: (enabled: boolean) => {
    if (!enabled && beatAdvanceTimer) {
      clearTimeout(beatAdvanceTimer);
      beatAdvanceTimer = null;
    }
    set({ autoAdvanceBeats: enabled });
  },

  selectLessonBeat: (
    messageId: string,
    index: number,
    options?: { autoPlay?: boolean },
  ) => {
    unlockAudioContext();
    cancelSpeechQueue("beat_select");
    const msg = get().messages.find((m) => m.id === messageId);
    const beats = msg?.lessonPlan?.beats ?? [];
    if (beats.length === 0) return;
    const clamped = Math.max(0, Math.min(index, beats.length - 1));
    const beat = beats[clamped];
    const shouldPlay = options?.autoPlay ?? get().isVoiceAutoSpeak;

    set((state) => ({
      activeBeatMessageId: messageId,
      activeBeatIndex: clamped,
      speechStatus: shouldPlay && beat?.speech ? "synthesizing" : "idle",
      speechError: null,
      speechQueueProgress: { current: 0, total: 0, skippedCount: 0 },
      activeSpeechMessageId: shouldPlay && beat?.speech ? messageId : null,
      isFetchingSpeechScript: false,
      lastSpokenScript: beat?.speech || state.lastSpokenScript,
      speechScriptsByMessageId: beat?.speech
        ? { ...state.speechScriptsByMessageId, [messageId]: beat.speech }
        : state.speechScriptsByMessageId,
    }));

    if (shouldPlay && beat?.speech) {
      const persona = get().activePersona;
      enqueueSpokenScript(messageId, beat.speech, persona, {
        intent: "introduce_concept",
        emotion: beat.emotion || "encouraging",
        pace: beat.pace || "natural",
        visual_needed: true,
        await_student_response: false,
        suggested_replies: [],
      });
      syncIdleIfFinished();
    }
  },

  playActiveLessonBeat: (messageId: string, index?: number) => {
    const targetIdx = index ?? get().activeBeatIndex ?? 0;
    get().selectLessonBeat(messageId, targetIdx, { autoPlay: true });
  },

  runScratchpad: async () => {
    const {
      user,
      conceptSlug,
      stageByConcept,
      activeQuestionId,
      language,
      codeByKey,
      customStdin,
      isRunning,
      isSubmitting,
    } = get();
    if (isRunning || isSubmitting || !conceptSlug) return;

    const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
    const isLearnMode = stage === "learn";
    const key = getActiveCodeKey(stage, conceptSlug, activeQuestionId, language);
    const sourceCode = codeByKey[key] ?? "";
    if (!sourceCode.trim()) {
      set({ errorBanner: "Editor is empty. Write some code before running." });
      return;
    }

    set({ isRunning: true, errorBanner: null });
    try {
      const execution = await runWorkspaceScratchpad({
        language,
        source_code: sourceCode,
        custom_stdin: customStdin,
        user_id: user?.id ?? null,
        concept_slug: conceptSlug,
        question_id: isLearnMode ? null : activeQuestionId || null,
        execution_mode: isLearnMode ? "free_run" : "evaluate",
        mode: isLearnMode ? "teach" : "practice",
      });
      set((state) => ({
        lastExecution: execution,
        isRunning: false,
        hasUnreadCrashAlert:
          state.isMentorMinimized &&
            (!execution.passed || Boolean(execution.sanitizer_triggered))
            ? true
            : state.hasUnreadCrashAlert,
      }));
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Scratchpad execution failed";
      set({ isRunning: false, errorBanner: message });
    }
  },

  submitSolution: async () => {
    const {
      user,
      conceptSlug,
      stageByConcept,
      activeQuestionId,
      language,
      codeByKey,
      cognitiveState,
      questionOpenedAt,
      keystrokeCount,
      pasteBurstRatio,
      isRunning,
      isSubmitting,
    } = get();

    const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
    if (
      stage !== "practice" ||
      !user ||
      !activeQuestionId ||
      isRunning ||
      isSubmitting
    ) {
      return;
    }

    const key = getActiveCodeKey(
      "practice",
      conceptSlug,
      activeQuestionId,
      language,
    );
    const sourceCode = codeByKey[key] ?? "";
    if (!sourceCode.trim()) {
      set({ errorBanner: "Editor is empty. Write some code before submitting." });
      return;
    }

    set({ isSubmitting: true, errorBanner: null });
    try {
      const elapsedSeconds = questionOpenedAt
        ? Math.max(0, Math.round((Date.now() - questionOpenedAt) / 1000))
        : null;
      const res = await submitWorkspaceSolution({
        user_id: user.id,
        concept_slug: conceptSlug,
        question_id: activeQuestionId,
        language,
        source_code: sourceCode,
        paste_burst_ratio: Number(pasteBurstRatio.toFixed(4)),
        keystroke_count: keystrokeCount,
        elapsed_seconds: elapsedSeconds,
      });

      const nextCognitive: CognitiveStateResponse | null = cognitiveState
        ? {
          ...cognitiveState,
          p_mastery: res.cognitive.p_mastery_after,
          raw_mastery:
            res.cognitive.raw_mastery ?? res.cognitive.p_mastery_after,
          effective_mastery:
            res.cognitive.effective_mastery ?? res.cognitive.p_mastery_after,
          transfer_passes_count:
            res.cognitive.transfer_passes_count ??
            cognitiveState.transfer_passes_count ??
            0,
          needs_calibration:
            res.cognitive.needs_calibration ?? false,
          days_since_last_practice:
            res.cognitive.days_since_last_practice ?? 0,
          is_suspicious_last_attempt: Boolean(
            res.cognitive.is_suspicious_paste,
          ),
          is_mastered: res.cognitive.is_mastered,
          preferred_pedagogy: res.cognitive.preferred_pedagogy,
          consecutive_failures: res.cognitive.consecutive_failures,
          valid_attempts_count: res.cognitive.valid_attempts_count,
          error_taxonomy_counts: res.cognitive.error_taxonomy_counts,
          last_error_tag: res.execution.passed
            ? null
            : res.cognitive.classified_error_tag,
        }
        : null;

      const nextSolved = { ...get().solvedQuestionIds };
      if (res.execution.passed) {
        nextSolved[activeQuestionId] = true;
        writeSolvedQuestions(nextSolved);
      }

      set((state) => ({
        lastExecution: {
          ...res.execution,
          minimal_counterexample: res.minimal_counterexample ?? null,
          suspected_pitfall: res.suspected_pitfall ?? null,
          defense_challenge: res.defense_challenge ?? null,
        },
        lastEvaluation: res.cognitive,
        cognitiveState: nextCognitive,
        lastSubmissionIntegrity: {
          is_suspicious_paste: Boolean(res.cognitive.is_suspicious_paste),
          transfer_passes_count:
            res.cognitive.transfer_passes_count ??
            nextCognitive?.transfer_passes_count ??
            0,
          effective_mastery:
            res.cognitive.effective_mastery ?? res.cognitive.p_mastery_after,
          needs_calibration: Boolean(res.cognitive.needs_calibration),
        },
        solvedQuestionIds: nextSolved,
        isSubmitting: false,
        hasUnreadCrashAlert:
          state.isMentorMinimized &&
            (!res.execution.passed || Boolean(res.execution.sanitizer_triggered))
            ? true
            : state.hasUnreadCrashAlert,
      }));

      // Detect card rarity tier-up (BRONZE -> SILVER -> GOLD -> FOIL) on passing submission
      if (res.execution.passed && cognitiveState && nextCognitive) {
        const beforeEst = estimateOvrAndRarity(
          cognitiveState.effective_mastery ?? cognitiveState.p_mastery,
          cognitiveState.valid_attempts_count,
        );
        const afterEst = estimateOvrAndRarity(
          nextCognitive.effective_mastery ?? nextCognitive.p_mastery,
          nextCognitive.valid_attempts_count,
        );
        if (RARITY_RANK[afterEst.rarity] > RARITY_RANK[beforeEst.rarity]) {
          const lobby = await fetchBattleLobby(user.id).catch(() => null);
          const conceptData = get().conceptData;
          const liveCard = lobby?.deck.find((c) => c.slug === conceptSlug);
          const fallbackCard: BattleCard = liveCard ?? {
            concept_id: conceptData?.id ?? conceptSlug,
            slug: conceptSlug,
            title: conceptData?.title ?? conceptSlug,
            concept_type: conceptData?.concept_type ?? "foundational_logic",
            p_mastery: nextCognitive.p_mastery,
            attack_power: Math.round(16 + afterEst.ovr * 0.32),
            is_sealed: nextCognitive.is_mastered,
            ovr: afterEst.ovr,
            rarity: afterEst.rarity,
            stats: {
              ovr: afterEst.ovr,
              rarity: afterEst.rarity,
              logic: afterEst.ovr,
              memory: afterEst.ovr,
              syntax: afterEst.ovr,
              debug: 50,
              tracing: 50,
              power: afterEst.ovr,
            },
          };
          set({
            cardEvolution: {
              previousRarity: beforeEst.rarity,
              newRarity: fallbackCard.rarity,
              previousOvr: beforeEst.ovr,
              newOvr: fallbackCard.ovr,
              card: fallbackCard,
              unlockedPassive: TIER_PASSIVE_LABEL[fallbackCard.rarity],
            },
          });
        }
      }
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Submission grading failed";
      set({ isSubmitting: false, errorBanner: message });
    }
  },

  sendMentorMessage: async (text: string) => {
    const trimmed = text.trim();
    const {
      user,
      conceptSlug,
      conceptData,
      stageByConcept,
      activeQuestionId,
      language,
      codeByKey,
      lastExecution,
      videoTimestampSec,
      cognitiveState,
      messages,
      isStreamingChat,
    } = get();

    if (!trimmed || !user || !conceptSlug || isStreamingChat) return;

    const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
    const activeMode: MentorMode = stage === "learn" ? "teach" : "coach";

    // Keep the last 8 mode-scoped non-notice turns for multi-turn Mentor memory
    const history: ChatHistoryTurn[] = messages
      .filter((m) => m.mode === activeMode && !m.isNotice && m.content.trim().length > 0)
      .slice(-8)
      .map((m) => ({
        role: m.role,
        content: m.content,
      }));

    if (activeChatAbort) {
      activeChatAbort.abort();
    }
    activeChatAbort = new AbortController();

    const userMsg: ChatMessage = {
      id: `user-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      role: "user",
      mode: activeMode,
      content: trimmed,
      timestamp: new Date().toISOString(),
    };

    const activeKey = getActiveCodeKey(
      stage,
      conceptSlug,
      activeQuestionId,
      language,
    );
    const codeSnapshot = codeByKey[activeKey] ?? null;
    const { traceResult } = get();
    const baseStderr =
      (lastExecution && lastExecution.stderr ? lastExecution.stderr : null) ??
      traceResult?.error_message ??
      null;
    const sanitizerHeader = lastExecution?.sanitizer_summary
      ? `[C17 Sanitizer] ${lastExecution.sanitizer_summary}`
      : null;
    const stderrSnapshot =
      sanitizerHeader && baseStderr
        ? `${sanitizerHeader}\n${baseStderr}`
        : sanitizerHeader ?? baseStderr;
    const videoContext = conceptData?.video_title
      ? `Watching "${conceptData.video_title}" at ${formatMMSS(videoTimestampSec)}`
      : conceptData?.youtube_video_id
        ? `Watching lesson video at ${formatMMSS(videoTimestampSec)}`
        : null;

    set({
      messages: [...messages, userMsg],
      isStreamingChat: true,
      streamingBuffer: "",
      mentorError: null,
      lastFailedPrompt: null,
      errorBanner: null,
    });

    const activeStrategy = cognitiveState?.preferred_pedagogy ?? "analogy_first";
    const activeErrorTag = cognitiveState?.last_error_tag ?? null;
    const activePersona = get().activePersona;
    const priorSpokenContext = get().lastSpokenScript;
    const prevBeatMsgId = get().activeBeatMessageId;
    const prevBeatIdx = get().activeBeatIndex;
    const prevBeatMsg = prevBeatMsgId
      ? messages.find((m) => m.id === prevBeatMsgId)
      : undefined;
    const prevBeatPlan = prevBeatMsg?.lessonPlan;
    const prevBeatObj =
      prevBeatPlan && prevBeatPlan.beats[prevBeatIdx]
        ? prevBeatPlan.beats[prevBeatIdx]
        : undefined;
    const assistantMsgId = `assistant-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    let leakGuardTriggered = false;
    let pendingLessonPlan: CoordinatedLessonPlan | undefined;
    let pendingVerificationSummary: LessonVerificationSummary | undefined;
    let pendingParseMode: string | undefined;
    let pendingFallbackMarkdown = "";

    // Interrupt any active speech immediately when user sends a new prompt
    unlockAudioContext();
    cancelSpeechQueue("new_message");
    currentInFlightMessageId = assistantMsgId;
    suppressedMessageIds.delete(assistantMsgId);
    set({
      speechStatus: get().isVoiceAutoSpeak ? "fetching_script" : "idle",
      speechError: null,
      speechQueueProgress: { current: 0, total: 0, skippedCount: 0 },
      activeSpeechMessageId: get().isVoiceAutoSpeak ? assistantMsgId : null,
      isFetchingSpeechScript: get().isVoiceAutoSpeak,
    });

    const requestStartMs =
      typeof performance !== "undefined" ? performance.now() : Date.now();
    let sseSpeechTurnMs: number | null = null;

    await streamMentorChat(
      {
        user_id: user.id,
        concept_slug: conceptSlug,
        question_id: stage === "practice" ? activeQuestionId || null : null,
        language,
        phase: lastExecution?.phase ?? "run",
        exit_code: lastExecution?.exit_code ?? null,
        message: trimmed,
        history,
        code_snapshot: codeSnapshot,
        stderr_snapshot: stderrSnapshot,
        video_context: videoContext,
        mode: activeMode,
        persona: activePersona,
        spoken_context: priorSpokenContext,
        active_lesson_subtopic: prevBeatPlan?.active_subtopic ?? null,
        active_beat_id: prevBeatObj?.id ?? null,
        active_beat_title: prevBeatObj?.title ?? null,
        include_spoken_script: true,
        stream: true,
      },
      {
        onDelta: (chunk: string) => {
          set((state) => ({
            streamingBuffer: state.streamingBuffer + chunk,
          }));
        },
        onGuardrail: (sanitizedContent: string, triggered: boolean) => {
          leakGuardTriggered = triggered;
          set({ streamingBuffer: sanitizedContent });
        },
        onLessonBeats: ({
          lessonPlan,
          verificationSummary,
          fallbackMarkdown,
          parseMode,
        }) => {
          pendingLessonPlan = lessonPlan;
          pendingVerificationSummary = verificationSummary;
          pendingParseMode = parseMode;
          pendingFallbackMarkdown = fallbackMarkdown;

          const beat0 = lessonPlan.beats[0];
          const beat0Speech = beat0?.speech?.trim() || "";
          set((state) => ({
            activeBeatMessageId: assistantMsgId,
            activeBeatIndex: 0,
            lastSpokenScript: beat0Speech || state.lastSpokenScript,
            isFetchingSpeechScript: false,
            speechScriptsByMessageId: beat0Speech
              ? { ...state.speechScriptsByMessageId, [assistantMsgId]: beat0Speech }
              : state.speechScriptsByMessageId,
          }));
          if (suppressedMessageIds.has(assistantMsgId)) {
            suppressedMessageIds.delete(assistantMsgId);
            return;
          }
          if (get().isVoiceAutoSpeak && beat0Speech) {
            const beatDir: SpeechDirectionMeta = {
              turn_type: "concept_beat",
              intent: "introduce_concept",
              emotion: beat0.emotion || "encouraging",
              pace: beat0.pace || "natural",
              visual_needed: true,
              await_student_response: false,
              suggested_replies: lessonPlan.check_in?.suggested_replies ?? [],
            };
            cancelSpeechQueue();
            set({
              isFetchingSpeechScript: false,
              speechStatus: "synthesizing",
              speechError: null,
              speechQueueProgress: { current: 0, total: 0, skippedCount: 0 },
              activeSpeechMessageId: assistantMsgId,
              activeSpeechDirection: beatDir,
            });
            enqueueSpokenScript(assistantMsgId, beat0Speech, activePersona, beatDir);
            syncIdleIfFinished();
          } else {
            syncIdleIfFinished();
          }
        },
        onSpeechScript: (script: string, sentences: string[], meta) => {
          if (suppressedMessageIds.has(assistantMsgId)) {
            suppressedMessageIds.delete(assistantMsgId);
            return;
          }
          sseSpeechTurnMs = Math.round(
            (typeof performance !== "undefined" ? performance.now() : Date.now()) -
              requestStartMs,
          );
          const fullScript = script || sentences.join(" ");
          const direction = meta?.direction ?? null;
          if (meta?.speechStatus === "unavailable" || !fullScript.trim()) {
            set({ isFetchingSpeechScript: false });
            syncIdleIfFinished();
            return;
          }
          console.debug("[Mentor Speech Script]", {
            speechSource: meta?.speechSource ?? "delimiter",
            messageId: meta?.messageId ?? assistantMsgId,
            direction,
            script: fullScript,
          });
          set((state) => ({
            lastSpokenScript: fullScript,
            isFetchingSpeechScript: false,
            activeSpeechDirection: direction,
            pendingReplayScript: {
              messageId: assistantMsgId,
              text: fullScript,
              persona: activePersona,
            },
            speechScriptsByMessageId: {
              ...state.speechScriptsByMessageId,
              [assistantMsgId]: fullScript,
            },
            speechDirectionByMessageId: direction
              ? {
                ...state.speechDirectionByMessageId,
                [assistantMsgId]: direction,
              }
              : state.speechDirectionByMessageId,
          }));
          if (get().isVoiceAutoSpeak && fullScript) {
            cancelSpeechQueue();
            set({
              isFetchingSpeechScript: false,
              speechStatus: "synthesizing",
              speechError: null,
              speechQueueProgress: { current: 0, total: 0, skippedCount: 0 },
              activeSpeechMessageId: assistantMsgId,
              activeSpeechDirection: direction,
            });
            enqueueSpokenScript(assistantMsgId, fullScript, activePersona, direction);
            syncIdleIfFinished();
          } else {
            syncIdleIfFinished();
          }
        },
        onDone: () => {
          const visualCompleteMs = Math.round(
            (typeof performance !== "undefined" ? performance.now() : Date.now()) -
              requestStartMs,
          );
          console.debug("[Mentor Timing]", {
            sse_speech_turn_ms: sseSpeechTurnMs,
            visual_complete_ms: visualCompleteMs,
          });
          const finalText = get().streamingBuffer.trim();
          const finalContent =
            pendingFallbackMarkdown ||
            finalText ||
            "Let's look closely at your current implementation. What value do you expect on the failing line?";
          const assistantMsg: ChatMessage = {
            id: assistantMsgId,
            role: "assistant",
            mode: activeMode,
            content: finalContent,
            lessonPlan: pendingLessonPlan,
            verificationSummary: pendingVerificationSummary,
            parseMode: pendingParseMode,
            strategyUsed: activeStrategy,
            strategy_used: activeStrategy,
            persona_used: activePersona,
            leak_guard_triggered: leakGuardTriggered,
            errorTag: activeErrorTag,
            timestamp: new Date().toISOString(),
          };
          set((state) => ({
            messages: [...state.messages, assistantMsg],
            isStreamingChat: false,
            streamingBuffer: "",
            isFetchingSpeechScript: false,
          }));
          persistActiveChatThread(get());
          syncIdleIfFinished();
          activeChatAbort = null;
        },
        onError: (errMsg: string) => {
          set({
            isStreamingChat: false,
            streamingBuffer: "",
            isFetchingSpeechScript: false,
            mentorError: errMsg,
            lastFailedPrompt: trimmed,
            errorBanner: `Mentor chat error: ${errMsg}`,
          });
          syncIdleIfFinished();
          activeChatAbort = null;
        },
      },
      activeChatAbort.signal,
    );
  },
}));

onActiveUserSwitch(() => {
  useWorkspaceStore.getState().resetForUserSwitch();
});
