"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Code2,
  Database,
  GitBranch,
  Lock,
  RefreshCw,
  Server,
  Unlock,
  XCircle,
  Zap,
} from "lucide-react";
import {
  checkHealth,
  fetchDemoUser,
  fetchSkillTree,
  type HealthResponse,
} from "@/lib/api";
import type { NodeStatus } from "@/types/skillTree";

type ServiceState = "checking" | "connected" | "error";

const SEEDED_CONCEPTS = [
  {
    slug: "variables-control-flow",
    title: "Variables, Types & Control Flow",
    tier: 1,
    languages: ["Python", "C17"],
    description:
      "Conditionals, loops, variable scoping, and primitive type boundaries.",
  },
  {
    slug: "functions-call-stack",
    title: "Functions & Call Stack Frames",
    tier: 1,
    languages: ["Python", "C17"],
    description:
      "Function invocation, pass-by-value vs pass-by-reference, and stack frame lifetimes.",
  },
  {
    slug: "arrays-memory-layout",
    title: "Arrays & Contiguous Memory Layout",
    tier: 2,
    languages: ["Python", "C17"],
    description:
      "Zero-indexed addressing, boundary validation, and linear traversal patterns.",
  },
  {
    slug: "pointers-references",
    title: "Pointers, Addresses & Dereferencing",
    tier: 2,
    languages: ["C17"],
    description:
      "Memory addresses, pointer arithmetic, null safety, and aliasing.",
  },
  {
    slug: "recursion-base-cases",
    title: "Recursion & Base Case Termination",
    tier: 3,
    languages: ["Python", "C17"],
    description:
      "Self-referential problem decomposition, base-case guards, and stack overflow prevention.",
  },
  {
    slug: "singly-linked-lists",
    title: "Singly Linked Lists & Node Manipulation",
    tier: 3,
    languages: ["C17"],
    description:
      "Dynamic node linking, head/tail pointer updates, and safe traversal without losing references.",
  },
];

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

function ConceptNodeStatusPill({ status }: { status?: NodeStatus }) {
  if (!status) return null;
  if (status === "MASTERED") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
        <CheckCircle2 className="h-3 w-3" />
        MASTERED
      </span>
    );
  }
  if (status === "UNLOCKED") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-cyan-500/40 bg-cyan-500/10 px-2 py-0.5 text-[10px] font-semibold text-cyan-300">
        <Unlock className="h-3 w-3" />
        UNLOCKED
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-950 px-2 py-0.5 text-[10px] font-medium text-slate-400">
      <Lock className="h-3 w-3" />
      LOCKED
    </span>
  );
}

