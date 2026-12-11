import type {
  ActiveChallenge,
  BattleLobbyResponse,
  BattleState,
  BattleTurnResponse,
  LeaderboardEntry,
  PvpRoomResponse,
} from "@/types/battle";
import type {
  BugClass,
  BugHuntAbandonResponse,
  BugHuntAccuseResponse,
  BugHuntAttempt,
  BugHuntBootstrap,
  BugHuntChallengeSummary,
  BugHuntHintResponse,
  BugHuntLiveStage,
  BugHuntLiveStageEntry,
  BugHuntProbeVerdict,
  BugHuntSourcePref,
} from "@/types/bugHunt";
import type {
  SkillTreeResponse,
  TestOutStartResponse,
  TestOutSubmitResponse,
} from "@/types/skillTree";
import type {
  AuthTokenResponse,
  AuthUser,
  ChatHistoryTurn,
  CognitiveOverviewResponse,
  CognitiveStateResponse,
  ConceptLockedDetail,
  ConceptVideoResponse,
  ConceptWorkspaceData,
  DemoUser,
  DemoUserCard,
  DoubtResolveResponse,
  Language,
  MentorMode,
  Phase,
  MemoryExportPromptResponse,
  MemoryImportCommitResponse,
  MemoryImportItemInput,
  MemoryImportPreviewResponse,
  MemoryImportSource,
  ProfileAiMemory,
  ProfileMeResponse,
  PublicExecutionResponse,
  WorkspaceSubmitResponse,
  WorkspaceTraceRequest,
  WorkspaceTraceResponse,
} from "@/types/workspace";
import { setStoredActiveUser } from "./authStorage";

export interface HealthResponse {
  status: "ok" | "error";
  postgres: "connected" | "disconnected" | "error";
  redis: "connected" | "disconnected" | "error";
}

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const AUTH_TOKEN_STORAGE_KEY = "codemon:auth_token";

export function getStoredAuthToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredAuthToken(token: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (token) {
      window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors
  }
}

export class ConceptLockedError extends Error {
  detail: ConceptLockedDetail;

  constructor(detail: ConceptLockedDetail) {
    super(detail.message);
    this.name = "ConceptLockedError";
    this.detail = detail;
  }
}

function apiFetch(input: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers ?? undefined);
  const token = getStoredAuthToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return fetch(input, {
    ...init,
    credentials: "include",
    headers,
  });
}

export function resolveAssetUrl(pathOrUrl: string): string {
  if (pathOrUrl.startsWith("http://") || pathOrUrl.startsWith("https://")) {
    return pathOrUrl;
  }
  return `${API_BASE_URL}${pathOrUrl.startsWith("/") ? "" : "/"}${pathOrUrl}`;
}

async function parseErrorDetail(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as { detail?: unknown };
    if (typeof payload?.detail === "string") {
      return payload.detail;
    }
    if (payload?.detail !== undefined) {
      return JSON.stringify(payload.detail);
    }
  } catch {
    // Ignore non-JSON error bodies
  }
  return `Request failed with status ${response.status}`;
}

export async function checkHealth(): Promise<HealthResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/health`, {
    method: "GET",
    cache: "no-store",
  });

  if (!response.ok) {
    let detail: Partial<HealthResponse> = {};
    try {
      const payload = (await response.json()) as {
        detail?: Partial<HealthResponse>;
      };
      if (payload?.detail) {
        detail = payload.detail;
      }
    } catch {
      // Ignore JSON parse errors on non-JSON error responses.
    }

    return {
      status: "error",
      postgres: detail.postgres ?? "error",
      redis: detail.redis ?? "error",
    };
  }

  return (await response.json()) as HealthResponse;
}

export async function fetchDsaBankStatus(): Promise<{ available: boolean }> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/arena/dsa/status`, {
    method: "GET",
    cache: "no-store",
  });
  if (!response.ok) {
    return { available: false };
  }
  return (await response.json()) as { available: boolean };
}

export async function fetchDemoUser(): Promise<DemoUser> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/workspace/demo-user`, {
    method: "GET",
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as DemoUser;
}

export async function fetchCurrentUser(): Promise<AuthUser | null> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/auth/me`, {
    method: "GET",
    cache: "no-store",
  });
  if (response.status === 401) {
    return null;
  }
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as AuthUser;
}

function persistAuthResponse(data: AuthTokenResponse): void {
  setStoredAuthToken(data.access_token);
  setStoredActiveUser({
    id: data.user.id,
    username: data.user.username,
    display_name: data.user.display_name || data.user.username,
    tagline: data.user.tagline || "",
    unlock_all: Boolean(data.user.unlock_all),
    default_language: data.user.default_language || "cpp",
    elo_rating: data.user.elo_rating,
    xp: data.user.xp ?? 0,
    is_guest: data.user.is_guest,
  });
}

export async function registerUser(payload: {
  username: string;
  display_name?: string;
  email?: string;
  password: string;
  tagline?: string;
  default_language?: string;
}): Promise<AuthTokenResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  const data = (await response.json()) as AuthTokenResponse;
  persistAuthResponse(data);
  return data;
}

export async function loginUser(payload: {
  username?: string;
  username_or_email?: string;
  password?: string | null;
}): Promise<AuthTokenResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      username: payload.username,
      username_or_email: payload.username_or_email,
      ...(payload.password ? { password: payload.password } : {}),
    }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  const data = (await response.json()) as AuthTokenResponse;
  persistAuthResponse(data);
  return data;
}

export async function startGuestSession(): Promise<AuthTokenResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/auth/guest`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  const data = (await response.json()) as AuthTokenResponse;
  setStoredAuthToken(data.access_token);
  return data;
}

export async function fetchDemoUsers(): Promise<DemoUserCard[]> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/auth/demo-users`, {
    method: "GET",
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as DemoUserCard[];
}

export async function demoLogin(username: string): Promise<AuthTokenResponse> {
  return loginUser({ username });
}

export async function logoutUser(): Promise<void> {
  setStoredAuthToken(null);
  setStoredActiveUser(null);
  await apiFetch(`${API_BASE_URL}/api/v1/auth/logout`, {
    method: "POST",
  }).catch(() => undefined);
}

export async function fetchProfileMe(): Promise<ProfileMeResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/profile/me`, {
    method: "GET",
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as ProfileMeResponse;
}

export async function refreshProfileMemory(): Promise<ProfileAiMemory> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/profile/memory/refresh`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as ProfileAiMemory;
}

export async function deleteProfileMemoryItem(
  itemId: string,
): Promise<{ ok: boolean; deleted_id: string; ai_memory: ProfileAiMemory }> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/profile/memory/${encodeURIComponent(itemId)}`,
    {
      method: "DELETE",
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as {
    ok: boolean;
    deleted_id: string;
    ai_memory: ProfileAiMemory;
  };
}

export async function fetchMemoryExportPrompt(): Promise<MemoryExportPromptResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/profile/memory/export-prompt`,
    {
      method: "GET",
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as MemoryExportPromptResponse;
}

export async function previewImportedMemory(
  sourceAi: MemoryImportSource,
  rawText: string,
): Promise<MemoryImportPreviewResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/profile/memory/import`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      source_ai: sourceAi,
      raw_text: rawText,
      mode: "preview",
    }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as MemoryImportPreviewResponse;
}

export async function commitImportedMemory(
  sourceAi: MemoryImportSource,
  rawText: string,
  selectedItems: MemoryImportItemInput[],
): Promise<MemoryImportCommitResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/profile/memory/import`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      source_ai: sourceAi,
      raw_text: rawText,
      mode: "commit",
      selected_items: selectedItems,
    }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as MemoryImportCommitResponse;
}

