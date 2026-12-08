import assert from "node:assert/strict";
import fs from "node:fs";
import module from "node:module";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import type {
  AudioBufferLike,
  AudioBufferSourceNodeLike,
  AudioContextLike,
} from "../lib/audio/WebAudioStreamPlayer";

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

const { PREBUFFER_SAMPLES, WebAudioStreamPlayer } = await import(
  "../lib/audio/WebAudioStreamPlayer"
);

class FakeAudioBuffer implements AudioBufferLike {
  readonly length: number;
  readonly duration: number;
  readonly data: Float32Array;

  constructor(length: number, sampleRate: number) {
    this.length = length;
    this.duration = length / sampleRate;
    this.data = new Float32Array(length);
  }

  getChannelData(): Float32Array {
    return this.data;
  }
}

class FakeSourceNode implements AudioBufferSourceNodeLike {
  buffer: AudioBufferLike | null = null;
  onended: (() => void) | null = null;
  startedAt: number | null = null;
  stopped = false;
  disconnected = false;

  connect(): void {}
  disconnect(): void {
    this.disconnected = true;
  }
  start(when = 0): void {
    this.startedAt = when;
  }
  stop(): void {
    this.stopped = true;
  }
}

class FakeAudioContext implements AudioContextLike {
  state: "suspended" | "running" | "closed";
  currentTime = 0;
  destination = {};
  sources: FakeSourceNode[] = [];
  buffers: FakeAudioBuffer[] = [];

  constructor(initialState: "suspended" | "running" = "running") {
    this.state = initialState;
  }

  createBuffer(_ch: number, length: number, sampleRate: number): AudioBufferLike {
    const b = new FakeAudioBuffer(length, sampleRate);
    this.buffers.push(b);
    return b;
  }

  createBufferSource(): AudioBufferSourceNodeLike {
    const s = new FakeSourceNode();
    this.sources.push(s);
    return s;
  }

  async resume(): Promise<void> {
    this.state = "running";
  }

  async suspend(): Promise<void> {
    this.state = "suspended";
  }

  async close(): Promise<void> {
    this.state = "closed";
  }
}

function makePcm16Bytes(samples: number[]): Uint8Array {
  const buf = new ArrayBuffer(samples.length * 2);
  const view = new DataView(buf);
  for (let i = 0; i < samples.length; i++) {
    view.setInt16(i * 2, samples[i], true);
  }
  return new Uint8Array(buf);
}

describe("WebAudioStreamPlayer — Step 2 PCM Streaming", () => {
  it("assembles odd-byte chunk boundaries identically to aligned PCM16LE", () => {
    const samples = [1000, -2000, 16384];
    const fullBytes = makePcm16Bytes(samples);

    const ctxAligned = new FakeAudioContext("running");
    const pAligned = new WebAudioStreamPlayer({
      audioContextFactory: () => ctxAligned,
    });
    pAligned.pushPcmChunk(fullBytes);
    pAligned.markStreamEnd();

    const ctxSplit = new FakeAudioContext("running");
    const pSplit = new WebAudioStreamPlayer({
      audioContextFactory: () => ctxSplit,
    });
    // Split 6 bytes into [b0, b1, b2] + [b3, b4, b5]
    pSplit.pushPcmChunk(fullBytes.slice(0, 3));
    pSplit.pushPcmChunk(fullBytes.slice(3, 6));
    pSplit.markStreamEnd();

    const alignedOut = Array.from(ctxAligned.buffers[0].data);
    const splitOut = [
      ...Array.from(ctxSplit.buffers[0].data),
      ...Array.from(ctxSplit.buffers[1].data),
    ];
    assert.deepEqual(splitOut, alignedOut);
  });

  it("holds playback until 38,400 samples (1.6s) arrive, or flushes immediately on markStreamEnd", () => {
    const ctx = new FakeAudioContext("running");
    let startedCount = 0;
    let completedCount = 0;
    const player = new WebAudioStreamPlayer({
      audioContextFactory: () => ctx,
      onPlaybackStarted: () => {
        startedCount += 1;
      },
      onPlaybackComplete: () => {
        completedCount += 1;
      },
    });

    // Push 20,000 samples (< 38,400 prebuffer)
    player.pushPcmChunk(new Uint8Array(20000 * 2));
    assert.equal(ctx.sources.length, 0);
    assert.equal(startedCount, 0);

    // Push another 18,400 samples -> hits 38,400 threshold and schedules immediately
    player.pushPcmChunk(new Uint8Array((PREBUFFER_SAMPLES - 20000) * 2));
    assert.equal(startedCount, 1);
    assert.equal(ctx.sources.length, 2);

    // Finish stream and trigger onended on scheduled nodes
    player.markStreamEnd();
    ctx.sources.forEach((s) => s.onended?.());
    assert.equal(completedCount, 1);

    // Short clip (< 1.6s) flushes immediately once markStreamEnd() is called
    const ctxShort = new FakeAudioContext("running");
    let shortStarted = 0;
    const pShort = new WebAudioStreamPlayer({
      audioContextFactory: () => ctxShort,
      onPlaybackStarted: () => {
        shortStarted += 1;
      },
    });
    pShort.pushPcmChunk(new Uint8Array(4800 * 2)); // 0.2s
    assert.equal(ctxShort.sources.length, 0);
    pShort.markStreamEnd();
    assert.equal(shortStarted, 1);
    assert.equal(ctxShort.sources.length, 1);
  });

  it("triggers onAutoplayBlocked without dropping buffered PCM when AudioContext is suspended, and resume() schedules cleanly", async () => {
    const ctx = new FakeAudioContext("suspended");
    let blockedCount = 0;
    let startedCount = 0;
    const player = new WebAudioStreamPlayer({
      audioContextFactory: () => ctx,
      onAutoplayBlocked: () => {
        blockedCount += 1;
      },
      onPlaybackStarted: () => {
        startedCount += 1;
      },
    });

    player.pushPcmChunk(new Uint8Array(PREBUFFER_SAMPLES * 2));
    assert.equal(blockedCount, 1);
    assert.equal(startedCount, 0);
    assert.equal(ctx.sources.length, 0);
    assert.equal(player.getDebugState().pendingBufferCount, 1);

    const resumed = await player.resume();
    assert.equal(resumed, true);
    assert.equal(startedCount, 1);
    assert.equal(ctx.sources.length, 1);
    assert.equal(player.getDebugState().pendingBufferCount, 0);
  });

  it("stop() halts active AudioBufferSourceNodes and resets nextStartTime", () => {
    const ctx = new FakeAudioContext("running");
    const player = new WebAudioStreamPlayer({
      audioContextFactory: () => ctx,
    });

    player.pushPcmChunk(new Uint8Array(PREBUFFER_SAMPLES * 2));
    assert.equal(ctx.sources.length, 1);
    assert.ok(player.getDebugState().nextStartTime > 0);

    player.stop();
    assert.equal(ctx.sources[0].stopped, true);
    assert.equal(ctx.sources[0].disconnected, true);
    assert.equal(player.getDebugState().nextStartTime, 0);
    assert.equal(player.getDebugState().activeSourceCount, 0);
  });
});
