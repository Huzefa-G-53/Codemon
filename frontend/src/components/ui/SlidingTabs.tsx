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
      className={`inline-flex items-center rounded-[4px] border border-[#272E42] bg-[#0C0E14] p-0.5 ${className}`}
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
              className={`relative z-10 rounded-[3px] px-2.5 py-1 font-mono text-[11px] transition-colors ${
                disabled
                  ? "cursor-not-allowed text-[#475569] opacity-60"
                  : active
                    ? "cursor-pointer font-semibold text-[#F8FAFC]"
                    : "cursor-pointer text-[#94A3B8] hover:text-[#E2E8F0]"
              }`}
            >
              {active && !disabled && (
                <motion.span
                  layoutId={layoutId}
                  transition={{ type: "spring", stiffness: 420, damping: 32 }}
                  className="absolute inset-0 -z-10 rounded-[3px] border border-[#38BDF8]/40 bg-[#1B2436]"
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
