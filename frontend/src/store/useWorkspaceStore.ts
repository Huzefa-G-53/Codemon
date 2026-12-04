"use client";

import { create } from "zustand";
import {
  fetchCognitiveState,
  fetchConceptWorkspace,
  fetchDemoUser,
  runWorkspaceScratchpad,
  streamMentorChat,
  submitWorkspaceSolution,
  traceWorkspaceCode,
  updateConceptYoutubeVideo,
  uploadConceptVideoFile,
} from "@/lib/api";
import type {
  ChatHistoryTurn,
  ChatMessage,
  CognitiveStateResponse,
  ConceptWorkspaceData,
  DemoUser,
  EvaluateAttemptResponse,
  Language,
  MentorMode,
  PublicExecutionResponse,
  QuestionSummary,
  WorkspaceStage,
  WorkspaceTraceResponse,
} from "@/types/workspace";

const STORAGE_PREFIX = "codemon:code:";
const SOLVED_STORAGE_KEY = "codemon:solved_questions";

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
  return `${activeQuestionId}:${language}`;
}

function readPersistedCode(key: string): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(`${STORAGE_PREFIX}${key}`);
  } catch {
    return null;
  }
}

function writePersistedCode(key: string, code: string): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(`${STORAGE_PREFIX}${key}`, code);
  } catch {
    // Ignore localStorage quota/privacy errors
  }
}

function resolveLearnCode(
  conceptSlug: string,
  lang: Language,
  existingMap: Record<string, string>,
): { key: string; code: string } {
  const key = `learn:${conceptSlug}:${lang}`;
  if (existingMap[key] !== undefined) {
    return { key, code: existingMap[key] };
  }
  const saved = readPersistedCode(key);
  if (saved !== null) {
    return { key, code: saved };
  }
  return { key, code: LEARN_TEMPLATES[lang] };
}

function resolveQuestionCode(
  question: QuestionSummary,
  lang: Language,
  existingMap: Record<string, string>,
): { key: string; code: string } {
  const key = `${question.id}:${lang}`;
  if (existingMap[key] !== undefined) {
    return { key, code: existingMap[key] };
  }
  const saved = readPersistedCode(key);
  if (saved !== null) {
    return { key, code: saved };
  }
  return { key, code: question.starter_code_json[lang] ?? "" };
}

let activeChatAbort: AbortController | null = null;

interface WorkspaceState {
  user: DemoUser | null;
  conceptSlug: string;
  conceptData: ConceptWorkspaceData | null;
  stageByConcept: Record<string, WorkspaceStage>;
  activeQuestionId: string;
  language: Language;
  codeByKey: Record<string, string>;
  solvedQuestionIds: Record<string, boolean>;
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
  isVideoPipOpen: boolean;
  isProblemSidebarCollapsed: boolean;
  isRunning: boolean;
  isSubmitting: boolean;
  lastExecution: PublicExecutionResponse | null;
  cognitiveState: CognitiveStateResponse | null;
  lastEvaluation: EvaluateAttemptResponse | null;
  messages: ChatMessage[];
  isStreamingChat: boolean;
  streamingBuffer: string;
  errorBanner: string | null;

  initWorkspace: (
    slug: string,
    options?: { stage?: WorkspaceStage; questionId?: string },
  ) => Promise<void>;
  setStage: (stage: WorkspaceStage) => void;
  selectQuestion: (questionId: string) => void;
  setLanguage: (lang: Language) => void;
  updateCode: (code: string) => void;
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
  runCodeTrace: (conceptSlug?: string) => Promise<void>;
  setVideoPipOpen: (open: boolean) => void;
  toggleVideoPip: () => void;
  toggleProblemSidebar: () => void;
  setVideoTimestampSec: (seconds: number) => void;
  attachYoutubeVideo: (youtubeUrl: string, title?: string) => Promise<boolean>;
  uploadVideoFile: (file: File, title?: string) => Promise<boolean>;
  clearConceptVideo: () => Promise<void>;
  clearErrorBanner: () => void;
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
  language: "python",
  codeByKey: {},
  solvedQuestionIds: {},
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
  isVideoPipOpen: false,
  isProblemSidebarCollapsed: false,
  isRunning: false,
  isSubmitting: false,
  lastExecution: null,
  cognitiveState: null,
  lastEvaluation: null,
  messages: [],
  isStreamingChat: false,
  streamingBuffer: "",
  errorBanner: null,

