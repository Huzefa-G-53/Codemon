import type {
  ActiveChallenge,
  BattleLobbyResponse,
  BattleState,
  BattleTurnResponse,
  LeaderboardEntry,
  PvpRoomResponse,
} from "@/types/battle";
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
  DoubtResolveResponse,
  Language,
  MentorMode,
  Phase,
  PublicExecutionResponse,
  WorkspaceSubmitResponse,
  WorkspaceTraceRequest,
  WorkspaceTraceResponse,
} from "@/types/workspace";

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

export async function registerUser(payload: {
  username: string;
  email: string;
  password: string;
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
  setStoredAuthToken(data.access_token);
  return data;
}

export async function loginUser(payload: {
  username_or_email: string;
  password: string;
}): Promise<AuthTokenResponse> {
  const response = await apiFetch(`${API_BASE_URL}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  const data = (await response.json()) as AuthTokenResponse;
  setStoredAuthToken(data.access_token);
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

export async function logoutUser(): Promise<void> {
  setStoredAuthToken(null);
  await apiFetch(`${API_BASE_URL}/api/v1/auth/logout`, {
    method: "POST",
  }).catch(() => undefined);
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
  const response = await fetch(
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
  const response = await fetch(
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
  const response = await fetch(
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
  const response = await fetch(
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
  const response = await fetch(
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
      max_steps: payload.max_steps ?? 35,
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

export async function fetchMentorTtsAudio(
  text: string,
  persona: import("@/types/workspace").MentorPersonaId,
  signal?: AbortSignal,
): Promise<Blob | null> {
  const trimmed = text.trim();
  if (!trimmed) return null;
  try {
    const response = await apiFetch(`${API_BASE_URL}/api/v1/mentor/tts`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: trimmed.slice(0, 1200),
        persona,
      }),
      signal,
    });
    if (!response.ok) return null;
    const blob = await response.blob();
    return blob.size > 0 ? blob : null;
  } catch {
    return null;
  }
}

export interface StreamMentorCallbacks {
  onDelta: (chunk: string) => void;
  onVoiceSentence?: (
    sentence: string,
    persona: import("@/types/workspace").MentorPersonaId,
  ) => void;
  onGuardrail?: (sanitizedContent: string, leakGuardTriggered: boolean) => void;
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
        persona?: import("@/types/workspace").MentorPersonaId;
        type?: string;
        leak_guard_triggered?: boolean;
        sanitized_content?: string;
      };
      if (
        parsed.type === "guardrail" &&
        parsed.leak_guard_triggered &&
        typeof parsed.sanitized_content === "string"
      ) {
        callbacks.onGuardrail?.(parsed.sanitized_content, true);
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
  const response = await fetch(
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
  const response = await fetch(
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
  const response = await fetch(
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
  const response = await fetch(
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
  const response = await fetch(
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
  const response = await fetch(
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
    return () => {};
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
  const response = await fetch(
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
    return () => {};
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
