"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, Loader2, Maximize2, Pause, Play, RotateCcw, Square, X } from "lucide-react";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";
import { PERSONA_META } from "@/types/workspace";

const ORB_POS_KEY = "codemon:mentor_orb_pos";
const ORB_SIZE = 42;
const DRAG_THRESHOLD_PX = 6;
const RADIAL_BAR_COUNT = 48;
const INNER_EQ_BASE = [0.45, 0.78, 1.0, 0.78, 0.45];

interface OrbPos {
  x: number;
  y: number;
}

function clampPos(x: number, y: number): OrbPos {
  if (typeof window === "undefined") return { x: 24, y: 420 };
  const maxX = Math.max(8, window.innerWidth - ORB_SIZE - 8);
  const maxY = Math.max(64, window.innerHeight - ORB_SIZE - 8);
  return {
    x: Math.max(8, Math.min(x, maxX)),
    y: Math.max(64, Math.min(y, maxY)),
  };
}

function readInitialPos(): OrbPos {
  if (typeof window === "undefined") return { x: 24, y: 420 };
  try {
    const raw = window.localStorage.getItem(ORB_POS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as { x?: number; y?: number };
      if (typeof parsed.x === "number" && typeof parsed.y === "number") {
        return clampPos(parsed.x, parsed.y);
      }
    }
  } catch {
    // Ignore storage errors
  }
  return clampPos(24, window.innerHeight - 160);
}

function radialBarColor(index: number, paused: boolean): string {
  if (paused) {
    return index % 2 === 0 ? "#D97706" : "#F59E0B";
  }
  // Sweep smoothly from Cobalt (#1D4ED8) on the left to Electric Cyan (#38BDF8) on the right
  const angle = (index / RADIAL_BAR_COUNT) * Math.PI * 2;
  const t = (Math.cos(angle) + 1) / 2; // 0 on left, 1 on right
  const r = Math.round(29 + (56 - 29) * t);
  const g = Math.round(78 + (189 - 78) * t);
  const b = Math.round(216 + (248 - 216) * t);
  return `rgb(${r}, ${g}, ${b})`;
}

const EMOTION_PILL_LABELS: Record<string, string> = {
  curious: "Curious",
  encouraging: "Encouraging",
  reassuring: "Reassuring",
  patient: "Patient",
  excited: "Excited",
  playfully_impressed: "Impressed",
};

