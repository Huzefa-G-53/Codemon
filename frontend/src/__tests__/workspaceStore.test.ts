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

describe("useWorkspaceStore mentor offline & retry flow", () => {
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

  it("preserves lastFailedPrompt and sets mentorError on 503, then recovers via retryLastMentorMessage", async () => {
    const { useWorkspaceStore } = await import("../store/useWorkspaceStore");

    useWorkspaceStore.setState({
      user: {
        id: "user-1",
        username: "ada",
        email: "ada@example.com",
        elo_rating: 1000,
        streak_days: 1,
        mentor_persona: "study_buddy",
      },
      conceptSlug: "variables-control-flow",
      conceptData: null,
      activeQuestionId: "",
      language: "python",
      isVoiceAutoSpeak: false,
      messages: [],
      mentorError: null,
      lastFailedPrompt: null,
      errorBanner: null,
    });

    globalThis.fetch = (async () =>
      new Response(
        JSON.stringify({ code: "MENTOR_UNAVAILABLE", message: "Mentor LLM is offline" }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      )) as typeof fetch;

    await useWorkspaceStore.getState().sendMentorMessage("Explain stack frames");

    let state = useWorkspaceStore.getState();
    assert.ok(state.mentorError);
    assert.equal(state.lastFailedPrompt, "Explain stack frames");
    assert.equal(state.isStreamingChat, false);

    // Retry once gateway comes back online
    const ssePayload = [
      'data: {"delta":"Stack frames hold local variables and return addresses."}\n\n',
      'data: {"done":true}\n\n',
    ].join("");
    globalThis.fetch = (async () =>
      new Response(ssePayload, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      })) as typeof fetch;

    await useWorkspaceStore.getState().retryLastMentorMessage();

    state = useWorkspaceStore.getState();
    assert.equal(state.mentorError, null);
    assert.equal(state.lastFailedPrompt, null);
    assert.equal(state.isStreamingChat, false);
    const assistantMessages = state.messages.filter((m) => m.role === "assistant");
    assert.ok(assistantMessages.length >= 1);
    assert.match(assistantMessages[assistantMessages.length - 1].content, /Stack frames hold/);

    // Explicit clearMentorError resets state
    useWorkspaceStore.setState({ mentorError: "temporary", lastFailedPrompt: "x" });
    useWorkspaceStore.getState().clearMentorError();
    assert.equal(useWorkspaceStore.getState().mentorError, null);
    assert.equal(useWorkspaceStore.getState().lastFailedPrompt, null);
  });

  it("sends execution_mode='free_run' in learn stage and 'evaluate' in practice stage", async () => {
    const { useWorkspaceStore } = await import("../store/useWorkspaceStore");
    const requests: Array<Record<string, unknown>> = [];
    globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.body && typeof init.body === "string") {
        requests.push(JSON.parse(init.body) as Record<string, unknown>);
      }
      return new Response(
        JSON.stringify({
          phase: "run",
          exit_code: 0,
          stdout: "Hi\n",
          stderr: "",
          timed_out: false,
          runtime_ms: 4,
          passed: true,
          execution_mode: "free_run",
          status: "ran",
          passed_cases: 0,
          total_cases: 0,
          test_results: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    useWorkspaceStore.setState({
      user: {
        id: "user-1",
        username: "huzaifa",
        email: "huzaifa@codemon.dev",
        is_guest: false,
        elo_rating: 1200,
        streak_days: 1,
        mentor_persona: "study_buddy",
      },
      conceptSlug: "variables-control-flow",
      stageByConcept: { "variables-control-flow": "learn" },
      activeQuestionId: "variables-control-flow-q1",
      language: "python",
      customStdin: "",
      isRunning: false,
      isSubmitting: false,
      codeByKey: {
        "learn:variables-control-flow:python": 'print("Hi")',
        "practice:variables-control-flow:variables-control-flow-q1:python": "print(input())",
      },
    });

    await useWorkspaceStore.getState().runScratchpad();
    assert.equal(requests.length, 1);
    assert.equal(requests[0].execution_mode, "free_run");
    assert.equal(requests[0].mode, "teach");
    assert.equal(requests[0].question_id, null);

    useWorkspaceStore.setState({
      stageByConcept: { "variables-control-flow": "practice" },
    });
    await useWorkspaceStore.getState().runScratchpad();
    assert.equal(requests.length, 2);
    assert.equal(requests[1].execution_mode, "evaluate");
    assert.equal(requests[1].mode, "practice");
    assert.equal(requests[1].question_id, "variables-control-flow-q1");
  });
});
