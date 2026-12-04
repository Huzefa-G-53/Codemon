"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import {
  ArrowRight,
  Command,
  GitBranch,
  Home,
  Loader2,
  Lock,
  Search,
  Swords,
  X,
} from "lucide-react";
import { fetchDemoUser, fetchSkillTree } from "@/lib/api";
import type { SkillTreeNode } from "@/types/skillTree";

interface AppNavbarProps {
  sandboxReady?: boolean | null;
  username?: string | null;
  eloRating?: number | null;
  concepts?: SkillTreeNode[] | null;
}

const STATIC_ROUTE_ITEMS = [
  { href: "/", label: "Studio Launchpad", tag: "PAGE", icon: Home, locked: false },
  {
    href: "/skill-tree",
    label: "Constellation Skill Tree",
    tag: "PAGE",
    icon: GitBranch,
    locked: false,
  },
  {
    href: "/arena",
    label: "Dark Obsidian Boss Arena",
    tag: "PAGE",
    icon: Swords,
    locked: false,
  },
];

export function AppNavbar({
  sandboxReady = null,
  username = null,
  eloRating = null,
  concepts = null,
}: AppNavbarProps) {
  const pathname = usePathname();
  const router = useRouter();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [fetchedConcepts, setFetchedConcepts] = useState<SkillTreeNode[] | null>(
    null,
  );

  const loadingConcepts = paletteOpen && !concepts && fetchedConcepts === null;

  const isStudio = pathname === "/" || pathname.startsWith("/studio");
  const isSkillTree = pathname.startsWith("/skill-tree");
  const isArena = pathname.startsWith("/arena");

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
      } else if (e.key === "Escape") {
        setPaletteOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  // Lazily fetch concept nodes from backend when opening ⌘K if not passed via props
  useEffect(() => {
    if (!paletteOpen || concepts || fetchedConcepts !== null) return;
    let active = true;
    fetchDemoUser()
      .then((u) => fetchSkillTree(u.id))
      .then((tree) => {
        if (active) setFetchedConcepts(tree.nodes);
      })
      .catch(() => {
        if (active) setFetchedConcepts([]);
      });
    return () => {
      active = false;
    };
  }, [paletteOpen, concepts, fetchedConcepts]);

  const allItems = useMemo(() => {
    const activeConcepts = concepts ?? fetchedConcepts ?? [];
    const sorted = [...activeConcepts].sort(
      (a, b) => a.difficulty_tier - b.difficulty_tier || a.title.localeCompare(b.title),
    );
    const dynamicItems = sorted.map((node) => ({
      href:
        node.status === "LOCKED"
          ? "/skill-tree"
          : `/workspace/${node.slug}?stage=learn`,
      label: node.title,
      tag: `T${node.difficulty_tier} · ${node.status}`,
      icon: node.status === "LOCKED" ? Lock : ArrowRight,
      locked: node.status === "LOCKED",
    }));
    return [...STATIC_ROUTE_ITEMS, ...dynamicItems];
  }, [concepts, fetchedConcepts]);

  const filteredItems = allItems.filter((item) =>
    item.label.toLowerCase().includes(query.trim().toLowerCase()),
  );

  const dotClass =
    sandboxReady === null
      ? "animate-pulse bg-[#646770]"
      : sandboxReady
        ? "animate-pulse bg-[#15803D]"
        : "bg-[#B45309]";

  return (
    <>
      <header
        className={`sticky top-0 z-30 h-14 border-b backdrop-blur-md transition-colors ${
          isArena
            ? "border-[#272E42] bg-[#0C0E14]/85 text-[#F8FAFC]"
            : "border-[#E2DFD7] bg-[#F7F6F2]/85 text-[#141518]"
        }`}
      >
        <div className="mx-auto flex h-full max-w-[1220px] items-center justify-between gap-3 px-4 sm:px-6">
          {/* Left: Geometric Codemon Brand Mark */}
          <Link href="/" className="flex items-center gap-2.5">
            <svg
              width="28"
              height="28"
              viewBox="0 0 28 28"
              fill="none"
              xmlns="http://www.w3.org/2000/svg"
              aria-hidden="true"
            >
              <rect
                x="1.5"
                y="1.5"
                width="25"
                height="25"
                rx="6"
                fill={isArena ? "#141822" : "#141518"}
                stroke={isArena ? "#F59E0B" : "#141518"}
                strokeWidth="1.5"
              />
              <path
                d="M10 9.5L6.5 14L10 18.5"
                stroke="#F7F6F2"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <path
                d="M18 9.5L21.5 14L18 18.5"
                stroke="#E04F33"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <circle cx="14" cy="14" r="1.8" fill="#E04F33" />
            </svg>
            <span className="text-lg font-extrabold tracking-tight">
              Codemon
            </span>
          </Link>

          {/* Center: Shared-Element Pill Navigation */}
          <nav aria-label="Primary navigation" className="flex items-center gap-1">
            {[
              { href: "/", label: "Studio", active: isStudio },
              { href: "/skill-tree", label: "Skill Tree", active: isSkillTree },
              { href: "/arena", label: "Boss Arena", active: isArena },
            ].map((item) => (
              <Link
                key={item.href}
                href={item.href}
                className={`relative rounded-lg px-3 py-1.5 text-xs transition-colors ${
                  item.active
                    ? isArena
                      ? "font-semibold text-[#0C0E14]"
                      : "font-semibold text-white"
                    : isArena
                      ? "font-medium text-[#94A3B8] hover:text-white"
                      : "font-medium text-[#52555E] hover:text-[#141518]"
                }`}
              >
                {item.active && (
                  <motion.span
                    layoutId="navbar-active-pill"
                    transition={{ type: "spring", stiffness: 420, damping: 32 }}
                    className={`absolute inset-0 z-0 rounded-lg ${
                      isArena ? "bg-[#F59E0B]" : "bg-[#141518]"
                    }`}
                  />
                )}
                <span className="relative z-10">{item.label}</span>
              </Link>
            ))}
          </nav>

          {/* Right: Quick Jump Trigger + Sandbox + Learner Elo Badge */}
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              aria-label="Open quick jump palette"
              className={`hidden cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1 font-mono text-[11px] font-medium transition-colors md:inline-flex ${
                isArena
                  ? "border-[#272E42] bg-[#141822] text-[#94A3B8] hover:border-[#3B4664] hover:text-white"
                  : "border-[#E2DFD7] bg-white text-[#52555E] hover:border-[#CFCBC0] hover:text-[#141518]"
              }`}
            >
              <Search className="h-3 w-3" />
              <span>Jump</span>
              <kbd className="inline-flex items-center gap-0.5 rounded border border-current/20 px-1 text-[10px]">
                <Command className="h-2.5 w-2.5" />K
              </kbd>
            </button>

            <div
              aria-label={
                sandboxReady === null
                  ? "Checking sandbox status"
                  : sandboxReady
                    ? "Sandbox Ready"
                    : "Sandbox Degraded"
              }
              className={`inline-flex items-center gap-2 rounded-full border px-2.5 py-1 font-mono text-xs sm:px-3 ${
                isArena
                  ? "border-[#272E42] bg-[#141822] text-[#F8FAFC]"
                  : "border-[#E2DFD7] bg-white text-[#141518]"
              }`}
            >
              <span className={`h-2 w-2 rounded-full ${dotClass}`} />
              <span className="hidden lg:inline">
                {sandboxReady === null
                  ? "Checking..."
                  : sandboxReady
                    ? "Sandbox Ready"
                    : "Sandbox Degraded"}
              </span>
            </div>

            <div
              className={`flex min-h-[28px] items-center rounded-full border px-3 py-1 font-mono text-xs font-medium tabular-nums ${
                isArena
                  ? "border-[#272E42] bg-[#141822] text-[#F8FAFC]"
                  : "border-[#E2DFD7] bg-white text-[#141518]"
              }`}
            >
              {username ? (
                `@${username} · Elo ${eloRating ?? "—"}`
              ) : (
                <span
                  className={`inline-block h-3.5 w-28 animate-pulse rounded ${
                    isArena ? "bg-[#272E42]" : "bg-[#E2DFD7]"
                  }`}
                  aria-label="Loading learner profile"
                />
              )}
            </div>
          </div>
        </div>
      </header>

      {/* Dynamic Command Palette Quick Jump */}
      <AnimatePresence>
        {paletteOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setPaletteOpen(false)}
            className="fixed inset-0 z-50 flex items-start justify-center bg-black/55 px-4 pt-24 backdrop-blur-xs"
          >
            <motion.div
              role="dialog"
              aria-modal="true"
              aria-label="Quick jump navigation"
              initial={{ opacity: 0, y: -12, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: -8, scale: 0.98 }}
              onClick={(e) => e.stopPropagation()}
              className="w-full max-w-lg overflow-hidden rounded-2xl border border-[#E2DFD7] bg-white text-[#141518] shadow-2xl"
            >
              <div className="flex items-center gap-2.5 border-b border-[#E2DFD7] px-4 py-3">
                <Search className="h-4 w-4 text-[#52555E]" />
                <input
                  type="text"
                  autoFocus
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Jump to Studio, Skill Tree, Arena, or any concept..."
                  className="flex-1 bg-transparent text-sm text-[#141518] placeholder:text-[#5F626B] focus:outline-none"
                />
                {loadingConcepts && (
                  <Loader2 className="h-4 w-4 animate-spin text-[#52555E]" />
                )}
                <button
                  type="button"
                  onClick={() => setPaletteOpen(false)}
                  aria-label="Close quick jump"
                  className="cursor-pointer rounded-md p-1 text-[#52555E] hover:bg-[#F1EFEA] hover:text-[#141518]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <div className="max-h-80 overflow-y-auto p-2">
                {filteredItems.length === 0 ? (
                  <div className="px-3 py-6 text-center text-xs text-[#52555E]">
                    No matching chapters or routes.
                  </div>
                ) : (
                  filteredItems.map((item) => {
                    const Icon = item.icon;
                    return (
                      <button
                        key={`${item.href}-${item.label}`}
                        type="button"
                        onClick={() => {
                          setPaletteOpen(false);
                          setQuery("");
                          router.push(item.href);
                        }}
                        className="flex w-full cursor-pointer items-center justify-between rounded-xl px-3 py-2.5 text-left text-sm transition-colors hover:bg-[#F7F6F2]"
                      >
                        <span
                          className={`flex items-center gap-2.5 font-semibold ${
                            item.locked ? "text-[#5F626B]" : "text-[#141518]"
                          }`}
                        >
                          <Icon
                            className={`h-4 w-4 ${
                              item.locked ? "text-[#5F626B]" : "text-[#E04F33]"
                            }`}
                          />
                          {item.label}
                        </span>
                        <span className="rounded border border-[#E2DFD7] bg-[#F7F6F2] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#52555E]">
                          {item.tag}
                        </span>
                      </button>
                    );
                  })
                )}
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
