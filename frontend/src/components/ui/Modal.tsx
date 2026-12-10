"use client";

import { useEffect, type ReactNode } from "react";
import { AnimatePresence, motion } from "motion/react";
import { X } from "lucide-react";
import { useMotionPreferences } from "@/components/motion/MotionProvider";
import { MOTION_DURATIONS, MOTION_EASINGS } from "@/components/motion/tokens";

interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  maxWidthClass?: string;
  children: ReactNode;
}

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  maxWidthClass = "max-w-3xl",
  children,
}: ModalProps) {
  const { prefersReducedMotion } = useMotionPreferences();

  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={prefersReducedMotion ? { opacity: 1 } : { opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={prefersReducedMotion ? { opacity: 0 } : { opacity: 0 }}
          transition={{ duration: MOTION_DURATIONS.fast }}
          onClick={onClose}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-[2px] sm:p-6"
        >
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label={title}
            initial={
              prefersReducedMotion
                ? { opacity: 1 }
                : { opacity: 0, y: 12, scale: 0.99 }
            }
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={
              prefersReducedMotion
                ? { opacity: 0 }
                : { opacity: 0, y: 8, scale: 0.99 }
            }
            transition={{
              duration: MOTION_DURATIONS.base,
              ease: MOTION_EASINGS.expoOut,
            }}
            onClick={(e) => e.stopPropagation()}
            className={`flex max-h-[88vh] w-full flex-col overflow-hidden rounded-[8px] bg-[var(--bg-canvas)] text-[var(--fg-primary)] shadow-2xl ${maxWidthClass}`}
          >
            <div className="flex shrink-0 items-start justify-between gap-4 px-6 pt-6 pb-4">
              <div>
                <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--fg-primary)]">
                  {title}
                </h2>
                {subtitle && (
                  <p className="mt-1 text-[14px] text-[var(--fg-secondary)]">
                    {subtitle}
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label={`Close ${title}`}
                className="flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-[6px] bg-[var(--bg-surface)] text-[var(--fg-secondary)] transition-colors hover:bg-[var(--bg-elevated)] hover:text-[var(--fg-primary)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto px-6 pt-2 pb-6">
              {children}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
