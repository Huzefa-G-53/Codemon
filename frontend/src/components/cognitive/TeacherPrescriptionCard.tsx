"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Compass,
  Flame,
  ShieldAlert,
  Sparkles,
  Swords,
  Timer,
} from "lucide-react";
import {
  fetchNextAction,
  type PrescribedAction,
  type PrescribedActionType,
} from "@/lib/api";

const COLLAPSE_STORAGE_KEY = "codemon:teacher_prescription:collapsed";

interface ActionVisualSpec {
  badgeLabel: string;
  accentBar: string;
  badgeClass: string;
  ctaClass: string;
}

const ACTION_STYLES: Record<PrescribedActionType, ActionVisualSpec> = {
  guided_trace_remediation: {
    badgeLabel: "Needs Focus",
    accentBar: "bg-rose-500",
    badgeClass: "border-rose-200 bg-rose-50 text-rose-700",
    ctaClass: "bg-rose-600 text-white hover:bg-rose-700",
  },
  targeted_trace_checkpoint: {
    badgeLabel: "Needs Focus",
    accentBar: "bg-amber-500",
    badgeClass: "border-amber-200 bg-amber-50 text-amber-800",
    ctaClass: "bg-amber-600 text-white hover:bg-amber-700",
  },
  unassisted_isomorphic_drill: {
    badgeLabel: "Solo Check",
    accentBar: "bg-violet-500",
    badgeClass: "border-violet-200 bg-violet-50 text-violet-700",
    ctaClass: "bg-violet-600 text-white hover:bg-violet-700",
  },
  timed_bot_drill: {
    badgeLabel: "Speed Drill",
    accentBar: "bg-indigo-500",
    badgeClass: "border-indigo-200 bg-indigo-50 text-indigo-700",
    ctaClass: "bg-indigo-600 text-white hover:bg-indigo-700",
  },
  spaced_retention_warmup: {
    badgeLabel: "Memory Refresh",
    accentBar: "bg-cyan-500",
    badgeClass: "border-cyan-200 bg-cyan-50 text-cyan-800",
    ctaClass: "bg-cyan-700 text-white hover:bg-cyan-800",
  },
  advance_curriculum: {
    badgeLabel: "Ready to Advance",
    accentBar: "bg-emerald-500",
    badgeClass: "border-emerald-200 bg-emerald-50 text-emerald-700",
    ctaClass: "bg-[#15803D] text-white hover:bg-[#116932]",
  },
};

function ActionIcon({ type }: { type: PrescribedActionType }) {
  switch (type) {
    case "guided_trace_remediation":
    case "targeted_trace_checkpoint":
      return <Flame className="h-3.5 w-3.5" />;
    case "unassisted_isomorphic_drill":
      return <ShieldAlert className="h-3.5 w-3.5" />;
    case "timed_bot_drill":
      return <Swords className="h-3.5 w-3.5" />;
    case "spaced_retention_warmup":
      return <Timer className="h-3.5 w-3.5" />;
    case "advance_curriculum":
      return <Compass className="h-3.5 w-3.5" />;
  }
}

interface TeacherPrescriptionCardProps {
  conceptSlug?: string;
  initialAction?: PrescribedAction | null;
  refreshKey?: string | number;
  className?: string;
}

export function TeacherPrescriptionCard({
  conceptSlug,
  initialAction = null,
  refreshKey,
  className = "",
}: TeacherPrescriptionCardProps) {
  const router = useRouter();
  const [fetchedAction, setFetchedAction] = useState<PrescribedAction | null>(null);
  const [loading, setLoading] = useState(!initialAction);
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    try {
      return window.sessionStorage.getItem(COLLAPSE_STORAGE_KEY) === "1";
    } catch {
      return false;
    }
  });

  const action = fetchedAction ?? initialAction;

  useEffect(() => {
    if (initialAction && refreshKey === undefined) return;
    let active = true;
    fetchNextAction(conceptSlug)
      .then((res) => {
        if (active) setFetchedAction(res);
      })
      .catch(() => {
        // Hide quietly if unauthenticated or backend offline
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [conceptSlug, refreshKey, initialAction]);

  const toggleCollapsed = useCallback(() => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        window.sessionStorage.setItem(COLLAPSE_STORAGE_KEY, next ? "1" : "0");
      } catch {
        // Ignore sessionStorage errors
      }
      return next;
    });
  }, []);

  const handleCta = useCallback(() => {
    if (!action) return;
    if (action.action_type === "timed_bot_drill") {
      router.push(
        `/arena?mode=bot&focus_concept=${encodeURIComponent(action.concept_slug)}&focus_skill=${encodeURIComponent(action.target_skill_tag)}`,
      );
      return;
    }
    router.push(action.target_route);
  }, [action, router]);

  if (loading && !action) {
    return (
      <div
        className={`h-14 w-full animate-pulse rounded-2xl border border-[#E2DFD7] bg-white ${className}`}
      />
    );
  }

  if (!action) {
    return null;
  }

  const style = ACTION_STYLES[action.action_type] ?? ACTION_STYLES.advance_curriculum;
  const isUnassisted = action.metadata?.unassisted_challenge === true;

  return (
    <section
      aria-label="Teacher's Plan Prescription"
      className={`relative overflow-hidden rounded-2xl border border-[#E2DFD7] bg-white shadow-xs ${className}`}
    >
      <div
        className={`absolute inset-y-0 left-0 w-1.5 ${style.accentBar}`}
        aria-hidden="true"
      />
      <div className="pl-5 pr-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wider ${style.badgeClass}`}
            >
              <ActionIcon type={action.action_type} />
              {style.badgeLabel}
            </span>
            <span className="inline-flex items-center rounded-md border border-[#E2DFD7] bg-[#F7F6F2] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#52555E]">
              {action.target_skill_tag}
            </span>
            {isUnassisted && (
              <span className="inline-flex items-center gap-1 rounded-md border border-violet-200 bg-violet-50 px-2 py-0.5 font-mono text-[10px] font-bold text-violet-700">
                <Sparkles className="h-3 w-3" />
                Unassisted Mode — Hints Off
              </span>
            )}
            {collapsed && (
              <span className="truncate text-xs font-bold text-[#141518]">
                {action.headline}
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleCta}
              className={`inline-flex cursor-pointer items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-bold transition-colors ${style.ctaClass}`}
            >
              {action.cta_label}
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={toggleCollapsed}
              aria-expanded={!collapsed}
              aria-label={collapsed ? "Expand Teacher's Plan" : "Collapse Teacher's Plan"}
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#E2DFD7] bg-[#F7F6F2] px-2 py-1.5 text-[11px] font-semibold text-[#52555E] hover:bg-[#EFECE5] hover:text-[#141518]"
            >
              {collapsed ? (
                <ChevronDown className="h-3.5 w-3.5" />
              ) : (
                <ChevronUp className="h-3.5 w-3.5" />
              )}
            </button>
          </div>
        </div>

        {!collapsed && (
          <div className="mt-2 flex flex-col gap-0.5 sm:flex-row sm:items-baseline sm:justify-between">
            <h2 className="text-sm font-extrabold text-[#141518]">
              {action.headline}
            </h2>
            <p className="text-xs text-[#52555E] sm:max-w-xl sm:text-right">
              {action.rationale_evidence}
            </p>
          </div>
        )}
      </div>
    </section>
  );
}