export function FloatingMentorOrb() {
  const speechStatus = useWorkspaceStore((s) => s.speechStatus);
  const speechError = useWorkspaceStore((s) => s.speechError);
  const activeSpeechDirection = useWorkspaceStore((s) => s.activeSpeechDirection);
  const pendingReplayScript = useWorkspaceStore((s) => s.pendingReplayScript);
  const activePersona = useWorkspaceStore((s) => s.activePersona);
  const hasUnreadCrashAlert = useWorkspaceStore((s) => s.hasUnreadCrashAlert);
  const setMentorMinimized = useWorkspaceStore((s) => s.setMentorMinimized);
  const pauseSpeech = useWorkspaceStore((s) => s.pauseSpeech);
  const resumeSpeech = useWorkspaceStore((s) => s.resumeSpeech);
  const resumeBlockedPlayback = useWorkspaceStore((s) => s.resumeBlockedPlayback);
  const retrySpeech = useWorkspaceStore((s) => s.retrySpeech);
  const dismissSpeechError = useWorkspaceStore((s) => s.dismissSpeechError);
  const stopSpeech = useWorkspaceStore((s) => s.stopSpeech);

  const [pos, setPos] = useState<OrbPos>(() => readInitialPos());
  const [hovered, setHovered] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [phase, setPhase] = useState(0);

  const dragRef = useRef<{
    pointerId: number;
    startClientX: number;
    startClientY: number;
    startX: number;
    startY: number;
    moved: boolean;
  } | null>(null);

  // Clamp position on window resize
  useEffect(() => {
    const onResize = () => {
      setPos((prev) => clampPos(prev.x, prev.y));
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  // Organic wave animation loop for active speech & subtle idle breath
  useEffect(() => {
    if (speechStatus === "paused") return;
    let rafId = 0;
    let lastTick = performance.now();
    const step = (now: number) => {
      if (now - lastTick >= 33) {
        lastTick = now;
        const speed = speechStatus === "speaking" ? 0.16 : 0.035;
        setPhase((p) => (p + speed) % (Math.PI * 200));
      }
      rafId = window.requestAnimationFrame(step);
    };
    rafId = window.requestAnimationFrame(step);
    return () => window.cancelAnimationFrame(rafId);
  }, [speechStatus]);

  const handlePointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (e.button !== 0) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      dragRef.current = {
        pointerId: e.pointerId,
        startClientX: e.clientX,
        startClientY: e.clientY,
        startX: pos.x,
        startY: pos.y,
        moved: false,
      };
      setDragging(true);
    },
    [pos.x, pos.y],
  );

  const handlePointerMove = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      const drag = dragRef.current;
      if (!drag || drag.pointerId !== e.pointerId) return;
      const dx = e.clientX - drag.startClientX;
      const dy = e.clientY - drag.startClientY;
      if (!drag.moved && Math.hypot(dx, dy) >= DRAG_THRESHOLD_PX) {
        drag.moved = true;
      }
      if (drag.moved) {
        setPos(clampPos(drag.startX + dx, drag.startY + dy));
      }
    },
    [],
  );

  const handlePointerUp = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      const drag = dragRef.current;
      if (!drag || drag.pointerId !== e.pointerId) return;
      if (e.currentTarget.hasPointerCapture(e.pointerId)) {
        e.currentTarget.releasePointerCapture(e.pointerId);
      }
      const wasDrag = drag.moved;
      dragRef.current = null;
      setDragging(false);

      if (wasDrag) {
        const next = clampPos(
          drag.startX + (e.clientX - drag.startClientX),
          drag.startY + (e.clientY - drag.startClientY),
        );
        setPos(next);
        try {
          window.localStorage.setItem(ORB_POS_KEY, JSON.stringify(next));
        } catch {
          // Ignore storage errors
        }
      } else {
        setMentorMinimized(false);
      }
    },
    [setMentorMinimized],
  );

  const isOnRightHalf =
    typeof window !== "undefined" && pos.x + ORB_SIZE / 2 >= window.innerWidth / 2;
  const isPaused = speechStatus === "paused" || speechStatus === "autoplay_blocked";
  const isSpeaking = speechStatus === "speaking";
  const isBusy =
    speechStatus === "fetching_script" || speechStatus === "synthesizing";
  const isError = speechStatus === "error";
  const personaLabel =
    (PERSONA_META[activePersona] ?? PERSONA_META.study_buddy).label;
  const emotionLabel =
    activeSpeechDirection && (isSpeaking || isBusy)
      ? (EMOTION_PILL_LABELS[activeSpeechDirection.emotion] ?? null)
      : null;
  const statusWord =
    speechStatus === "fetching_script"
      ? "Preparing script..."
      : speechStatus === "synthesizing"
        ? "Buffering voice..."
        : speechStatus === "speaking"
          ? "Speaking"
          : speechStatus === "paused"
            ? "Paused"
            : speechStatus === "autoplay_blocked"
              ? "Audio paused by browser"
              : speechStatus === "error"
                ? "Voice error"
                : "Ready";
  const forceShowActionPill =
    speechStatus === "autoplay_blocked" || speechStatus === "error";

  return (
    <div
      style={{
        transform: `translate3d(${pos.x}px, ${pos.y}px, 0)`,
      }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      className="fixed top-0 left-0 z-40 h-[42px] w-[42px] select-none"
    >
      {/* Draggable / Clickable 108x108 Acoustic Halo + 64x64 Obsidian Core */}
      <div
        role="button"
        tabIndex={0}
        aria-label="Expand AI Mentor panel"
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            setMentorMinimized(false);
          }
        }}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        className={`relative flex h-full w-full touch-none items-center justify-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38BDF8] ${
          dragging ? "cursor-grabbing" : "cursor-grab"
        }`}
      >
        {/* Outer Architectural Dial & 64-Bar Radial Acoustic Halo */}
        <svg
          width={ORB_SIZE}
          height={ORB_SIZE}
          viewBox="0 0 108 108"
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 overflow-visible"
        >
          {/* Outer delicate architectural dial rings */}
          <circle
            cx="54"
            cy="54"
            r="52"
            fill="none"
            stroke={isPaused ? "rgba(217,119,6,0.28)" : "rgba(148,163,184,0.34)"}
            strokeWidth="0.75"
          />
          <circle
            cx="54"
            cy="54"
            r="48"
            fill="none"
            stroke={isPaused ? "rgba(245,158,11,0.24)" : "rgba(96,165,250,0.26)"}
            strokeWidth="0.6"
          />

          {/* Fine perimeter dial ticks */}
          {Array.from({ length: 36 }).map((_, i) => {
            const rad = (i / 36) * Math.PI * 2;
            const isMajor = i % 9 === 0;
            const r1 = isMajor ? 45.5 : 47.2;
            const r2 = 49.4;
            return (
              <line
                key={`t-${i}`}
                x1={54 + Math.cos(rad) * r1}
                y1={54 + Math.sin(rad) * r1}
                x2={54 + Math.cos(rad) * r2}
                y2={54 + Math.sin(rad) * r2}
                stroke={
                  isPaused
                    ? "rgba(217,119,6,0.45)"
                    : isMajor
                      ? "rgba(59,130,246,0.65)"
                      : "rgba(148,163,184,0.35)"
                }
                strokeWidth={isMajor ? 0.9 : 0.55}
              />
            );
          })}

          {/* 64 Radial Acoustic Waveform Bars */}
          {Array.from({ length: RADIAL_BAR_COUNT }).map((_, i) => {
            const rad = (i / RADIAL_BAR_COUNT) * Math.PI * 2;
            const wave = isSpeaking
              ? 0.45 +
                0.35 * Math.sin(i * 0.45 + phase * 1.4) +
                0.25 * Math.cos(i * 0.85 - phase * 1.9) +
                0.15 * Math.sin(i * 0.2 + phase * 0.7)
              : isPaused
                ? 0.34 + 0.08 * Math.sin(i * 0.5)
                : 0.22 + 0.07 * Math.sin(i * 0.35 + phase);
            const barLen = Math.max(3, Math.min(13.5, 2.8 + wave * 9.5));
            const rStart = 33.5;
            const rEnd = rStart + barLen;
            return (
              <line
                key={`b-${i}`}
                x1={54 + Math.cos(rad) * rStart}
                y1={54 + Math.sin(rad) * rStart}
                x2={54 + Math.cos(rad) * rEnd}
                y2={54 + Math.sin(rad) * rEnd}
                stroke={radialBarColor(i, isPaused)}
                strokeWidth="1.45"
                strokeLinecap="round"
                opacity={isSpeaking ? 0.94 : isPaused ? 0.82 : 0.62}
              />
            );
          })}
        </svg>

        {/* 28x28 Brushed Cobalt Metallic Bezel + Glossy Obsidian Glass Core */}
        <div
          className="relative flex h-[28px] w-[28px] items-center justify-center rounded-full p-[2px] shadow-[0_4px_12px_rgba(15,23,42,0.5)] transition-transform duration-150 hover:scale-[1.06]"
          style={{
            background: isPaused
              ? "linear-gradient(135deg, #F59E0B 0%, #B45309 45%, #78350F 75%, #FBBF24 100%)"
              : "linear-gradient(135deg, #60A5FA 0%, #1D4ED8 38%, #0F1E4A 72%, #38BDF8 100%)",
          }}
        >
          {/* Obsidian Glass Interior */}
          <div
            className="relative flex h-full w-full items-center justify-center overflow-hidden rounded-full border border-white/15"
            style={{
              background:
                "radial-gradient(circle at 38% 30%, #1E2433 0%, #11141B 52%, #07090E 100%)",
            }}
          >
            {/* Top-left curved specular glass reflection */}
            <div
              aria-hidden="true"
              className="pointer-events-none absolute top-[2px] left-[3px] h-[9px] w-[14px] -rotate-[26deg] rounded-full opacity-55"
              style={{
                background:
                  "linear-gradient(180deg, rgba(255,255,255,0.62) 0%, rgba(255,255,255,0.06) 75%, transparent 100%)",
              }}
            />

            {/* 5 Glowing Vertical Cyan-to-Cobalt Equalizer Bars */}
            <div
              className="relative z-10 flex items-center justify-center gap-[1.5px]"
              style={{
                filter: isPaused
                  ? "drop-shadow(0 0 3px rgba(245,158,11,0.75))"
                  : "drop-shadow(0 0 3px rgba(56,189,248,0.9))",
              }}
            >
              {INNER_EQ_BASE.map((base, idx) => {
                const mod = isSpeaking
                  ? 0.55 +
                    0.45 *
                      Math.abs(Math.sin(phase * 1.8 + idx * 0.95))
                  : isPaused
                    ? 0.48
                    : 0.62 + 0.1 * Math.sin(phase + idx * 0.7);
                const h = Math.max(3, Math.round(11 * base * mod));
                return (
                  <span
                    key={idx}
                    className="w-[1.5px] rounded-full transition-[height] duration-75"
                    style={{
                      height: `${h}px`,
                      background: isPaused
                        ? "linear-gradient(180deg, #FEF3C7 0%, #F59E0B 55%, #D97706 100%)"
                        : "linear-gradient(180deg, #E0F2FE 0%, #38BDF8 50%, #1D4ED8 100%)",
                    }}
                  />
                );
              })}
            </div>
          </div>

          {/* Vermilion Crash Alert Pulse Dot on Bezel (when idle + unread error) */}
          {speechStatus === "idle" && hasUnreadCrashAlert && (
            <span
              title="New runtime/compiler fault detected — click to open Mentor"
              className="absolute -top-0.5 -right-0.5 flex h-2.5 w-2.5"
            >
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#E04F33] opacity-75" />
              <span className="relative inline-flex h-2.5 w-2.5 rounded-full border border-[#16181D] bg-[#E04F33]" />
            </span>
          )}
        </div>
      </div>

      {/* Hover / Recovery Quick-Action Pill (Auto-flips left/right so it never clips off-screen) */}
      {(hovered || forceShowActionPill) && !dragging && (
        <div
          className={`absolute top-1/2 z-50 flex -translate-y-1/2 items-center gap-1.5 rounded-full border bg-[#16181D]/95 px-2.5 py-1 text-white shadow-2xl backdrop-blur-md ${
            isError
              ? "border-[#E04F33]/80"
              : speechStatus === "autoplay_blocked"
                ? "border-[#F59E0B]/80"
                : "border-[#334155]/80"
          } ${isOnRightHalf ? "right-[48px]" : "left-[48px]"}`}
        >
          <span className="inline-flex items-center gap-1 whitespace-nowrap border-r border-[#334155] pr-2 font-mono text-[10px] font-semibold text-[#CBD5E1]">
            {isBusy && <Loader2 className="h-3 w-3 animate-spin text-[#38BDF8]" />}
            {isError && <AlertCircle className="h-3 w-3 text-[#FCA5A5]" />}
            {personaLabel} ·{" "}
            <span
              className={
                isSpeaking || isBusy
                  ? "text-[#38BDF8]"
                  : isPaused
                    ? "text-[#FCD34D]"
                    : isError
                      ? "text-[#FCA5A5]"
                      : "text-[#94A3B8]"
              }
            >
              {isError && speechError?.message ? speechError.message : statusWord}
            </span>
            {emotionLabel && (
              <span className="ml-1 rounded-full bg-white/10 px-1.5 py-0.5 text-[9px] font-semibold tracking-wide text-[#E2E8F0]">
                {emotionLabel}
              </span>
            )}
          </span>
          {speechStatus === "autoplay_blocked" && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                resumeBlockedPlayback();
              }}
              className="inline-flex cursor-pointer items-center gap-1 whitespace-nowrap rounded-full bg-[#F59E0B] px-2.5 py-1 text-[11px] font-bold text-[#141518] transition-colors hover:bg-[#FBBF24]"
            >
              <Play className="h-3 w-3 fill-current" />
              Click to Play Mentor Voice
            </button>
          )}
          {speechStatus === "error" && (
            <>
              {pendingReplayScript && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    retrySpeech();
                  }}
                  className="inline-flex cursor-pointer items-center gap-1 whitespace-nowrap rounded-full bg-[#E04F33] px-2.5 py-1 text-[11px] font-bold text-white transition-colors hover:bg-[#C94126]"
                >
                  <RotateCcw className="h-3 w-3" />
                  Retry Voice
                </button>
              )}
              <button
                type="button"
                aria-label="Dismiss voice error"
                onClick={(e) => {
                  e.stopPropagation();
                  dismissSpeechError();
                }}
                className="inline-flex cursor-pointer items-center rounded-full p-1 text-[#94A3B8] hover:bg-white/10 hover:text-white"
              >
                <X className="h-3 w-3" />
              </button>
            </>
          )}
          {speechStatus === "speaking" && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                pauseSpeech();
              }}
              title="Pause Mentor voice"
              className="inline-flex cursor-pointer items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold text-[#FCD34D] transition-colors hover:bg-white/10"
            >
              <Pause className="h-3 w-3" />
              Pause
            </button>
          )}
          {speechStatus === "paused" && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                resumeSpeech();
              }}
              title="Resume Mentor voice"
              className="inline-flex cursor-pointer items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold text-[#4ADE80] transition-colors hover:bg-white/10"
            >
              <Play className="h-3 w-3" />
              Resume
            </button>
          )}
          {speechStatus !== "idle" && speechStatus !== "error" && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                stopSpeech();
              }}
              title="Stop Mentor voice"
              className="inline-flex cursor-pointer items-center gap-1 rounded-full px-2 py-1 text-[11px] font-semibold text-[#FCA5A5] transition-colors hover:bg-white/10"
            >
              <Square className="h-2.5 w-2.5 fill-current" />
              Stop
            </button>
          )}
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setMentorMinimized(false);
            }}
            className="inline-flex cursor-pointer items-center gap-1 whitespace-nowrap rounded-full bg-[#1D4ED8] px-2.5 py-1 text-[11px] font-bold text-white transition-colors hover:bg-[#1E40AF]"
          >
            <Maximize2 className="h-3 w-3" />
            Open Mentor
          </button>
        </div>
      )}
    </div>
  );
}
