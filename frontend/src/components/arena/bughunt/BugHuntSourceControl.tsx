"use client";

import { SlidingTabs } from "@/components/ui/SlidingTabs";
import type { BugHuntSourcePref } from "@/types/bugHunt";

interface BugHuntSourceControlProps {
  value: BugHuntSourcePref;
  liveEnabled: boolean;
  onChange: (next: BugHuntSourcePref) => void;
  layoutId?: string;
}

export function BugHuntSourceControl({
  value,
  liveEnabled,
  onChange,
  layoutId = "bughunt-source-tabs",
}: BugHuntSourceControlProps) {
  const effectiveValue: BugHuntSourcePref = liveEnabled ? value : "pool";

  return (
    <div className="flex flex-col items-start gap-1 sm:items-end">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[10px] uppercase tracking-wider text-[#94A3B8]">
          Code source
        </span>
        <SlidingTabs<BugHuntSourcePref>
          layoutId={layoutId}
          ariaLabel="Code source"
          value={effectiveValue}
          onChange={onChange}
          options={[
            {
              value: "live",
              label: "Live AI ⚡",
              disabled: !liveEnabled,
              tooltip: liveEnabled
                ? "Always generate a brand-new challenge live via LLM + sandbox"
                : "Live generation is turned off",
            },
            {
              value: "pool",
              label: "Pre-generated 📦",
              tooltip: "Serve instantly from the verified challenge pool",
            },
            {
              value: "auto",
              label: "Auto",
              disabled: !liveEnabled,
              tooltip: liveEnabled
                ? "Prefetch live challenges with automatic pool fallback"
                : "Live generation is turned off",
            },
          ]}
        />
      </div>
      <p className="font-mono text-[10px] text-[#64748B]">
        Live = new code every time, slower; Pre-generated = instant, verified pool.
      </p>
    </div>
  );
}