export async function startDiagnosticTestOut(
  slug: string,
  payload?: { user_id?: string | null; language?: Language | null },
): Promise<TestOutStartResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/skill-tree/${encodeURIComponent(slug)}/test-out/start`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload ?? {}),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as TestOutStartResponse;
}

export async function submitDiagnosticTestOut(
  slug: string,
  payload: {
    test_out_token: string;
    submitted_code: string;
    paste_burst_ratio: number;
    language?: Language | null;
  },
): Promise<TestOutSubmitResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/skill-tree/${encodeURIComponent(slug)}/test-out/submit`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as TestOutSubmitResponse;
}

export async function fetchConceptWorkspace(
  slug: string,
): Promise<ConceptWorkspaceData> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/workspace/concepts/${encodeURIComponent(slug)}`,
    {
      method: "GET",
      cache: "no-store",
    },
  );
  if (response.status === 403) {
    try {
      const body = (await response.json()) as { detail?: ConceptLockedDetail };
      if (body?.detail?.code === "CONCEPT_LOCKED") {
        throw new ConceptLockedError(body.detail);
      }
    } catch (err) {
      if (err instanceof ConceptLockedError) throw err;
    }
  }
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as ConceptWorkspaceData;
}

export async function updateConceptYoutubeVideo(
  slug: string,
  youtubeUrl: string,
  videoTitle?: string,
): Promise<ConceptVideoResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/workspace/concepts/${encodeURIComponent(slug)}/video`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        youtube_url: youtubeUrl,
        video_title: videoTitle?.trim() || null,
      }),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as ConceptVideoResponse;
}

export async function uploadConceptVideoFile(
  slug: string,
  file: File,
  videoTitle?: string,
): Promise<ConceptVideoResponse> {
  const formData = new FormData();
  formData.append("file", file);
  if (videoTitle?.trim()) {
    formData.append("video_title", videoTitle.trim());
  }
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/workspace/concepts/${encodeURIComponent(slug)}/video-upload`,
    {
      method: "POST",
      body: formData,
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as ConceptVideoResponse;
}

export async function fetchCognitiveState(
  userId: string,
  slug: string,
): Promise<CognitiveStateResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/cognitive/state/${encodeURIComponent(userId)}/${encodeURIComponent(slug)}`,
    {
      method: "GET",
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as CognitiveStateResponse;
}

export async function fetchCognitiveOverview(
  userId: string,
): Promise<CognitiveOverviewResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/cognitive/overview/${encodeURIComponent(userId)}`,
    {
      method: "GET",
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as CognitiveOverviewResponse;
}

export async function fetchSkillTree(
  userId: string,
): Promise<SkillTreeResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/skill-tree/${encodeURIComponent(userId)}`,
    {
      method: "GET",
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as SkillTreeResponse;
}

export async function runWorkspaceScratchpad(
  payload: import("@/types/workspace").WorkspaceRunRequest,
): Promise<PublicExecutionResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/workspace/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as PublicExecutionResponse;
}

export async function traceWorkspaceCode(
  payload: WorkspaceTraceRequest,
): Promise<WorkspaceTraceResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/workspace/trace`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      concept_slug: payload.concept_slug,
      language: payload.language,
      code: payload.code,
      stdin: payload.stdin ?? "",
      max_steps: payload.max_steps ?? 150,
      user_id: payload.user_id ?? null,
      question_id: payload.question_id ?? null,
    }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as WorkspaceTraceResponse;
}

export async function submitTracePrediction(
  payload: import("@/types/workspace").TracePredictRequest,
): Promise<import("@/types/workspace").TracePredictResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/workspace/trace/predict`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as import("@/types/workspace").TracePredictResponse;
}

export async function submitWorkspaceSolution(
  payload: import("@/types/workspace").WorkspaceSubmitRequest,
): Promise<WorkspaceSubmitResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/workspace/submit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as WorkspaceSubmitResponse;
}

export async function submitDefensePrediction(
  defenseToken: string,
  predictedOutput: string,
): Promise<import("@/types/workspace").WorkspaceDefendResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/workspace/defend`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      defense_token: defenseToken,
      predicted_output: predictedOutput,
    }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as import("@/types/workspace").WorkspaceDefendResponse;
}

export interface StreamMentorChatPayload {
  user_id: string;
  concept_slug: string;
  question_id?: string | null;
  language: Language;
  phase: Phase;
  exit_code: number | null;
  message: string;
  history?: ChatHistoryTurn[];
  code_snapshot: string | null;
  stderr_snapshot: string | null;
  video_context: string | null;
  mode: MentorMode;
  persona?: import("@/types/workspace").MentorPersonaId;
  spoken_context?: string | null;
  active_lesson_subtopic?: string | null;
  active_beat_id?: string | null;
  active_beat_title?: string | null;
  include_spoken_script?: boolean;
  stream?: boolean;
}

export interface SpeechScriptPayload {
  concept_slug: string;
  stage: string;
  mode: MentorMode;
  persona: import("@/types/workspace").MentorPersonaId;
  user_message: string;
  assistant_reply?: string | null;
  editor_code: string;
  language: Language;
  question_id?: string | number | null;
  trace_summary?: string | null;
  user_id?: string | null;
}

export interface SpeechScriptResponse {
  sentences: string[];
  full_script: string;
  persona: import("@/types/workspace").MentorPersonaId;
}

export async function fetchMentorSpeechScript(
  payload: SpeechScriptPayload,
  signal?: AbortSignal,
): Promise<SpeechScriptResponse | null> {
  try {
    const response = await apiFetch(
      `${API_BASE_URL}/api/v1/mentor/speech-script`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal,
      },
    );
    if (!response.ok) return null;
    const data = (await response.json()) as SpeechScriptResponse;
    if (!Array.isArray(data.sentences)) return null;
    return data;
  } catch {
    return null;
  }
}

export async function updateMentorPersona(
  persona: import("@/types/workspace").MentorPersonaId,
): Promise<{ persona: import("@/types/workspace").MentorPersonaId }> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/mentor/persona`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ persona }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as {
    persona: import("@/types/workspace").MentorPersonaId;
  };
}

export type SpeechErrorCode =
  | "TTS_WARMING_UP"
  | "TTS_BUSY"
  | "TTS_UNAVAILABLE"
  | "TTS_TIMEOUT"
  | "TTS_QUEUE_TIMEOUT"
  | "TTS_FIRST_CHUNK_TIMEOUT"
  | "TTS_MIDSTREAM_TIMEOUT"
  | "TTS_MIDSTREAM_ERROR"
  | "TTS_CANCELLED"
  | "TTS_STREAM_TRUNCATED"
  | "INVALID_AUDIO_ENCODING"
  | "EMPTY_AUDIO"
  | "INVALID_SPEECH_TEXT"
  | "NETWORK_ERROR"
  | "ABORTED"
  | "AUTOPLAY_BLOCKED"
  | "DECODE_ERROR"
  | "UNKNOWN_ERROR";

export interface SpeechErrorInfo {
  code: SpeechErrorCode;
  message: string;
  httpStatus?: number;
  retryable: boolean;
  segmentIndex?: number;
}

export type SynthesizeSpeechResult =
  | { ok: true; blob: Blob; contentType: string; synthMs?: number }
  | { ok: false; error: SpeechErrorInfo };

export interface TtsHealthResponse {
  status: "ready" | "warming" | "error";
  engine: string;
  loaded_voices: string[];
  active_jobs: number;
  queue_depth: number;
  last_error: string | null;
  last_synth_ms: number | null;
  avg_synth_ms: number | null;
}

