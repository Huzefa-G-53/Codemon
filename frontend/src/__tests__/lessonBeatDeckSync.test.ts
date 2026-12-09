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
  start() {
    setTimeout(() => {
      if (!this.stopped && this.onended) {
        this.onended();
      }
    }, 10);
  }
  stop() {
    this.stopped = true;
  }
}

class FakeAudioContext {
  state: "suspended" | "running" | "closed" = "running";
  private startedAtMs = Date.now();
  destination = {};
  connect() {}
  createGain() {
    return {
      gain: { value: 1, setValueAtTime: () => {}, linearRampToValueAtTime: () => {} },
      connect: () => {},
      disconnect: () => {},
    };
  }
  get currentTime(): number {
    return (Date.now() - this.startedAtMs) / 1000;
  }
  createBuffer(_ch: number, length: number, sampleRate: number) {
    return new FakeAudioBuffer(length, sampleRate);
  }
  createBufferSource() {
    return new FakeSourceNode();
  }
  async resume() {
    this.state = "running";
  }
  async suspend() {
    this.state = "suspended";
  }
  async close() {
    this.state = "closed";
  }
}

function encodeTtsFrame(type: number, payload: Uint8Array): Uint8Array {
  const out = new Uint8Array(5 + payload.byteLength);
  out[0] = type;
  const view = new DataView(out.buffer);
  view.setUint32(1, payload.byteLength, false);
  out.set(payload, 5);
  return out;
}

function makeFakeFramedTtsResponse(): Response {
  const meta = encodeTtsFrame(0x02, new TextEncoder().encode(JSON.stringify({ sample_rate: 24000 })));
  const pcm = encodeTtsFrame(0x01, new Uint8Array(4800));
  const done = encodeTtsFrame(0x03, new TextEncoder().encode(JSON.stringify({ status: "completed" })));
  const combined = new Uint8Array(meta.byteLength + pcm.byteLength + done.byteLength);
  combined.set(meta, 0);
  combined.set(pcm, meta.byteLength);
  combined.set(done, meta.byteLength + pcm.byteLength);
  return new Response(combined, {
    status: 200,
    headers: { "Content-Type": "application/vnd.codemon.tts-stream+bin" },
  });
}

describe("Coordinated LessonBeatDeck Audio Sync & Context Forwarding", () => {
  const originalFetch = globalThis.fetch;

  beforeEach(async () => {
    (globalThis as unknown as Record<string, unknown>).window = {
      localStorage: {
        getItem: () => null,
        setItem: () => {},
        removeItem: () => {},
      },
    };
    (globalThis as unknown as Record<string, unknown>).AudioContext = FakeAudioContext;
    const { __resetSharedAudioContextForTests } = await import(
      "../lib/audio/WebAudioStreamPlayer"
    );
    __resetSharedAudioContextForTests();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
  });

  it("auto-advances Beat 0 -> Beat 1, cancels immediately on manual select/stop, and forwards active_beat context on follow-up", async () => {
    const ttsTexts: string[] = [];
    const chatRequests: Array<Record<string, unknown>> = [];

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/mentor/tts/stream")) {
        const body = JSON.parse(String(init?.body || "{}")) as { text?: string };
        ttsTexts.push(body.text || "");
        return makeFakeFramedTtsResponse();
      }
      if (url.endsWith("/api/v1/mentor/chat")) {
        const body = JSON.parse(String(init?.body || "{}")) as Record<string, unknown>;
        chatRequests.push(body);
        const ssePayload = {
          type: "lesson_beats",
          lesson_plan: {
            lesson_title: "Divide & Conquer Sorting",
            active_subtopic: "Merge Sort",
            subtopics_remaining: ["Quicksort"],
            beats: [
              {
                id: "beat_1",
                title: "Intuition",
                speech: "First narration for beat one.",
                emotion: "encouraging",
                pace: "natural",
                visual: { type: "concept_card", heading: "Why Split?" },
              },
              {
                id: "beat_2",
                title: "Array Trace",
                speech: "Second narration for beat two.",
                emotion: "curious",
                pace: "natural",
                visual: { type: "array_states", heading: "Trace [5,2,8,1]" },
              },
            ],
            check_in: {
              question: "Ready for Quicksort?",
              suggested_replies: ["Move on to Quicksort"],
            },
          },
          verification_summary: {
            code_verified: true,
            code_checks_run: 1,
            input_consistent: true,
            array_conserved: true,
            warnings: [],
            code_errors: [],
          },
          fallback_markdown: "## Divide & Conquer Sorting",
        };
        const sse = `data: ${JSON.stringify(ssePayload)}\n\ndata: [DONE]\n\n`;
        return new Response(sse, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        });
      }
      return new Response("{}", { status: 200 });
    }) as typeof fetch;

    const { useWorkspaceStore } = await import("../store/useWorkspaceStore");
    useWorkspaceStore.setState({
      user: { id: "u-1", username: "huzaifa", elo_rating: 1420, streak_days: 5 },
      conceptSlug: "sorting-algorithms",
      stageByConcept: { "sorting-algorithms": "learn" },
      messages: [],
      isStreamingChat: false,
      isVoiceAutoSpeak: true,
      autoAdvanceBeats: true,
      activeBeatMessageId: null,
      activeBeatIndex: 0,
    });

    await useWorkspaceStore.getState().sendMentorMessage("Teach me this topic step by step");
    const msgId = useWorkspaceStore.getState().activeBeatMessageId;
    assert.ok(msgId, "activeBeatMessageId should be set");
    assert.equal(useWorkspaceStore.getState().activeBeatIndex, 0);

    // Wait for Beat 0 completion + 600ms auto-advance -> Beat 1 TTS trigger
    await new Promise((r) => setTimeout(r, 850));
    assert.equal(useWorkspaceStore.getState().activeBeatIndex, 1);
    assert.ok(
      ttsTexts.some((t) => t.includes("First narration")),
      "Beat 0 speech should synthesize",
    );
    assert.ok(
      ttsTexts.some((t) => t.includes("Second narration")),
      "Beat 1 speech should auto-advance and synthesize",
    );

    // Stop speech immediately clears playback without throwing
    useWorkspaceStore.getState().stopSpeech();
    assert.equal(useWorkspaceStore.getState().speechStatus, "idle");

    // Manual beat select jumps immediately to Beat 0 cleanly
    useWorkspaceStore.getState().selectLessonBeat(msgId, 0, { autoPlay: true });
    assert.equal(useWorkspaceStore.getState().activeBeatIndex, 0);
    await new Promise((r) => setTimeout(r, 40));

    // Interrupting follow-up from Beat 1 forwards exact active beat metadata
    useWorkspaceStore.getState().selectLessonBeat(msgId, 1, { autoPlay: false });
    await useWorkspaceStore.getState().sendMentorMessage("Why does merging need a scratch array?");
    assert.equal(chatRequests.length, 2);
    assert.equal(chatRequests[1].active_lesson_subtopic, "Merge Sort");
    assert.equal(chatRequests[1].active_beat_id, "beat_2");
    assert.equal(chatRequests[1].active_beat_title, "Array Trace");

    useWorkspaceStore.getState().stopSpeech();
  });
});
