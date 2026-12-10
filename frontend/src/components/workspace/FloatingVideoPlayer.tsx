"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  GripHorizontal,
  Link2,
  Maximize2,
  Minimize2,
  PlaySquare,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { resolveAssetUrl } from "@/lib/api";
import { formatMMSS, useWorkspaceStore } from "@/store/useWorkspaceStore";

const MIN_WIDTH = 320;
const MAX_WIDTH = 840;
const MIN_HEIGHT = 210;
const MAX_HEIGHT = 540;
const DEFAULT_WIDTH = 440;
const DEFAULT_HEIGHT = 300;
const VIEWPORT_MARGIN = 12;

function clampPosition(
  x: number,
  y: number,
  width: number,
  height: number,
): { x: number; y: number } {
  if (typeof window === "undefined") return { x, y };
  const maxX = Math.max(VIEWPORT_MARGIN, window.innerWidth - width - VIEWPORT_MARGIN);
  const maxY = Math.max(VIEWPORT_MARGIN, window.innerHeight - height - VIEWPORT_MARGIN);
  return {
    x: Math.min(Math.max(VIEWPORT_MARGIN, x), maxX),
    y: Math.min(Math.max(VIEWPORT_MARGIN, y), maxY),
  };
}

function readSavedYtTimestamp(
  storageKey: string | null,
  videoId: string | null,
): number {
  if (!storageKey || !videoId || typeof window === "undefined") return 0;
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (!raw) return 0;
    const parsed = JSON.parse(raw) as { url?: string; currentTime?: number };
    if (
      parsed &&
      parsed.url === videoId &&
      typeof parsed.currentTime === "number" &&
      Number.isFinite(parsed.currentTime)
    ) {
      return Math.max(0, Math.floor(parsed.currentTime));
    }
  } catch {
    // Ignore storage read errors
  }
  return 0;
}