const VALID_SPEECH_ERROR_CODES = new Set<SpeechErrorCode>([
  "TTS_WARMING_UP",
  "TTS_BUSY",
  "TTS_UNAVAILABLE",
  "TTS_TIMEOUT",
  "TTS_QUEUE_TIMEOUT",
  "TTS_FIRST_CHUNK_TIMEOUT",
  "TTS_MIDSTREAM_TIMEOUT",
  "TTS_MIDSTREAM_ERROR",
  "TTS_CANCELLED",
  "TTS_STREAM_TRUNCATED",
  "INVALID_AUDIO_ENCODING",
  "EMPTY_AUDIO",
  "INVALID_SPEECH_TEXT",
  "NETWORK_ERROR",
  "ABORTED",
  "AUTOPLAY_BLOCKED",
  "DECODE_ERROR",
  "UNKNOWN_ERROR",
]);

function coerceSpeechErrorCode(raw: unknown, httpStatus: number): SpeechErrorCode {
  if (typeof raw === "string" && VALID_SPEECH_ERROR_CODES.has(raw as SpeechErrorCode)) {
    return raw as SpeechErrorCode;
  }
  if (httpStatus === 504) return "TTS_TIMEOUT";
  if (httpStatus === 502) return "EMPTY_AUDIO";
  if (httpStatus === 422) return "INVALID_SPEECH_TEXT";
  if (httpStatus === 503) return "TTS_UNAVAILABLE";
  return "UNKNOWN_ERROR";
}

export async function fetchTtsHealth(
  signal?: AbortSignal,
): Promise<TtsHealthResponse | null> {
  try {
    const response = await apiFetch(`${API_BASE_URL}/api/v1/mentor/tts/health`, {
      method: "GET",
      cache: "no-store",
      signal,
    });
    if (!response.ok) return null;
    return (await response.json()) as TtsHealthResponse;
  } catch {
    return null;
  }
}

export async function fetchMentorTtsAudio(
  text: string,
  persona?: import("@/types/workspace").MentorPersonaId | null,
  signal?: AbortSignal,
  options?: { emotion?: string; pace?: string },
): Promise<SynthesizeSpeechResult> {
  const trimmed = text.trim();
  if (!trimmed) {
    return {
      ok: false,
      error: {
        code: "INVALID_SPEECH_TEXT",
        message: "Speech text is empty.",
        retryable: false,
      },
    };
  }
  const startedAt = typeof performance !== "undefined" ? performance.now() : Date.now();
  try {
    const response = await apiFetch(`${API_BASE_URL}/api/v1/mentor/tts`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: trimmed.slice(0, 1200),
        persona: persona ?? "study_buddy",
        ...(options?.emotion ? { emotion: options.emotion } : {}),
        ...(options?.pace ? { pace: options.pace } : {}),
      }),
      signal,
    });
    if (!response.ok) {
      let parsed: { error_code?: unknown; detail?: unknown; retryable?: unknown } | null = null;
      try {
        parsed = (await response.json()) as {
          error_code?: unknown;
          detail?: unknown;
          retryable?: unknown;
        };
      } catch {
        parsed = null;
      }
      const code = coerceSpeechErrorCode(parsed?.error_code, response.status);
      const message =
        typeof parsed?.detail === "string" && parsed.detail.trim()
          ? parsed.detail
          : `Voice engine request failed (HTTP ${response.status}).`;
      const retryable =
        typeof parsed?.retryable === "boolean"
          ? parsed.retryable
          : code === "TTS_WARMING_UP" ||
          code === "TTS_BUSY" ||
          code === "TTS_TIMEOUT" ||
          code === "EMPTY_AUDIO";
      return {
        ok: false,
        error: {
          code,
          message,
          httpStatus: response.status,
          retryable,
        },
      };
    }
    const blob = await response.blob();
    if (blob.size === 0) {
      return {
        ok: false,
        error: {
          code: "EMPTY_AUDIO",
          message: "Voice engine returned empty audio.",
          httpStatus: response.status,
          retryable: true,
        },
      };
    }
    const elapsed =
      (typeof performance !== "undefined" ? performance.now() : Date.now()) - startedAt;
    return {
      ok: true,
      blob,
      contentType: response.headers.get("content-type") || "audio/wav",
      synthMs: Math.round(elapsed),
    };
  } catch (err) {
    const isAbort =
      signal?.aborted ||
      (err instanceof Error && err.name === "AbortError") ||
      (typeof DOMException !== "undefined" &&
        err instanceof DOMException &&
        err.name === "AbortError");
    if (isAbort) {
      return {
        ok: false,
        error: {
          code: "ABORTED",
          message: "Voice request cancelled.",
          retryable: false,
        },
      };
    }
    return {
      ok: false,
      error: {
        code: "NETWORK_ERROR",
        message:
          err instanceof Error
            ? err.message
            : "Network error contacting voice engine.",
        retryable: true,
      },
    };
  }
}

export interface StreamSpeechPcmHeaders {
  sampleRate: number;
  channels: number;
  bitDepth: number;
  persona: string;
}

export interface SpeechDirectionMeta {
  turn_type?: string;
  intent: string;
  emotion: string;
  pace: string;
  visual_needed?: boolean;
  await_student_response: boolean;
  suggested_replies: string[];
  referenced_lines?: number[];
}

export const TTS_FRAME_AUDIO_PCM = 0x01;
export const TTS_FRAME_META = 0x02;
export const TTS_FRAME_COMPLETE = 0x03;
export const TTS_FRAME_ERROR = 0x04;

export interface TtsStreamFrame {
  type: number;
  payload: Uint8Array;
}

/** Stateful 5-byte length-prefixed binary frame demuxer handling arbitrary TCP chunk splits. */
export class TtsBinaryFrameDemuxer {
  private buffer = new Uint8Array(0);

  push(chunk: Uint8Array): TtsStreamFrame[] {
    if (!chunk || chunk.byteLength === 0) return [];
    const combined = new Uint8Array(this.buffer.byteLength + chunk.byteLength);
    combined.set(this.buffer, 0);
    combined.set(chunk, this.buffer.byteLength);
    this.buffer = combined;

    const frames: TtsStreamFrame[] = [];
    let offset = 0;
    while (this.buffer.byteLength - offset >= 5) {
      const frameType = this.buffer[offset];
      const payloadLen =
        ((this.buffer[offset + 1] << 24) >>> 0) |
        (this.buffer[offset + 2] << 16) |
        (this.buffer[offset + 3] << 8) |
        this.buffer[offset + 4];
      if (this.buffer.byteLength - offset < 5 + payloadLen) {
        break;
      }
      const payload = this.buffer.slice(offset + 5, offset + 5 + payloadLen);
      frames.push({ type: frameType, payload });
      offset += 5 + payloadLen;
    }
    if (offset > 0) {
      this.buffer = this.buffer.slice(offset);
    }
    return frames;
  }

  hasTrailingBytes(): boolean {
    return this.buffer.byteLength > 0;
  }
}

export interface StreamSpeechPcmOptions {
  text: string;
  persona?: import("@/types/workspace").MentorPersonaId | null;
  emotion?: string;
  pace?: string;
  clientSessionId?: string;
  signal?: AbortSignal;
  onHeaders?: (headers: StreamSpeechPcmHeaders) => void;
  onChunk: (chunk: Uint8Array) => void;
}

export type StreamSpeechPcmResult =
  | { ok: true; totalBytes: number; ttfcMs?: number }
  | { ok: false; error: SpeechErrorInfo };

