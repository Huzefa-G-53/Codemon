"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { Search, X } from "lucide-react";
import { fetchSkillTree } from "@/lib/api";
import { useAuthStore } from "@/store/useAuthStore";
import { useThemeStore } from "@/store/useThemeStore";
import { MOTION_SPRINGS } from "@/components/motion/tokens";
import type { SkillTreeNode } from "@/types/skillTree";

interface PaletteEntry {
  id: string;
  label: string;
  meta: string;
  kind: "route" | "chapter" | "action";
  href?: string;
  slug?: string;
  action?: () => void;
}

function fuzzyScore(query: string, target: string): number {
  if (!query) return 1;
  const q = query.toLowerCase();
  const t = target.toLowerCase();
  if (t.includes(q)) return 100 - t.indexOf(q);
  let qi = 0;
  let score = 0;
  for (let ti = 0; ti < t.length && qi < q.length; ti++) {
    if (t[ti] === q[qi]) {
      score += 4;
      qi++;
    }
  }
  return qi === q.length ? score : 0;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  onFocusConceptSlug?: (slug: string) => void;
}

export function CommandPalette({
  open,
  onClose,
  onFocusConceptSlug,
}: CommandPaletteProps) {
  const router = useRouter();
  const { activeUser, clearActiveUser } = useAuthStore();
  const { theme, toggleTheme } = useThemeStore();

  const [query, setQuery] = useState("");
  const [nodes, setNodes] = useState<SkillTreeNode[]>([]);
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const focusTimer = window.setTimeout(() => {
      setSelectedIndex(0);
      inputRef.current?.focus();
    }, 24);

    if (nodes.length === 0 && activeUser?.id) {
      void fetchSkillTree(activeUser.id)
        .then((tree) => setNodes(tree.nodes))
        .catch(() => {});
    }
    return () => window.clearTimeout(focusTimer);
  }, [open, nodes.length, activeUser?.id]);

  const entries = useMemo<PaletteEntry[]>(() => {
    const routes: PaletteEntry[] = [
      { id: "r-studio", label: "Studio", meta: "Home / Telemetry", kind: "route", href: "/studio" },
      { id: "r-tree", label: "Skill Tree", meta: "22-Node Curriculum Graph", kind: "route", href: "/skill-tree" },
      { id: "r-arena", label: "Boss Arena", meta: "Ranked / Boss / 250 DSA", kind: "route", href: "/arena" },
      { id: "r-analytics", label: "Analytics", meta: "Cognitive Telemetry", kind: "route", href: "/analytics" },
      { id: "r-profile", label: "Learner Profile", meta: "Memory & Account", kind: "route", href: "/profile" },
      { id: "r-landing", label: "Overview", meta: "System Architecture", kind: "route", href: "/landing" },
    ];

    const chapters: PaletteEntry[] = nodes.map((n) => ({
      id: `c-${n.slug}`,
      label: n.title,
      meta: `${Math.round(n.p_mastery * 100)}% BKT · ${n.status}`,
      kind: "chapter",
      href: `/workspace/${n.slug}`,
      slug: n.slug,
    }));

    const actions: PaletteEntry[] = [
      {
        id: "a-theme",
        label: `Switch to ${theme === "dark" ? "Light" : "Dark"} Mode`,
        meta: "Action · Theme",
        kind: "action",
        action: () => toggleTheme(),
      },
      ...(activeUser
        ? [
            {
              id: "a-signout",
              label: "Sign out of session",
              meta: `@${activeUser.username}`,
              kind: "action" as const,
              action: () => {
                clearActiveUser();
                router.push("/login");
              },
            },
          ]
        : []),
    ];

    const all = [...routes, ...chapters, ...actions];
    const q = query.trim();
    if (!q) return all.slice(0, 12);

    return all
      .map((entry) => ({
        entry,
        score: Math.max(
          fuzzyScore(q, entry.label),
          fuzzyScore(q, entry.meta) * 0.6,
        ),
      }))
      .filter((x) => x.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 12)
      .map((x) => x.entry);
  }, [nodes, theme, activeUser, query, toggleTheme, clearActiveUser, router]);

  const safeIndex = Math.min(selectedIndex, Math.max(0, entries.length - 1));

  const execute = (item: PaletteEntry) => {
    onClose();
    setQuery("");
    if (item.action) {
      item.action();
      return;
    }
    if (item.slug && onFocusConceptSlug) {
      onFocusConceptSlug(item.slug);
      return;
    }
    if (item.href) {
      router.push(item.href);
    }
  };

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          role="dialog"
          aria-modal="true"
          aria-label="Command palette — jump to screen, chapter, or action"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.18 }}
          className="fixed inset-0 z-[80] flex items-start justify-center bg-black/72 px-4 pt-[12vh] backdrop-blur-[2px]"
          onClick={onClose}
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: -8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97, y: -6 }}
            transition={MOTION_SPRINGS.palette}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-2xl border border-[var(--border-strong)] bg-[var(--bg-canvas)] text-[var(--fg-primary)]"
          >
            <div className="flex items-center gap-3 border-b border-[var(--border)] px-5 py-4">
              <Search className="h-4 w-4 text-[var(--fg-muted)]" strokeWidth={1.5} />
              <input
                id="command-palette-search"
                name="command_palette_search"
                ref={inputRef}
                type="text"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setSelectedIndex(0);
                }}
                onKeyDown={(e) => {
                  if (e.key === "ArrowDown") {
                    e.preventDefault();
                    setSelectedIndex((i) => Math.min(entries.length - 1, i + 1));
                  } else if (e.key === "ArrowUp") {
                    e.preventDefault();
                    setSelectedIndex((i) => Math.max(0, i - 1));
                  } else if (e.key === "Enter" && entries[safeIndex]) {
                    e.preventDefault();
                    execute(entries[safeIndex]);
                  } else if (e.key === "Escape") {
                    e.preventDefault();
                    onClose();
                  }
                }}
                placeholder="Jump to chapter, screen, or action..."
                className="w-full bg-transparent text-base text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:outline-none"
              />
              <button
                type="button"
                aria-label="Close command palette"
                onClick={onClose}
                className="flex h-8 w-8 cursor-pointer items-center justify-center text-[var(--fg-muted)] transition-colors hover:text-[var(--fg-primary)]"
              >
                <X className="h-4 w-4" strokeWidth={1.5} />
              </button>
            </div>

            <ul className="max-h-[52vh] divide-y divide-[var(--border-subtle)] overflow-y-auto">
              {entries.length === 0 ? (
                <li className="px-5 py-8 text-sm text-[var(--fg-secondary)]">
                  No matching chapters, routes, or actions.
                </li>
              ) : (
                entries.map((item, idx) => {
                  const selected = idx === safeIndex;
                  return (
                    <li key={item.id}>
                      <button
                        type="button"
                        onMouseEnter={() => setSelectedIndex(idx)}
                        onClick={() => execute(item)}
                        className={`flex w-full cursor-pointer items-center justify-between gap-4 px-5 py-3 text-left transition-colors ${
                          selected
                            ? "bg-[var(--bg-elevated)] text-[var(--fg-primary)]"
                            : "text-[var(--fg-secondary)]"
                        }`}
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <span
                            className="h-1.5 w-1.5 shrink-0"
                            style={{
                              backgroundColor: selected
                                ? "var(--accent)"
                                : "transparent",
                            }}
                          />
                          <span className="truncate text-[15px] font-medium">
                            {item.label}
                          </span>
                        </div>
                        <span className="shrink-0 text-[13px] font-medium text-[var(--fg-secondary)]">
                          {item.meta}
                        </span>
                      </button>
                    </li>
                  );
                })
              )}
            </ul>

            <div className="flex items-center justify-between border-t border-[var(--border)] px-5 py-3 text-[13px] text-[var(--fg-secondary)]">
              <span>↑↓ Select · ↵ Execute</span>
              <span>ESC Dismiss</span>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
