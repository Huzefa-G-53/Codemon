/**
 * Gapless Web Audio API player for streaming 24,000 Hz 16-bit mono little-endian PCM.
 *
 * - Odd-byte carry buffer prevents Int16 misalignment pops across network chunks.
 * - 1.6s pre-buffer (38,400 samples @ 24 kHz) calibrated to CPU RTF ~1.21.
 * - 0.8s underrun re-buffer guard (19,200 samples) prevents mid-sentence clipping.
 * - Preserves buffered PCM when AudioContext is suspended (autoplay policy) for 1-click resume().
 */

export const PCM_SAMPLE_RATE = 24000;
export const PREBUFFER_SAMPLES = 38400; // 1.6s at 24 kHz
export const UNDERRUN_REBUFFER_SAMPLES = 19200; // 0.8s at 24 kHz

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
  resume(): Promise<void>;
  suspend(): Promise<void>;
  close(): Promise<void>;
}

export interface WebAudioStreamPlayerOptions {
  sampleRate?: number;
  prebufferSamples?: number;
  underrunRebufferSamples?: number;
  onPlaybackStarted?: () => void;
  onAutoplayBlocked?: () => void;
  onPlaybackComplete?: () => void;
  audioContextFactory?: (sampleRate: number) => AudioContextLike;
}

function defaultAudioContextFactory(sampleRate: number): AudioContextLike {
  const Ctor =
    (globalThis as unknown as {
      AudioContext?: new (opts?: { sampleRate?: number }) => AudioContextLike;
      webkitAudioContext?: new (opts?: { sampleRate?: number }) => AudioContextLike;
    }).AudioContext ??
    (globalThis as unknown as {
      webkitAudioContext?: new (opts?: { sampleRate?: number }) => AudioContextLike;
    }).webkitAudioContext;
  if (!Ctor) {
    throw new Error("Web Audio API AudioContext is unavailable in this environment.");
  }
  return new Ctor({ sampleRate });
}

export class WebAudioStreamPlayer {
  private readonly sampleRate: number;
  private readonly prebufferSamples: number;
  private readonly underrunRebufferSamples: number;
  private readonly onPlaybackStarted?: () => void;
  private readonly onAutoplayBlocked?: () => void;
  private readonly onPlaybackComplete?: () => void;
  private readonly audioContextFactory: (sampleRate: number) => AudioContextLike;

  private ctx: AudioContextLike | null = null;
  private leftoverByte: Uint8Array | null = null;
  private pendingBuffers: AudioBufferLike[] = [];
  private activeSources = new Set<AudioBufferSourceNodeLike>();
  private bufferedSamples = 0;
  private nextStartTime = 0;
  private streamEnded = false;
  private hasStartedPlayback = false;
  private isRebuffering = false;
  private autoplayBlocked = false;
  private generationId = 0;

  constructor(options: WebAudioStreamPlayerOptions = {}) {
    this.sampleRate = options.sampleRate ?? PCM_SAMPLE_RATE;
    this.prebufferSamples = options.prebufferSamples ?? PREBUFFER_SAMPLES;
    this.underrunRebufferSamples =
      options.underrunRebufferSamples ?? UNDERRUN_REBUFFER_SAMPLES;
    this.onPlaybackStarted = options.onPlaybackStarted;
    this.onAutoplayBlocked = options.onAutoplayBlocked;
    this.onPlaybackComplete = options.onPlaybackComplete;
    this.audioContextFactory =
      options.audioContextFactory ?? defaultAudioContextFactory;
  }

  private ensureContext(): AudioContextLike {
    if (!this.ctx || this.ctx.state === "closed") {
      this.ctx = this.audioContextFactory(this.sampleRate);
    }
    return this.ctx;
  }

  /** Begin a new logical stream session without closing the underlying AudioContext. */
  resetForNewStream(): void {
    this.stop();
  }

  /** Push a raw PCM16LE chunk (may have odd byte length) into the player buffer. */
  pushPcmChunk(chunk: Uint8Array): number {
    if (!chunk || chunk.byteLength === 0) return 0;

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
    this.trySchedule();
    return sampleCount;
  }

