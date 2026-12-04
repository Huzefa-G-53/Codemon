"use client";

import { motion } from "motion/react";

export interface SlidingTabItem<T extends string = string> {
  id: T;
  label: string;
  activeTextClass?: string;
}

interface SlidingTabsProps<T extends string = string> {
  items: SlidingTabItem<T>[];
  activeId: T;
  onChange: (id: T) => void;
  layoutId: string;
  className?: string;
  pillClassName?: string;
}

export function SlidingTabs<T extends string = string>({
  items,
  activeId,
  onChange,
  layoutId,
  className = "flex items-center gap-1 rounded-xl border border-[#E2DFD7] bg-[#F1EFEA] p-1",
  pillClassName = "rounded-lg border border-[#E2DFD7] bg-white shadow-2xs",
}: SlidingTabsProps<T>) {
  return (
    <div className={className}>
      {items.map((item) => {
        const isActive = item.id === activeId;
        return (
          <button
            key={item.id}
            type="button"
            onClick={() => onChange(item.id)}
            className={`relative cursor-pointer rounded-lg px-3.5 py-1.5 text-xs transition-colors ${
              isActive
                ? `font-bold ${item.activeTextClass ?? "text-[#141518]"}`
                : "font-medium text-[#52555E] hover:text-[#141518]"
            }`}
          >
            {isActive && (
              <motion.span
                layoutId={layoutId}
                transition={{ type: "spring", stiffness: 420, damping: 32 }}
                className={`absolute inset-0 z-0 ${pillClassName}`}
              />
            )}
            <span className="relative z-10">{item.label}</span>
          </button>
        );
      })}
    </div>
  );
}
