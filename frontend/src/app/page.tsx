"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Database,
  RefreshCw,
  Server,
  XCircle,
  Zap,
} from "lucide-react";
import { checkHealth, type HealthResponse } from "@/lib/api";

type ServiceState = "checking" | "connected" | "error";

function StatusBadge({
  label,
  state,
}: {
  label: string;
  state: ServiceState;
}) {
  if (state === "checking") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-zinc-700 bg-zinc-800/80 px-3 py-1 text-xs font-medium text-zinc-300">
        <span className="h-2 w-2 animate-pulse rounded-full bg-amber-400" />
        Checking
      </span>
    );
  }

  if (state === "connected") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-400">
        <CheckCircle2 className="h-3.5 w-3.5" />
        {label}
      </span>
    );
  }

  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-500/30 bg-rose-500/10 px-3 py-1 text-xs font-medium text-rose-400">
      <XCircle className="h-3.5 w-3.5" />
      Disconnected
    </span>
  );
}

export default function Home() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [fastapiState, setFastapiState] = useState<ServiceState>("checking");
  const [loading, setLoading] = useState(true);
  const [lastChecked, setLastChecked] = useState<string>("");

  const runHealthCheck = useCallback(async () => {
    try {
      const data = await checkHealth();
      setHealth(data);
      setFastapiState("connected");
    } catch {
      setHealth({
        status: "error",
        postgres: "error",
        redis: "error",
      });
      setFastapiState("error");
    } finally {
      setLoading(false);
      setLastChecked(new Date().toLocaleTimeString());
    }
  }, []);

  const handleRefresh = useCallback(() => {
    setLoading(true);
    void runHealthCheck();
  }, [runHealthCheck]);

  useEffect(() => {
    let active = true;
    checkHealth()
      .then((data) => {
        if (!active) return;
        setHealth(data);
        setFastapiState("connected");
      })
      .catch(() => {
        if (!active) return;
        setHealth({
          status: "error",
          postgres: "error",
          redis: "error",
        });
        setFastapiState("error");
      })
      .finally(() => {
        if (!active) return;
        setLoading(false);
        setLastChecked(new Date().toLocaleTimeString());
      });
    return () => {
      active = false;
    };
  }, []);

  const postgresState: ServiceState = loading
    ? "checking"
    : health?.postgres === "connected"
      ? "connected"
      : "error";

  const redisState: ServiceState = loading
    ? "checking"
    : health?.redis === "connected"
      ? "connected"
      : "error";

  const services = [
    {
      name: "FastAPI Backend",
      description: "GET /api/v1/health",
      icon: Server,
      state: loading ? ("checking" as const) : fastapiState,
      badgeLabel: "Online",
    },
    {
      name: "PostgreSQL 16",
      description: "Async SQLAlchemy (SELECT 1)",
      icon: Database,
      state: postgresState,
      badgeLabel: "Connected",
    },
    {
      name: "Redis 7",
      description: "Async Pool (PING)",
      icon: Zap,
      state: redisState,
      badgeLabel: "Connected",
    },
  ];

  return (
    <main className="flex flex-1 items-center justify-center bg-zinc-950 px-6 py-16 text-zinc-100">
      <div className="w-full max-w-xl rounded-2xl border border-zinc-800 bg-zinc-900/70 p-8 shadow-2xl">
        <div className="flex items-start justify-between gap-4">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-zinc-800 bg-zinc-950 px-3 py-1 text-xs font-medium text-zinc-400">
              <Activity className="h-3.5 w-3.5 text-emerald-400" />
              Step 0 · Infrastructure Telemetry
            </div>
            <h1 className="mt-4 text-2xl font-semibold tracking-tight text-white">
              Codemon System Status
            </h1>
            <p className="mt-1 text-sm text-zinc-400">
              Live connectivity check across FastAPI, PostgreSQL, and Redis.
            </p>
          </div>

          <button
            type="button"
            onClick={handleRefresh}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-lg border border-zinc-700 bg-zinc-800 px-3.5 py-2 text-xs font-medium text-zinc-200 transition hover:bg-zinc-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
            />
            Refresh
          </button>
        </div>

        <div className="mt-8 space-y-3">
          {services.map((service) => {
            const Icon = service.icon;
            return (
              <div
                key={service.name}
                className="flex items-center justify-between rounded-xl border border-zinc-800/90 bg-zinc-950/70 px-4 py-3.5"
              >
                <div className="flex items-center gap-3">
                  <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-800 bg-zinc-900 text-zinc-300">
                    <Icon className="h-4 w-4" />
                  </div>
                  <div>
                    <p className="text-sm font-medium text-zinc-100">
                      {service.name}
                    </p>
                    <p className="font-mono text-xs text-zinc-500">
                      {service.description}
                    </p>
                  </div>
                </div>
                <StatusBadge label={service.badgeLabel} state={service.state} />
              </div>
            );
          })}
        </div>

        <div className="mt-6 flex items-center justify-between border-t border-zinc-800 pt-4 text-xs text-zinc-500">
          <span>
            Overall status:{" "}
            <strong className="font-mono text-zinc-300">
              {loading ? "checking..." : (health?.status ?? "error")}
            </strong>
          </span>
          <span>{lastChecked ? `Last checked at ${lastChecked}` : "—"}</span>
        </div>
      </div>
    </main>
  );
}
