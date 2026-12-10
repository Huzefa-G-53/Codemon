"use client";

export function Label({
  children,
  index,
  className = "",
}: {
  children: React.ReactNode;
  index?: string;
  className?: string;
}) {
  return (
    <p
      className={`text-sm font-medium tracking-[0.02em] text-[var(--fg-secondary)] ${className}`}
    >
      {index ? `${index} · ` : ""}
      {children}
    </p>
  );
}