export default function Home() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [fastapiState, setFastapiState] = useState<ServiceState>("checking");
  const [loading, setLoading] = useState(true);
  const [lastChecked, setLastChecked] = useState<string>("");
  const [statusBySlug, setStatusBySlug] = useState<Record<string, NodeStatus>>(
    {},
  );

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

    fetchDemoUser()
      .then((user) => fetchSkillTree(user.id))
      .then((tree) => {
        if (!active) return;
        const map: Record<string, NodeStatus> = {};
        for (const node of tree.nodes) {
          map[node.slug] = node.status;
        }
        setStatusBySlug(map);
      })
      .catch(() => {
        // Ignore if backend is offline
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
    <main className="flex flex-1 flex-col items-center justify-center bg-slate-950 px-6 py-12 text-slate-100">
      <div className="w-full max-w-4xl space-y-8">
        {/* Hero Skill Tree CTA */}
        <section className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-indigo-500/30 bg-gradient-to-r from-indigo-950/70 via-slate-900 to-slate-900 p-6 shadow-2xl">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3 py-1 text-xs font-medium text-indigo-300">
              <GitBranch className="h-3.5 w-3.5" />
              Concept-Node Dependency DAG
            </div>
            <h1 className="mt-3 text-2xl font-semibold tracking-tight text-white">
              Codemon Cognitive Learning Graph
            </h1>
            <p className="mt-1 text-sm text-slate-300">
              Explore your prerequisite skill tree, track BKT mastery gates, and
              launch directly into Teach-First workspaces.
            </p>
          </div>
          <Link
            href="/skill-tree"
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-3 text-sm font-semibold text-white shadow-lg transition hover:bg-indigo-500"
          >
            Open Interactive Skill Tree
            <ArrowRight className="h-4 w-4" />
          </Link>
        </section>

        {/* System Status Card */}
        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6 shadow-2xl">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <div className="inline-flex items-center gap-2 rounded-full border border-slate-800 bg-slate-950 px-3 py-1 text-xs font-medium text-slate-400">
                <Activity className="h-3.5 w-3.5 text-emerald-400" />
                System Telemetry
              </div>
              <h2 className="mt-2.5 text-lg font-semibold tracking-tight text-white">
                Service Connectivity
              </h2>
            </div>

            <button
              type="button"
              onClick={handleRefresh}
              disabled={loading}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-800 px-3.5 py-2 text-xs font-medium text-slate-200 transition hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
              />
              Refresh
            </button>
          </div>

          <div className="mt-5 grid gap-3 sm:grid-cols-3">
            {services.map((service) => {
              const Icon = service.icon;
              return (
                <div
                  key={service.name}
                  className="flex items-center justify-between rounded-xl border border-slate-800/90 bg-slate-950/70 px-4 py-3"
                >
                  <div className="flex items-center gap-2.5">
                    <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-slate-800 bg-slate-900 text-slate-300">
                      <Icon className="h-4 w-4" />
                    </div>
                    <div>
                      <p className="text-xs font-medium text-slate-100">
                        {service.name}
                      </p>
                      <p className="font-mono text-[10px] text-slate-500">
                        {service.description}
                      </p>
                    </div>
                  </div>
                  <StatusBadge
                    label={service.badgeLabel}
                    state={service.state}
                  />
                </div>
              );
            })}
          </div>

          <div className="mt-4 flex items-center justify-between border-t border-slate-800 pt-3 text-xs text-slate-500">
            <span>
              Overall status:{" "}
              <strong className="font-mono text-slate-300">
                {loading ? "checking..." : (health?.status ?? "error")}
              </strong>
            </span>
            <span>{lastChecked ? `Last checked at ${lastChecked}` : "—"}</span>
          </div>
        </section>

        {/* Concept Quick-Launch Cards */}
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-300">
              <Code2 className="h-4 w-4 text-indigo-400" />
              Adaptive Learning Workspaces
            </h2>
            <span className="text-xs text-slate-500">
              6 Seeded Concept Nodes
            </span>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {SEEDED_CONCEPTS.map((concept) => (
              <Link
                key={concept.slug}
                href={`/workspace/${concept.slug}`}
                className="group flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/60 p-5 transition hover:border-indigo-500/50 hover:bg-slate-900"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded-md border border-slate-700 bg-slate-950 px-2 py-0.5 font-mono text-[11px] text-slate-300">
                      Tier {concept.tier}
                    </span>
                    <ConceptNodeStatusPill
                      status={statusBySlug[concept.slug]}
                    />
                  </div>

                  <div className="mt-2 flex items-center gap-1">
                    {concept.languages.map((lang) => (
                      <span
                        key={lang}
                        className="rounded-md border border-indigo-500/20 bg-indigo-500/10 px-1.5 py-0.5 font-mono text-[10px] text-indigo-300"
                      >
                        {lang}
                      </span>
                    ))}
                  </div>

                  <h3 className="mt-2.5 text-sm font-semibold text-white group-hover:text-indigo-300">
                    {concept.title}
                  </h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
                    {concept.description}
                  </p>
                </div>

                <div className="mt-4 flex items-center justify-between border-t border-slate-800/80 pt-3 text-xs font-medium text-indigo-400">
                  <span>Open 3-Pane Workspace</span>
                  <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-1" />
                </div>
              </Link>
            ))}
          </div>
        </section>
      </div>
    </main>
  );
}
