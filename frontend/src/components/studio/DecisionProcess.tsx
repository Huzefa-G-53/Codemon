"use client";

import { useState } from "react";

const STEPS = [
  {
    code: "00",
    title: "Diagnose",
    metric: "P(L0) = 0.25",
    description:
      "Every chapter starts with a Bayesian prior and error profile before your first run.",
  },
  {
    code: "01",
    title: "Teach",
    metric: "Beats 01–05",
    description:
      "Learn Mode pairs short lesson beats with stack-frame and memory traces.",
  },
  {
    code: "02",
    title: "Practice",
    metric: "Q1 → Q4",
    description:
      "Four distinct problems compile and run inside an isolated container.",
  },
  {
    code: "03",
    title: "Gate",
    metric: "≥80% + 4/4",
    description:
      "Mastery unlocks when BKT reaches 80% and all four distinct problems pass.",
  },
  {
    code: "04",
    title: "Escalate",
    metric: "Elo + Calibration",
    description:
      "Cleared chapters unlock Boss Raids, Ranked Duels, and daily stdout drills.",
  },
] as const;

export function DecisionProcess() {
  const [activeIndex, setActiveIndex] = useState(0);

  return (
    <div className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
      {STEPS.map((step, idx) => {
        const active = idx === activeIndex;
        return (
          <button
            key={step.code}
            type="button"
            onClick={() => setActiveIndex(idx)}
            className={`editorial-row grid w-full cursor-pointer grid-cols-12 items-baseline gap-4 py-6 text-left ${
              active ? "bg-[var(--bg-canvas)] px-3" : "px-2"
            }`}
          >
            <span
              className={`col-span-2 text-sm font-medium tabular-nums ${
                active ? "text-[var(--accent)]" : "text-[var(--fg-secondary)]"
              }`}
            >
              {step.code}
            </span>
            <div className="col-span-10">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h3 className="text-lg font-medium text-[var(--fg-primary)]">
                  {step.title}
                </h3>
                <span className="text-sm font-medium text-[var(--fg-secondary)]">
                  {step.metric}
                </span>
              </div>
              <p className="mt-1.5 text-[15px] leading-relaxed text-[var(--fg-secondary)]">
                {step.description}
              </p>
            </div>
          </button>
        );
      })}
    </div>
  );
}
