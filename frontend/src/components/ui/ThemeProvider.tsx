"use client";

import { useEffect } from "react";
import { THEME_STORAGE_KEY, useThemeStore } from "@/store/useThemeStore";

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const initTheme = useThemeStore((s) => s.initTheme);
  const setTheme = useThemeStore((s) => s.setTheme);

  useEffect(() => {
    initTheme();

    const mq = window.matchMedia?.("(prefers-color-scheme: light)");
    if (!mq) return;

    const handleChange = (ev: MediaQueryListEvent) => {
      try {
        const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
        if (saved === "light" || saved === "dark") return;
      } catch {
        // Ignore storage errors
      }
      setTheme(ev.matches ? "light" : "dark");
    };

    mq.addEventListener("change", handleChange);
    return () => mq.removeEventListener("change", handleChange);
  }, [initTheme, setTheme]);

  return <>{children}</>;
}
