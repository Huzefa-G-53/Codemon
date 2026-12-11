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
    <div className="flex items-center gap-2.5">
      <span className="text-xs font-medium text-[var(--fg-secondary)]">
        Source
      </span>
      <SlidingTabs<BugHuntSourcePref>
        layoutId={layoutId}
        ariaLabel="Code source"
        value={effectiveValue}
        onChange={onChange}
        options={[
          {
            value: "live",
            label: "Live",
            disabled: !liveEnabled,
            tooltip: liveEnabled
              ? "Generate a new challenge live via LLM and sandbox"
              : "Live generation is turned off",
          },
          {
            value: "pool",
            label: "Pool",
            tooltip: "Serve instantly from the verified challenge pool",
          },
          {
            value: "auto",
            label: "Auto",
            disabled: !liveEnabled,
            tooltip: liveEnabled
              ? "Prefer live generation with automatic pool fallback"
              : "Live generation is turned off",
          },
        ]}
      />
    </div>
  );
}
