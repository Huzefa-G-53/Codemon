"use client";

import { useEffect, useState } from "react";

export function OfflineBanner() {
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    const update = () => setOffline(!navigator.onLine);
    update();
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);

  if (!offline) return null;

  return (
    <div
      role="status"
      className="border-b border-[var(--danger)]/40 bg-[var(--danger-soft)] px-4 py-2 text-center text-xs font-medium text-[var(--fg-primary)]"
    >
      Network offline. Sandbox execution and telemetry sync paused until connection returns.
    </div>
  );
}