export function FloatingVideoPlayer() {
  const conceptSlug = useWorkspaceStore((s) => s.conceptSlug);
  const conceptData = useWorkspaceStore((s) => s.conceptData);
  const isVideoPipOpen = useWorkspaceStore((s) => s.isVideoPipOpen);
  const videoTimestampSec = useWorkspaceStore((s) => s.videoTimestampSec);
  const isUpdatingVideo = useWorkspaceStore((s) => s.isUpdatingVideo);

  const setVideoPipOpen = useWorkspaceStore((s) => s.setVideoPipOpen);
  const setVideoTimestampSec = useWorkspaceStore((s) => s.setVideoTimestampSec);
  const attachYoutubeVideo = useWorkspaceStore((s) => s.attachYoutubeVideo);
  const uploadVideoFile = useWorkspaceStore((s) => s.uploadVideoFile);
  const clearConceptVideo = useWorkspaceStore((s) => s.clearConceptVideo);

  const videoId = conceptData?.youtube_video_id ?? null;
  const localVideoUrl = conceptData?.local_video_url ?? null;
  const hasAnyVideo = Boolean(videoId || localVideoUrl);
  const ytStorageKey = conceptSlug ? `codemon:yt_state:${conceptSlug}` : null;

  const [hasEverOpened, setHasEverOpened] = useState(isVideoPipOpen);
  const [pos, setPos] = useState<{ x: number; y: number }>(() => {
    if (typeof window === "undefined") return { x: 24, y: 80 };
    return clampPosition(
      window.innerWidth - 460,
      window.innerHeight - 330,
      DEFAULT_WIDTH,
      DEFAULT_HEIGHT,
    );
  });
  const [size, setSize] = useState<{ width: number; height: number }>({
    width: DEFAULT_WIDTH,
    height: DEFAULT_HEIGHT,
  });
  const [isMinimized, setIsMinimized] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [isResizing, setIsResizing] = useState(false);
  const [showUrlBar, setShowUrlBar] = useState(!hasAnyVideo);
  const [pickerTab, setPickerTab] = useState<"youtube" | "upload">("youtube");
  const [ytUrl, setYtUrl] = useState("");
  const [videoTitleInput, setVideoTitleInput] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const localVideoRef = useRef<HTMLVideoElement | null>(null);
  const lastSavedSecRef = useRef<number>(-1);
  const dragOriginRef = useRef<{
    mouseX: number;
    mouseY: number;
    startX: number;
    startY: number;
  } | null>(null);
  const resizeOriginRef = useRef<{
    mouseX: number;
    mouseY: number;
    startW: number;
    startH: number;
  } | null>(null);

  if (isVideoPipOpen && !hasEverOpened) {
    setHasEverOpened(true);
  }

  const pausePlayer = useCallback(() => {
    iframeRef.current?.contentWindow?.postMessage(
      JSON.stringify({ event: "command", func: "pauseVideo", args: [] }),
      "*",
    );
    localVideoRef.current?.pause();
  }, []);

  // Pause playback immediately whenever the floating window is closed or minimized
  useEffect(() => {
    if (!isVideoPipOpen || isMinimized) {
      pausePlayer();
    }
  }, [isVideoPipOpen, isMinimized, pausePlayer]);

  // Compute embed URL once per (conceptSlug, videoId) with saved start time for cold reloads
  const { embedSrc, initialSavedSec } = useMemo(() => {
    if (!videoId) return { embedSrc: null, initialSavedSec: 0 };
    const saved = readSavedYtTimestamp(ytStorageKey, videoId);
    const params = new URLSearchParams({
      enablejsapi: "1",
      rel: "0",
    });
    if (typeof window !== "undefined" && window.location?.origin) {
      params.set("origin", window.location.origin);
    }
    if (saved > 2) {
      params.set("start", String(saved));
    }
    return {
      embedSrc: `https://www.youtube-nocookie.com/embed/${videoId}?${params.toString()}`,
      initialSavedSec: saved,
    };
  }, [videoId, ytStorageKey]);

  useEffect(() => {
    if (initialSavedSec > 2) {
      setVideoTimestampSec(initialSavedSec);
      lastSavedSecRef.current = initialSavedSec;
    } else {
      lastSavedSecRef.current = -1;
    }
  }, [initialSavedSec, setVideoTimestampSec]);

  // Clamp inside viewport on window resize
  useEffect(() => {
    const handleResize = () => {
      setPos((prev) =>
        clampPosition(
          prev.x,
          prev.y,
          isMinimized ? 260 : size.width,
          isMinimized ? 44 : size.height,
        ),
      );
    };
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, [size.width, size.height, isMinimized]);

  // Dragging & Resizing pointer listeners
  useEffect(() => {
    if (!isDragging && !isResizing) return;

    const handleMouseMove = (e: MouseEvent) => {
      if (isDragging && dragOriginRef.current) {
        const { mouseX, mouseY, startX, startY } = dragOriginRef.current;
        const nextX = startX + (e.clientX - mouseX);
        const nextY = startY + (e.clientY - mouseY);
        setPos(
          clampPosition(
            nextX,
            nextY,
            isMinimized ? 260 : size.width,
            isMinimized ? 44 : size.height,
          ),
        );
      } else if (isResizing && resizeOriginRef.current) {
        const { mouseX, mouseY, startW, startH } = resizeOriginRef.current;
        const nextW = Math.min(
          MAX_WIDTH,
          Math.max(MIN_WIDTH, startW + (e.clientX - mouseX)),
        );
        const nextH = Math.min(
          MAX_HEIGHT,
          Math.max(MIN_HEIGHT, startH + (e.clientY - mouseY)),
        );
        setSize({ width: nextW, height: nextH });
        setPos((prev) => clampPosition(prev.x, prev.y, nextW, nextH));
      }
    };

    const handleMouseUp = () => {
      setIsDragging(false);
      setIsResizing(false);
      dragOriginRef.current = null;
      resizeOriginRef.current = null;
    };

    window.addEventListener("mousemove", handleMouseMove);
    window.addEventListener("mouseup", handleMouseUp);
    return () => {
      window.removeEventListener("mousemove", handleMouseMove);
      window.removeEventListener("mouseup", handleMouseUp);
    };
  }, [isDragging, isResizing, size.width, size.height, isMinimized]);

  const sendListeningHandshake = useCallback(() => {
    const win = iframeRef.current?.contentWindow;
    if (!win) return;
    win.postMessage(JSON.stringify({ event: "listening", id: 1 }), "*");
  }, []);

  // YouTube enablejsapi timestamp listener + localStorage persistence
  useEffect(() => {
    if (!videoId) return;

    const handleMessage = (event: MessageEvent) => {
      if (
        typeof event.origin === "string" &&
        !event.origin.includes("youtube.com") &&
        !event.origin.includes("youtube-nocookie.com")
      ) {
        return;
      }

      try {
        const parsed =
          typeof event.data === "string"
            ? (JSON.parse(event.data) as {
                event?: string;
                info?: { currentTime?: number };
              })
            : (event.data as {
                event?: string;
                info?: { currentTime?: number };
              });

        if (
          parsed &&
          parsed.info &&
          typeof parsed.info.currentTime === "number" &&
          Number.isFinite(parsed.info.currentTime)
        ) {
          const sec = Math.max(0, Math.floor(parsed.info.currentTime));
          setVideoTimestampSec(parsed.info.currentTime);
          if (ytStorageKey && sec !== lastSavedSecRef.current) {
            lastSavedSecRef.current = sec;
            try {
              window.localStorage.setItem(
                ytStorageKey,
                JSON.stringify({ url: videoId, currentTime: sec }),
              );
            } catch {
              // Ignore storage quota / privacy mode errors
            }
          }
        }
      } catch {
        // Ignore unrelated postMessage payloads
      }
    };

    window.addEventListener("message", handleMessage);

    const interval = window.setInterval(sendListeningHandshake, 3000);
    return () => {
      window.removeEventListener("message", handleMessage);
      window.clearInterval(interval);
    };
  }, [videoId, ytStorageKey, setVideoTimestampSec, sendListeningHandshake]);

  const startDrag = useCallback(
    (e: React.MouseEvent) => {
      if ((e.target as HTMLElement).closest("button")) return;
      e.preventDefault();
      dragOriginRef.current = {
        mouseX: e.clientX,
        mouseY: e.clientY,
        startX: pos.x,
        startY: pos.y,
      };
      setIsDragging(true);
    },
    [pos.x, pos.y],
  );

  const startResize = useCallback(
    (e: React.MouseEvent) => {
      e.preventDefault();
      e.stopPropagation();
      resizeOriginRef.current = {
        mouseX: e.clientX,
        mouseY: e.clientY,
        startW: size.width,
        startH: size.height,
      };
      setIsResizing(true);
    },
    [size.width, size.height],
  );

  const handleSaveYoutube = async () => {
    if (!ytUrl.trim() || isUpdatingVideo) return;
    const ok = await attachYoutubeVideo(ytUrl, videoTitleInput);
    if (ok) {
      setShowUrlBar(false);
      setYtUrl("");
      setVideoTitleInput("");
    }
  };

  const handleUploadFile = async () => {
    if (!selectedFile || isUpdatingVideo) return;
    const ok = await uploadVideoFile(selectedFile, videoTitleInput);
    if (ok) {
      setShowUrlBar(false);
      setSelectedFile(null);
      setVideoTitleInput("");
    }
  };

  const handleClearVideo = async () => {
    pausePlayer();
    if (ytStorageKey && typeof window !== "undefined") {
      try {
        window.localStorage.removeItem(ytStorageKey);
      } catch {
        // Ignore storage errors
      }
    }
    lastSavedSecRef.current = -1;
    await clearConceptVideo();
  };

  if (!isVideoPipOpen && (!hasEverOpened || !hasAnyVideo)) {
    return null;
  }

  return (
    <div
      aria-hidden={!isVideoPipOpen}
      style={{
        left: `${pos.x}px`,
        top: `${pos.y}px`,
        width: isMinimized ? "270px" : `${size.width}px`,
        height: isMinimized ? "auto" : `${size.height}px`,
      }}
      className={`fixed flex flex-col overflow-hidden rounded-[2px] border border-[var(--border-strong)] bg-[var(--bg-surface)] ${
        isVideoPipOpen
          ? "z-40 opacity-100"
          : "invisible pointer-events-none opacity-0 -z-10"
      }`}
    >
      {/* Top Drag Header Bar */}
      <div
        onMouseDown={startDrag}
        className="flex shrink-0 cursor-grab select-none items-center justify-between border-b border-[var(--border)] bg-[var(--bg-surface)] px-3 py-2 text-[var(--text-primary)] active:cursor-grabbing"
      >
        <div className="flex items-center gap-2">
          <GripHorizontal className="h-4 w-4 text-[var(--fg-secondary)]" />
          <span className="text-xs font-medium text-[var(--fg-primary)]">
            Lecture Video
          </span>
          <span className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-1.5 py-0.5 text-xs font-medium tabular-nums text-[var(--fg-primary)]">
            {formatMMSS(videoTimestampSec)}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {!isMinimized && (
            <button
              type="button"
              onClick={() => setShowUrlBar((prev) => !prev)}
              className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] px-2 py-0.5 text-xs font-medium text-[var(--fg-primary)] transition-colors hover:border-[var(--border-strong)]"
            >
              Source
            </button>
          )}
          {hasAnyVideo && !isMinimized && (
            <button
              type="button"
              disabled={isUpdatingVideo}
              onClick={() => void handleClearVideo()}
              title="Remove video"
              className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] p-1 text-[var(--text-muted)] transition-colors hover:text-[var(--status-err)]"
            >
              <Trash2 className="h-3 w-3" />
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              if (!isMinimized) pausePlayer();
              setIsMinimized((prev) => !prev);
            }}
            title={isMinimized ? "Restore video window" : "Minimize to pill"}
            className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] p-1 text-[var(--text-primary)] transition-colors hover:border-[var(--border-strong)]"
          >
            {isMinimized ? (
              <Maximize2 className="h-3 w-3" />
            ) : (
              <Minimize2 className="h-3 w-3" />
            )}
          </button>
          <button
            type="button"
            onClick={() => {
              pausePlayer();
              setVideoPipOpen(false);
            }}
            title="Close floating video"
            className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-2)] p-1 text-[var(--text-primary)] transition-colors hover:border-[var(--status-err)] hover:text-[var(--status-err)]"
          >
            <X className="h-3 w-3" />
          </button>
        </div>
      </div>

      {/* Body (kept mounted when minimized via CSS visibility so iframe never resets to 0:00) */}
      <div
        aria-hidden={isMinimized}
        className={
          isMinimized
            ? "invisible pointer-events-none absolute inset-0 -z-10 flex flex-col bg-[var(--bg-canvas)] opacity-0"
            : "relative flex min-h-0 flex-1 flex-col bg-[var(--bg-canvas)]"
        }
      >
          {/* Inline URL / Upload Bar */}
          {(showUrlBar || !hasAnyVideo) && (
            <div className="shrink-0 space-y-2 border-b border-[var(--border)] bg-[var(--bg-surface)] p-3">
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setPickerTab("youtube")}
                  className={`inline-flex items-center gap-1 rounded-[2px] border px-2.5 py-1 text-xs font-medium ${
                    pickerTab === "youtube"
                      ? "border-[var(--border-strong)] bg-[var(--bg-surface-2)] text-[var(--fg-primary)]"
                      : "border-transparent text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                  }`}
                >
                  <Link2 className="h-3 w-3" />
                  YouTube URL
                </button>
                <button
                  type="button"
                  onClick={() => setPickerTab("upload")}
                  className={`inline-flex items-center gap-1 rounded-[2px] border px-2.5 py-1 text-xs font-medium ${
                    pickerTab === "upload"
                      ? "border-[var(--border-strong)] bg-[var(--bg-surface-2)] text-[var(--fg-primary)]"
                      : "border-transparent text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                  }`}
                >
                  <Upload className="h-3 w-3" />
                  Upload File
                </button>
              </div>

              {pickerTab === "youtube" ? (
                <div className="flex gap-1.5">
                  <input
                    type="text"
                    value={ytUrl}
                    onChange={(e) => setYtUrl(e.target.value)}
                    placeholder="Paste YouTube URL or 11-char ID..."
                    className="flex-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-2.5 py-1 font-mono text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent)] focus:outline-none"
                  />
                  <button
                    type="button"
                    disabled={isUpdatingVideo || !ytUrl.trim()}
                    onClick={() => void handleSaveYoutube()}
                    className="rounded-[2px] bg-[var(--accent)] px-3 py-1 font-mono text-xs uppercase tracking-[0.08em] text-[var(--bg-canvas)] hover:opacity-90 disabled:opacity-50"
                  >
                    {isUpdatingVideo ? "Saving..." : "Load"}
                  </button>
                </div>
              ) : (
                <div className="flex items-center gap-1.5">
                  <input
                    type="file"
                    accept="video/mp4,video/webm,video/ogg,video/quicktime,.mp4,.webm,.mov,.mkv"
                    onChange={(e) =>
                      setSelectedFile(e.target.files?.[0] ?? null)
                    }
                    className="flex-1 font-mono text-[13px] text-[var(--text-muted)] file:mr-2 file:rounded-[2px] file:border file:border-[var(--border)] file:bg-[var(--bg-surface-2)] file:px-2 file:py-1 file:font-mono file:text-xs file:uppercase file:text-[var(--text-primary)]"
                  />
                  <button
                    type="button"
                    disabled={isUpdatingVideo || !selectedFile}
                    onClick={() => void handleUploadFile()}
                    className="rounded-[2px] bg-[var(--accent)] px-3 py-1 font-mono text-xs uppercase tracking-[0.08em] text-[var(--bg-canvas)] hover:opacity-90 disabled:opacity-50"
                  >
                    {isUpdatingVideo ? "..." : "Upload"}
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Video Viewport */}
          <div
            className={`relative min-h-0 flex-1 ${
              isDragging || isResizing ? "pointer-events-none" : ""
            }`}
          >
            {localVideoUrl ? (
              <video
                key={localVideoUrl}
                ref={localVideoRef}
                src={resolveAssetUrl(localVideoUrl)}
                controls
                onTimeUpdate={(e) =>
                  setVideoTimestampSec(e.currentTarget.currentTime)
                }
                className="h-full w-full bg-[var(--bg-canvas)] object-contain"
              />
            ) : videoId && embedSrc ? (
              <iframe
                key={videoId}
                ref={iframeRef}
                onLoad={sendListeningHandshake}
                className="h-full w-full"
                src={embedSrc}
                title={conceptData?.video_title ?? "Lecture Video"}
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                allowFullScreen
              />
            ) : (
              <div className="flex h-full flex-col items-center justify-center gap-2 p-4 text-center text-[var(--text-muted)]">
                <PlaySquare className="h-7 w-7" />
                <p className="font-mono text-[13px]">
                  Paste a YouTube lecture URL above to watch while coding.
                </p>
              </div>
            )}
          </div>

          {/* Bottom-Right Corner Resize Grip Handle */}
          <div
            onMouseDown={startResize}
            title="Drag to resize"
            className="absolute bottom-0 right-0 z-10 flex h-5 w-5 cursor-nwse-resize items-end justify-end p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)]"
          >
            <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
              <path
                d="M9 1L1 9M9 5L5 9"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
              />
            </svg>
          </div>
      </div>
    </div>
  );
}
