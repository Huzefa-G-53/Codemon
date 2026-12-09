/**
 * Gapless Web Audio API player for streaming 24,000 Hz 16-bit mono little-endian PCM.
 *
 * - Singleton shared AudioContext (browser default sample rate) + persistent master GainNode.
 * - Explicit playerState machine separating manual pause from autoplay blocking.
 * - Drift-free sample-clock scheduling with 4ms click-free gain ramps.
 * - Adaptive RTF-aware pre-buffering + short-turn hold-until-COMPLETE policy.
 * - Audible-playback truthfulness: onAudibleStart fires only when ctx.currentTime >= firstScheduledStartTime.
 */

export const PCM_SAMPLE_RATE = 24000;
export const PREBUFFER_SAMPLES = 38400; // Fallback 1.6s at 24 kHz
export const UNDERRUN_REBUFFER_SAMPLES = 19200; // Fallback 0.8s at 24 kHz

export type PlayerState =
  | "idle"
  | "buffering"
  | "playing"
  | "rebuffering"
  | "paused"
  | "autoplay_blocked"
  | "error";

export interface GainParamLike {
  value: number;
  setValueAtTime(value: number, startTime: number): void;
  linearRampToValueAtTime(value: number, endTime: number): void;
  cancelScheduledValues?(cancelTime: number): void;
}

export interface GainNodeLike {
  gain: GainParamLike;
  connect(destination: unknown): void;
  disconnect?(): void;
}

export interface AudioBufferLike {
  readonly duration: number;
  readonly length: number;
  getChannelData(channel: number): Float32Array;
}

export interface AudioBufferSourceNodeLike {
  buffer: AudioBufferLike | null;
  onended: (() => void) | null;
  connect(destination: unknown): void;
  disconnect(): void;
  start(when?: number): void;
  stop(when?: number): void;
}

export interface AudioContextLike {
  readonly state: "suspended" | "running" | "closed";
  readonly currentTime: number;
  readonly destination: unknown;
  createBuffer(
    numberOfChannels: number,
    length: number,
    sampleRate: number,
  ): AudioBufferLike;
  createBufferSource(): AudioBufferSourceNodeLike;
  createGain?: () => GainNodeLike;
  resume(): Promise<void>;
  suspend(): Promise<void>;
  close(): Promise<void>;
}

export interface WebAudioStreamPlayerOptions {
  sampleRate?: number;
  prebufferSamples?: number;
  underrunRebufferSamples?: number;
  onPlaybackStarted?: () => void;
  onAudibleStart?: () => void;
  onRebuffering?: () => void;
  onAutoplayBlocked?: () => void;
  onPlaybackComplete?: () => void;
  audioContextFactory?: (sampleRate: number) => AudioContextLike;
}

export interface AudioDebugStats {
  audioContextCreations: number;
  activeSourceCount: number;
  underrunCount: number;
  observedRtf: number;
  prebufferTargetMs: number;
  queuedAudioMs: number;
  audibleStartMs: number | null;
  playerState: PlayerState;
}

let sharedAudioCtx: AudioContextLike | null = null;
let sharedMasterGain: GainNodeLike | null = null;
let audioContextCreations = 0;
let sharedObservedRtf = 1.25;
let sharedInterChunkJitterSec = 0.12;
let lastActiveStats: AudioDebugStats = {
  audioContextCreations: 0,
  activeSourceCount: 0,
  underrunCount: 0,
  observedRtf: 1.25,
  prebufferTargetMs: 1600,
  queuedAudioMs: 0,
  audibleStartMs: null,
  playerState: "idle",
};

function clamp(val: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, val));
}

function getBrowserAudioContextCtor():
  | (new (opts?: { sampleRate?: number }) => AudioContextLike)
  | null {
  const g = globalThis as unknown as {
    AudioContext?: new (opts?: { sampleRate?: number }) => AudioContextLike;
    webkitAudioContext?: new (opts?: { sampleRate?: number }) => AudioContextLike;
  };
  return g.AudioContext ?? g.webkitAudioContext ?? null;
}

