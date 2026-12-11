"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight } from "lucide-react";
import { fetchDemoUsers, loginUser } from "@/lib/api";
import { useAuthStore } from "@/store/useAuthStore";
import { useThemeStore } from "@/store/useThemeStore";
import { Button } from "@/components/ui/Button";
import { Label } from "@/components/ui/Label";
import { SplitText } from "@/components/ui/SplitText";
import { ErrorState, Skeleton } from "@/components/ui/ds";

type DemoUserCard = Awaited<ReturnType<typeof fetchDemoUsers>>[number];
type AuthTab = "signin" | "register";

const USERNAME_RE = /^[a-z0-9_-]{3,24}$/;
const LANGUAGE_CHOICES = [
  { id: "cpp", label: "C++17" },
  { id: "python", label: "Python" },
  { id: "c", label: "C17" },
  { id: "java", label: "Java" },
] as const;

export default function LoginPage() {
  const router = useRouter();
  const { setActiveUser, register } = useAuthStore();
  const { theme, toggleTheme } = useThemeStore();

  const [authTab, setAuthTab] = useState<AuthTab>("signin");
  const [demoUsers, setDemoUsers] = useState<DemoUserCard[]>([]);
  const [loadingCards, setLoadingCards] = useState(true);

  const [usernameInput, setUsernameInput] = useState("");
  const [passwordInput, setPasswordInput] = useState("");

  const [regUsername, setRegUsername] = useState("");
  const [regDisplayName, setRegDisplayName] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [regDefaultLang, setRegDefaultLang] = useState<string>("cpp");
  const [regTagline, setRegTagline] = useState("");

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

  const handleLogin = async (username: string, password?: string) => {
    const clean = username.trim();
    if (!clean || submittingUser) return;
    setSubmittingUser(clean);
    setErrorMsg(null);
    try {
      const auth = await loginUser({
        username: clean,
        password: password?.trim() ? password : undefined,
      });
      setActiveUser({
        id: auth.user.id,
        username: auth.user.username,
        display_name: auth.user.display_name || auth.user.username,
        tagline: auth.user.tagline || "",
        unlock_all: Boolean(auth.user.unlock_all),
        default_language: auth.user.default_language || "cpp",
        elo_rating: auth.user.elo_rating,
        xp: auth.user.xp ?? 0,
        is_guest: auth.user.is_guest,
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

  const normalizedRegUsername = regUsername.trim().toLowerCase();
  const regUsernameValid =
    normalizedRegUsername.length === 0 || USERNAME_RE.test(normalizedRegUsername);

  const handleRegister = async () => {
    if (submittingUser) return;
    if (!USERNAME_RE.test(normalizedRegUsername)) {
      setErrorMsg("Username must be 3–24 characters using letters, numbers, _ or -.");
      return;
    }
    if (!regDisplayName.trim()) {
      setErrorMsg("Display Name is required.");
      return;
    }
    if (regPassword.length < 6) {
      setErrorMsg("Password must be at least 6 characters.");
      return;
    }
    setSubmittingUser(normalizedRegUsername);
    setErrorMsg(null);
    try {
      await register({
        username: normalizedRegUsername,
        display_name: regDisplayName.trim(),
        password: regPassword,
        tagline: regTagline.trim() || undefined,
        default_language: regDefaultLang,
      });
      router.replace("/studio");
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Could not create account.",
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
          {/* Left 5 cols: Title + Sign In / Create Account */}
          <div className="lg:col-span-5">
            <Label>Session Access</Label>
            <SplitText
              as="h1"
              text={"Enter the\nstudio."}
              className="mt-5 font-medium leading-[0.94] tracking-[-0.045em]"
              style={{ fontSize: "clamp(2.6rem, 5.4vw, 4.6rem)" }}
            />
            <p className="mt-4 max-w-sm text-sm leading-relaxed text-[var(--fg-secondary)]">
              Sign in with your account, create a new learner profile, or pick a quick demo persona.
            </p>

            {/* Segmented Mode Switcher */}
            <div
              role="tablist"
              aria-label="Account access mode"
              className="mt-8 inline-flex border border-[var(--border-strong)] bg-[var(--bg-surface)] p-0.5"
            >
              {(
                [
                  { id: "signin", label: "Sign In" },
                  { id: "register", label: "Create Account" },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={authTab === tab.id}
                  onClick={() => {
                    setAuthTab(tab.id);
                    setErrorMsg(null);
                  }}
                  className={`cursor-pointer px-4 py-2 text-xs font-medium transition-colors ${
                    authTab === tab.id
                      ? "bg-[var(--fg-primary)] text-[var(--bg-canvas)]"
                      : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {authTab === "signin" ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleLogin(usernameInput, passwordInput);
                }}
                className="mt-6 space-y-4 border-t border-[var(--border)] pt-6"
              >
                <div>
                  <label
                    htmlFor="username-input"
                    className="mb-1.5 block text-xs font-medium text-[var(--fg-secondary)]"
                  >
                    Username
                  </label>
                  <input
                    id="username-input"
                    name="username"
                    type="text"
                    value={usernameInput}
                    onChange={(e) => setUsernameInput(e.target.value)}
                    placeholder="e.g. huzaifa or your_handle"
                    className="h-11 w-full border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-sm text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor="password-input"
                    className="mb-1.5 block text-xs font-medium text-[var(--fg-secondary)]"
                  >
                    Password
                  </label>
                  <input
                    id="password-input"
                    name="password"
                    type="password"
                    value={passwordInput}
                    onChange={(e) => setPasswordInput(e.target.value)}
                    placeholder="••••••••"
                    className="h-11 w-full border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 text-sm text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
                  />
                  <p className="mt-1.5 text-[12px] text-[var(--fg-muted)]">
                    Leave blank for demo accounts
                  </p>
                </div>

                <Button
                  type="submit"
                  variant="primary"
                  size="lg"
                  magnetic
                  className="h-11 w-full justify-center"
                  loading={
                    submittingUser !== null &&
                    submittingUser.toLowerCase() === usernameInput.trim().toLowerCase()
                  }
                  disabled={!usernameInput.trim() || submittingUser !== null}
                  iconRight={<ArrowRight className="arrow-nudge h-4 w-4" strokeWidth={1.5} />}
                >
                  Sign In
                </Button>
              </form>
            ) : (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleRegister();
                }}
                className="mt-6 space-y-3.5 border-t border-[var(--border)] pt-6"
              >
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="reg-username"
                      className="mb-1 block text-xs font-medium text-[var(--fg-secondary)]"
                    >
                      Username
                    </label>
                    <input
                      id="reg-username"
                      type="text"
                      value={regUsername}
                      onChange={(e) => setRegUsername(e.target.value)}
                      placeholder="ada_lovelace"
                      className={`h-10 w-full border bg-[var(--bg-surface)] px-3 text-sm text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:outline-none ${
                        regUsernameValid
                          ? "border-[var(--border-strong)] focus:border-[var(--accent)]"
                          : "border-[var(--danger)]"
                      }`}
                    />
                    <p
                      className={`mt-1 text-[11px] ${
                        regUsernameValid ? "text-[var(--fg-muted)]" : "text-[var(--danger)]"
                      }`}
                    >
                      letters, numbers, _ or - (3–24 chars)
                    </p>
                  </div>

                  <div>
                    <label
                      htmlFor="reg-display-name"
                      className="mb-1 block text-xs font-medium text-[var(--fg-secondary)]"
                    >
                      Display Name
                    </label>
                    <input
                      id="reg-display-name"
                      type="text"
                      maxLength={60}
                      value={regDisplayName}
                      onChange={(e) => setRegDisplayName(e.target.value)}
                      placeholder="Ada Lovelace"
                      className="h-10 w-full border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 text-sm text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="reg-password"
                      className="mb-1 block text-xs font-medium text-[var(--fg-secondary)]"
                    >
                      Password
                    </label>
                    <input
                      id="reg-password"
                      type="password"
                      value={regPassword}
                      onChange={(e) => setRegPassword(e.target.value)}
                      placeholder="Min 6 characters"
                      className="h-10 w-full border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 text-sm text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="reg-default-lang"
                      className="mb-1 block text-xs font-medium text-[var(--fg-secondary)]"
                    >
                      Default Language
                    </label>
                    <select
                      id="reg-default-lang"
                      value={regDefaultLang}
                      onChange={(e) => setRegDefaultLang(e.target.value)}
                      className="h-10 w-full border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 text-sm text-[var(--fg-primary)] focus:border-[var(--accent)] focus:outline-none"
                    >
                      {LANGUAGE_CHOICES.map((opt) => (
                        <option key={opt.id} value={opt.id}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="reg-tagline"
                    className="mb-1 block text-xs font-medium text-[var(--fg-secondary)]"
                  >
                    Goal / Tagline <span className="text-[var(--fg-muted)]">(optional)</span>
                  </label>
                  <input
                    id="reg-tagline"
                    type="text"
                    maxLength={240}
                    value={regTagline}
                    onChange={(e) => setRegTagline(e.target.value)}
                    placeholder="Preparing for DSA & backend interviews"
                    className="h-10 w-full border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 text-sm text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
                  />
                </div>

                <Button
                  type="submit"
                  variant="primary"
                  size="lg"
                  magnetic
                  className="mt-1 h-11 w-full justify-center"
                  loading={
                    submittingUser !== null &&
                    submittingUser === normalizedRegUsername
                  }
                  disabled={
                    !normalizedRegUsername ||
                    !regUsernameValid ||
                    !regDisplayName.trim() ||
                    regPassword.length < 6 ||
                    submittingUser !== null
                  }
                  iconRight={<ArrowRight className="arrow-nudge h-4 w-4" strokeWidth={1.5} />}
                >
                  Create Account
                </Button>
              </form>
            )}

            {errorMsg && (
              <ErrorState
                className="mt-6"
                title={authTab === "register" ? "Registration failed" : "Authentication error"}
                message={errorMsg}
                onRetry={loadDemoUsers}
              />
            )}
          </div>

          {/* Right 7 cols: Quick Demo Accounts as crisp hairline rows */}
          <div className="lg:col-span-7">
            <div className="flex items-baseline justify-between border-b border-[var(--border)] pb-3">
              <span className="text-xs font-medium text-[var(--fg-secondary)]">
                Quick Demo Accounts ({loadingCards ? 6 : demoUsers.length})
              </span>
              <span className="text-xs text-[var(--fg-muted)]">
                Click row for 1-click access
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
                        <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-[var(--fg-primary)]">
                          <span>{card.display_name}</span>
                          <span className="text-xs font-normal text-[var(--fg-secondary)]">
                            @{card.username}
                          </span>
                          {card.unlock_all && (
                            <span className="border border-[var(--accent-border)] bg-[var(--accent-soft)] px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.08em] text-[var(--accent)]">
                              ALL UNLOCKED
                            </span>
                          )}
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
