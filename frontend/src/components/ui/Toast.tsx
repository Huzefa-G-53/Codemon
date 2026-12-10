"use client";

import { create } from "zustand";
import { X } from "lucide-react";

export type ToastTone = "neutral" | "success" | "danger" | "warning";

interface ToastItem {
  id: string;
  title: string;
  description?: string;
  tone: ToastTone;
}

interface ToastStore {
  toasts: ToastItem[];
  push: (toast: Omit<ToastItem, "id">) => void;
  dismiss: (id: string) => void;
}

export const useToastStore = create<ToastStore>((set) => ({
  toasts: [],
  push: (toast) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    set((state) => ({ toasts: [...state.toasts.slice(-3), { ...toast, id }] }));
    window.setTimeout(() => {
      set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) }));
    }, 4200);
  },
  dismiss: (id) =>
    set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) })),
}));

export function pushToast(
  title: string,
  description?: string,
  tone: ToastTone = "neutral",
) {
  useToastStore.getState().push({ title, description, tone });
}

export function ToastViewport() {
  const { toasts, dismiss } = useToastStore();

  if (toasts.length === 0) return null;

  return (
    <div
      aria-live="polite"
      className="pointer-events-none fixed right-5 bottom-16 z-50 flex w-full max-w-sm flex-col gap-2 md:bottom-5"
    >
      {toasts.map((t) => {
        const indicator =
          t.tone === "danger"
            ? "var(--danger)"
            : t.tone === "success" || t.tone === "warning"
              ? "var(--accent)"
              : "var(--fg-primary)";
        return (
          <div
            key={t.id}
            role="status"
            className="pointer-events-auto flex items-start justify-between gap-3 border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-4 py-3 text-[var(--fg-primary)]"
          >
            <div className="flex items-start gap-2.5">
              <span
                className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full"
                style={{ backgroundColor: indicator }}
              />
              <div>
                <p className="text-sm font-medium">{t.title}</p>
                {t.description && (
                  <p className="mt-0.5 text-[13px] text-[var(--fg-secondary)]">
                    {t.description}
                  </p>
                )}
              </div>
            </div>
            <button
              type="button"
              onClick={() => dismiss(t.id)}
              aria-label="Dismiss notification"
              className="cursor-pointer p-0.5 text-[var(--fg-muted)] hover:text-[var(--fg-primary)]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
