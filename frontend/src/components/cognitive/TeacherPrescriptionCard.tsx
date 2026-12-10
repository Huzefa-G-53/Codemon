"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { fetchNextAction, type PrescribedAction } from "@/lib/api";

export function TeacherPrescriptionCard({
  initialAction,
}: {
  initialAction?: PrescribedAction | null;
}) {
  const [fetched, setFetched] = useState<PrescribedAction | null>(null);

  useEffect(() => {
    if (initialAction) return;
    let active = true;
    void fetchNextAction()
      .then((res) => {
        if (active) setFetched(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [initialAction]);

  const prescription = initialAction ?? fetched;
  if (!prescription) return null;

  return (
    <div className="flex flex-col justify-between gap-4 border-y border-[var(--border)] py-5 sm:flex-row sm:items-center">
      <div className="space-y-1.5">
        <p className="text-xs font-medium text-[var(--accent)]">
          Prescription · {prescription.action_type.replace(/_/g, " ")}
        </p>
        <p className="text-base font-medium tracking-[-0.02em] text-[var(--fg-primary)]">
          {prescription.headline}
        </p>
        <p className="max-w-2xl text-sm leading-relaxed text-[var(--fg-secondary)]">
          {prescription.rationale_evidence}
        </p>
      </div>
      {prescription.target_route && (
        <Link
          href={prescription.target_route}
          className="editorial-link shrink-0 text-sm font-medium text-[var(--fg-primary)]"
        >
          {prescription.cta_label || "Open chapter"}
          <ArrowRight className="arrow-nudge h-3.5 w-3.5" strokeWidth={1.5} />
        </Link>
      )}
    </div>
  );
}
