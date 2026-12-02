import type { SkillTreeResponse } from "@/types/skillTree";
import type {
  CognitiveOverviewResponse,
  CognitiveStateResponse,
  ConceptVideoResponse,
  ConceptWorkspaceData,
  DemoUser,
  Language,
  MentorMode,
  Phase,
  PublicExecutionResponse,
  WorkspaceSubmitResponse,
} from "@/types/workspace";

export interface HealthResponse {
  status: "ok" | "error";
  postgres: "connected" | "disconnected" | "error";
  redis: "connected" | "disconnected" | "error";
}

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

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
  const response = await fetch(`${API_BASE_URL}/api/v1/health`, {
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
  const response = await fetch(`${API_BASE_URL}/api/v1/workspace/demo-user`, {
    method: "GET",
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as DemoUser;
}

export async function fetchConceptWorkspace(
  slug: string,
): Promise<ConceptWorkspaceData> {
  const response = await fetch(
    `${API_BASE_URL}/api/v1/workspace/concepts/${encodeURIComponent(slug)}`,
    {
      method: "GET",
      cache: "no-store",
    },
  );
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

export async function runWorkspaceScratchpad(payload: {
  language: Language;
  source_code: string;
  custom_stdin: string;
}): Promise<PublicExecutionResponse> {
  const response = await fetch(`${API_BASE_URL}/api/v1/workspace/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return (await response.json()) as PublicExecutionResponse;
}

export async function submitWorkspaceSolution(payload: {
  user_id: string;
  concept_slug: string;
  question_id: string;
  language: Language;
  source_code: string;
}): Promise<WorkspaceSubmitResponse> {
  const response = await fetch(`${API_BASE_URL}/api/v1/workspace/submit`, {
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
  language: Language;
  phase: Phase;
  exit_code: number | null;
  message: string;
  code_snapshot: string | null;
  stderr_snapshot: string | null;
  video_context: string | null;
  mode: MentorMode;
  stream?: boolean;
}

export interface StreamMentorCallbacks {
  onDelta: (chunk: string) => void;
  onDone: () => void;
  onError: (msg: string) => void;
}

export async function streamMentorChat(
  payload: StreamMentorChatPayload,
  callbacks: StreamMentorCallbacks,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/api/v1/mentor/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...payload, mode: payload.mode, stream: true }),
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
      const parsed = JSON.parse(dataPayload) as { delta?: string };
      if (typeof parsed.delta === "string") {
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
