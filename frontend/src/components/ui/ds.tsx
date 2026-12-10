"use client";

import React from "react";
import { RefreshCw } from "lucide-react";
import { Button, type ButtonProps } from "@/components/ui/Button";
import { Label } from "@/components/ui/Label";

export { Button, type ButtonProps };

export type SemanticTone =
  | "neutral"
  | "accent"
  | "green"
  | "emerald"
  | "amber"
  | "red"
  | "blue";

const TONE_MAP: Record<SemanticTone, string> = {
  neutral: "border-[var(--border)] text-[var(--fg-secondary)]",
  accent: "border-[var(--accent-border)] text-[var(--accent)]",
  green: "border-[var(--border-strong)] text-[var(--fg-primary)]",
  emerald: "border-[var(--border-strong)] text-[var(--fg-primary)]",
  amber: "border-[var(--border-strong)] text-[var(--fg-secondary)]",
  red: "border-[var(--danger-border)] text-[var(--danger)]",
  blue: "border-[var(--border-strong)] text-[var(--fg-primary)]",
};

export function Chip({
  tone = "neutral",
  className = "",
  children,
}: {
  tone?: SemanticTone;
  mono?: boolean;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-[2px] border px-2.5 py-0.5 text-xs font-medium leading-tight tabular-nums ${TONE_MAP[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function Card({
  className = "",
  padding,
  children,
}: {
  className?: string;
  level?: number;
  padding?: string;
  children: React.ReactNode;
}) {
  const padClass =
    padding === "none"
      ? "p-0"
      : padding === "sm"
        ? "p-3"
        : padding === "lg"
          ? "p-6"
          : "p-5";
  return (
    <div
      className={`border border-[var(--border)] bg-[var(--bg-surface)] ${padClass} ${className}`}
    >
      {children}
    </div>
  );
}

export function ProgressBar({
  value,
  max = 100,
  tone = "accent",
  height,
  className = "",
}: {
  value: number;
  max?: number;
  tone?: SemanticTone;
  height?: string;
  className?: string;
}) {
  const pct = Math.max(0, Math.min(100, (value / Math.max(1, max)) * 100));
  const color =
    tone === "green" || tone === "emerald"
      ? "var(--success)"
      : tone === "red"
        ? "var(--danger)"
        : tone === "amber"
          ? "var(--warning)"
          : tone === "neutral"
            ? "var(--fg-primary)"
            : "var(--accent)";
  return (
    <div
      className={`w-full bg-[var(--border)] ${className}`}
      style={{ height: height ?? "2px" }}
    >
      <div
        className="h-full transition-all duration-300"
        style={{ width: `${pct}%`, backgroundColor: color }}
      />
    </div>
  );
}

export function StatusPill({
  tone = "neutral",
  label,
  children,
  pulse = false,
  className = "",
}: {
  tone?: SemanticTone;
  label?: string;
  children?: React.ReactNode;
  mono?: boolean;
  pulse?: boolean;
  className?: string;
}) {
  const dotColor =
    tone === "green" || tone === "emerald"
      ? "var(--success)"
      : tone === "red"
        ? "var(--danger)"
        : tone === "amber"
          ? "var(--warning)"
          : tone === "accent"
            ? "var(--accent)"
            : "var(--fg-muted)";
  return (
    <span
      className={`inline-flex items-center gap-2 text-xs font-medium text-[var(--fg-secondary)] ${className}`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${pulse ? "animate-pulse" : ""}`}
        style={{ backgroundColor: dotColor }}
      />
      <span>{label ?? children}</span>
    </span>
  );
}

export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
  className = "",
}: {
  options: Array<{ value: T; label: string }>;
  value: T;
  onChange: (next: T) => void;
  ariaLabel?: string;
  className?: string;
}) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className={`inline-flex border border-[var(--border)] bg-[var(--bg-canvas)] ${className}`}
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            role="tab"
            aria-selected={active}
            type="button"
            onClick={() => onChange(opt.value)}
            className={`cursor-pointer px-3.5 py-2 text-[13px] font-medium transition-colors ${
              active
                ? "bg-[var(--fg-primary)] text-[var(--bg-canvas)]"
                : "text-[var(--fg-secondary)] hover:text-[var(--fg-primary)]"
            }`}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

export function EditorialLabel({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return <Label className={className}>{children}</Label>;
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return <div aria-hidden="true" className={`codemon-skeleton ${className}`} />;
}

export function EmptyState({
  title,
  description,
  action,
  className = "",
}: {
  title: string;
  description?: string;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`flex flex-col items-start justify-between gap-4 border-y border-[var(--border)] py-6 sm:flex-row sm:items-center ${className}`}
    >
      <div>
        <p className="text-[15px] font-medium text-[var(--fg-primary)]">
          {title}
        </p>
        {description && (
          <p className="mt-1 text-sm text-[var(--fg-secondary)]">{description}</p>
        )}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

export function ErrorState({
  title = "Unable to load data",
  message,
  onRetry,
  className = "",
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div
      role="alert"
      className={`border border-[var(--danger-border)] bg-[var(--danger-soft)] px-5 py-4 ${className}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-[15px] font-medium text-[var(--fg-primary)]">
            {title}
          </p>
          <p className="mt-1 text-sm text-[var(--fg-secondary)]">{message}</p>
        </div>
        {onRetry && (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={onRetry}
            iconLeft={<RefreshCw className="h-3.5 w-3.5" strokeWidth={1.5} />}
          >
            Retry
          </Button>
        )}
      </div>
    </div>
  );
}

export function MasteryGateMeter({
  bktPercent,
  bktPct,
  solvedCount,
  requiredCount = 4,
  compact = false,
}: {
  bktPercent?: number;
  bktPct?: number;
  solvedCount: number;
  requiredCount?: number;
  transferPasses?: number;
  compact?: boolean;
}) {
  const rawBkt = bktPercent ?? bktPct ?? 0;
  const clampedBkt = Math.max(0, Math.min(100, Math.round(rawBkt)));
  const bktPass = clampedBkt >= 80;
  const solvedPass = solvedCount >= requiredCount;

  if (compact) {
    return (
      <div className="inline-flex items-center gap-2.5 text-xs font-medium tabular-nums text-[var(--fg-secondary)]">
        <span className={bktPass ? "text-[var(--fg-primary)]" : "text-[var(--fg-primary)]"}>
          BKT {clampedBkt}%
        </span>
        <span className="text-[var(--fg-muted)]">/</span>
        <span className={solvedPass ? "text-[var(--fg-primary)]" : "text-[var(--fg-primary)]"}>
          {Math.min(solvedCount, requiredCount)}/{requiredCount}
        </span>
      </div>
    );
  }

  return (
    <div className="space-y-3.5 border-t border-[var(--border)] pt-4">
      <div className="flex items-center justify-between text-xs font-medium">
        <span className="text-[var(--fg-secondary)]">Mastery gate</span>
        <span
          className={
            bktPass && solvedPass
              ? "text-[var(--accent)]"
              : "text-[var(--fg-primary)]"
          }
        >
          {bktPass && solvedPass ? "Open" : "Locked"}
        </span>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <div className="mb-2 flex items-baseline justify-between text-xs">
            <span className="text-[var(--fg-secondary)]">BKT probability</span>
            <span className="font-medium tabular-nums text-[var(--fg-primary)]">
              {clampedBkt}% / 80%
            </span>
          </div>
          <div className="relative h-[2px] w-full bg-[var(--border)]">
            <div
              className="h-full transition-all duration-500"
              style={{
                width: `${clampedBkt}%`,
                backgroundColor: bktPass ? "var(--success)" : "var(--accent)",
              }}
            />
            <div
              className="absolute -top-[4px] h-[10px] w-[1px] bg-[var(--fg-primary)]"
              style={{ left: "80%" }}
              aria-hidden="true"
            />
          </div>
        </div>

        <div>
          <div className="mb-2 flex items-baseline justify-between text-xs">
            <span className="text-[var(--fg-secondary)]">Distinct problems</span>
            <span className="font-medium tabular-nums text-[var(--fg-primary)]">
              {Math.min(solvedCount, requiredCount)} / {requiredCount}
            </span>
          </div>
          <div className="grid grid-cols-4 gap-1">
            {Array.from({ length: requiredCount }).map((_, idx) => (
              <div
                key={idx}
                className="h-[2px] transition-colors duration-300"
                style={{
                  backgroundColor:
                    idx < solvedCount
                      ? solvedPass
                        ? "var(--success)"
                        : "var(--fg-primary)"
                      : "var(--border)",
                }}
              />
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export function ArtDirectionFrame({
  aspect = "16 / 9",
  mobileAutoHeight = false,
  children,
  className = "",
}: {
  index?: string;
  title?: string;
  aspect?: string;
  mobileAutoHeight?: boolean;
  note?: string;
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`relative w-full overflow-hidden border border-[var(--border)] bg-[var(--bg-surface)] ${
        mobileAutoHeight ? "md:aspect-[21/9]" : ""
      } ${className}`}
      style={mobileAutoHeight ? undefined : { aspectRatio: aspect }}
    >
      {children}
    </div>
  );
}
