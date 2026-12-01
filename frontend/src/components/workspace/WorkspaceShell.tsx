"use client";

import { useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import { AlertTriangle, Loader2, X } from "lucide-react";
import { EditorConsolePane } from "@/components/workspace/EditorConsolePane";
import { LectureProblemPane } from "@/components/workspace/LectureProblemPane";
import { MentorChatPane } from "@/components/workspace/MentorChatPane";
import {
  type LayoutPreset,
  WorkspaceHeader,
} from "@/components/workspace/WorkspaceHeader";
import { useWorkspaceStore } from "@/store/useWorkspaceStore";

export function WorkspaceShell() {
  const params = useParams<{ slug: string }>();
  const slug = typeof params?.slug === "string" ? params.slug : "";

  const initWorkspace = useWorkspaceStore((s) => s.initWorkspace);
  const isLoadingConcept = useWorkspaceStore((s) => s.isLoadingConcept);
  const errorBanner = useWorkspaceStore((s) => s.errorBanner);
  const clearErrorBanner = useWorkspaceStore((s) => s.clearErrorBanner);

  const [layoutPreset, setLayoutPreset] = useState<LayoutPreset>("three-pane");
  const [pane1Pct, setPane1Pct] = useState(28);
  const [pane2Pct, setPane2Pct] = useState(44);
  const [focusEditorPct, setFocusEditorPct] = useState(62);
  const [draggingDivider, setDraggingDivider] = useState<
    "left" | "right" | "focus" | null
  >(null);

  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (slug) {
      void initWorkspace(slug);
    }
  }, [slug, initWorkspace]);

  useEffect(() => {
    if (!draggingDivider) return;

    const handleMouseMove = (event: MouseEvent) => {
      const container = containerRef.current;
      if (!container) return;

      const rect = container.getBoundingClientRect();
      if (rect.width <= 0) return;

      const relPct = ((event.clientX - rect.left) / rect.width) * 100;

      if (draggingDivider === "focus") {
        const clamped = Math.min(78, Math.max(35, relPct));
        setFocusEditorPct(clamped);
        return;
      }

      if (draggingDivider === "left") {
        const maxPane1 = 100 - (100 - pane1Pct - pane2Pct) - 22;
        const nextPane1 = Math.min(Math.max(18, relPct), Math.max(18, maxPane1));
        const delta = nextPane1 - pane1Pct;
        const nextPane2 = pane2Pct - delta;
        if (nextPane2 >= 22) {
          setPane1Pct(nextPane1);
          setPane2Pct(nextPane2);
        }
        return;
      }

      if (draggingDivider === "right") {
        const minRightEdge = pane1Pct + 22;
        const maxRightEdge = 82;
        const rightEdge = Math.min(maxRightEdge, Math.max(minRightEdge, relPct));
        setPane2Pct(rightEdge - pane1Pct);
      }
    };

    const handleMouseUp = () => {
      setDraggingDivider(null);
    };

    window.addEventListener("mousemove", handleMouseMove);
    window.addEventListener("mouseup", handleMouseUp);
    return () => {
      window.removeEventListener("mousemove", handleMouseMove);
      window.removeEventListener("mouseup", handleMouseUp);
    };
  }, [draggingDivider, pane1Pct, pane2Pct]);

  const pane3Pct = Math.max(18, 100 - pane1Pct - pane2Pct);

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-slate-950 text-slate-100">
      <WorkspaceHeader
        layoutPreset={layoutPreset}
        onChangeLayoutPreset={setLayoutPreset}
      />

      {errorBanner && (
        <div className="flex items-center justify-between gap-3 border-b border-rose-500/30 bg-rose-950/60 px-4 py-2 text-xs text-rose-200">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
            <span>{errorBanner}</span>
          </div>
          <button
            type="button"
            onClick={clearErrorBanner}
            className="rounded p-1 text-rose-300 transition hover:bg-rose-900/60 hover:text-white"
            aria-label="Dismiss error"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {isLoadingConcept ? (
        <main className="flex flex-1 items-center justify-center">
          <div className="flex items-center gap-2.5 text-sm text-slate-400">
            <Loader2 className="h-5 w-5 animate-spin text-indigo-400" />
            Loading cognitive workspace...
          </div>
        </main>
      ) : (
        <main
          ref={containerRef}
          className={`relative flex flex-1 overflow-hidden ${
            draggingDivider ? "select-none" : ""
          }`}
        >
          {draggingDivider && (
            <div className="fixed inset-0 z-50 cursor-col-resize" />
          )}

          {layoutPreset === "three-pane" ? (
            <>
              <div
                className="h-full overflow-hidden"
                style={{ width: `${pane1Pct}%` }}
              >
                <LectureProblemPane />
              </div>

              <div
                role="separator"
                aria-orientation="vertical"
                onMouseDown={() => setDraggingDivider("left")}
                className="w-1.5 shrink-0 cursor-col-resize bg-slate-900 transition hover:bg-indigo-500/70"
              />

              <div
                className="h-full overflow-hidden"
                style={{ width: `${pane2Pct}%` }}
              >
                <EditorConsolePane />
              </div>

              <div
                role="separator"
                aria-orientation="vertical"
                onMouseDown={() => setDraggingDivider("right")}
                className="w-1.5 shrink-0 cursor-col-resize bg-slate-900 transition hover:bg-indigo-500/70"
              />

              <div
                className="h-full overflow-hidden"
                style={{ width: `${pane3Pct}%` }}
              >
                <MentorChatPane />
              </div>
            </>
          ) : (
            <>
              <div
                className="h-full overflow-hidden"
                style={{ width: `${focusEditorPct}%` }}
              >
                <EditorConsolePane />
              </div>

              <div
                role="separator"
                aria-orientation="vertical"
                onMouseDown={() => setDraggingDivider("focus")}
                className="w-1.5 shrink-0 cursor-col-resize bg-slate-900 transition hover:bg-indigo-500/70"
              />

              <div
                className="h-full overflow-hidden"
                style={{ width: `${100 - focusEditorPct}%` }}
              >
                <MentorChatPane />
              </div>
            </>
          )}
        </main>
      )}
    </div>
  );
}
