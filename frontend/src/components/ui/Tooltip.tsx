"use client";

export function Tooltip({
  title,
  detail,
  x,
  y,
  visible,
}: {
  title: string;
  detail?: string;
  x: number;
  y: number;
  visible: boolean;
}) {
  if (!visible) return null;

  return (
    <div
      role="tooltip"
      className="pointer-events-none fixed z-50 border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-xs text-[var(--fg-primary)]"
      style={{
        left: `${x}px`,
        top: `${y}px`,
        transform: "translate(-50%, calc(-100% - 10px))",
        borderRadius: "var(--radius-xs)",
      }}
    >
      <div className="font-medium">{title}</div>
      {detail && <div className="mt-0.5 text-[var(--fg-secondary)]">{detail}</div>}
    </div>
  );
}
