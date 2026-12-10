"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight } from "lucide-react";
import { demoLogin, fetchDemoUsers } from "@/lib/api";
import { useAuthStore } from "@/store/useAuthStore";
import { useThemeStore } from "@/store/useThemeStore";
import { Button } from "@/components/ui/Button";
import { Label } from "@/components/ui/Label";
import { SplitText } from "@/components/ui/SplitText";
import { ErrorState, Skeleton } from "@/components/ui/ds";

type DemoUserCard = Awaited<ReturnType<typeof fetchDemoUsers>>[number];

export default function LoginPage() {
  const router = useRouter();
  const { setActiveUser } = useAuthStore();
  const { theme, toggleTheme } = useThemeStore();

  const [demoUsers, setDemoUsers] = useState<DemoUserCard[]>([]);
  const [loadingCards, setLoadingCards] = useState(true);
  const [usernameInput, setUsernameInput] = useState("");
  const [submittingUser, setSubmittingUser] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadDemoUsers = useCallback(async () => {
    setLoadingCards(true);
    setErrorMsg(null);
    try {
      const list = await fetchDemoUsers();
      setDemoUsers(list);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Could not reach the Codemon backend on port 8000.",
      );
    } finally {
      setLoadingCards(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    void fetchDemoUsers()
      .then((list) => {
        if (active) setDemoUsers(list);
      })
      .catch((err) => {
        if (active) {
          setErrorMsg(
            err instanceof Error
              ? err.message
              : "Could not reach the Codemon backend on port 8000.",
          );
        }
      })
      .finally(() => {
        if (active) setLoadingCards(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleLogin = async (username: string) => {
    const clean = username.trim();
    if (!clean || submittingUser) return;
    setSubmittingUser(clean);
    setErrorMsg(null);
    try {
      const auth = await demoLogin(clean);
      setActiveUser({
        id: auth.user.id,
        username: auth.user.username,
        display_name: auth.user.display_name || auth.user.username,
        tagline: auth.user.tagline || "",
        unlock_all: Boolean(auth.user.unlock_all),
        default_language: auth.user.default_language || "cpp",
        elo_rating: auth.user.elo_rating,
        xp: auth.user.xp ?? 0,
      });
      router.replace("/studio");
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Authentication failed.",
      );
    } finally {
      setSubmittingUser(null);
    }
  };

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--fg-primary)]">
      <header className="border-b border-[var(--border)]">
        <div className="editorial-shell flex h-16 items-center justify-between">
          <Link
            href="/"
            className="text-[15px] font-semibold tracking-[-0.03em] text-[var(--fg-primary)]"
          >
            CODEMON
          </Link>
          <div className="flex items-center gap-6 text-xs font-medium">
            <Link
              href="/landing"
              className="editorial-link text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
            >
              Overview
            </Link>
            <button
              type="button"
              onClick={(e) => toggleTheme({ clientX: e.clientX, clientY: e.clientY })}
              className="cursor-pointer text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
            >
              {theme === "dark" ? "Light" : "Dark"}
            </button>
          </div>
        </div>
      </header>

      <main className="editorial-shell py-16 sm:py-24">
        <div className="grid grid-cols-1 gap-14 lg:grid-cols-12 lg:gap-16">
          {/* Left 5 cols: Title + Direct Username Form */}
          <div className="lg:col-span-5">
            <Label>Session Access</Label>
            <SplitText
              as="h1"
              text={"Enter the\nstudio."}
              className="mt-5 font-medium leading-[0.94] tracking-[-0.045em]"
              style={{ fontSize: "clamp(2.6rem, 5.4vw, 4.6rem)" }}
            />
            <p className="mt-4 max-w-sm text-sm leading-relaxed text-[var(--fg-secondary)]">
              Enter a handle or pick a pre-seeded profile to begin.
            </p>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleLogin(usernameInput);
              }}
              className="mt-10 space-y-3 border-t border-[var(--border)] pt-6"
            >
              <label
                htmlFor="username-input"
                className="block text-xs font-medium text-[var(--fg-secondary)]"
              >
                Handle
              </label>
              <div className="flex gap-2">
                <input
                  id="username-input"
                  name="username"
                  type="text"
                  value={usernameInput}
                  onChange={(e) => setUsernameInput(e.target.value)}
                  placeholder="e.g. huzaifa"
                  className="h-12 flex-1 border border-[var(--border-strong)] bg-[var(--bg-surface)] px-4 text-sm text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
                />
                <Button
                  type="submit"
                  variant="primary"
                  size="lg"
                  magnetic
                  className="h-12"
                  loading={
                    submittingUser !== null &&
                    submittingUser.toLowerCase() === usernameInput.trim().toLowerCase()
                  }
                  disabled={!usernameInput.trim() || submittingUser !== null}
                  iconRight={<ArrowRight className="arrow-nudge h-4 w-4" strokeWidth={1.5} />}
                >
                  Enter
                </Button>
              </div>
            </form>

            {errorMsg && (
              <ErrorState
                className="mt-6"
                title="Authentication unavailable"
                message={errorMsg}
                onRetry={loadDemoUsers}
              />
            )}
          </div>

          {/* Right 7 cols: Pre-seeded personas as crisp hairline rows */}
          <div className="lg:col-span-7">
            <div className="flex items-baseline justify-between border-b border-[var(--border)] pb-3">
              <span className="text-xs font-medium text-[var(--fg-secondary)]">
                Pre-Seeded Personas ({loadingCards ? 6 : demoUsers.length})
              </span>
              <span className="text-xs text-[var(--fg-muted)]">
                Click row to launch
              </span>
            </div>

            {loadingCards ? (
              <div className="mt-4 space-y-3">
                {Array.from({ length: 6 }).map((_, i) => (
                  <Skeleton key={i} className="h-20 w-full" />
                ))}
              </div>
            ) : demoUsers.length === 0 ? (
              <div className="border-b border-[var(--border)] py-10 text-sm text-[var(--fg-secondary)]">
                Demo personas unavailable. Ensure backend is running on port 8000.
              </div>
            ) : (
              <div className="divide-y divide-[var(--border)] border-b border-[var(--border)]">
                {demoUsers.map((card, idx) => {
                  const busy =
                    submittingUser !== null &&
                    submittingUser.toLowerCase() === card.username.toLowerCase();
                  return (
                    <button
                      key={card.id}
                      type="button"
                      disabled={submittingUser !== null}
                      onClick={() => void handleLogin(card.username)}
                      className="editorial-row group grid w-full cursor-pointer grid-cols-12 items-baseline gap-3 py-6 text-left disabled:opacity-50"
                    >
                      <span className="col-span-1 text-xs font-medium tabular-nums text-[var(--fg-muted)] group-hover:text-[var(--accent)]">
                        {String(idx + 1).padStart(2, "0")}
                      </span>
                      <div className="col-span-7 transition-transform duration-200 group-hover:translate-x-1 sm:col-span-6">
                        <p className="text-sm font-medium text-[var(--fg-primary)]">
                          {card.display_name}{" "}
                          <span className="text-xs font-normal text-[var(--fg-secondary)]">
                            @{card.username}
                          </span>
                        </p>
                        <p className="mt-1 text-[13.5px] text-[var(--fg-secondary)]">
                          {card.tagline}
                        </p>
                      </div>
                      <div className="col-span-4 text-right text-xs text-[var(--fg-secondary)] sm:col-span-5">
                        <span className="font-medium tabular-nums text-[var(--fg-primary)]">
                          {card.elo_rating} Elo
                        </span>
                        <span className="ml-3 hidden tabular-nums sm:inline">
                          {card.unlocked_concepts_count}/{card.total_concepts_count}
                        </span>
                        <span className="ml-3 text-[var(--accent)]">
                          {busy ? "…" : "→"}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
