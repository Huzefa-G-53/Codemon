import assert from "node:assert/strict";
import fs from "node:fs";
import module from "node:module";
import path from "node:path";
import { describe, it, beforeEach, afterEach } from "node:test";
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

class FakeAudioBuffer {
  length: number;
  duration: number;
  data: Float32Array;
  constructor(length: number, sampleRate: number) {
    this.length = length;
    this.duration = length / sampleRate;
    this.data = new Float32Array(length);
  }
  getChannelData() {
    return this.data;
  }
}

class FakeSourceNode {
  buffer: FakeAudioBuffer | null = null;
  onended: (() => void) | null = null;
  stopped = false;
  connect() {}
  disconnect() {}
  start() {}
  stop() {
    this.stopped = true;
  }
}

class FakeAudioContext {
  state: "suspended" | "running" | "closed";
  private startedAtMs = Date.now();
  destination = {};
  sources: FakeSourceNode[] = [];
  static initialState: "suspended" | "running" = "running";
  static blockNextResume = false;
  static instances: FakeAudioContext[] = [];

  constructor() {
    this.state = FakeAudioContext.initialState;
    FakeAudioContext.instances.push(this);
  }
  get currentTime(): number {
    return this.state === "running" ? (Date.now() - this.startedAtMs) / 1000 : 0;
  }
  createBuffer(_ch: number, length: number, sampleRate: number) {
    return new FakeAudioBuffer(length, sampleRate);
  }
  createBufferSource() {
    const s = new FakeSourceNode();
    this.sources.push(s);
    return s;
  }
  async resume() {
    if (FakeAudioContext.blockNextResume) {
      FakeAudioContext.blockNextResume = false;
      return;
    }
    this.startedAtMs = Date.now();
    this.state = "running";
  }
  async suspend() {
    this.state = "suspended";
  }
  async close() {
    this.state = "closed";
  }
}

function installBrowserGlobals() {
  (globalThis as unknown as Record<string, unknown>).window = {
    localStorage: {
      getItem: () => null,
      setItem: () => {},
      removeItem: () => {},
    },
  };
  (globalThis as unknown as Record<string, unknown>).AudioContext = FakeAudioContext;
}

