"use client";

import { motion } from "motion/react";

export interface SlidingTabOption<T extends string> {
  value: T;
  label: string;
  disabled?: boolean;
  tooltip?: string;
}

interface SlidingTabsProps<T extends string> {
  options: Array<SlidingTabOption<T>>;
  value: T;
  onChange: (next: T) => void;
  layoutId: string;
  ariaLabel?: string;
  className?: string;
}

export function SlidingTabs<T extends string>({
  options,
  value,
  onChange,
  layoutId,
  ariaLabel,
  className = "",
}: SlidingTabsProps<T>) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className={`inline-flex h-9 items-center rounded-md border border-[var(--border)] bg-[var(--bg-canvas)] p-0.5 ${className}`}
    >
      {options.map((opt) => {
        const active = opt.value === value;
        const disabled = Boolean(opt.disabled);
        return (
          <span
            key={opt.value}
            title={opt.tooltip}
            className={disabled ? "cursor-not-allowed" : undefined}
          >
            <button
              type="button"
              role="tab"
              aria-selected={active}
              disabled={disabled}
              title={opt.tooltip}
              onClick={() => {
                if (!disabled) onChange(opt.value);
              }}
              className={`relative z-10 rounded-[5px] px-3 py-1 text-xs font-medium transition-colors ${
                disabled
                  ? "cursor-not-allowed text-[var(--fg-muted)] opacity-50"
                  : active
                    ? "cursor-pointer text-[var(--bg-canvas)]"
                    : "cursor-pointer text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
              }`}
            >
              {active && !disabled && (
                <motion.span
                  layoutId={layoutId}
                  transition={{ type: "spring", stiffness: 420, damping: 32 }}
                  className="absolute inset-0 -z-10 rounded-[5px] bg-[var(--fg-primary)]"
                />
              )}
              {opt.label}
            </button>
          </span>
        );
      })}
    </div>
  );
}