export async function streamSpeechPcm(
  options: StreamSpeechPcmOptions,
): Promise<StreamSpeechPcmResult> {
  const trimmed = options.text.trim();
  if (!trimmed) {
    return {
      ok: false,
      error: {
        code: "INVALID_SPEECH_TEXT",
        message: "Speech text is empty.",
        retryable: false,
      },
    };
  }
  const startedAt =
    typeof performance !== "undefined" ? performance.now() : Date.now();
  try {
    const response = await apiFetch(`${API_BASE_URL}/api/v1/mentor/tts/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: trimmed.slice(0, 2400),
        persona: options.persona ?? "study_buddy",
        ...(options.emotion ? { emotion: options.emotion } : {}),
        ...(options.pace ? { pace: options.pace } : {}),
        ...(options.clientSessionId ? { client_session_id: options.clientSessionId } : {}),
      }),
      signal: options.signal,
    });

    if (!response.ok) {
      let parsed: {
        error_code?: unknown;
        detail?: unknown;
        retryable?: unknown;
      } | null = null;
      try {
        parsed = (await response.json()) as {
          error_code?: unknown;
          detail?: unknown;
          retryable?: unknown;
        };
      } catch {
        parsed = null;
      }
      const code = coerceSpeechErrorCode(parsed?.error_code, response.status);
      const message =
        typeof parsed?.detail === "string" && parsed.detail.trim()
          ? parsed.detail
          : `Voice stream request failed (HTTP ${response.status}).`;
      const retryable =
        typeof parsed?.retryable === "boolean"
          ? parsed.retryable
          : code === "TTS_WARMING_UP" ||
          code === "TTS_BUSY" ||
          code === "TTS_TIMEOUT" ||
          code === "EMPTY_AUDIO";
      return {
        ok: false,
        error: {
          code,
          message,
          httpStatus: response.status,
          retryable,
        },
      };
    }

    if (!response.body) {
      return {
        ok: false,
        error: {
          code: "EMPTY_AUDIO",
          message: "Voice engine returned an empty audio stream.",
          httpStatus: response.status,
          retryable: true,
        },
      };
    }

    options.onHeaders?.({
      sampleRate: Number(response.headers.get("X-Audio-Sample-Rate") || 24000),
      channels: Number(response.headers.get("X-Audio-Channels") || 1),
      bitDepth: Number(response.headers.get("X-Audio-Bit-Depth") || 16),
      persona: response.headers.get("X-TTS-Persona") || "cosette",
    });

    const reader = response.body.getReader();
    const contentType = response.headers.get("content-type") || "";
    const isFramed = contentType.includes("application/vnd.codemon.tts-stream+bin");
    const demuxer = isFramed ? new TtsBinaryFrameDemuxer() : null;
    const decoder = new TextDecoder("utf-8");
    let totalBytes = 0;
    let ttfcMs: number | undefined;
    let sawComplete = false;

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      if (!value || value.byteLength === 0) continue;

      if (!demuxer) {
        if (ttfcMs === undefined) {
          ttfcMs = Math.round(
            (typeof performance !== "undefined" ? performance.now() : Date.now()) -
            startedAt,
          );
        }
        totalBytes += value.byteLength;
        options.onChunk(value);
        continue;
      }

      for (const frame of demuxer.push(value)) {
        if (frame.type === TTS_FRAME_AUDIO_PCM) {
          if (frame.payload.byteLength > 0) {
            if (ttfcMs === undefined) {
              ttfcMs = Math.round(
                (typeof performance !== "undefined" ? performance.now() : Date.now()) -
                startedAt,
              );
            }
            totalBytes += frame.payload.byteLength;
            options.onChunk(frame.payload);
          }
        } else if (frame.type === TTS_FRAME_META) {
          // Metadata frame acknowledged
        } else if (frame.type === TTS_FRAME_COMPLETE) {
          sawComplete = true;
        } else if (frame.type === TTS_FRAME_ERROR) {
          let errJson: {
            error_code?: unknown;
            detail?: unknown;
            retryable?: unknown;
          } = {};
          try {
            errJson = JSON.parse(decoder.decode(frame.payload)) as typeof errJson;
          } catch {
            errJson = {};
          }
          const code = coerceSpeechErrorCode(errJson.error_code, 502);
          const message =
            typeof errJson.detail === "string" && errJson.detail.trim()
              ? errJson.detail
              : "Voice stream interrupted mid-turn.";
          return {
            ok: false,
            error: {
              code,
              message,
              httpStatus: response.status,
              retryable:
                typeof errJson.retryable === "boolean" ? errJson.retryable : true,
            },
          };
        }
      }
    }

    if (demuxer && !sawComplete) {
      return {
        ok: false,
        error: {
          code: "TTS_STREAM_TRUNCATED",
          message: "Voice stream closed before completion frame.",
          httpStatus: response.status,
          retryable: true,
        },
      };
    }

    if (totalBytes === 0) {
      return {
        ok: false,
        error: {
          code: "EMPTY_AUDIO",
          message: "Voice engine stream returned zero audio bytes.",
          httpStatus: response.status,
          retryable: true,
        },
      };
    }

    return { ok: true, totalBytes, ttfcMs };
  } catch (err) {
    const isAbort =
      options.signal?.aborted ||
      (err instanceof Error && err.name === "AbortError") ||
      (typeof DOMException !== "undefined" &&
        err instanceof DOMException &&
        err.name === "AbortError");
    if (isAbort) {
      return {
        ok: false,
        error: {
          code: "ABORTED",
          message: "Voice stream cancelled.",
          retryable: false,
        },
      };
    }
    return {
      ok: false,
      error: {
        code: "NETWORK_ERROR",
        message:
          err instanceof Error
            ? err.message
            : "Network error streaming mentor voice.",
        retryable: true,
      },
    };
  }
}

export interface StreamMentorCallbacks {
  onDelta: (chunk: string) => void;
  onVoiceSentence?: (
    sentence: string,
    persona: import("@/types/workspace").MentorPersonaId,
  ) => void;
  onSpeechScript?: (
    script: string,
    sentences: string[],
    meta?: {
      speechStatus?: string;
      speechSource?: string;
      reason?: string;
      messageId?: string | null;
      direction?: SpeechDirectionMeta | null;
    },
  ) => void;
  onGuardrail?: (sanitizedContent: string, leakGuardTriggered: boolean) => void;
  onLessonBeats?: (payload: {
    lessonPlan: import("@/types/workspace").CoordinatedLessonPlan;
    verificationSummary?: import("@/types/workspace").LessonVerificationSummary;
    fallbackMarkdown: string;
    parseMode?: string;
    intent?: string;
    strategyUsed?: string;
  }) => void;
  onDone: () => void;
  onError: (msg: string) => void;
}

export async function streamMentorChat(
  payload: StreamMentorChatPayload,
  callbacks: StreamMentorCallbacks,
  signal?: AbortSignal,
): Promise<void> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/mentor/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ...payload,
      history: payload.history ?? [],
      mode: payload.mode,
      stream: true,
    }),
    signal,
  });

  if (!response.ok) {
    callbacks.onError(await parseErrorDetail(response));
    return;
  }

  if (!response.body) {
    callbacks.onError("Empty streaming response body");
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let doneCalled = false;

  const processFrame = (rawFrame: string): boolean => {
    const trimmedFrame = rawFrame.trim();
    if (!trimmedFrame) return false;

    const lines = trimmedFrame.split(/\r?\n/);
    let eventName = "message";
    const dataLines: string[] = [];

    for (const line of lines) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trimStart());
      }
    }

    const dataPayload = dataLines.join("\n");
    if (!dataPayload) return false;

    if (eventName === "error") {
      try {
        const parsed = JSON.parse(dataPayload) as { detail?: string };
        callbacks.onError(parsed.detail ?? "Mentor stream error");
      } catch {
        callbacks.onError(dataPayload);
      }
      doneCalled = true;
      return true;
    }

    if (dataPayload === "[DONE]") {
      callbacks.onDone();
      doneCalled = true;
      return true;
    }

    try {
      const parsed = JSON.parse(dataPayload) as {
        delta?: string;
        content?: string;
        sentence?: string;
        script?: string;
        sentences?: string[];
        turn_type?: string;
        emotion?: string;
        pace?: string;
        visual_needed?: boolean;
        await_student_response?: boolean;
        suggested_replies?: string[];
        referenced_lines?: number[];
        speech_status?: string;
        speech_source?: string;
        reason?: string;
        message_id?: string | null;
        direction?: SpeechDirectionMeta | null;
        persona?: import("@/types/workspace").MentorPersonaId;
        type?: string;
        leak_guard_triggered?: boolean;
        sanitized_content?: string;
        lesson_plan?: import("@/types/workspace").CoordinatedLessonPlan;
        verification_summary?: import("@/types/workspace").LessonVerificationSummary;
        fallback_markdown?: string;
        parse_mode?: string;
        intent?: string;
        strategy_used?: string;
      };
      if (
        parsed.type === "lesson_beats" &&
        parsed.lesson_plan &&
        Array.isArray(parsed.lesson_plan.beats)
      ) {
        callbacks.onLessonBeats?.({
          lessonPlan: parsed.lesson_plan,
          verificationSummary: parsed.verification_summary,
          fallbackMarkdown:
            typeof parsed.fallback_markdown === "string"
              ? parsed.fallback_markdown
              : parsed.lesson_plan.lesson_title,
          parseMode: parsed.parse_mode,
          intent: parsed.intent,
          strategyUsed: parsed.strategy_used,
        });
      } else if (
        parsed.type === "guardrail" &&
        parsed.leak_guard_triggered &&
        typeof parsed.sanitized_content === "string"
      ) {
        callbacks.onGuardrail?.(parsed.sanitized_content, true);
      } else if (parsed.type === "speech_turn" || parsed.type === "speech_script") {
        const script = typeof parsed.script === "string" ? parsed.script : "";
        const sentences = Array.isArray(parsed.sentences)
          ? parsed.sentences.filter((s): s is string => typeof s === "string" && s.trim().length > 0)
          : [];
        const dirSrc = parsed.direction;
        const direction: SpeechDirectionMeta | null =
          dirSrc &&
            typeof dirSrc === "object" &&
            typeof dirSrc.emotion === "string"
            ? {
              turn_type: dirSrc.turn_type ?? parsed.turn_type,
              intent: String(dirSrc.intent ?? "introduce_concept"),
              emotion: String(dirSrc.emotion),
              pace: String(dirSrc.pace ?? "natural"),
              visual_needed:
                typeof dirSrc.visual_needed === "boolean"
                  ? dirSrc.visual_needed
                  : parsed.visual_needed ?? true,
              await_student_response: Boolean(dirSrc.await_student_response),
              suggested_replies: Array.isArray(dirSrc.suggested_replies)
                ? dirSrc.suggested_replies
                  .filter((r): r is string => typeof r === "string" && r.trim().length > 0)
                  .slice(0, 3)
                : [],
              referenced_lines: Array.isArray(dirSrc.referenced_lines)
                ? dirSrc.referenced_lines.filter((n): n is number => typeof n === "number")
                : [],
            }
            : typeof parsed.emotion === "string"
              ? {
                turn_type: parsed.turn_type,
                intent: "introduce_concept",
                emotion: parsed.emotion,
                pace: parsed.pace ?? "natural",
                visual_needed: parsed.visual_needed ?? true,
                await_student_response: Boolean(parsed.await_student_response),
                suggested_replies: Array.isArray(parsed.suggested_replies)
                  ? parsed.suggested_replies
                    .filter((r): r is string => typeof r === "string" && r.trim().length > 0)
                    .slice(0, 3)
                  : [],
                referenced_lines: Array.isArray(parsed.referenced_lines)
                  ? parsed.referenced_lines.filter((n): n is number => typeof n === "number")
                  : [],
              }
              : null;
        callbacks.onSpeechScript?.(script, sentences, {
          speechStatus: parsed.speech_status,
          speechSource: parsed.speech_source,
          reason: parsed.reason,
          messageId: parsed.message_id ?? null,
          direction,
        });
      } else if (
        parsed.type === "voice_sentence" &&
        typeof parsed.sentence === "string"
      ) {
        callbacks.onVoiceSentence?.(
          parsed.sentence,
          parsed.persona ?? payload.persona ?? "study_buddy",
        );
      } else if (
        parsed.type === "token" &&
        typeof parsed.content === "string"
      ) {
        callbacks.onDelta(parsed.content);
      } else if (typeof parsed.delta === "string" && parsed.delta.length > 0) {
        callbacks.onDelta(parsed.delta);
      }
    } catch {
      // Ignore malformed JSON chunks
    }
    return false;
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() ?? "";

      for (const frame of frames) {
        if (processFrame(frame)) {
          return;
        }
      }
    }

    if (buffer.trim()) {
      processFrame(buffer);
    }

    if (!doneCalled) {
      callbacks.onDone();
    }
  } catch (err) {
    if (signal?.aborted) {
      return;
    }
    const message = err instanceof Error ? err.message : "Stream read failed";
    callbacks.onError(message);
  }
}

export async function fetchBattleLobby(
  userId: string,
): Promise<BattleLobbyResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/battle/lobby/${encodeURIComponent(userId)}`,
    {
      method: "GET",
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as BattleLobbyResponse;
}

export async function startBattle(
  userId: string,
  bossSlug: string,
  loadoutSlugs?: string[],
): Promise<BattleState> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/battle/start`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: userId,
      boss_slug: bossSlug,
      ...(loadoutSlugs && loadoutSlugs.length > 0
        ? { loadout_slugs: loadoutSlugs.slice(0, 3) }
        : {}),
    }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as BattleState;
}

export async function drawBattleCard(
  battleId: string,
  conceptSlug: string,
  untimed = false,
): Promise<ActiveChallenge> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/battle/${encodeURIComponent(battleId)}/draw`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        concept_slug: conceptSlug,
        untimed,
      }),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as ActiveChallenge;
}