describe("Speech Rebuild Step 1 + 2 — Frontend Speech Lifecycle", () => {
  const originalFetch = globalThis.fetch;

  beforeEach(async () => {
    installBrowserGlobals();
    FakeAudioContext.instances = [];
    FakeAudioContext.initialState = "running";
    FakeAudioContext.blockNextResume = false;
    const { __resetSharedAudioContextForTests } = await import(
      "../lib/audio/WebAudioStreamPlayer"
    );
    __resetSharedAudioContextForTests();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
  });

  it("fetchMentorTtsAudio returns typed errors for 503, 504, 0-byte blob, and AbortError", async () => {
    const { fetchMentorTtsAudio } = await import("../lib/api");

    globalThis.fetch = (async () =>
      new Response(
        JSON.stringify({
          error_code: "TTS_WARMING_UP",
          detail: "Warming up",
          retryable: true,
        }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      )) as typeof fetch;
    const r503 = await fetchMentorTtsAudio("Hello.", "study_buddy");
    assert.equal(r503.ok, false);
    if (!r503.ok) {
      assert.equal(r503.error.code, "TTS_WARMING_UP");
      assert.equal(r503.error.httpStatus, 503);
      assert.equal(r503.error.retryable, true);
    }

    globalThis.fetch = (async () =>
      new Response(
        JSON.stringify({
          error_code: "TTS_TIMEOUT",
          detail: "Timed out",
          retryable: true,
        }),
        { status: 504, headers: { "Content-Type": "application/json" } },
      )) as typeof fetch;
    const r504 = await fetchMentorTtsAudio("Hello.", "study_buddy");
    assert.equal(r504.ok, false);
    if (!r504.ok) {
      assert.equal(r504.error.code, "TTS_TIMEOUT");
      assert.equal(r504.error.httpStatus, 504);
    }

    globalThis.fetch = (async () =>
      new Response(new Uint8Array(0), {
        status: 200,
        headers: { "Content-Type": "audio/wav" },
      })) as typeof fetch;
    const rEmpty = await fetchMentorTtsAudio("Hello.", "study_buddy");
    assert.equal(rEmpty.ok, false);
    if (!rEmpty.ok) {
      assert.equal(rEmpty.error.code, "EMPTY_AUDIO");
      assert.equal(rEmpty.error.retryable, true);
    }

    const ac = new AbortController();
    ac.abort();
    globalThis.fetch = (async () => {
      const err = new Error("Aborted");
      err.name = "AbortError";
      throw err;
    }) as typeof fetch;
    const rAbort = await fetchMentorTtsAudio("Hello.", "study_buddy", ac.signal);
    assert.equal(rAbort.ok, false);
    if (!rAbort.ok) {
      assert.equal(rAbort.error.code, "ABORTED");
      assert.equal(rAbort.error.retryable, false);
    }
  });

  it("retries transient turn failure once, skips failed turn when later turns remain, and plays remaining stream", async () => {
    const { useWorkspaceStore } = await import("../store/useWorkspaceStore");

    let callCount = 0;
    globalThis.fetch = (async () => {
      callCount += 1;
      if (callCount <= 2) {
        return new Response(
          JSON.stringify({ error_code: "TTS_BUSY", detail: "Busy", retryable: true }),
          { status: 503, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(new Uint8Array(4800 * 2), {
        status: 200,
        headers: { "Content-Type": "audio/pcm;rate=24000;encoding=signed-int;bits=16" },
      });
    }) as typeof fetch;

    // Two coherent turns (> 650 chars total so splitIntoCoherentTurns produces 2 turns)
    const longTurn1 = "First coherent turn explaining pointers cleanly. ".repeat(14).trim();
    const longTurn2 = "Second coherent turn succeeds cleanly.";
    const fullScript = `${longTurn1} ${longTurn2}`;

    useWorkspaceStore.setState({
      conceptSlug: "",
      speechScriptsByMessageId: { "m-retry": fullScript },
    });
    useWorkspaceStore.getState().speakMessage("m-retry", fullScript);

    await new Promise((r) => setTimeout(r, 1100));

    const st = useWorkspaceStore.getState();
    assert.equal(callCount, 3);
    assert.equal(st.speechQueueProgress.skippedCount, 1);
    assert.equal(st.speechStatus, "speaking");
    assert.ok(FakeAudioContext.instances.length >= 1);

    useWorkspaceStore.getState().stopSpeech();
  });

  it("transitions suspended AudioContext -> autoplay_blocked -> resumeBlockedPlayback() -> speaking, and cleans up on stopSpeech", async () => {
    const { useWorkspaceStore } = await import("../store/useWorkspaceStore");

    FakeAudioContext.initialState = "suspended";
    FakeAudioContext.blockNextResume = true;
    globalThis.fetch = (async () =>
      new Response(new Uint8Array(4800 * 2), {
        status: 200,
        headers: { "Content-Type": "audio/pcm;rate=24000;encoding=signed-int;bits=16" },
      })) as typeof fetch;

    useWorkspaceStore.setState({
      conceptSlug: "",
      speechScriptsByMessageId: { "m-auto": "Hello from Pocket TTS stream." },
    });
    useWorkspaceStore.getState().speakMessage("m-auto", "Hello from Pocket TTS stream.");

    await new Promise((r) => setTimeout(r, 150));

    let st = useWorkspaceStore.getState();
    assert.equal(st.speechStatus, "autoplay_blocked");
    assert.equal(st.speechError?.code, "AUTOPLAY_BLOCKED");

    useWorkspaceStore.getState().resumeBlockedPlayback();
    await new Promise((r) => setTimeout(r, 50));

    st = useWorkspaceStore.getState();
    assert.equal(st.speechStatus, "speaking");
    assert.equal(st.speechError, null);

    useWorkspaceStore.getState().stopSpeech();
    st = useWorkspaceStore.getState();
    assert.equal(st.speechStatus, "idle");
    assert.equal(st.activeSpeechMessageId, null);
    assert.ok(FakeAudioContext.instances[0].sources[0].stopped);
  });

  it("cancels active mentor speech and resets queue state when switching questions", async () => {
    const { useWorkspaceStore } = await import("../store/useWorkspaceStore");

    globalThis.fetch = (async () =>
      new Response(new Uint8Array(4800 * 2), {
        status: 200,
        headers: { "Content-Type": "audio/pcm;rate=24000;encoding=signed-int;bits=16" },
      })) as typeof fetch;

    useWorkspaceStore.setState({
      conceptSlug: "variables-control-flow",
      activeQuestionId: "q-1",
      stageByConcept: { "variables-control-flow": "practice" },
      conceptData: {
        id: "c-1",
        slug: "variables-control-flow",
        title: "Variables",
        concept_type: "foundational_logic",
        difficulty_tier: 1,
        description: "desc",
        overview_md: "overview",
        questions: [
          {
            id: "q-1",
            order_index: 1,
            title: "Q1",
            prompt_md: "p1",
            question_type: "code",
            difficulty_tier: 1,
            supported_languages: ["c"],
            starter_code_json: { c: "int main() { return 0; }" },
          },
          {
            id: "q-2",
            order_index: 2,
            title: "Q2",
            prompt_md: "p2",
            question_type: "code",
            difficulty_tier: 1,
            supported_languages: ["c"],
            starter_code_json: { c: "int main() { return 1; }" },
          },
        ],
      } as unknown as NonNullable<ReturnType<typeof useWorkspaceStore.getState>["conceptData"]>,
      speechScriptsByMessageId: { "m-q1": "Look closely at line two of question one." },
    });

    useWorkspaceStore.getState().speakMessage("m-q1", "Look closely at line two of question one.");
    await new Promise((r) => setTimeout(r, 80));
    assert.equal(useWorkspaceStore.getState().speechStatus, "speaking");

    useWorkspaceStore.getState().selectQuestion("q-2");
    const after = useWorkspaceStore.getState();
    assert.equal(after.activeQuestionId, "q-2");
    assert.equal(after.speechStatus, "idle");
    assert.equal(after.activeSpeechMessageId, null);
    assert.ok(FakeAudioContext.instances[0].sources[0].stopped);
  });
});