function getOrCreateSharedContext(): AudioContextLike {
  if (!sharedAudioCtx || sharedAudioCtx.state === "closed") {
    const Ctor = getBrowserAudioContextCtor();
    if (!Ctor) {
      throw new Error("Web Audio API AudioContext is unavailable in this environment.");
    }
    // Use browser/OS default sample rate so Windows WASAPI 48kHz drivers resample 24kHz buffers cleanly
    sharedAudioCtx = new Ctor();
    audioContextCreations += 1;
    if (typeof sharedAudioCtx.createGain === "function") {
      sharedMasterGain = sharedAudioCtx.createGain();
      sharedMasterGain.gain.value = 1.0;
      sharedMasterGain.connect(sharedAudioCtx.destination);
    } else {
      sharedMasterGain = null;
    }
  }
  return sharedAudioCtx;
}

/** Idempotent user-gesture unlock helper; safe to call synchronously inside any click/submit handler. */
export function unlockAudioContext(): void {
  if (typeof window === "undefined") return;
  try {
    const ctx = getOrCreateSharedContext();
    if (ctx.state === "suspended") {
      void ctx.resume().catch(() => {});
    }
  } catch {
    // Ignore in environments without Web Audio
  }
}

export function getAudioDebugStats(): AudioDebugStats {
  return {
    ...lastActiveStats,
    audioContextCreations,
    observedRtf: Number(sharedObservedRtf.toFixed(3)),
  };
}

/** Test-only reset for module-level singleton AudioContext between isolated unit tests. */
export function __resetSharedAudioContextForTests(): void {
  sharedAudioCtx = null;
  sharedMasterGain = null;
  audioContextCreations = 0;
  sharedObservedRtf = 1.25;
  sharedInterChunkJitterSec = 0.12;
}

/** Expose on window for automated Playwright verification without stubbing AudioContext. */
if (typeof window !== "undefined") {
  (window as unknown as { __codemonAudioStats?: () => AudioDebugStats }).__codemonAudioStats =
    getAudioDebugStats;
}

export class WebAudioStreamPlayer {
  private sampleRate: number;
  private readonly customPrebufferSamples?: number;
  private readonly customUnderrunSamples?: number;
  private readonly onPlaybackStarted?: () => void;
  private readonly onAudibleStart?: () => void;
  private readonly onRebuffering?: () => void;
  private readonly onAutoplayBlocked?: () => void;
  private readonly onPlaybackComplete?: () => void;
  private readonly audioContextFactory?: (sampleRate: number) => AudioContextLike;

  private ctx: AudioContextLike | null = null;
  private masterGain: GainNodeLike | null = null;
  private leftoverByte: Uint8Array | null = null;
  private pendingBuffers: AudioBufferLike[] = [];
  private activeSources = new Set<AudioBufferSourceNodeLike>();
  private bufferedSamples = 0;

  private playerState: PlayerState = "idle";
  private isManuallyPaused = false;
  private streamEnded = false;
  private hasStartedPlayback = false;
  private hasStartedAudiblePlayback = false;
  private autoplayBlocked = false;
  private generationId = 0;

  private playbackOriginTime = 0;
  private scheduledSampleCount = 0;
  private firstScheduledStartTime = 0;
  private nextStartTime = 0;

  private sessionStartMs = 0;
  private audibleStartMs: number | null = null;
  private lastChunkArrivalMs = 0;
  private underrunCount = 0;
  private prebufferTargetSec = 1.6;
  private isShortTurn = false;
  private shortTurnSafetyTimer: ReturnType<typeof setTimeout> | null = null;
  private audibleCheckTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(options: WebAudioStreamPlayerOptions = {}) {
    this.sampleRate = options.sampleRate ?? PCM_SAMPLE_RATE;
    this.customPrebufferSamples = options.prebufferSamples;
    this.customUnderrunSamples = options.underrunRebufferSamples;
    this.onPlaybackStarted = options.onPlaybackStarted;
    this.onAudibleStart = options.onAudibleStart;
    this.onRebuffering = options.onRebuffering;
    this.onAutoplayBlocked = options.onAutoplayBlocked;
    this.onPlaybackComplete = options.onPlaybackComplete;
    this.audioContextFactory = options.audioContextFactory;
  }