export async function resolveBattleTurn(
  battleId: string,
  challengeId: string,
  submittedCode: string,
): Promise<BattleTurnResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/battle/${encodeURIComponent(battleId)}/resolve`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        challenge_id: challengeId,
        submitted_code: submittedCode,
      }),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as BattleTurnResponse;
}

export async function createPvpRoom(
  userId: string,
  loadoutSlugs?: string[],
): Promise<PvpRoomResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/battle/pvp/create`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: userId,
      ...(loadoutSlugs && loadoutSlugs.length > 0
        ? { loadout_slugs: loadoutSlugs.slice(0, 3) }
        : {}),
    }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as PvpRoomResponse;
}

export async function joinPvpRoom(
  roomCode: string,
  guestName: string,
  guestUserId?: string,
  loadoutSlugs?: string[],
): Promise<PvpRoomResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/battle/pvp/join`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      room_code: roomCode,
      guest_name: guestName,
      guest_user_id: guestUserId ?? null,
      ...(loadoutSlugs && loadoutSlugs.length > 0
        ? { loadout_slugs: loadoutSlugs.slice(0, 3) }
        : {}),
    }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as PvpRoomResponse;
}

export async function fetchPvpRoom(roomCode: string): Promise<PvpRoomResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/battle/pvp/${encodeURIComponent(roomCode)}`,
    {
      method: "GET",
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as PvpRoomResponse;
}

export async function playPvpCard(
  roomCode: string,
  seat: "host" | "guest",
  seatToken: string,
  conceptSlug: string,
): Promise<PvpRoomResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/battle/pvp/${encodeURIComponent(roomCode)}/play`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        seat,
        seat_token: seatToken,
        concept_slug: conceptSlug,
      }),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as PvpRoomResponse;
}

export async function answerPvpChallenge(
  roomCode: string,
  seat: "host" | "guest",
  seatToken: string,
  challengeId: string,
  submittedCode: string,
): Promise<PvpRoomResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/battle/pvp/${encodeURIComponent(roomCode)}/answer`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        seat,
        seat_token: seatToken,
        challenge_id: challengeId,
        submitted_code: submittedCode,
      }),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as PvpRoomResponse;
}

