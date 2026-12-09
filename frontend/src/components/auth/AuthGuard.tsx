"use client";

import { Suspense, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { getStoredActiveUsername, useAuthStore } from "@/store/useAuthStore";

const PUBLIC_ROUTES = new Set(["/login"]);

function AuthGuardInner({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const activeUser = useAuthStore((s) => s.activeUser);
  const [checked, setChecked] = useState(false);

  const isPublicRoute = PUBLIC_ROUTES.has(pathname || "");

  useEffect(() => {
    const stored = getStoredActiveUsername();
    if (!stored && !isPublicRoute) {
      router.replace("/login");
      return;
    }
    const id = window.setTimeout(() => {
      if (stored && !useAuthStore.getState().hydrated) {
        useAuthStore.getState().hydrateFromStorage();
      }
      setChecked(true);
    }, 0);
    return () => window.clearTimeout(id);
  }, [isPublicRoute, pathname, router, activeUser]);

  if (isPublicRoute) {
    return <>{children}</>;
  }

  if (!checked && !activeUser) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F7F6F2] text-sm font-medium text-[#52555E]">
        Checking learner session...
      </div>
    );
  }

  return <>{children}</>;
}

export function AuthGuard({ children }: { children: React.ReactNode }) {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[#F7F6F2] text-sm font-medium text-[#52555E]">
          Loading Codemon...
        </div>
      }
    >
      <AuthGuardInner>{children}</AuthGuardInner>
    </Suspense>
  );
}