  private ensureContext(): AudioContextLike {
    if (this.audioContextFactory) {
      if (!this.ctx || this.ctx.state === "closed") {
        this.ctx = this.audioContextFactory(this.sampleRate);
        audioContextCreations += 1;
        if (typeof this.ctx.createGain === "function") {
          this.masterGain = this.ctx.createGain();
          this.masterGain.gain.value = 1.0;
          this.masterGain.connect(this.ctx.destination);
        } else {
          this.masterGain = null;
        }
      }
      return this.ctx;
    }
    this.ctx = getOrCreateSharedContext();
    this.masterGain = sharedMasterGain;
    return this.ctx;
  }

  private rampGain(target: number, durationSec = 0.004): void {
    if (!this.masterGain || !this.ctx) return;
    const now = this.ctx.currentTime;
    try {
      this.masterGain.gain.cancelScheduledValues?.(now);
      this.masterGain.gain.setValueAtTime(this.masterGain.gain.value, now);
      this.masterGain.gain.linearRampToValueAtTime(target, now + durationSec);
    } catch {
      this.masterGain.gain.value = target;
    }
  }

  private syncDebugStats(): void {
    lastActiveStats = {
      audioContextCreations,
      activeSourceCount: this.activeSources.size,
      underrunCount: this.underrunCount,
      observedRtf: Number(sharedObservedRtf.toFixed(3)),
      prebufferTargetMs: Math.round(this.prebufferTargetSec * 1000),
      queuedAudioMs: Math.round((this.bufferedSamples / this.sampleRate) * 1000),
      audibleStartMs: this.audibleStartMs,
      playerState: this.playerState,
    };
  }

  /** Configure adaptive buffering for a new spoken turn. */
  startSession(opts?: { textWordCount?: number; sampleRate?: number }): void {
    this.stop();
    if (opts?.sampleRate && opts.sampleRate > 0) {
      this.sampleRate = opts.sampleRate;
    }
    const words = Math.max(1, opts?.textWordCount ?? 25);
    const expectedDurationSec = clamp(words / 2.4, 1.0, 30.0);
    this.isShortTurn = words <= 12 || expectedDurationSec <= 4.0;

    if (this.customPrebufferSamples !== undefined) {
      this.prebufferTargetSec = this.customPrebufferSamples / this.sampleRate;
    } else if (sharedObservedRtf > 1.0) {
      this.prebufferTargetSec = clamp(
        expectedDurationSec * (sharedObservedRtf - 1.0) +
          0.65 +
          2.0 * sharedInterChunkJitterSec,
        1.2,
        4.5,
      );
    } else {
      this.prebufferTargetSec = clamp(0.45 + 2.0 * sharedInterChunkJitterSec, 0.45, 1.5);
    }

    this.sessionStartMs = typeof performance !== "undefined" ? performance.now() : Date.now();
    this.audibleStartMs = null;
    this.lastChunkArrivalMs = this.sessionStartMs;
    this.playerState = "buffering";

    if (this.isShortTurn && this.customPrebufferSamples === undefined) {
      const gen = this.generationId;
      this.shortTurnSafetyTimer = setTimeout(() => {
        if (gen !== this.generationId) return;
        this.isShortTurn = false;
        this.trySchedule();
      }, 5000);
      (this.shortTurnSafetyTimer as unknown as { unref?: () => void })?.unref?.();
    }
    this.syncDebugStats();
  }

  resetForNewStream(): void {
    this.stop();
  }

  resetForRetry(): void {
    this.stop();
  }

