import { getStoredActiveUsername } from "@/lib/authStorage";
import type { Language, WorkspaceStage } from "@/types/workspace";

const DRAFTS_KEY_PREFIX = "codemon:drafts:";
const UI_KEY_PREFIX = "codemon:ui:";
const CHAT_KEY_PREFIX = "codemon:chat:";

const MAX_CHAT_MESSAGES_PER_THREAD = 30;
const MAX_CHAT_THREADS_PER_USER = 20;
const DRAFT_DEBOUNCE_MS = 250;

export interface DraftEntry {
  code: string;
  updatedAt: number;
}

export interface PersistedUserUiState {
  activeStage?: WorkspaceStage;
  stageByConcept?: Record<string, WorkspaceStage>;
  activeConceptSlug?: string;
  activeExerciseByConcept?: Record<string, string>;
  language?: Language;
  langByContext?: Record<string, Language>;
  persona?: string;
  isVoiceAutoSpeak?: boolean;
  isMentorMinimized?: boolean;
  arenaSection?: "duels" | "bughunt" | "dsa";
  arenaMode?: "ranked" | "boss" | "pvp" | "blitz" | "leaderboard";
  dsaFilters?: {
    difficulty?: string;
    tag?: string;
    statusFilter?: string;
    searchInput?: string;
    page?: number;
  };
  dsaSelectedSlug?: string | null;
}

export interface CachedChatThread<TMsg = unknown> {
  messages: TMsg[];
  speechScriptsByMessageId: Record<string, string>;
  updatedAt: number;
}

type UserSwitchListener = (prevUser: string | null, nextUser: string | null) => void;

const userSwitchListeners = new Set<UserSwitchListener>();
const pendingDraftWrites = new Map<
  string,
  { username: string; draftKey: string; code: string; updatedAt: number }
>();
let flushTimer: ReturnType<typeof setTimeout> | null = null;
let lifecycleListenersBound = false;

function normalizeUsername(username?: string | null): string | null {
  const raw = (username !== undefined ? username : getStoredActiveUsername()) ?? "";
  const clean = raw.trim().toLowerCase();
  return clean.length > 0 ? clean : null;
}

function getStorage(): Storage | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage ?? null;
  } catch {
    return null;
  }
}

function readJsonRecord<T>(storageKey: string): Record<string, T> {
  const storage = getStorage();
  if (!storage) return {};
  try {
    const raw = storage.getItem(storageKey);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as unknown;
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? (parsed as Record<string, T>)
      : {};
  } catch {
    return {};
  }
}

function writeJsonWithQuotaPrune(
  storageKey: string,
  value: Record<string, { updatedAt?: number }>,
): boolean {
  const storage = getStorage();
  if (!storage) return false;
  try {
    storage.setItem(storageKey, JSON.stringify(value));
    return true;
  } catch {
    // Prune oldest entries (by updatedAt) if localStorage quota is exceeded.
    try {
      const entries = Object.entries(value).sort(
        ([, a], [, b]) => Number(a?.updatedAt ?? 0) - Number(b?.updatedAt ?? 0),
      );
      if (entries.length <= 1) return false;
      const keepFrom = Math.max(1, Math.ceil(entries.length * 0.25));
      const pruned = Object.fromEntries(entries.slice(keepFrom));
      storage.setItem(storageKey, JSON.stringify(pruned));
      return true;
    } catch {
      return false;
    }
  }
}

function bindLifecycleFlushListeners(): void {
  if (lifecycleListenersBound || typeof window === "undefined") return;
  lifecycleListenersBound = true;
  try {
    window.addEventListener?.("beforeunload", () => {
      flushPendingDrafts();
    });
    if (typeof document !== "undefined") {
      document.addEventListener?.("visibilitychange", () => {
        if (document.visibilityState === "hidden") {
          flushPendingDrafts();
        }
      });
    }
  } catch {
    // Ignore environments without DOM events (e.g. unit test shims)
  }
}

export function flushPendingDrafts(): void {
  if (flushTimer !== null) {
    clearTimeout(flushTimer);
    flushTimer = null;
  }
  if (pendingDraftWrites.size === 0) return;

  const grouped = new Map<string, Array<{ draftKey: string; code: string; updatedAt: number }>>();
  for (const item of pendingDraftWrites.values()) {
    const list = grouped.get(item.username) ?? [];
    list.push({ draftKey: item.draftKey, code: item.code, updatedAt: item.updatedAt });
    grouped.set(item.username, list);
  }
  pendingDraftWrites.clear();

  for (const [uname, items] of grouped.entries()) {
    const storageKey = `${DRAFTS_KEY_PREFIX}${uname}`;
    const existing = readJsonRecord<DraftEntry>(storageKey);
    for (const item of items) {
      existing[item.draftKey] = { code: item.code, updatedAt: item.updatedAt };
    }
    writeJsonWithQuotaPrune(storageKey, existing);
  }
}

export function getDraft(draftKey: string, username?: string | null): string | null {
  const uname = normalizeUsername(username);
  if (!uname || !draftKey) return null;
  const pending = pendingDraftWrites.get(`${uname}::${draftKey}`);
  if (pending !== undefined) {
    return pending.code;
  }
  const map = readJsonRecord<DraftEntry>(`${DRAFTS_KEY_PREFIX}${uname}`);
  const entry = map[draftKey];
  return entry && typeof entry.code === "string" ? entry.code : null;
}

