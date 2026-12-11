"use client";

import { AnimatePresence, motion } from "motion/react";
import { X } from "lucide-react";
import { MOTION_DURATIONS, MOTION_EASINGS } from "@/components/motion/tokens";

interface PanelProps {
  open: boolean;
  onClose: () => void;
  title: string;
  eyebrow?: string;
  className?: string;
  children: React.ReactNode;
}

export function Panel({
  open,
  onClose,
  title,
  eyebrow,
  className = "",
  children,
}: PanelProps) {
  return (
    <AnimatePresence>
      {open && (
        <motion.aside
          aria-label={title}
          initial={{ clipPath: "inset(0 0 0 100%)", opacity: 0.9 }}
          animate={{ clipPath: "inset(0 0 0 0%)", opacity: 1 }}
          exit={{ clipPath: "inset(0 0 0 100%)", opacity: 0.9 }}
          transition={{
            duration: MOTION_DURATIONS.slow,
            ease: MOTION_EASINGS.expoOut,
          }}
          className={`w-full shrink-0 border-t border-[var(--border)] bg-[var(--bg-surface)] p-6 lg:w-[400px] lg:border-t-0 lg:border-l lg:p-8 ${className}`}
        >
          <div className="flex items-start justify-between gap-4 border-b border-[var(--border)] pb-5">
            <div>
              {eyebrow && (
                <p className="text-xs font-medium text-[var(--accent)]">
                  {eyebrow}
                </p>
              )}
              <h2 className="mt-2 text-xl font-medium tracking-[-0.025em] text-[var(--fg-primary)]">
                {title}
              </h2>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close panel"
              className="flex h-9 w-9 cursor-pointer items-center justify-center border border-[var(--border)] text-[var(--fg-secondary)] transition-colors hover:border-[var(--border-strong)] hover:text-[var(--fg-primary)]"
            >
              <X className="h-4 w-4" strokeWidth={1.5} />
            </button>
          </div>
          <div className="mt-6">{children}</div>
        </motion.aside>
      )}
    </AnimatePresence>
  );
}