  /** Push a raw PCM16LE chunk (may have odd byte length) into the player buffer. */
  pushPcmChunk(chunk: Uint8Array): number {
    if (!chunk || chunk.byteLength === 0) return 0;

    const nowMs = typeof performance !== "undefined" ? performance.now() : Date.now();
    if (this.lastChunkArrivalMs > 0) {
      const deltaSec = (nowMs - this.lastChunkArrivalMs) / 1000;
      if (deltaSec > 0.005 && deltaSec < 5.0) {
        sharedInterChunkJitterSec = 0.3 * deltaSec + 0.7 * sharedInterChunkJitterSec;
      }
    }
    this.lastChunkArrivalMs = nowMs;

    let combined: Uint8Array;
    if (this.leftoverByte !== null) {
      combined = new Uint8Array(1 + chunk.byteLength);
      combined[0] = this.leftoverByte[0];
      combined.set(chunk, 1);
      this.leftoverByte = null;
    } else {
      combined = chunk;
    }

    const usableBytes = combined.byteLength - (combined.byteLength % 2);
    if (combined.byteLength % 2 === 1) {
      this.leftoverByte = new Uint8Array([combined[combined.byteLength - 1]]);
    }
    if (usableBytes === 0) return 0;

    const sampleCount = usableBytes / 2;
    const view = new DataView(combined.buffer, combined.byteOffset, usableBytes);
    const ctx = this.ensureContext();
    const audioBuffer = ctx.createBuffer(1, sampleCount, this.sampleRate);
    const channelData = audioBuffer.getChannelData(0);
    for (let i = 0; i < sampleCount; i++) {
      channelData[i] = view.getInt16(i * 2, true) / 32768.0;
    }

    this.pendingBuffers.push(audioBuffer);
    this.bufferedSamples += sampleCount;
    if (this.playerState === "idle") {
      this.playerState = "buffering";
    }
    // While manually paused, decode and queue ONLY — never schedule or trigger autoplay_blocked
    if (!this.isManuallyPaused) {
      this.trySchedule();
    }
    this.syncDebugStats();
    return sampleCount;
  }

  /** Mark the network PCM stream as complete so short clips flush immediately. */
  markStreamEnd(): void {
    this.streamEnded = true;
    this.isShortTurn = false;
    if (this.shortTurnSafetyTimer) {
      clearTimeout(this.shortTurnSafetyTimer);
      this.shortTurnSafetyTimer = null;
    }
    if (this.playerState === "rebuffering") {
      this.playerState = "playing";
    }

    // Update EWMA observedRtf from completed stream
    const totalSamples = this.scheduledSampleCount + this.bufferedSamples;
    if (this.sessionStartMs > 0 && totalSamples > this.sampleRate * 0.4) {
      const nowMs = typeof performance !== "undefined" ? performance.now() : Date.now();
      const synthSec = Math.max(0.05, (nowMs - this.sessionStartMs) / 1000);
      const durSec = totalSamples / this.sampleRate;
      const measuredRtf = clamp(synthSec / durSec, 0.5, 2.5);
      sharedObservedRtf = clamp(0.35 * measuredRtf + 0.65 * sharedObservedRtf, 0.5, 2.5);
    }

    if (!this.isManuallyPaused) {
      this.trySchedule();
    }
    if (
      this.pendingBuffers.length === 0 &&
      this.activeSources.size === 0 &&
      !this.autoplayBlocked &&
      !this.isManuallyPaused
    ) {
      this.playerState = "idle";
      this.onPlaybackComplete?.();
    }
    this.syncDebugStats();
  }