  initWorkspace: async (
    slug: string,
    options?: { stage?: WorkspaceStage; questionId?: string },
  ) => {
    if (activeChatAbort) {
      activeChatAbort.abort();
      activeChatAbort = null;
    }

    const initialStage: WorkspaceStage =
      options?.stage === "practice" || options?.stage === "learn"
        ? options.stage
        : "learn";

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
        errorBanner: null,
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
        messages:
          initialStage === "practice"
            ? [
                {
                  id: `notice-${Date.now()}`,
                  role: "assistant",
                  mode: "coach",
                  isNotice: true,
                  content:
                    "Switched to Practice Mode — Mentor is now in Socratic Coach mode and won't give away Q1–Q4 solutions.",
                  timestamp: new Date().toISOString(),
                },
              ]
            : [],
        streamingBuffer: "",
        isStreamingChat: false,
      };
    });

    try {
      const [user, conceptData] = await Promise.all([
        fetchDemoUser(),
        fetchConceptWorkspace(slug),
      ]);
      const cognitiveState = await fetchCognitiveState(user.id, slug);

      const requestedQuestion = options?.questionId
        ? conceptData.questions.find((q) => q.id === options.questionId)
        : undefined;
      const targetQuestion = requestedQuestion ?? conceptData.questions[0];
      const activeQuestionId = targetQuestion ? targetQuestion.id : "";
      const language: Language =
        targetQuestion && targetQuestion.supported_languages.length > 0
          ? targetQuestion.supported_languages[0]
          : "python";

      const nextCodeByKey: Record<string, string> = { ...get().codeByKey };
      const learnResolved = resolveLearnCode(slug, language, nextCodeByKey);
      nextCodeByKey[learnResolved.key] = learnResolved.code;

      if (targetQuestion) {
        const qResolved = resolveQuestionCode(
          targetQuestion,
          language,
          nextCodeByKey,
        );
        nextCodeByKey[qResolved.key] = qResolved.code;
      }

      set({
        user,
        conceptData,
        cognitiveState,
        activeQuestionId,
        language,
        codeByKey: nextCodeByKey,
        isLoadingConcept: false,
      });
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Failed to initialize workspace";
      set({
        isLoadingConcept: false,
        errorBanner: message,
      });
    }
  },

  setStage: (stage: WorkspaceStage) => {
    const {
      conceptSlug,
      conceptData,
      stageByConcept,
      activeQuestionId,
      language,
      codeByKey,
      messages,
    } = get();
    if (!conceptSlug) return;

    const prevStage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
    if (prevStage === stage) return;

    if (activeChatAbort) {
      activeChatAbort.abort();
      activeChatAbort = null;
    }

    const nextCodeByKey = { ...codeByKey };
    let nextLanguage = language;
    const nextMessages = [...messages];

    if (stage === "practice") {
      const activeQuestion = conceptData?.questions.find(
        (q) => q.id === activeQuestionId,
      );
      if (activeQuestion) {
        nextLanguage = activeQuestion.supported_languages.includes(language)
          ? language
          : (activeQuestion.supported_languages[0] ?? "python");
        const resolved = resolveQuestionCode(
          activeQuestion,
          nextLanguage,
          nextCodeByKey,
        );
        nextCodeByKey[resolved.key] = resolved.code;
      }

      const practiceNotice =
        "Switched to Practice Mode — Mentor is now in Socratic Coach mode and won't give away Q1–Q4 solutions.";
      const lastMessage = nextMessages[nextMessages.length - 1];
      if (prevStage === "learn" && lastMessage?.content !== practiceNotice) {
        nextMessages.push({
          id: `notice-${Date.now()}`,
          role: "assistant",
          mode: "coach",
          isNotice: true,
          content: practiceNotice,
          timestamp: new Date().toISOString(),
        });
      }
    } else {
      const resolved = resolveLearnCode(
        conceptSlug,
        nextLanguage,
        nextCodeByKey,
      );
      nextCodeByKey[resolved.key] = resolved.code;
    }

    set({
      stageByConcept: {
        ...stageByConcept,
        [conceptSlug]: stage,
      },
      language: nextLanguage,
      codeByKey: nextCodeByKey,
      messages: nextMessages,
      lastExecution: null,
      isStreamingChat: false,
      streamingBuffer: "",
    });
  },

  selectQuestion: (questionId: string) => {
    const { conceptData, conceptSlug, stageByConcept, language, codeByKey } =
      get();
    if (!conceptData) return;

    const target = conceptData.questions.find((q) => q.id === questionId);
    if (!target) return;

    const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
    const nextLang: Language =
      stage === "practice" && !target.supported_languages.includes(language)
        ? (target.supported_languages[0] ?? "python")
        : language;

    const nextCodeByKey = { ...codeByKey };
    if (stage === "practice") {
      const resolved = resolveQuestionCode(target, nextLang, nextCodeByKey);
      nextCodeByKey[resolved.key] = resolved.code;
    }

    set({
      activeQuestionId: questionId,
      language: nextLang,
      lastExecution: null,
      codeByKey: nextCodeByKey,
    });
  },

  setLanguage: (lang: Language) => {
    const {
      conceptSlug,
      conceptData,
      stageByConcept,
      activeQuestionId,
      codeByKey,
    } = get();
    if (!conceptData || !conceptSlug) return;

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
      const resolved = resolveQuestionCode(activeQuestion, lang, codeByKey);
      set({
        language: lang,
        codeByKey: {
          ...codeByKey,
          [resolved.key]: resolved.code,
        },
      });
      return;
    }

    const resolved = resolveLearnCode(conceptSlug, lang, codeByKey);
    set({
      language: lang,
      codeByKey: {
        ...codeByKey,
        [resolved.key]: resolved.code,
      },
    });
  },

  updateCode: (code: string) => {
    const { conceptSlug, stageByConcept, activeQuestionId, language, codeByKey } =
      get();
    if (!conceptSlug) return;
    const stage: WorkspaceStage = stageByConcept[conceptSlug] ?? "learn";
    if (stage === "practice" && !activeQuestionId) return;

    const key = getActiveCodeKey(stage, conceptSlug, activeQuestionId, language);
    writePersistedCode(key, code);
    set({
      codeByKey: {
        ...codeByKey,
        [key]: code,
      },
    });
  },

  resetStarterCode: () => {
    const {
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
      starter = activeQuestion.starter_code_json[language] ?? "";
    }

    writePersistedCode(key, starter);
    set({
      codeByKey: {
        ...codeByKey,
        [key]: starter,
      },
    });
  },

  loadExampleIntoEditor: (code: string, detectedLang?: Language) => {
    const { conceptSlug, stageByConcept, language, codeByKey } = get();
    if (!conceptSlug) return;

    const targetLang: Language =
      detectedLang === "c" || detectedLang === "python"
        ? detectedLang
        : language;
    const key = `learn:${conceptSlug}:${targetLang}`;
    writePersistedCode(key, code);

    set({
      stageByConcept: {
        ...stageByConcept,
        [conceptSlug]: "learn",
      },
      language: targetLang,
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
        max_steps: 35,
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

  setVideoPipOpen: (open: boolean) => set({ isVideoPipOpen: open }),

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

  runScratchpad: async () => {
    const {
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
      });
      set({ lastExecution: execution, isRunning: false });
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
      const res = await submitWorkspaceSolution({
        user_id: user.id,
        concept_slug: conceptSlug,
        question_id: activeQuestionId,
        language,
        source_code: sourceCode,
      });

      const nextCognitive: CognitiveStateResponse | null = cognitiveState
        ? {
            ...cognitiveState,
            p_mastery: res.cognitive.p_mastery_after,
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

      set({
        lastExecution: res.execution,
        lastEvaluation: res.cognitive,
        cognitiveState: nextCognitive,
        solvedQuestionIds: nextSolved,
        isSubmitting: false,
      });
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
    const stderrSnapshot =
      (lastExecution && lastExecution.stderr ? lastExecution.stderr : null) ??
      traceResult?.error_message ??
      null;
    const videoContext = conceptData?.video_title
      ? `Watching "${conceptData.video_title}" at ${formatMMSS(videoTimestampSec)}`
      : conceptData?.youtube_video_id
        ? `Watching lesson video at ${formatMMSS(videoTimestampSec)}`
        : null;

    set({
      messages: [...messages, userMsg],
      isStreamingChat: true,
      streamingBuffer: "",
      errorBanner: null,
    });

    const activeStrategy = cognitiveState?.preferred_pedagogy ?? "analogy_first";
    const activeErrorTag = cognitiveState?.last_error_tag ?? null;

    await streamMentorChat(
      {
        user_id: user.id,
        concept_slug: conceptSlug,
        language,
        phase: lastExecution?.phase ?? "run",
        exit_code: lastExecution?.exit_code ?? null,
        message: trimmed,
        history,
        code_snapshot: codeSnapshot,
        stderr_snapshot: stderrSnapshot,
        video_context: videoContext,
        mode: activeMode,
        stream: true,
      },
      {
        onDelta: (chunk: string) => {
          set((state) => ({
            streamingBuffer: state.streamingBuffer + chunk,
          }));
        },
        onDone: () => {
          const finalText = get().streamingBuffer.trim();
          const assistantMsg: ChatMessage = {
            id: `assistant-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
            role: "assistant",
            mode: activeMode,
            content:
              finalText ||
              "Let's look closely at your current implementation. What value do you expect on the failing line?",
            strategyUsed: activeStrategy,
            errorTag: activeErrorTag,
            timestamp: new Date().toISOString(),
          };
          set((state) => ({
            messages: [...state.messages, assistantMsg],
            isStreamingChat: false,
            streamingBuffer: "",
          }));
          activeChatAbort = null;
        },
        onError: (errMsg: string) => {
          set({
            isStreamingChat: false,
            streamingBuffer: "",
            errorBanner: `Mentor chat error: ${errMsg}`,
          });
          activeChatAbort = null;
        },
      },
      activeChatAbort.signal,
    );
  },
}));
