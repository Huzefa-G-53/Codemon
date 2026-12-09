"use client";

import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Circle,
  Clock,
  Loader2,
  Search,
  Sparkles,
} from "lucide-react";
import {
  fetchArenaDsaProblems,
  type ArenaDsaProblemsListResponse,
} from "@/lib/api";
import { DsaSolverView } from "@/components/arena/DsaSolverView";

interface DsaPracticeSectionProps {
  userId: string | null;
  onTelemetryRefresh: () => void | Promise<void>;
}

const PAGE_SIZE = 25;

export function DsaPracticeSection({
  userId,
  onTelemetryRefresh,
}: DsaPracticeSectionProps) {
  const [selectedSlug, setSelectedSlug] = useState<string | null>(null);
  const [difficulty, setDifficulty] = useState<string>("all");
  const [tag, setTag] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [page, setPage] = useState(1);

  const [data, setData] = useState<ArenaDsaProblemsListResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedSearch(searchInput);
      setPage(1);
    }, 250);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  const loadProblems = useCallback(async () => {
    try {
      const res = await fetchArenaDsaProblems({
        difficulty,
        tag,
        search: debouncedSearch,
        status: statusFilter,
        page,
        page_size: PAGE_SIZE,
        user_id: userId,
      });
      setData(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load DSA problem bank");
    }
  }, [difficulty, tag, debouncedSearch, statusFilter, page, userId]);

  useEffect(() => {
    if (selectedSlug) return;
    let active = true;
    void fetchArenaDsaProblems({
      difficulty,
      tag,
      search: debouncedSearch,
      status: statusFilter,
      page,
      page_size: PAGE_SIZE,
      user_id: userId,
    })
      .then((res) => {
        if (!active) return;
        setData(res);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load DSA problem bank");
      });
    return () => {
      active = false;
    };
  }, [difficulty, tag, debouncedSearch, statusFilter, page, userId, selectedSlug]);

  if (selectedSlug) {
    return (
      <DsaSolverView
        key={selectedSlug}
        slug={selectedSlug}
        userId={userId}
        onBack={() => setSelectedSlug(null)}
        onSolvedOrSubmitted={async () => {
          await onTelemetryRefresh();
          await loadProblems();
        }}
      />
    );
  }

  const counts = data?.counts_by_difficulty ?? { all: 250, easy: 100, medium: 100, hard: 50 };
  const solved = data?.solved_by_difficulty ?? { all: 0, easy: 0, medium: 0, hard: 0 };

  return (
    <section className="space-y-5">
      {/* Difficulty Selector Cards */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {(
          [
            {
              key: "all",
              label: "All",
              accent: "border-[#38BDF8]/40 text-[#38BDF8]",
              activeRing: "ring-2 ring-[#38BDF8]/50 bg-[#141822]",
            },
            {
              key: "easy",
              label: "Easy",
              accent: "border-[#15803D]/50 text-[#4ADE80]",
              activeRing: "ring-2 ring-[#15803D] bg-[#15803D]/10",
            },
            {
              key: "medium",
              label: "Medium",
              accent: "border-[#F59E0B]/50 text-[#FCD34D]",
              activeRing: "ring-2 ring-[#F59E0B]/70 bg-[#F59E0B]/10",
            },
            {
              key: "hard",
              label: "Hard",
              accent: "border-[#E04F33]/50 text-[#FCA5A5]",
              activeRing: "ring-2 ring-[#E04F33] bg-[#E04F33]/10",
            },
          ] as const
        ).map((card) => {
          const active = difficulty === card.key;
          return (
            <button
              key={card.key}
              type="button"
              onClick={() => {
                setDifficulty(card.key);
                setPage(1);
              }}
              className={`cursor-pointer rounded-2xl border p-4 text-left transition-all ${card.accent} ${
                active
                  ? card.activeRing
                  : "border-[#272E42] bg-[#141822]/90 hover:border-[#475569]"
              }`}
            >
              <div className="font-mono text-[11px] font-bold uppercase tracking-wider opacity-85">
                {card.label}
              </div>
              <div className="mt-1.5 text-2xl font-black text-white">
                {solved[card.key] ?? 0}{" "}
                <span className="text-sm font-semibold text-[#94A3B8]">
                  / {counts[card.key] ?? 0}
                </span>
              </div>
            </button>
          );
        })}
      </div>

      {/* Filter Controls */}
      <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-[#272E42] bg-[#141822]/90 p-3.5">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#94A3B8]" />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search by #ID, problem title, or topic..."
            className="w-full rounded-xl border border-[#272E42] bg-[#0C0E14] py-2 pl-9 pr-3 text-xs text-white placeholder:text-[#64748B] focus:border-[#E04F33] focus:outline-none"
          />
        </div>

        <select
          value={tag}
          onChange={(e) => {
            setTag(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by topic tag"
          className="rounded-xl border border-[#272E42] bg-[#0C0E14] px-3 py-2 text-xs font-medium text-[#E2E8F0] focus:border-[#E04F33] focus:outline-none"
        >
          <option value="all">All Topics</option>
          {(data?.available_tags ?? []).map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>

        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by completion status"
          className="rounded-xl border border-[#272E42] bg-[#0C0E14] px-3 py-2 text-xs font-medium text-[#E2E8F0] focus:border-[#E04F33] focus:outline-none"
        >
          <option value="all">All Status</option>
          <option value="solved">Solved</option>
          <option value="attempted">Attempted</option>
          <option value="unsolved">Unsolved</option>
        </select>
      </div>

      {/* Problems Table */}
      <div className="overflow-hidden rounded-3xl border border-[#272E42] bg-[#141822]/90">
        {error ? (
          <div className="p-6 text-xs text-[#FECACA]">{error}</div>
        ) : !data ? (
          <div className="flex h-48 items-center justify-center gap-2 text-xs text-[#94A3B8]">
            <Loader2 className="h-4 w-4 animate-spin text-[#E04F33]" />
            Loading DSA bank...
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#272E42] bg-[#0C0E14] font-mono text-[10px] uppercase tracking-wider text-[#94A3B8]">
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Problem</th>
                  <th className="px-4 py-3">Topics</th>
                  <th className="px-4 py-3">Difficulty</th>
                  <th className="px-4 py-3">XP</th>
                  <th className="px-4 py-3">Best Runtime</th>
                </tr>
              </thead>
              <tbody>
                {(data?.items ?? []).length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-[#94A3B8]">
                      No DSA problems matched your filters.
                    </td>
                  </tr>
                ) : (
                  (data?.items ?? []).map((item) => (
                    <tr
                      key={item.slug}
                      onClick={() => setSelectedSlug(item.slug)}
                      className="cursor-pointer border-b border-[#272E42]/60 transition-colors hover:bg-[#1E2538]"
                    >
                      <td className="px-4 py-3">
                        {item.solved ? (
                          <CheckCircle2 className="h-4 w-4 text-[#4ADE80]" />
                        ) : item.attempted ? (
                          <Clock className="h-4 w-4 text-[#FCD34D]" />
                        ) : (
                          <Circle className="h-4 w-4 text-[#475569]" />
                        )}
                      </td>
                      <td className="px-4 py-3 font-semibold text-white">
                        <span className="mr-2 font-mono text-[#94A3B8]">
                          #{item.question_id}
                        </span>
                        {item.title}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-1">
                          {item.tags.slice(0, 3).map((t) => (
                            <span
                              key={t}
                              className="rounded-md border border-[#272E42] bg-[#0C0E14] px-2 py-0.5 text-[10px] text-[#CBD5E1]"
                            >
                              {t}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-bold uppercase ${
                            item.difficulty === "easy"
                              ? "border-[#15803D]/50 bg-[#15803D]/15 text-[#4ADE80]"
                              : item.difficulty === "medium"
                                ? "border-[#F59E0B]/50 bg-[#F59E0B]/15 text-[#FCD34D]"
                                : "border-[#E04F33]/50 bg-[#E04F33]/15 text-[#FCA5A5]"
                          }`}
                        >
                          {item.difficulty}
                        </span>
                      </td>
                      <td className="px-4 py-3 font-mono text-[#FCD34D]">
                        <span className="inline-flex items-center gap-1">
                          <Sparkles className="h-3 w-3" />+{item.xp_reward}
                        </span>
                      </td>
                      <td className="px-4 py-3 font-mono text-[#94A3B8]">
                        {item.best_runtime_ms !== null
                          ? `${item.best_runtime_ms} ms`
                          : "—"}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#272E42] bg-[#0C0E14] px-4 py-3 text-xs text-[#94A3B8]">
          <span>
            Showing {data?.items.length ?? 0} of {data?.total ?? 0} problems
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={!data || page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#272E42] bg-[#141822] px-2.5 py-1 text-xs font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Previous
            </button>
            <span className="font-mono text-xs text-white">
              Page {data?.page ?? 1} of {data?.total_pages ?? 1}
            </span>
            <button
              type="button"
              disabled={!data || page >= data.total_pages}
              onClick={() => setPage((p) => p + 1)}
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-[#272E42] bg-[#141822] px-2.5 py-1 text-xs font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