  private scheduleAudibleCheck(gen: number): void {
    if (this.audibleCheckTimer) {
      clearTimeout(this.audibleCheckTimer);
      this.audibleCheckTimer = null;
    }
    const check = () => {
      if (gen !== this.generationId || this.isManuallyPaused) return;
      const ctx = this.ctx;
      if (!ctx || ctx.state !== "running") return;
      if (ctx.currentTime >= this.firstScheduledStartTime - 0.005) {
        if (!this.hasStartedAudiblePlayback) {
          this.hasStartedAudiblePlayback = true;
          this.playerState = "playing";
          this.audibleStartMs = Math.round(
            (typeof performance !== "undefined" ? performance.now() : Date.now()) -
              this.sessionStartMs,
          );
          this.onAudibleStart?.();
          this.onPlaybackStarted?.();
          this.syncDebugStats();
        }
      } else {
        this.audibleCheckTimer = setTimeout(check, 15);
        (this.audibleCheckTimer as unknown as { unref?: () => void })?.unref?.();
      }
    };
    this.audibleCheckTimer = setTimeout(check, 0);
    (this.audibleCheckTimer as unknown as { unref?: () => void })?.unref?.();
  }

  private trySchedule(): void {
    if (this.pendingBuffers.length === 0 || this.isManuallyPaused) return;

    const prebufferSamples = Math.round(this.prebufferTargetSec * this.sampleRate);

    // 1. Pre-buffer / short-turn gate before first sound
    if (!this.hasStartedPlayback) {
      if (!this.streamEnded) {
        if (this.isShortTurn || this.bufferedSamples < prebufferSamples) {
          return;
        }
      }
    }

    const ctx = this.ensureContext();

    // 2. Autoplay policy check: preserve buffers if suspended (only when NOT manually paused)
    if (ctx.state === "suspended") {
      if (!this.autoplayBlocked) {
        this.autoplayBlocked = true;
        this.playerState = "autoplay_blocked";
        this.onAutoplayBlocked?.();
        this.syncDebugStats();
      }
      return;
    }

    // 3. Mid-stream underrun guard
    if (
      this.hasStartedPlayback &&
      !this.streamEnded &&
      this.activeSources.size === 0 &&
      this.nextStartTime > 0 &&
      this.nextStartTime < ctx.currentTime
    ) {
      if (this.playerState !== "rebuffering") {
        this.underrunCount += 1;
        this.playerState = "rebuffering";
        this.rampGain(0.0, 0.004);
        this.onRebuffering?.();
      }
    }

    if (this.playerState === "rebuffering") {
      const rebufferSamples =
        this.customUnderrunSamples ??
        Math.round(clamp(this.prebufferTargetSec * 0.6, 0.8, 2.0) * this.sampleRate);
      if (!this.streamEnded && this.bufferedSamples < rebufferSamples) {
        this.syncDebugStats();
        return;
      }
      this.playerState = "playing";
      this.playbackOriginTime = ctx.currentTime + 0.02;
      this.scheduledSampleCount = 0;
      this.rampGain(1.0, 0.004);
    }

    if (!this.hasStartedPlayback) {
      this.playbackOriginTime = ctx.currentTime + 0.02;
      this.scheduledSampleCount = 0;
      this.firstScheduledStartTime = this.playbackOriginTime;
      this.rampGain(1.0, 0.004);
    }

    const gen = this.generationId;
    while (this.pendingBuffers.length > 0) {
      const buffer = this.pendingBuffers.shift();
      if (!buffer) break;
      this.bufferedSamples = Math.max(0, this.bufferedSamples - buffer.length);

      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(this.masterGain ?? ctx.destination);

      const startTime =
        this.playbackOriginTime + this.scheduledSampleCount / this.sampleRate;
      this.scheduledSampleCount += buffer.length;
      this.nextStartTime = startTime + buffer.duration;
      this.activeSources.add(source);

      source.onended = () => {
        this.activeSources.delete(source);
        try {
          source.disconnect();
        } catch {
          // Ignore disconnect errors on ended nodes
        }
        if (gen !== this.generationId) return;
        if (
          this.streamEnded &&
          this.pendingBuffers.length === 0 &&
          this.activeSources.size === 0 &&
          !this.isManuallyPaused
        ) {
          this.playerState = "idle";
          this.syncDebugStats();
          this.onPlaybackComplete?.();
        }
      };

      source.start(startTime);

      if (!this.hasStartedPlayback) {
        this.hasStartedPlayback = true;
        this.autoplayBlocked = false;
        this.onPlaybackStarted?.();
        this.scheduleAudibleCheck(gen);
      }
    }
    this.syncDebugStats();
  }

