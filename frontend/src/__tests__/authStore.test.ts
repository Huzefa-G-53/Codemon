import assert from "node:assert/strict";
import fs from "node:fs";
import module from "node:module";
import path from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const SRC_ROOT = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
);

interface RegisterHooksModule {
  registerHooks?: (hooks: {
    resolve: (
      specifier: string,
      context: { parentURL?: string },
      nextResolve: (specifier: string, context: { parentURL?: string }) => unknown,
    ) => unknown;
  }) => void;
}

(module as unknown as RegisterHooksModule).registerHooks?.({
  resolve(specifier, context, nextResolve) {
    if (specifier.startsWith("@/")) {
      const base = path.join(SRC_ROOT, specifier.slice(2));
      for (const candidate of [`${base}.ts`, `${base}.tsx`, path.join(base, "index.ts")]) {
        if (fs.existsSync(candidate)) {
          return { url: pathToFileURL(candidate).href, shortCircuit: true };
        }
      }
    }
    if (
      (specifier.startsWith("./") || specifier.startsWith("../")) &&
      context.parentURL?.startsWith("file:")
    ) {
      const parentDir = path.dirname(fileURLToPath(context.parentURL));
      const base = path.resolve(parentDir, specifier);
      for (const candidate of [`${base}.ts`, `${base}.tsx`]) {
        if (fs.existsSync(candidate)) {
          return { url: pathToFileURL(candidate).href, shortCircuit: true };
        }
      }
    }
    return nextResolve(specifier, context);
  },
});

function createMemoryStorage(): Storage {
  const map = new Map<string, string>();
  return {
    get length() {
      return map.size;
    },
    clear() {
      map.clear();
    },
    getItem(key: string) {
      return map.has(key) ? map.get(key)! : null;
    },
    key(index: number) {
      return Array.from(map.keys())[index] ?? null;
    },
    removeItem(key: string) {
      map.delete(key);
    },
    setItem(key: string, value: string) {
      map.set(key, String(value));
    },
  };
}

describe("useAuthStore and authStorage session lifecycle", () => {
  const originalWindow = (globalThis as { window?: unknown }).window;

  beforeEach(() => {
    const localStorage = createMemoryStorage();
    (globalThis as { window?: unknown }).window = { localStorage };
  });

  afterEach(() => {
    if (originalWindow === undefined) {
      delete (globalThis as { window?: unknown }).window;
    } else {
      (globalThis as { window?: unknown }).window = originalWindow;
    }
  });

  it("hydrates valid session user, clears solved cache on user switch, and resets cleanly on clearActiveUser", async () => {
    const {
      ACTIVE_USER_STORAGE_KEY,
      useAuthStore,
    } = await import("../store/useAuthStore");

    const storage = (globalThis as unknown as { window: { localStorage: Storage } }).window.localStorage;
    storage.setItem(
      ACTIVE_USER_STORAGE_KEY,
      JSON.stringify({
        id: "user-1",
        username: "grace",
        display_name: "Grace",
        unlock_all: false,
        default_language: "cpp",
        elo_rating: 1120,
        xp: 50,
      }),
    );
    storage.setItem("codemon:solved_questions", JSON.stringify(["q1"]));

    useAuthStore.getState().hydrateFromStorage();
    assert.equal(useAuthStore.getState().hydrated, true);
    assert.equal(useAuthStore.getState().activeUser?.username, "grace");

    // Switching to another user clears cached solved questions
    useAuthStore.getState().setActiveUser({
      id: "user-2",
      username: "alan",
      display_name: "Alan",
      unlock_all: false,
      default_language: "python",
      elo_rating: 1000,
      xp: 0,
    });
    assert.equal(storage.getItem("codemon:solved_questions"), null);
    assert.equal(useAuthStore.getState().activeUser?.username, "alan");

    // Clearing session removes stored active user cleanly
    useAuthStore.getState().clearActiveUser();
    assert.equal(useAuthStore.getState().activeUser, null);
    assert.equal(storage.getItem(ACTIVE_USER_STORAGE_KEY), null);
  });

  it("ignores malformed JSON in localStorage safely", async () => {
    const {
      ACTIVE_USER_STORAGE_KEY,
      getStoredActiveUser,
    } = await import("../lib/authStorage");

    const storage = (globalThis as unknown as { window: { localStorage: Storage } }).window.localStorage;
    storage.setItem(ACTIVE_USER_STORAGE_KEY, "{broken-json");
    assert.equal(getStoredActiveUser(), null);
  });

  it("isolates code drafts, UI preferences, and chat threads per username", async () => {
    const { useAuthStore } = await import("../store/useAuthStore");
    const {
      flushPendingDrafts,
      getDraft,
      readCachedChatThread,
      readUserUiState,
      saveDraft,
      writeCachedChatThread,
      writeUserUiState,
    } = await import("../lib/persistence");

    useAuthStore.getState().setActiveUser({
      id: "u-grace",
      username: "grace",
      display_name: "Grace",
      unlock_all: false,
      default_language: "cpp",
      elo_rating: 1200,
      xp: 0,
    });
    saveDraft("learn:pointers:cpp", "int x = 1;", "grace", false);
    writeUserUiState({ arenaSection: "dsa", language: "cpp" });
    writeCachedChatThread(
      "teach:pointers",
      [{ id: "m1", role: "user", content: "Explain pointers" }],
      { m1: "Pointers store memory addresses." },
    );
    flushPendingDrafts();

    // Switch to another user — drafts/ui/chat remain isolated to Grace
    useAuthStore.getState().setActiveUser({
      id: "u-ada",
      username: "ada",
      display_name: "Ada",
      unlock_all: false,
      default_language: "python",
      elo_rating: 1200,
      xp: 0,
    });
    assert.equal(getDraft("learn:pointers:cpp"), null);
    assert.equal(readUserUiState().arenaSection, undefined);
    assert.equal(readCachedChatThread("teach:pointers"), null);

    saveDraft("learn:pointers:cpp", "int y = 2;", "ada", true);
    assert.equal(getDraft("learn:pointers:cpp", "grace"), "int x = 1;");
    assert.equal(getDraft("learn:pointers:cpp", "ada"), "int y = 2;");
    assert.equal(readUserUiState("grace").arenaSection, "dsa");
    assert.equal(readCachedChatThread("teach:pointers", "grace")?.messages.length, 1);
  });
});
