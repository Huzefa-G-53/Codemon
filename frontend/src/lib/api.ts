export interface HealthResponse {
  status: "ok" | "error";
  postgres: "connected" | "disconnected" | "error";
  redis: "connected" | "disconnected" | "error";
}

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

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
