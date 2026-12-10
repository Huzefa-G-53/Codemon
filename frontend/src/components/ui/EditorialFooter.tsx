"use client";

import Link from "next/link";

export function EditorialFooter({
  showPublicLinks = false,
}: {
  showPublicLinks?: boolean;
}) {
  return (
    <footer className="border-t border-[var(--border)] bg-[var(--bg-canvas)] text-[var(--fg-primary)]">
      <div className="editorial-shell py-12">
        <div className="flex flex-col justify-between gap-8 sm:flex-row sm:items-center">
          <div>
            <Link
              href="/studio"
              className="text-[15px] font-semibold tracking-[-0.02em] text-[var(--fg-primary)]"
            >
              CODEMON
            </Link>
            <p className="mt-1.5 text-sm text-[var(--fg-secondary)]">
              22 Chapters · Isolated Sandbox · C17 / C++20 / Python / Java
            </p>
          </div>

          <nav
            aria-label="Footer navigation"
            className="flex flex-wrap items-center gap-6 text-[15px] text-[var(--fg-secondary)]"
          >
            <Link href="/studio" className="editorial-link">
              Studio
            </Link>
            <Link href="/skill-tree" className="editorial-link">
              Skill Tree
            </Link>
            <Link href="/arena" className="editorial-link">
              Arena
            </Link>
            <Link href="/analytics" className="editorial-link">
              Analytics
            </Link>
            {showPublicLinks ? (
              <Link href="/login" className="editorial-link font-medium text-[var(--fg-primary)]">
                Sign in
              </Link>
            ) : (
              <Link href="/profile" className="editorial-link">
                Profile
              </Link>
            )}
          </nav>
        </div>
      </div>
    </footer>
  );
}