export const submitPvpAnswer = answerPvpChallenge;

export async function postPvpSeatStatus(
  roomCode: string,
  seatToken: string,
  status: import("@/types/battle").PvpSeatStatus,
  seat: "host" | "guest" = "host",
): Promise<void> {
  try {
    await apiFetch(
      `${API_BASE_URL}/api/v1/battle/pvp/${encodeURIComponent(roomCode)}/status`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          seat,
          seat_token: seatToken,
          status,
        }),
      },
    );
  } catch {
    // Best-effort telemetry pulse
  }
}

export function subscribePvpEvents(
  roomCode: string,
  onEvent: (event: import("@/types/battle").PvpStreamEvent) => void,
): () => void {
  if (typeof window === "undefined" || typeof EventSource === "undefined") {
    return () => { };
  }
  const es = new EventSource(
    `${API_BASE_URL}/api/v1/battle/pvp/${encodeURIComponent(roomCode)}/events`,
  );
  es.onmessage = (msg) => {
    try {
      const parsed = JSON.parse(msg.data) as import("@/types/battle").PvpStreamEvent;
      if (parsed && typeof parsed.type === "string") {
        onEvent(parsed);
      }
    } catch {
      // Ignore malformed frames
    }
  };
  return () => {
    es.close();
  };
}

export async function resolveConceptDoubt(
  doubtId: string,
): Promise<DoubtResolveResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/cognitive/doubts/${encodeURIComponent(doubtId)}/resolve`,
    {
      method: "PATCH",
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as DoubtResolveResponse;
}

export async function fetchBattleLeaderboard(): Promise<LeaderboardEntry[]> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/battle/leaderboard`, {
    method: "GET",
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as LeaderboardEntry[];
}

export async function fetchAnalyticsOverview(): Promise<
  import("@/types/cognitive").AnalyticsOverview
> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/analytics/overview`, {
    method: "GET",
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as import("@/types/cognitive").AnalyticsOverview;
}

// ---------------------------------------------------------------------------
// Competitive Progression Stage 2 & 3 — Ranked Matchmaking & 3-Round Duels
// ---------------------------------------------------------------------------

export async function enqueueRankedMatchmaking(payload: {
  user_id?: string | null;
  prefer_bot?: boolean;
  focus_concept_slug?: string | null;
  focus_skill_tag?: string | null;
}): Promise<import("@/types/battle").MatchmakingStatusResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/arena/matchmaking/enqueue`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as import("@/types/battle").MatchmakingStatusResponse;
}

export async function pollRankedMatchmakingStatus(
  userId?: string | null,
): Promise<import("@/types/battle").MatchmakingStatusResponse> {
  const qs = userId ? `?user_id=${encodeURIComponent(userId)}` : "";
  const response = await apiFetch(`${API_BASE_URL}/api/v1/arena/matchmaking/status${qs}`, {
    method: "GET",
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as import("@/types/battle").MatchmakingStatusResponse;
}

export async function cancelRankedMatchmaking(
  userId?: string | null,
): Promise<{ cancelled: boolean }> {
  const qs = userId ? `?user_id=${encodeURIComponent(userId)}` : "";
  const response = await apiFetch(`${API_BASE_URL}/api/v1/arena/matchmaking/cancel${qs}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as { cancelled: boolean };
}

export async function fetchRankedMatchState(
  matchId: string,
  userId?: string | null,
  sinceVersion?: number | null,
): Promise<import("@/types/battle").RankedMatchStateResponse> {
  const params = new URLSearchParams();
  if (userId) params.set("user_id", userId);
  if (typeof sinceVersion === "number") params.set("since_version", String(sinceVersion));
  const qs = params.toString() ? `?${params.toString()}` : "";
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/arena/matches/${encodeURIComponent(matchId)}${qs}`,
    {
      method: "GET",
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as import("@/types/battle").RankedMatchStateResponse;
}

export async function submitRankedMatchRound(
  matchId: string,
  roundNumber: number,
  payload: {
    user_id?: string | null;
    source_code: string;
    language?: Language | null;
  },
): Promise<import("@/types/battle").RoundSubmitResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/arena/matches/${encodeURIComponent(matchId)}/rounds/${roundNumber}/submit`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as import("@/types/battle").RoundSubmitResponse;
}

export function subscribeRankedMatchEvents(
  matchId: string,
  userId: string | null | undefined,
  onState: (state: import("@/types/battle").RankedMatchStateResponse) => void,
  onError?: () => void,
): () => void {
  if (typeof window === "undefined" || typeof EventSource === "undefined") {
    return () => { };
  }
  const qs = userId ? `?user_id=${encodeURIComponent(userId)}` : "";
  const es = new EventSource(
    `${API_BASE_URL}/api/v1/arena/matches/${encodeURIComponent(matchId)}/stream${qs}`,
  );
  const handleMatchState = (ev: MessageEvent) => {
    try {
      const parsed = JSON.parse(
        ev.data,
      ) as import("@/types/battle").RankedMatchStateResponse;
      if (parsed && typeof parsed.state_version === "number") {
        onState(parsed);
      }
    } catch {
      // Ignore malformed SSE frames
    }
  };
  es.addEventListener("match_state", handleMatchState as EventListener);
  es.onerror = () => {
    onError?.();
  };
  return () => {
    es.removeEventListener("match_state", handleMatchState as EventListener);
    es.close();
  };
}

// ---------------------------------------------------------------------------
// Phase D3 — Daily 3-Question Decay Review & Cohort Misconceptions
// ---------------------------------------------------------------------------

export interface DailyReviewItemPublic {
  review_id: string;
  slot_index: number;
  concept_slug: string;
  concept_title: string;
  variant_kind: "fresh_input_predict" | "pitfall_trap_predict";
  language: Language;
  code: string;
  stdin: string;
  prompt: string;
  completed: boolean;
}

export interface DailyReviewResponse {
  date_utc: string;
  completed_count: number;
  total_count: number;
  items: DailyReviewItemPublic[];
}

export interface DailyReviewSubmitResponse {
  passed: boolean;
  expected_stdout: string;
  explanation: string;
  updated_effective_mastery: number;
  completed_count: number;
  total_count: number;
}

export interface CohortMisconceptionItem {
  pitfall_id: string;
  concept_slug: string;
  concept_title: string;
  label: string;
  diagnostic_hint: string;
  hit_count: number;
  affected_learners: number;
  subsequent_mastery_rate: number;
}

export interface ConceptFrictionItem {
  concept_slug: string;
  concept_title: string;
  avg_attempts_before_pass: number;
  dominant_error_tag: string | null;
  top_pitfall_label: string | null;
  defense_pass_rate: number;
}

export interface CohortMisconceptionOverview {
  active_learners_count: number;
  total_diagnosed_attempts: number;
  overall_defense_pass_rate: number;
  top_misconceptions: CohortMisconceptionItem[];
  concept_friction: ConceptFrictionItem[];
}

export async function fetchDailyReview(): Promise<DailyReviewResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/review/daily`, {
    method: "GET",
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as DailyReviewResponse;
}

export async function submitDailyReview(
  reviewId: string,
  predictedOutput: string,
): Promise<DailyReviewSubmitResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/review/submit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      review_id: reviewId,
      predicted_output: predictedOutput,
    }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as DailyReviewSubmitResponse;
}

export async function fetchCohortMisconceptions(): Promise<CohortMisconceptionOverview> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/analytics/misconceptions`, {
    method: "GET",
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as CohortMisconceptionOverview;
}

// ---------------------------------------------------------------------------
// Cognitive Engine Upgrade Step 3/4 — Action Router, Debriefs & Open Learner Model
// ---------------------------------------------------------------------------

export type PrescribedActionType =
  | "guided_trace_remediation"
  | "targeted_trace_checkpoint"
  | "unassisted_isomorphic_drill"
  | "timed_bot_drill"
  | "spaced_retention_warmup"
  | "advance_curriculum";

export interface PrescribedAction {
  action_type: PrescribedActionType;
  priority: number;
  concept_slug: string;
  target_skill_tag: string;
  headline: string;
  rationale_evidence: string;
  cta_label: string;
  target_route: string;
  metadata: Record<string, string | number | boolean | null | undefined>;
}

export interface DiagnosticEvidenceItem {
  source_mode: string;
  outcome: string;
  error_category: string | null;
  misconception_evidence: string | null;
  created_at: string | null;
}

export type SkillClassification =
  | "unassessed"
  | "strong_suit"
  | "proficient"
  | "developing"
  | "weak_area"
  | "pressure_fragile";

export interface UserSkillEvidenceItem {
  skill_tag: string;
  concept_slug: string;
  theta: number;
  learning_velocity: number;
  attempts: number;
  clean_passes: number;
  hint_passes: number;
  arena_passes: number;
  arena_failures: number;
  classification: SkillClassification;
  retrievability: number;
  user_override_status: "disputed" | "marked_understood" | null;
  recent_evidence: DiagnosticEvidenceItem[];
}

export interface SummaryBucket {
  count: number;
  skills: string[];
}

export interface MistakeBreakdown {
  practice: Record<string, number>;
  arena: Record<string, number>;
}

export interface ProfileOpenDoubtItem {
  doubt_id: string;
  concept_slug: string;
  doubt_tag: string;
  summary: string;
  category: string;
  skill_tags: string[];
  is_prerequisite_inherited: boolean;
  status: string;
}

export interface LearningStyleArm {
  strategy: string;
  posterior_mean: number;
  total_pulls: number;
}

export interface CognitiveOverview {
  recommended_action: PrescribedAction;
  skills: UserSkillEvidenceItem[];
  summary_buckets: {
    strong_suits: SummaryBucket;
    weak_areas: SummaryBucket;
    pressure_fragile: SummaryBucket;
    fading_skills: SummaryBucket;
  };
  mistake_breakdown: MistakeBreakdown;
  open_doubts: ProfileOpenDoubtItem[];
  learning_style_profile: LearningStyleArm[];
}

export interface SkillOverrideRequest {
  action: "mark_understood" | "dispute" | "request_recheck";
  note?: string;
}

export interface SkillOverrideResponse {
  skill_tag: string;
  concept_slug: string;
  classification: SkillClassification;
  user_override_status: string;
  recheck_recommended: boolean;
  verification_target: {
    concept_slug: string;
    skill_tag: string;
    question_id: string | null;
    target_route: string;
  } | null;
}

export type DiagnosisType =
  | "pressure_fragile"
  | "conceptual_gap"
  | "edge_case_trap"
  | "clean_mastery";

export interface DebriefRoundBreakdown {
  round_number: number;
  concept_slug: string;
  skill_tags: string[];
  passed: boolean;
  time_ms: number | null;
  error_category: string | null;
  misconception_summary: string;
  fix_tip: string;
}

export interface WhiteboardDebrief {
  headline: string;
  diagnosis_type: DiagnosisType;
  round_breakdowns: DebriefRoundBreakdown[];
  key_takeaway: string;
  prescribed_next_action: PrescribedAction;
}

export interface MatchDebriefResponse {
  match_id: string;
  user_id: string;
  persona_id: import("@/types/workspace").MentorPersonaId;
  diagnosis_type: DiagnosisType;
  cached: boolean;
  whiteboard_debrief: WhiteboardDebrief;
  spoken_debrief_script: string;
  created_at: string | null;
}

export async function fetchNextAction(
  conceptSlug?: string,
): Promise<PrescribedAction> {
  const qs = conceptSlug
    ? `?concept_slug=${encodeURIComponent(conceptSlug)}`
    : "";
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/profile/next-action${qs}`,
    {
      method: "GET",
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as PrescribedAction;
}

export async function fetchProfileCognitiveOverview(): Promise<CognitiveOverview> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/profile/cognitive-overview`,
    {
      method: "GET",
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as CognitiveOverview;
}

export async function overrideSkillState(
  skillTag: string,
  payload: SkillOverrideRequest,
): Promise<SkillOverrideResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/profile/skills/${encodeURIComponent(skillTag)}/override`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as SkillOverrideResponse;
}

export async function resolveLearnerDoubt(
  doubtId: string | number,
): Promise<void> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/profile/doubts/${encodeURIComponent(String(doubtId))}/resolve`,
    {
      method: "POST",
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
}

export async function fetchMatchDebrief(
  matchId: string,
  personaId?: string,
  forceRefresh = false,
): Promise<MatchDebriefResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/arena/matches/${encodeURIComponent(matchId)}/debrief`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        persona_id: personaId ?? null,
        force_refresh: forceRefresh,
      }),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as MatchDebriefResponse;
}

