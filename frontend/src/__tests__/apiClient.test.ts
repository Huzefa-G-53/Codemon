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

describe("api.ts HTTP client security and error contracts", () => {
  const originalFetch = globalThis.fetch;
  const originalWindow = (globalThis as { window?: unknown }).window;

  beforeEach(() => {
    const localStorage = createMemoryStorage();
    (globalThis as { window?: unknown }).window = { localStorage };
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    if (originalWindow === undefined) {
      delete (globalThis as { window?: unknown }).window;
    } else {
      (globalThis as { window?: unknown }).window = originalWindow;
    }
  });

  it("sends Authorization Bearer token and credentials=include without X-CodeMon-User", async () => {
    const {
      setStoredAuthToken,
      fetchCurrentUser,
    } = await import("../lib/api");

    setStoredAuthToken("jwt-token-xyz");
    const calls: Array<{ url: string; init: RequestInit }> = [];

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init ?? {} });
      return new Response(
        JSON.stringify({
          id: "u1",
          username: "ada",
          email: "ada@example.com",
          elo_rating: 1050,
          streak_days: 3,
          mentor_persona: "study_buddy",
          is_guest: false,
          display_name: "Ada",
          tagline: "",
          unlock_all: false,
          default_language: "cpp",
          xp: 120,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    const user = await fetchCurrentUser();
    assert.equal(user?.username, "ada");
    assert.equal(calls.length, 1);
    assert.equal(calls[0].init.credentials, "include");
    const headers = new Headers(calls[0].init.headers);
    assert.equal(headers.get("Authorization"), "Bearer jwt-token-xyz");
    assert.equal(headers.get("X-CodeMon-User"), null);
    assert.equal(headers.get("x-codemon-user"), null);
  });

  it("fetchCurrentUser returns null on HTTP 401", async () => {
    const { fetchCurrentUser } = await import("../lib/api");
    globalThis.fetch = (async () =>
      new Response(JSON.stringify({ detail: "Unauthorized" }), { status: 401 })) as typeof fetch;

    const user = await fetchCurrentUser();
    assert.equal(user, null);
  });

  it("fetchConceptWorkspace throws ConceptLockedError with prerequisite details on 403 CONCEPT_LOCKED", async () => {
    const { ConceptLockedError, fetchConceptWorkspace } = await import("../lib/api");
    globalThis.fetch = (async () =>
      new Response(
        JSON.stringify({
          detail: {
            code: "CONCEPT_LOCKED",
            message: "Complete prerequisites first",
            missing_prerequisites: ["variables-control-flow"],
          },
        }),
        { status: 403, headers: { "Content-Type": "application/json" } },
      )) as typeof fetch;

    await assert.rejects(
      () => fetchConceptWorkspace("pointers-references"),
      (err: unknown) => {
        assert.ok(err instanceof ConceptLockedError);
        assert.deepEqual(err.detail.missing_prerequisites, ["variables-control-flow"]);
        return true;
      },
    );
  });

  it("fetchDsaBankStatus returns { available: false } gracefully when endpoint errors", async () => {
    const { fetchDsaBankStatus } = await import("../lib/api");
    globalThis.fetch = (async () =>
      new Response("Service Unavailable", { status: 503 })) as typeof fetch;

    const st = await fetchDsaBankStatus();
    assert.deepEqual(st, { available: false });
  });
});