  /** Manual pause: mark paused, ramp gain to 0 over 5ms, then suspend AudioContext. */
  async pause(): Promise<void> {
    this.isManuallyPaused = true;
    this.playerState = "paused";
    this.rampGain(0.0, 0.005);
    if (this.ctx && this.ctx.state === "running") {
      await this.ctx.suspend();
    }
    this.syncDebugStats();
  }

  /** Resume from manual pause or autoplay block inside a user gesture and flush pending buffers. */
  async resume(): Promise<boolean> {
    const wasManuallyPaused = this.isManuallyPaused;
    this.isManuallyPaused = false;
    const ctx = this.ensureContext();
    try {
      if (ctx.state === "suspended") {
        await ctx.resume();
      }
    } catch {
      if (wasManuallyPaused) {
        this.isManuallyPaused = true;
        this.playerState = "paused";
      }
      this.syncDebugStats();
      return false;
    }
    if (ctx.state !== "running") {
      if (wasManuallyPaused) {
        this.isManuallyPaused = true;
        this.playerState = "paused";
      }
      this.syncDebugStats();
      return false;
    }
    this.autoplayBlocked = false;
    this.rampGain(1.0, 0.005);
    this.playerState = this.hasStartedAudiblePlayback ? "playing" : "buffering";
    this.trySchedule();
    this.syncDebugStats();
    return true;
  }

  /** Immediately stop all active AudioBufferSourceNodes and clear queued PCM state. */
  stop(): void {
    this.generationId += 1;
    if (this.shortTurnSafetyTimer) {
      clearTimeout(this.shortTurnSafetyTimer);
      this.shortTurnSafetyTimer = null;
    }
    if (this.audibleCheckTimer) {
      clearTimeout(this.audibleCheckTimer);
      this.audibleCheckTimer = null;
    }
    this.rampGain(0.0, 0.004);
    for (const source of this.activeSources) {
      source.onended = null;
      try {
        source.stop();
      } catch {
        // Ignore already-stopped nodes
      }
      try {
        source.disconnect();
      } catch {
        // Ignore disconnect errors
      }
    }
    this.activeSources.clear();
    this.pendingBuffers = [];
    this.leftoverByte = null;
    this.bufferedSamples = 0;
    this.playbackOriginTime = 0;
    this.scheduledSampleCount = 0;
    this.firstScheduledStartTime = 0;
    this.nextStartTime = 0;
    this.streamEnded = false;
    this.hasStartedPlayback = false;
    this.hasStartedAudiblePlayback = false;
    this.isManuallyPaused = false;
    this.autoplayBlocked = false;
    this.playerState = "idle";
    this.syncDebugStats();
  }

  async dispose(): Promise<void> {
    this.stop();
  }

  /** Diagnostics helper for unit tests and telemetry. */
  getDebugState(): {
    bufferedSamples: number;
    pendingBufferCount: number;
    activeSourceCount: number;
    nextStartTime: number;
    hasStartedPlayback: boolean;
    hasStartedAudiblePlayback: boolean;
    autoplayBlocked: boolean;
    isManuallyPaused: boolean;
    streamEnded: boolean;
    playerState: PlayerState;
  } {
    return {
      bufferedSamples: this.bufferedSamples,
      pendingBufferCount: this.pendingBuffers.length,
      activeSourceCount: this.activeSources.size,
      nextStartTime: this.nextStartTime,
      hasStartedPlayback: this.hasStartedPlayback,
      hasStartedAudiblePlayback: this.hasStartedAudiblePlayback,
      autoplayBlocked: this.autoplayBlocked,
      isManuallyPaused: this.isManuallyPaused,
      streamEnded: this.streamEnded,
      playerState: this.playerState,
    };
  }
}
