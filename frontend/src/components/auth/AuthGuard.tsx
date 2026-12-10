"use client";

import { Suspense, useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { fetchCurrentUser } from "@/lib/api";
import { useAuthStore } from "@/store/useAuthStore";

const PUBLIC_ROUTES = new Set(["/", "/landing", "/login"]);

function AuthGuardInner({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { activeUser, hydrated, hydrateFromStorage, clearActiveUser } = useAuthStore();

  useEffect(() => {
    hydrateFromStorage();
  }, [hydrateFromStorage]);

  useEffect(() => {
    if (!hydrated || !activeUser) return;
    let active = true;
    void fetchCurrentUser()
      .then((serverUser) => {
        if (active && !serverUser) {
          clearActiveUser();
        }
      })
      .catch(() => {
        // Ignore transient network failures when verifying session
      });
    return () => {
      active = false;
    };
  }, [hydrated, activeUser, clearActiveUser]);

  const isPublic = PUBLIC_ROUTES.has(pathname);

  useEffect(() => {
    if (!hydrated) return;
    if (!activeUser && !isPublic) {
      router.replace("/login");
    } else if (activeUser && pathname === "/login") {
      router.replace("/studio");
    }
  }, [hydrated, activeUser, isPublic, pathname, router]);

  if (!hydrated && !isPublic) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center bg-[var(--bg-canvas)] text-[var(--fg-primary)]">
        <div className="text-xs font-medium text-[var(--fg-secondary)]">
          Verifying session
        </div>
      </div>
    );
  }

  if (!activeUser && !isPublic) {
    return null;
  }

  return <>{children}</>;
}

export function AuthGuard({ children }: { children: React.ReactNode }) {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen flex-col items-center justify-center bg-[var(--bg-canvas)] text-[var(--fg-primary)]">
          <div className="text-xs font-medium text-[var(--fg-secondary)]">
            Loading
          </div>
        </div>
      }
    >
      <AuthGuardInner>{children}</AuthGuardInner>
    </Suspense>
  );
}