export function saveDraft(
  draftKey: string,
  code: string,
  username?: string | null,
  immediate = false,
): number | null {
  const uname = normalizeUsername(username);
  if (!uname || !draftKey) return null;
  bindLifecycleFlushListeners();

  const updatedAt = Date.now();
  pendingDraftWrites.set(`${uname}::${draftKey}`, {
    username: uname,
    draftKey,
    code,
    updatedAt,
  });

  if (immediate) {
    flushPendingDrafts();
    return updatedAt;
  }

  if (flushTimer !== null) {
    clearTimeout(flushTimer);
  }
  flushTimer = setTimeout(() => {
    flushTimer = null;
    flushPendingDrafts();
  }, DRAFT_DEBOUNCE_MS);
  return updatedAt;
}

export function removeDraft(draftKey: string, username?: string | null): void {
  const uname = normalizeUsername(username);
  if (!uname || !draftKey) return;
  pendingDraftWrites.delete(`${uname}::${draftKey}`);
  const storageKey = `${DRAFTS_KEY_PREFIX}${uname}`;
  const map = readJsonRecord<DraftEntry>(storageKey);
  if (draftKey in map) {
    delete map[draftKey];
    writeJsonWithQuotaPrune(storageKey, map);
  }
}

export function readUserUiState(username?: string | null): PersistedUserUiState {
  const uname = normalizeUsername(username);
  if (!uname) return {};
  return readJsonRecord<unknown>(`${UI_KEY_PREFIX}${uname}`) as PersistedUserUiState;
}

export function writeUserUiState(
  patch: Partial<PersistedUserUiState>,
  username?: string | null,
): void {
  const uname = normalizeUsername(username);
  const storage = getStorage();
  if (!uname || !storage) return;
  const storageKey = `${UI_KEY_PREFIX}${uname}`;
  const prev = readUserUiState(uname);
  const next: PersistedUserUiState = {
    ...prev,
    ...patch,
    ...(patch.stageByConcept
      ? { stageByConcept: { ...(prev.stageByConcept ?? {}), ...patch.stageByConcept } }
      : {}),
    ...(patch.activeExerciseByConcept
      ? {
          activeExerciseByConcept: {
            ...(prev.activeExerciseByConcept ?? {}),
            ...patch.activeExerciseByConcept,
          },
        }
      : {}),
    ...(patch.langByContext
      ? { langByContext: { ...(prev.langByContext ?? {}), ...patch.langByContext } }
      : {}),
    ...(patch.dsaFilters
      ? { dsaFilters: { ...(prev.dsaFilters ?? {}), ...patch.dsaFilters } }
      : {}),
  };
  try {
    storage.setItem(storageKey, JSON.stringify(next));
  } catch {
    // Ignore storage quota errors
  }
}

export function readCachedChatThread<TMsg = unknown>(
  threadKey: string,
  username?: string | null,
): CachedChatThread<TMsg> | null {
  const uname = normalizeUsername(username);
  if (!uname || !threadKey) return null;
  const threads = readJsonRecord<CachedChatThread<TMsg>>(`${CHAT_KEY_PREFIX}${uname}`);
  const found = threads[threadKey];
  if (!found || !Array.isArray(found.messages)) return null;
  return {
    messages: found.messages.slice(-MAX_CHAT_MESSAGES_PER_THREAD),
    speechScriptsByMessageId:
      found.speechScriptsByMessageId && typeof found.speechScriptsByMessageId === "object"
        ? found.speechScriptsByMessageId
        : {},
    updatedAt: Number(found.updatedAt ?? 0),
  };
}

export function writeCachedChatThread<TMsg = unknown>(
  threadKey: string,
  messages: TMsg[],
  speechScriptsByMessageId: Record<string, string>,
  username?: string | null,
): void {
  const uname = normalizeUsername(username);
  if (!uname || !threadKey) return;
  const storageKey = `${CHAT_KEY_PREFIX}${uname}`;
  const threads = readJsonRecord<CachedChatThread<TMsg>>(storageKey);
  const trimmedMsgs = messages.slice(-MAX_CHAT_MESSAGES_PER_THREAD);
  threads[threadKey] = {
    messages: trimmedMsgs,
    speechScriptsByMessageId,
    updatedAt: Date.now(),
  };

  // Cap stored threads per user to stay well inside localStorage quota
  const entries = Object.entries(threads);
  if (entries.length > MAX_CHAT_THREADS_PER_USER) {
    entries.sort(([, a], [, b]) => Number(b.updatedAt ?? 0) - Number(a.updatedAt ?? 0));
    const capped = Object.fromEntries(entries.slice(0, MAX_CHAT_THREADS_PER_USER));
    writeJsonWithQuotaPrune(storageKey, capped);
    return;
  }
  writeJsonWithQuotaPrune(storageKey, threads);
}

export function onActiveUserSwitch(listener: UserSwitchListener): () => void {
  userSwitchListeners.add(listener);
  return () => {
    userSwitchListeners.delete(listener);
  };
}

export function notifyActiveUserSwitch(
  prevUser: string | null,
  nextUser: string | null,
): void {
  flushPendingDrafts();
  for (const listener of userSwitchListeners) {
    try {
      listener(prevUser, nextUser);
    } catch {
      // Ignore listener errors during account switch cleanup
    }
  }
}