export type ArenaDsaDifficulty = "easy" | "medium" | "hard";
export type ArenaDsaLanguage = "cpp" | "python";

export interface ArenaDsaProblemSummary {
  slug: string;
  question_id: number;
  title: string;
  difficulty: ArenaDsaDifficulty;
  tags: string[];
  mapped_concept_slugs: string[];
  xp_reward: number;
  solved: boolean;
  attempted: boolean;
  attempts_count: number;
  best_runtime_ms: number | null;
}

export interface ArenaDsaProblemsListResponse {
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  counts_by_difficulty: {
    all: number;
    easy: number;
    medium: number;
    hard: number;
    [k: string]: number;
  };
  solved_by_difficulty: {
    all: number;
    easy: number;
    medium: number;
    hard: number;
    [k: string]: number;
  };
  available_tags: string[];
  items: ArenaDsaProblemSummary[];
}

export interface ArenaDsaSampleCase {
  input: string;
  output: string;
}

export interface ArenaDsaProblemDetail {
  slug: string;
  question_id: number;
  title: string;
  difficulty: ArenaDsaDifficulty;
  tags: string[];
  mapped_concept_slugs: string[];
  problem_description: string;
  default_language: ArenaDsaLanguage;
  starter_code_by_language: Record<string, string>;
  sample_cases: ArenaDsaSampleCase[];
  xp_reward: number;
  solved: boolean;
  best_runtime_ms: number | null;
  explanation: string | null;
}

export interface ArenaDsaCaseResult {
  case_index: number;
  input: string;
  stdout: string;
  actual_output: string;
  expected_output: string;
  passed: boolean;
  runtime_ms: number;
  error: string | null;
}

export interface ArenaDsaRunResponse {
  all_passed: boolean;
  cases: ArenaDsaCaseResult[];
  compile_error: string | null;
}

export interface ArenaDsaConceptImpact {
  slug: string;
  title: string;
  role: "primary" | "detected_in_code";
  old_score: number;
  new_score: number;
  delta: number;
}

export interface ArenaDsaSubmitResponse {
  verdict:
  | "Accepted"
  | "Wrong Answer"
  | "Time Limit Exceeded"
  | "Runtime Error"
  | "Compile Error";
  passed: boolean;
  runtime_ms: number;
  tests_passed: number;
  tests_total: number;
  error_tag: string | null;
  failing_detail: string | null;
  stdout: string;
  xp_awarded: number;
  elo_delta: number;
  new_elo: number;
  updated_concept_cards: ArenaDsaConceptImpact[];
  explanation: string | null;
}

