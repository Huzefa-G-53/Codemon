"use client";

import { create } from "zustand";

export type ThemeMode = "dark" | "light";

export const THEME_STORAGE_KEY = "codemon:theme";

interface ThemeOrigin {
  clientX: number;
  clientY: number;
}

interface ThemeStoreState {
  theme: ThemeMode;
  hydrated: boolean;
  initTheme: () => void;
  setTheme: (theme: ThemeMode) => void;
  toggleTheme: (origin?: ThemeOrigin) => void;
}

function applyThemeAttr(theme: ThemeMode) {
  if (typeof document === "undefined") return;
  document.documentElement.setAttribute("data-theme", theme);
  document.documentElement.style.colorScheme = theme;
}

function persistTheme(theme: ThemeMode) {
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // Ignore storage errors
  }
}

export const useThemeStore = create<ThemeStoreState>((set, get) => ({
  theme: "dark",
  hydrated: false,

  initTheme: () => {
    if (typeof window === "undefined") return;
    let resolved: ThemeMode = "dark";
    try {
      const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
      if (saved === "light" || saved === "dark") {
        resolved = saved;
      } else if (
        window.matchMedia &&
        window.matchMedia("(prefers-color-scheme: light)").matches
      ) {
        resolved = "light";
      }
    } catch {
      resolved = "dark";
    }
    applyThemeAttr(resolved);
    set({ theme: resolved, hydrated: true });
  },

  setTheme: (theme: ThemeMode) => {
    applyThemeAttr(theme);
    persistTheme(theme);
    set({ theme, hydrated: true });
  },

  toggleTheme: (origin?: ThemeOrigin) => {
    const next: ThemeMode = get().theme === "dark" ? "light" : "dark";
    if (typeof document === "undefined" || typeof window === "undefined") {
      get().setTheme(next);
      return;
    }

    const reducedMotion = window.matchMedia?.(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    const docWithTransition = document as Document & {
      startViewTransition?: (cb: () => void) => {
        ready: Promise<void>;
        finished: Promise<void>;
      };
    };

    if (reducedMotion || typeof docWithTransition.startViewTransition !== "function") {
      get().setTheme(next);
      return;
    }

    const x = origin?.clientX ?? window.innerWidth - 64;
    const y = origin?.clientY ?? 28;
    const maxRadius = Math.hypot(
      Math.max(x, window.innerWidth - x),
      Math.max(y, window.innerHeight - y),
    );

    document.documentElement.classList.add("theme-transitioning");
    const transition = docWithTransition.startViewTransition(() => {
      applyThemeAttr(next);
      persistTheme(next);
      set({ theme: next, hydrated: true });
    });

    transition.ready
      .then(() => {
        document.documentElement.animate(
          {
            clipPath: [
              `circle(0px at ${x}px ${y}px)`,
              `circle(${maxRadius}px at ${x}px ${y}px)`,
            ],
          },
          {
            duration: 520,
            easing: "cubic-bezier(0.16, 1, 0.3, 1)",
            pseudoElement: "::view-transition-new(root)",
          },
        );
      })
      .catch(() => {
        // Fallback already applied inside callback
      });

    transition.finished
      .finally(() => {
        document.documentElement.classList.remove("theme-transitioning");
      })
      .catch(() => {});
  },
}));
