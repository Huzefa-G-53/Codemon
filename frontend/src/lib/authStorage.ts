export const ACTIVE_USER_STORAGE_KEY = "codemon:active_user";

export interface ActiveSessionUser {
  id: string;
  username: string;
  display_name: string;
  tagline?: string;
  unlock_all: boolean;
  default_language: string;
  elo_rating: number;
  xp: number;
  is_guest?: boolean;
}

export function getStoredActiveUser(): ActiveSessionUser | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(ACTIVE_USER_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<ActiveSessionUser>;
    if (!parsed || typeof parsed.username !== "string" || !parsed.username.trim()) {
      return null;
    }
    return {
      id: String(parsed.id ?? ""),
      username: parsed.username.trim(),
      display_name: String(parsed.display_name || parsed.username).trim(),
      tagline: typeof parsed.tagline === "string" ? parsed.tagline : "",
      unlock_all: Boolean(parsed.unlock_all),
      default_language: String(parsed.default_language || "cpp"),
      elo_rating: Number(parsed.elo_rating ?? 1000),
      xp: Number(parsed.xp ?? 0),
      is_guest: Boolean(parsed.is_guest),
    };
  } catch {
    return null;
  }
}

export function getStoredActiveUsername(): string | null {
  return getStoredActiveUser()?.username ?? null;
}

export function setStoredActiveUser(user: ActiveSessionUser | null): void {
  if (typeof window === "undefined") return;
  try {
    if (user) {
      window.localStorage.setItem(ACTIVE_USER_STORAGE_KEY, JSON.stringify(user));
    } else {
      window.localStorage.removeItem(ACTIVE_USER_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors
  }
}