  /** Mark the network PCM stream as complete so short clips flush immediately. */
  markStreamEnd(): void {
    this.streamEnded = true;
    this.isRebuffering = false;
    this.trySchedule();
    if (
      this.pendingBuffers.length === 0 &&
      this.activeSources.size === 0 &&
      !this.autoplayBlocked
    ) {
      this.onPlaybackComplete?.();
    }
  }

  private trySchedule(): void {
    if (this.pendingBuffers.length === 0) return;

    // 1. Pre-buffer gate before first sound (1.6s or end-of-stream)
    if (!this.hasStartedPlayback) {
      if (!this.streamEnded && this.bufferedSamples < this.prebufferSamples) {
        return;
      }
    }

    const ctx = this.ensureContext();

    // 2. Autoplay policy check: preserve buffers if suspended
    if (ctx.state === "suspended") {
      if (!this.autoplayBlocked) {
        this.autoplayBlocked = true;
        this.onAutoplayBlocked?.();
      }
      return;
    }

    // 3. Underrun guard mid-stream: if playhead caught up while more chunks are coming, wait for 0.8s
    if (
      this.hasStartedPlayback &&
      !this.streamEnded &&
      this.activeSources.size === 0 &&
      this.nextStartTime > 0 &&
      this.nextStartTime < ctx.currentTime
    ) {
      this.isRebuffering = true;
    }
    if (this.isRebuffering) {
      if (!this.streamEnded && this.bufferedSamples < this.underrunRebufferSamples) {
        return;
      }
      this.isRebuffering = false;
    }

    const gen = this.generationId;
    while (this.pendingBuffers.length > 0) {
      const buffer = this.pendingBuffers.shift();
      if (!buffer) break;
      this.bufferedSamples = Math.max(0, this.bufferedSamples - buffer.length);

      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(ctx.destination);

      const startTime = Math.max(ctx.currentTime + 0.02, this.nextStartTime);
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
          this.activeSources.size === 0
        ) {
          this.onPlaybackComplete?.();
        }
      };

      source.start(startTime);

      if (!this.hasStartedPlayback) {
        this.hasStartedPlayback = true;
        this.autoplayBlocked = false;
        this.onPlaybackStarted?.();
      }
    }
  }

  /** Pause playback at the exact millisecond via AudioContext.suspend(). */
  async pause(): Promise<void> {
    if (this.ctx && this.ctx.state === "running") {
      await this.ctx.suspend();
    }
  }

  /** Resume suspended/autoplay-blocked AudioContext inside a user gesture and flush pending buffers. */
  async resume(): Promise<boolean> {
    const ctx = this.ensureContext();
    try {
      if (ctx.state === "suspended") {
        await ctx.resume();
      }
    } catch {
      return false;
    }
    if (ctx.state !== "running") {
      return false;
    }
    this.autoplayBlocked = false;
    this.trySchedule();
    return true;
  }

  /** Immediately stop all active AudioBufferSourceNodes and clear queued PCM state. */
  stop(): void {
    this.generationId += 1;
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
    this.nextStartTime = 0;
    this.streamEnded = false;
    this.hasStartedPlayback = false;
    this.isRebuffering = false;
    this.autoplayBlocked = false;
  }

  async dispose(): Promise<void> {
    this.stop();
    if (this.ctx && this.ctx.state !== "closed") {
      try {
        await this.ctx.close();
      } catch {
        // Ignore close errors
      }
    }
    this.ctx = null;
  }

  /** Diagnostics helper for unit tests and telemetry. */
  getDebugState(): {
    bufferedSamples: number;
    pendingBufferCount: number;
    activeSourceCount: number;
    nextStartTime: number;
    hasStartedPlayback: boolean;
    autoplayBlocked: boolean;
    streamEnded: boolean;
  } {
    return {
      bufferedSamples: this.bufferedSamples,
      pendingBufferCount: this.pendingBuffers.length,
      activeSourceCount: this.activeSources.size,
      nextStartTime: this.nextStartTime,
      hasStartedPlayback: this.hasStartedPlayback,
      autoplayBlocked: this.autoplayBlocked,
      streamEnded: this.streamEnded,
    };
  }
}
