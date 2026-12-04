"use client";

import { useCallback, useEffect, useRef, useState } from "react";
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

export function FloatingVideoPlayer() {
  const conceptData = useWorkspaceStore((s) => s.conceptData);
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

  // YouTube enablejsapi timestamp handshake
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
          typeof parsed.info.currentTime === "number"
        ) {
          setVideoTimestampSec(parsed.info.currentTime);
        }
      } catch {
        // Ignore unrelated postMessage payloads
      }
    };

    window.addEventListener("message", handleMessage);

    const sendHandshake = () => {
      const win = iframeRef.current?.contentWindow;
      if (!win) return;
      win.postMessage(
        JSON.stringify({ event: "listening" }),
        "https://www.youtube.com",
      );
      win.postMessage(
        JSON.stringify({ event: "command", func: "getCurrentTime", args: [] }),
        "https://www.youtube.com",
      );
    };

    const interval = window.setInterval(sendHandshake, 3000);
    return () => {
      window.removeEventListener("message", handleMessage);
      window.clearInterval(interval);
    };
  }, [videoId, setVideoTimestampSec]);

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

  return (
    <div
      style={{
        left: `${pos.x}px`,
        top: `${pos.y}px`,
        width: isMinimized ? "270px" : `${size.width}px`,
        height: isMinimized ? "auto" : `${size.height}px`,
      }}
      className="fixed z-40 flex flex-col overflow-hidden rounded-xl border border-[#2A2D36] bg-[#16181D] shadow-[0_16px_40px_rgba(20,21,24,0.28)]"
    >
      {/* Top Drag Header Bar */}
      <div
        onMouseDown={startDrag}
        className="flex shrink-0 cursor-grab select-none items-center justify-between border-b border-[#2A2D36] bg-[#16181D] px-3 py-2 text-white active:cursor-grabbing"
      >
        <div className="flex items-center gap-2">
          <GripHorizontal className="h-4 w-4 text-[#8A8D96]" />
          <span className="text-xs font-semibold">Lecture Video</span>
          <span className="rounded bg-[#272A34] px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-[#F7F6F2]">
            {formatMMSS(videoTimestampSec)}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {!isMinimized && (
            <button
              type="button"
              onClick={() => setShowUrlBar((prev) => !prev)}
              className="rounded bg-[#272A34] px-2 py-0.5 text-[11px] font-medium text-white transition-colors hover:bg-[#343846]"
            >
              Change URL
            </button>
          )}
          {hasAnyVideo && !isMinimized && (
            <button
              type="button"
              disabled={isUpdatingVideo}
              onClick={() => void clearConceptVideo()}
              title="Remove video"
              className="rounded bg-[#272A34] p-1 text-[#8A8D96] transition-colors hover:text-[#FECDD3]"
            >
              <Trash2 className="h-3 w-3" />
            </button>
          )}
          <button
            type="button"
            onClick={() => setIsMinimized((prev) => !prev)}
            title={isMinimized ? "Restore video window" : "Minimize to pill"}
            className="rounded bg-[#272A34] p-1 text-white transition-colors hover:bg-[#343846]"
          >
            {isMinimized ? (
              <Maximize2 className="h-3 w-3" />
            ) : (
              <Minimize2 className="h-3 w-3" />
            )}
          </button>
          <button
            type="button"
            onClick={() => setVideoPipOpen(false)}
            title="Close floating video"
            className="rounded bg-[#272A34] p-1 text-white transition-colors hover:bg-[#BE123C]"
          >
            <X className="h-3 w-3" />
          </button>
        </div>
      </div>

      {/* Body (Hidden when minimized) */}
      {!isMinimized && (
        <div className="relative flex min-h-0 flex-1 flex-col bg-[#111317]">
          {/* Inline URL / Upload Bar */}
          {(showUrlBar || !hasAnyVideo) && (
            <div className="shrink-0 space-y-2 border-b border-[#2A2D36] bg-[#16181D] p-3">
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setPickerTab("youtube")}
                  className={`inline-flex items-center gap-1 rounded px-2 py-1 text-[11px] font-semibold ${
                    pickerTab === "youtube"
                      ? "bg-[#272A34] text-white"
                      : "text-[#8A8D96] hover:text-white"
                  }`}
                >
                  <Link2 className="h-3 w-3" />
                  YouTube URL
                </button>
                <button
                  type="button"
                  onClick={() => setPickerTab("upload")}
                  className={`inline-flex items-center gap-1 rounded px-2 py-1 text-[11px] font-semibold ${
                    pickerTab === "upload"
                      ? "bg-[#272A34] text-white"
                      : "text-[#8A8D96] hover:text-white"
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
                    className="flex-1 rounded border border-[#2A2D36] bg-[#111317] px-2.5 py-1 text-xs text-white placeholder:text-[#8A8D96] focus:border-[#E04F33] focus:outline-none"
                  />
                  <button
                    type="button"
                    disabled={isUpdatingVideo || !ytUrl.trim()}
                    onClick={() => void handleSaveYoutube()}
                    className="rounded bg-[#E04F33] px-3 py-1 text-xs font-semibold text-white hover:bg-[#C94126] disabled:opacity-50"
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
                    className="flex-1 text-[11px] text-[#8A8D96] file:mr-2 file:rounded file:border-0 file:bg-[#272A34] file:px-2 file:py-1 file:text-[11px] file:font-semibold file:text-white"
                  />
                  <button
                    type="button"
                    disabled={isUpdatingVideo || !selectedFile}
                    onClick={() => void handleUploadFile()}
                    className="rounded bg-[#E04F33] px-3 py-1 text-xs font-semibold text-white hover:bg-[#C94126] disabled:opacity-50"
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
                src={resolveAssetUrl(localVideoUrl)}
                controls
                onTimeUpdate={(e) =>
                  setVideoTimestampSec(e.currentTarget.currentTime)
                }
                className="h-full w-full bg-[#111317] object-contain"
              />
            ) : videoId ? (
              <iframe
                ref={iframeRef}
                className="h-full w-full"
                src={`https://www.youtube.com/embed/${videoId}?enablejsapi=1&rel=0`}
                title={conceptData?.video_title ?? "Lecture Video"}
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                allowFullScreen
              />
            ) : (
              <div className="flex h-full flex-col items-center justify-center gap-2 p-4 text-center text-[#8A8D96]">
                <PlaySquare className="h-7 w-7" />
                <p className="text-xs">
                  Paste a YouTube lecture URL above to watch while coding.
                </p>
              </div>
            )}
          </div>

          {/* Bottom-Right Corner Resize Grip Handle */}
          <div
            onMouseDown={startResize}
            title="Drag to resize"
            className="absolute bottom-0 right-0 z-10 flex h-5 w-5 cursor-nwse-resize items-end justify-end p-1 text-[#8A8D96] hover:text-white"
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
      )}
    </div>
  );
}
