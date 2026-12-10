"use client";

import React from "react";
import { Loader2 } from "lucide-react";
import { Magnetic } from "@/components/ui/Magnetic";
import { MOTION_DURATIONS_MS, MOTION_EASINGS } from "@/components/motion/tokens";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type ButtonSize = "sm" | "md" | "lg";

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  magnetic?: boolean;
  rollLabel?: boolean;
  iconLeft?: React.ReactNode;
  iconRight?: React.ReactNode;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "bg-[var(--fg-primary)] text-[var(--bg-canvas)] border border-[var(--fg-primary)] hover:bg-[var(--accent)] hover:border-[var(--accent)] hover:text-[var(--accent-fg)]",
  secondary:
    "bg-transparent text-[var(--fg-primary)] border border-[var(--border-strong)] hover:border-[var(--fg-primary)]",
  ghost:
    "bg-transparent text-[var(--fg-secondary)] border border-transparent hover:text-[var(--fg-primary)]",
  danger:
    "bg-[var(--accent)] text-[var(--accent-fg)] border border-[var(--accent)] hover:bg-[var(--accent-hover)]",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "h-9 px-3.5 text-[13px] gap-2",
  md: "h-10 px-4 text-sm gap-2",
  lg: "h-12 px-6 text-sm gap-2.5",
};

export function Button({
  variant = "secondary",
  size = "md",
  loading = false,
  magnetic = false,
  rollLabel = true,
  iconLeft,
  iconRight,
  disabled,
  className = "",
  children,
  ...rest
}: ButtonProps) {
  const isSimpleText =
    rollLabel &&
    (typeof children === "string" || typeof children === "number");

  const buttonEl = (
    <button
      {...rest}
      disabled={disabled || loading}
      className={`group relative inline-flex cursor-pointer items-center justify-center overflow-hidden rounded-[2px] font-medium tracking-[-0.01em] transition-colors disabled:cursor-not-allowed disabled:opacity-45 ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${className}`}
      style={{
        transitionDuration: `${MOTION_DURATIONS_MS.fast}ms`,
        transitionTimingFunction: MOTION_EASINGS.expoOutCss,
      }}
    >
      {loading ? (
        <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.5} />
      ) : (
        iconLeft
      )}

      {isSimpleText ? (
        <span className="relative inline-block h-[1.25em] overflow-hidden leading-[1.25em]">
          <span
            className="block transition-transform group-hover:-translate-y-full"
            style={{
              transitionDuration: `${MOTION_DURATIONS_MS.base}ms`,
              transitionTimingFunction: MOTION_EASINGS.expoOutCss,
            }}
          >
            {children}
          </span>
          <span
            aria-hidden="true"
            className="block transition-transform group-hover:-translate-y-full"
            style={{
              transitionDuration: `${MOTION_DURATIONS_MS.base}ms`,
              transitionTimingFunction: MOTION_EASINGS.expoOutCss,
            }}
          >
            {children}
          </span>
        </span>
      ) : (
        <span>{children}</span>
      )}

      {!loading && iconRight}
    </button>
  );

  if (magnetic && !disabled && !loading) {
    return <Magnetic>{buttonEl}</Magnetic>;
  }

  return buttonEl;
}