export async function fetchArenaDsaProblems(params: {
  difficulty?: string;
  tag?: string;
  search?: string;
  status?: string;
  page?: number;
  page_size?: number;
  user_id?: string | null;
}): Promise<ArenaDsaProblemsListResponse> {
  const qs = new URLSearchParams();
  if (params.difficulty && params.difficulty !== "all") {
    qs.set("difficulty", params.difficulty);
  }
  if (params.tag && params.tag !== "all") {
    qs.set("tag", params.tag);
  }
  if (params.search && params.search.trim()) {
    qs.set("search", params.search.trim());
  }
  if (params.status && params.status !== "all") {
    qs.set("status", params.status);
  }
  if (params.page) {
    qs.set("page", String(params.page));
  }
  if (params.page_size) {
    qs.set("page_size", String(params.page_size));
  }
  if (params.user_id) {
    qs.set("user_id", params.user_id);
  }
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/arena/dsa/problems?${qs.toString()}`,
    { method: "GET", cache: "no-store" },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as ArenaDsaProblemsListResponse;
}

export async function fetchArenaDsaProblemDetail(
  slug: string,
  userId?: string | null,
): Promise<ArenaDsaProblemDetail> {
  const qs = userId ? `?user_id=${encodeURIComponent(userId)}` : "";
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/arena/dsa/problems/${encodeURIComponent(slug)}${qs}`,
    { method: "GET", cache: "no-store" },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as ArenaDsaProblemDetail;
}

export async function runArenaDsaCode(
  slug: string,
  language: ArenaDsaLanguage = "cpp",
  code: string,
  customCases?: Array<{ input: string }>,
): Promise<ArenaDsaRunResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/arena/dsa/problems/${encodeURIComponent(slug)}/run`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        language,
        code,
        custom_cases: customCases && customCases.length > 0 ? customCases : undefined,
      }),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as ArenaDsaRunResponse;
}

export async function submitArenaDsaCode(
  slug: string,
  language: ArenaDsaLanguage = "cpp",
  code: string,
  userId?: string | null,
): Promise<ArenaDsaSubmitResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/arena/dsa/problems/${encodeURIComponent(slug)}/submit`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: userId ?? null,
        language,
        code,
      }),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as ArenaDsaSubmitResponse;
}

export async function fetchBugHuntChallenges(
  conceptSlug?: string,
): Promise<BugHuntChallengeSummary[]> {
  const qs = conceptSlug
    ? `?concept_slug=${encodeURIComponent(conceptSlug)}`
    : "";
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/bug-hunt/challenges${qs}`,
    { method: "GET", cache: "no-store" },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as BugHuntChallengeSummary[];
}

export async function fetchBugHuntBootstrap(
  conceptSlug?: string,
): Promise<BugHuntBootstrap> {
  const qs = conceptSlug
    ? `?concept_slug=${encodeURIComponent(conceptSlug)}`
    : "";
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/bug-hunt/bootstrap${qs}`,
    { method: "GET", cache: "no-store" },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as BugHuntBootstrap;
}

export async function saveBugHuntSourcePreference(
  pref: BugHuntSourcePref,
): Promise<BugHuntSourcePref> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/bug-hunt/preferences`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ bug_hunt_source_pref: pref }),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  const data = (await response.json()) as {
    bug_hunt_source_pref: BugHuntSourcePref;
  };
  return data.bug_hunt_source_pref;
}

export async function startBugHuntAttempt(
  challengeId: string,
): Promise<BugHuntAttempt> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/bug-hunt/attempts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ challenge_id: challengeId }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as BugHuntAttempt;
}

export interface RegenerateBugHuntOptions {
  source?: BugHuntSourcePref;
  onStage?: (
    stage: BugHuntLiveStage,
    stages: BugHuntLiveStageEntry[],
    elapsedMs: number,
  ) => void;
}

export async function regenerateBugHuntAttempt(
  conceptSlug: string,
  options?: RegenerateBugHuntOptions,
): Promise<BugHuntAttempt> {
  const body: { concept_slug: string; source?: BugHuntSourcePref } = {
    concept_slug: conceptSlug,
  };
  if (options?.source) {
    body.source = options.source;
  }
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/bug-hunt/attempts/regenerate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }

  const payload = (await response.json()) as
    | BugHuntAttempt
    | { status: "generating"; job_id: string; concept_slug: string };

  if (!("job_id" in payload)) {
    return payload;
  }

  const jobId = payload.job_id;
  const sseResp = await apiFetch(
    `${API_BASE_URL}/api/v1/bug-hunt/live/jobs/${encodeURIComponent(jobId)}`,
    {
      method: "GET",
      headers: { Accept: "text/event-stream" },
      cache: "no-store",
    },
  );
  if (!sseResp.ok) {
    throw new Error(await parseErrorDetail(sseResp));
  }

  if (sseResp.body) {
    const reader = sseResp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const blocks = buffer.split("\n\n");
        buffer = blocks.pop() ?? "";
        for (const block of blocks) {
          let eventName = "message";
          const dataLines: string[] = [];
          for (const line of block.split("\n")) {
            if (line.startsWith("event:")) {
              eventName = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
              dataLines.push(line.slice(5).trim());
            }
          }
          if (dataLines.length === 0) continue;
          const parsed = JSON.parse(dataLines.join("\n")) as {
            stage?: BugHuntLiveStage;
            stages?: BugHuntLiveStageEntry[];
            elapsed_ms?: number;
            attempt?: BugHuntAttempt;
            detail?: string;
          };
          if (eventName === "stage" && parsed.stage && options?.onStage) {
            options.onStage(
              parsed.stage,
              parsed.stages ?? [],
              parsed.elapsed_ms ?? 0,
            );
          } else if (eventName === "complete" && parsed.attempt) {
            return parsed.attempt;
          } else if (eventName === "error") {
            throw new Error(parsed.detail || "Live challenge generation failed");
          }
        }
      }
    } catch (err) {
      if (
        err instanceof Error &&
        err.message &&
        err.message !== "Failed to fetch" &&
        !err.message.toLowerCase().includes("network") &&
        !err.message.toLowerCase().includes("aborted")
      ) {
        throw err;
      }
      // Fall back to snapshot poll if SSE stream interrupted prematurely
    }
  }

  // Fallback JSON snapshot poll if stream ended without a complete event
  const pollResp = await apiFetch(
    `${API_BASE_URL}/api/v1/bug-hunt/live/jobs/${encodeURIComponent(jobId)}?stream=false`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
    },
  );
  if (!pollResp.ok) {
    throw new Error(await parseErrorDetail(pollResp));
  }
  const snap = (await pollResp.json()) as { attempt?: BugHuntAttempt };
  if (!snap.attempt) {
    throw new Error("Live challenge generation did not return an attempt");
  }
  return snap.attempt;
}

export async function probeBugHuntAttempt(
  attemptId: string,
  stdin: string,
): Promise<BugHuntProbeVerdict> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/bug-hunt/attempts/${encodeURIComponent(attemptId)}/probe`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ stdin }),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as BugHuntProbeVerdict;
}

export async function requestBugHuntHint(
  attemptId: string,
): Promise<BugHuntHintResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/bug-hunt/attempts/${encodeURIComponent(attemptId)}/hint`,
    { method: "POST" },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as BugHuntHintResponse;
}

export async function accuseBugHuntAttempt(
  attemptId: string,
  payload: { line: number; bug_class: BugClass },
): Promise<BugHuntAccuseResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/bug-hunt/attempts/${encodeURIComponent(attemptId)}/accuse`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as BugHuntAccuseResponse;
}

export async function abandonBugHuntAttempt(
  attemptId: string,
): Promise<BugHuntAbandonResponse> {
  const response = await apiFetch(
    `${API_BASE_URL}/api/v1/bug-hunt/attempts/${encodeURIComponent(attemptId)}/abandon`,
    { method: "POST" },
  );
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as BugHuntAbandonResponse;
}
