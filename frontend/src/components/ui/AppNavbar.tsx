"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { ArrowUpRight, Menu, X } from "lucide-react";
import { useAuthStore } from "@/store/useAuthStore";
import { useThemeStore } from "@/store/useThemeStore";
import { checkHealth, type HealthResponse } from "@/lib/api";
import { CommandPalette } from "@/components/ui/CommandPalette";
import {
  MOTION_DURATIONS,
  MOTION_EASINGS,
  MOTION_SPRINGS,
  MOTION_STAGGERS,
} from "@/components/motion/tokens";

interface AppNavbarProps {
  active?: "studio" | "skill-tree" | "arena" | "analytics" | "profile";
  onFocusConceptSlug?: (slug: string) => void;
  sandboxReady?: boolean | null;
  username?: string | null;
  eloRating?: number | null;
  streakDays?: number | null;
  transparentOverHero?: boolean;
  alwaysVisible?: boolean;
}

const NAV_ITEMS = [
  { id: "studio" as const, label: "Studio", href: "/studio" },
  { id: "skill-tree" as const, label: "Skill Tree", href: "/skill-tree" },
  { id: "arena" as const, label: "Arena", href: "/arena" },
  { id: "analytics" as const, label: "Analytics", href: "/analytics" },
];

export function AppNavbar({
  active,
  onFocusConceptSlug,
  sandboxReady: sandboxReadyProp,
  username: usernameProp,
  eloRating: eloRatingProp,
  transparentOverHero = false,
  alwaysVisible = false,
}: AppNavbarProps) {
  const pathname = usePathname();
  const router = useRouter();
  const { activeUser, clearActiveUser } = useAuthStore();
  const { theme, toggleTheme } = useThemeStore();

  const [sandboxHealth, setSandboxHealth] = useState<HealthResponse | null>(null);
  const [hidden, setHidden] = useState(false);
  const [scrolledPastHero, setScrolledPastHero] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const lastScrollY = useRef(0);

  const currentActive =
    active ??
    (pathname === "/" || pathname.startsWith("/studio")
      ? "studio"
      : pathname.startsWith("/skill-tree")
        ? "skill-tree"
        : pathname.startsWith("/arena")
          ? "arena"
          : pathname.startsWith("/analytics")
            ? "analytics"
            : pathname.startsWith("/profile")
              ? "profile"
              : "studio");

  // Scroll behavior: transparent over hero (<80px), blurred hairline past 80px, hide on scroll down, return on scroll up
  useEffect(() => {
    const onScroll = () => {
      const y = window.scrollY;
      setScrolledPastHero(y > 80);
      if (alwaysVisible) {
        setHidden(false);
      } else if (!mobileMenuOpen) {
        if (y > 96 && y > lastScrollY.current + 6) {
          setHidden(true);
        } else if (y < lastScrollY.current - 6 || y <= 40) {
          setHidden(false);
        }
      }
      lastScrollY.current = y;
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [alwaysVisible, mobileMenuOpen]);

  // Body scroll lock for full-screen mobile overlay menu
  useEffect(() => {
    if (!mobileMenuOpen) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prevOverflow;
    };
  }, [mobileMenuOpen]);

  // Sandbox / backend health check
  useEffect(() => {
    let activeFlag = true;
    const poll = () => {
      void checkHealth()
        .then((res) => {
          if (activeFlag) setSandboxHealth(res);
        })
        .catch(() => {
          if (activeFlag) {
            setSandboxHealth({
              status: "error",
              postgres: "disconnected",
              redis: "disconnected",
            });
          }
        });
    };
    poll();
    const id = window.setInterval(poll, 45000);
    return () => {
      activeFlag = false;
      window.clearInterval(id);
    };
  }, []);

  // Global Cmd+K / Ctrl+K shortcut
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
      } else if (e.key === "Escape") {
        setPaletteOpen(false);
        setMobileMenuOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const sandboxReady =
    sandboxReadyProp !== undefined && sandboxReadyProp !== null
      ? sandboxReadyProp
      : sandboxHealth?.status === "ok";
  const displayUsername = usernameProp ?? activeUser?.username ?? null;
  const displayElo = eloRatingProp ?? activeUser?.elo_rating ?? null;

  const isTransparent = transparentOverHero && !scrolledPastHero && !mobileMenuOpen;

  return (
    <>
      <header
        className={`fixed inset-x-0 top-0 z-40 transition-all duration-300 ${
          hidden && !alwaysVisible && !mobileMenuOpen
            ? "-translate-y-full"
            : "translate-y-0"
        } ${
          isTransparent
            ? "border-b border-transparent bg-transparent"
            : "border-b border-[var(--border)] bg-[var(--bg-canvas)]/88 backdrop-blur-md"
        }`}
      >
        <div className="editorial-shell flex h-16 items-center justify-between gap-4">
          {/* Left: Wordmark + 4 links with shared layout sliding underline */}
          <div className="flex items-center gap-10">
            <Link
              href="/studio"
              className="text-[15px] font-semibold tracking-[-0.03em] text-[var(--fg-primary)]"
            >
              CODEMON
            </Link>

            <nav aria-label="Primary" className="hidden items-center gap-7 md:flex">
              {NAV_ITEMS.map((item) => {
                const isActive = currentActive === item.id;
                return (
                  <Link
                    key={item.id}
                    href={item.href}
                    className={`relative py-1 text-sm transition-colors ${
                      isActive
                        ? "font-medium text-[var(--fg-primary)]"
                        : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                    }`}
                  >
                    {item.label}
                    {isActive && (
                      <motion.span
                        layoutId="nav-active-line"
                        transition={MOTION_SPRINGS.interactive}
                        className="absolute inset-x-0 -bottom-0.5 h-[1.5px] bg-[var(--accent)]"
                      />
                    )}
                  </Link>
                );
              })}
            </nav>
          </div>

          {/* Right: Clean readable controls */}
          <div className="flex items-center gap-5 text-sm">
            <span
              className="hidden items-center gap-2 text-[var(--fg-secondary)] lg:inline-flex"
              title={
                sandboxReady
                  ? "Backend & sandbox connected"
                  : "Checking sandbox health"
              }
            >
              <span className="relative flex h-1.5 w-1.5">
                {sandboxReady && (
                  <span
                    className="absolute inline-flex h-full w-full animate-ping rounded-full opacity-50"
                    style={{ backgroundColor: "var(--fg-primary)" }}
                  />
                )}
                <span
                  className="relative inline-flex h-1.5 w-1.5 rounded-full"
                  style={{
                    backgroundColor:
                      sandboxHealth === null
                        ? "var(--fg-muted)"
                        : sandboxReady
                          ? "var(--fg-primary)"
                          : "var(--danger)",
                  }}
                />
              </span>
              <span>
                {sandboxHealth === null
                  ? "Sandbox"
                  : sandboxReady
                    ? "Sandbox"
                    : "Offline"}
              </span>
            </span>

            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              className="hidden cursor-pointer items-center gap-1.5 text-[var(--fg-secondary)] transition-colors hover:text-[var(--fg-primary)] sm:inline-flex"
              aria-label="Open command palette"
            >
              <span>Search</span>
              <span className="text-[13px] text-[var(--fg-muted)]">⌘K</span>
            </button>

            <button
              type="button"
              onClick={(e) => toggleTheme({ clientX: e.clientX, clientY: e.clientY })}
              className="cursor-pointer text-[var(--fg-secondary)] transition-colors hover:text-[var(--fg-primary)]"
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            >
              {theme === "dark" ? "Light" : "Dark"}
            </button>

            {displayUsername ? (
              <div className="hidden items-center gap-4 border-l border-[var(--border)] pl-5 sm:flex">
                <Link
                  href="/profile"
                  className="editorial-link font-medium text-[var(--fg-primary)]"
                >
                  <span>{displayUsername}</span>
                  {displayElo !== null && (
                    <span className="tabular-nums text-[var(--fg-secondary)]">
                      {displayElo}
                    </span>
                  )}
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    clearActiveUser();
                    router.push("/login");
                  }}
                  className="cursor-pointer text-[var(--fg-secondary)] transition-colors hover:text-[var(--fg-primary)]"
                >
                  Sign out
                </button>
              </div>
            ) : (
              <Link
                href="/login"
                className="editorial-link hidden text-sm font-medium text-[var(--fg-primary)] sm:inline-flex"
              >
                Sign in
                <ArrowUpRight className="arrow-nudge h-3.5 w-3.5" strokeWidth={1.5} />
              </Link>
            )}

            {/* Mobile menu toggle (≥44px touch target) */}
            <button
              type="button"
              aria-label={mobileMenuOpen ? "Close menu" : "Open menu"}
              aria-expanded={mobileMenuOpen}
              onClick={() => setMobileMenuOpen((v) => !v)}
              className="inline-flex h-11 w-11 cursor-pointer items-center justify-end text-[var(--fg-primary)] md:hidden"
            >
              {mobileMenuOpen ? (
                <X className="h-5 w-5" strokeWidth={1.5} />
              ) : (
                <Menu className="h-5 w-5" strokeWidth={1.5} />
              )}
            </button>
          </div>
        </div>
      </header>

      {/* Spacer for fixed header on standard pages */}
      {!transparentOverHero && <div className="h-16" aria-hidden="true" />}

      {/* Mobile full-screen clip-path reveal menu */}
      <AnimatePresence>
        {mobileMenuOpen && (
          <motion.div
            initial={{ clipPath: "inset(0% 0% 100% 0%)" }}
            animate={{
              clipPath: "inset(0% 0% 0% 0%)",
              transition: {
                duration: MOTION_DURATIONS.slow,
                ease: MOTION_EASINGS.expoOut,
              },
            }}
            exit={{
              clipPath: "inset(0% 0% 100% 0%)",
              transition: {
                duration: MOTION_DURATIONS.base,
                ease: MOTION_EASINGS.expoOut,
              },
            }}
            className="fixed inset-0 z-30 flex flex-col justify-between bg-[var(--bg-canvas)] px-6 pt-24 pb-10 text-[var(--fg-primary)] md:hidden"
          >
            <nav aria-label="Mobile navigation" className="flex flex-col">
              {[...NAV_ITEMS, { id: "profile" as const, label: "Profile", href: "/profile" }].map(
                (item, idx) => {
                  const isActive = currentActive === item.id;
                  return (
                    <motion.div
                      key={item.id}
                      initial={{ opacity: 0, y: 18 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{
                        duration: MOTION_DURATIONS.base,
                        delay: 0.1 + idx * MOTION_STAGGERS.line,
                        ease: MOTION_EASINGS.expoOut,
                      }}
                    >
                      <Link
                        href={item.href}
                        onClick={() => setMobileMenuOpen(false)}
                        className="flex min-h-[56px] items-baseline justify-between border-b border-[var(--border)] py-3 text-3xl font-medium tracking-[-0.03em]"
                      >
                        <span
                          className={
                            isActive
                              ? "text-[var(--accent)]"
                              : "text-[var(--fg-primary)]"
                          }
                        >
                          {item.label}
                        </span>
                        <span className="font-mono text-xs text-[var(--fg-muted)]">
                          0{idx + 1}
                        </span>
                      </Link>
                    </motion.div>
                  );
                },
              )}
            </nav>

            <div className="space-y-4 border-t border-[var(--border)] pt-5">
              <div className="flex items-center justify-between text-sm text-[var(--fg-secondary)]">
                <button
                  type="button"
                  onClick={() => {
                    setMobileMenuOpen(false);
                    setPaletteOpen(true);
                  }}
                  className="min-h-[44px] cursor-pointer"
                >
                  Search ⌘K
                </button>
                {displayUsername && (
                  <span className="tabular-nums">
                    @{displayUsername} · {displayElo ?? 1000} Elo
                  </span>
                )}
              </div>

              {displayUsername ? (
                <button
                  type="button"
                  onClick={() => {
                    setMobileMenuOpen(false);
                    clearActiveUser();
                    router.push("/login");
                  }}
                  className="flex min-h-[48px] w-full cursor-pointer items-center justify-center border border-[var(--border-strong)] text-sm font-medium text-[var(--fg-primary)]"
                >
                  Sign out
                </button>
              ) : (
                <Link
                  href="/login"
                  onClick={() => setMobileMenuOpen(false)}
                  className="flex min-h-[48px] w-full items-center justify-center bg-[var(--fg-primary)] text-sm font-medium text-[var(--bg-canvas)]"
                >
                  Enter Studio
                </Link>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        onFocusConceptSlug={onFocusConceptSlug}
      />
    </>
  );
}
