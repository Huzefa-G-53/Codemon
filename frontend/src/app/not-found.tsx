"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { AppNavbar } from "@/components/ui/AppNavbar";
import { Button } from "@/components/ui/Button";
import { Label } from "@/components/ui/Label";

export default function NotFoundPage() {
  return (
    <div className="flex min-h-screen flex-col bg-[var(--bg-canvas)] text-[var(--fg-primary)]">
      <AppNavbar />

      <main className="editorial-shell flex flex-1 flex-col justify-center py-20">
        <Label>Segmentation Fault · 0x00000000</Label>

        <h1
          className="mt-6 font-medium leading-[0.84] tracking-[-0.06em] tabular-nums text-[var(--fg-primary)] select-none"
          style={{ fontSize: "clamp(6rem, 22vw, 18rem)" }}
        >
          404
        </h1>

        <div className="mt-10 grid grid-cols-1 gap-8 border-t border-[var(--border)] pt-8 lg:grid-cols-12 lg:items-end">
          <div className="lg:col-span-7">
            <p className="text-xs font-medium text-[var(--accent)]">
              Null Pointer Dereference
            </p>
            <p className="mt-3 max-w-lg text-base leading-relaxed text-[var(--fg-secondary)]">
              The stack frame you requested is not mapped in this address space.
              Return to Studio before the call stack unwinds further.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-6 lg:col-span-5 lg:justify-end">
            <Link href="/studio">
              <Button
                variant="primary"
                size="lg"
                magnetic
                iconRight={<ArrowRight className="arrow-nudge h-4 w-4" strokeWidth={1.5} />}
              >
                Return to Studio
              </Button>
            </Link>
            <Link
              href="/skill-tree"
              className="editorial-link text-sm font-medium text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
            >
              Open Skill Tree
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
}
