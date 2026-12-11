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
import { readUserUiState, writeUserUiState } from "@/lib/persistence";
import { useAuthStore } from "@/store/useAuthStore";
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
  const activeUsername = useAuthStore((s) => s.activeUser?.username ?? null);
  return (
    <DsaPracticeSectionInner
      key={activeUsername ?? "__anon__"}
      activeUsername={activeUsername}
      userId={userId}
      onTelemetryRefresh={onTelemetryRefresh}
    />
  );
}

function DsaPracticeSectionInner({
  activeUsername,
  userId,
  onTelemetryRefresh,
}: DsaPracticeSectionProps & { activeUsername: string | null }) {
  const [initialUi] = useState(() => readUserUiState(activeUsername));
  const [selectedSlug, setSelectedSlug] = useState<string | null>(
    () => initialUi.dsaSelectedSlug ?? null,
  );
  const [difficulty, setDifficulty] = useState<string>(
    () => initialUi.dsaFilters?.difficulty ?? "all",
  );
  const [tag, setTag] = useState<string>(() => initialUi.dsaFilters?.tag ?? "all");
  const [statusFilter, setStatusFilter] = useState<string>(
    () => initialUi.dsaFilters?.statusFilter ?? "all",
  );
  const [searchInput, setSearchInput] = useState(
    () => initialUi.dsaFilters?.searchInput ?? "",
  );
  const [debouncedSearch, setDebouncedSearch] = useState(
    () => initialUi.dsaFilters?.searchInput ?? "",
  );
  const [page, setPage] = useState(() =>
    initialUi.dsaFilters?.page && initialUi.dsaFilters.page >= 1
      ? initialUi.dsaFilters.page
      : 1,
  );

  const [data, setData] = useState<ArenaDsaProblemsListResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeUsername) return;
    writeUserUiState(
      {
        dsaSelectedSlug: selectedSlug,
        dsaFilters: {
          difficulty,
          tag,
          statusFilter,
          searchInput,
          page,
        },
      },
      activeUsername,
    );
  }, [activeUsername, selectedSlug, difficulty, tag, statusFilter, searchInput, page]);

  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedSearch((prev) => {
        if (prev !== searchInput) {
          setPage(1);
        }
        return searchInput;
      });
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
            { key: "all", label: "All", tone: "text-[var(--fg-primary)]" },
            { key: "easy", label: "Easy", tone: "text-[var(--fg-secondary)]" },
            { key: "medium", label: "Medium", tone: "text-[var(--fg-secondary)]" },
            { key: "hard", label: "Hard", tone: "text-[var(--accent)]" },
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
              className={`cursor-pointer rounded-[2px] border p-4 text-left transition-colors ${
                active
                  ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                  : "border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)]"
              }`}
            >
              <div className={`text-xs font-medium ${card.tone}`}>
                {card.label}
              </div>
              <div className="mt-1.5 text-2xl font-medium tabular-nums text-[var(--fg-primary)]">
                {solved[card.key] ?? 0}{" "}
                <span className="text-xs font-normal text-[var(--fg-secondary)]">
                  / {counts[card.key] ?? 0}
                </span>
              </div>
            </button>
          );
        })}
      </div>

      {/* Filter Controls */}
      <div className="flex flex-wrap items-center gap-3 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] p-3.5">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[var(--fg-secondary)]" />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search by #ID, problem title, or topic..."
            className="w-full rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] py-2 pr-3 pl-9 text-sm text-[var(--fg-primary)] placeholder:text-[var(--fg-muted)] focus:border-[var(--accent)] focus:outline-none"
          />
        </div>

        <select
          value={tag}
          onChange={(e) => {
            setTag(e.target.value);
            setPage(1);
          }}
          aria-label="Filter by topic tag"
          className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--fg-primary)] focus:border-[var(--accent)] focus:outline-none"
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
          className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--fg-primary)] focus:border-[var(--accent)] focus:outline-none"
        >
          <option value="all">All Status</option>
          <option value="solved">Solved</option>
          <option value="attempted">Attempted</option>
          <option value="unsolved">Unsolved</option>
        </select>
      </div>

      {/* Problems Table */}
      <div className="overflow-hidden rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)]">
        {error ? (
          <div className="p-6 text-sm text-[var(--danger)]">{error}</div>
        ) : !data ? (
          <div className="flex h-48 items-center justify-center gap-2 text-xs font-medium text-[var(--fg-secondary)]">
            <Loader2 className="h-4 w-4 animate-spin text-[var(--accent)]" />
            Loading DSA bank...
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-[var(--border)] bg-[var(--bg-canvas)] text-[13px] font-medium text-[var(--fg-secondary)]">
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
                    <td colSpan={6} className="px-4 py-8 text-center text-[var(--fg-secondary)]">
                      No DSA problems matched your filters.
                    </td>
                  </tr>
                ) : (
                  (data?.items ?? []).map((item) => (
                    <tr
                      key={item.slug}
                      onClick={() => setSelectedSlug(item.slug)}
                      className="cursor-pointer border-b border-[var(--border)] transition-colors hover:bg-[var(--bg-surface-2)]"
                    >
                      <td className="px-4 py-3">
                        {item.solved ? (
                          <CheckCircle2 className="h-4 w-4 text-[var(--accent)]" />
                        ) : item.attempted ? (
                          <Clock className="h-4 w-4 text-[var(--fg-primary)]" />
                        ) : (
                          <Circle className="h-4 w-4 text-[var(--fg-muted)]" />
                        )}
                      </td>
                      <td className="px-4 py-3 font-medium text-[var(--fg-primary)]">
                        <span className="mr-2 tabular-nums text-[var(--fg-secondary)]">
                          #{item.question_id}
                        </span>
                        {item.title}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-1">
                          {item.tags.slice(0, 3).map((t) => (
                            <span
                              key={t}
                              className="rounded-[2px] border border-[var(--border)] bg-[var(--bg-canvas)] px-2 py-0.5 text-xs text-[var(--fg-secondary)]"
                            >
                              {t}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`rounded-[2px] border px-2 py-0.5 text-xs font-medium capitalize ${
                            item.difficulty === "hard"
                              ? "border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent)]"
                              : "border-[var(--border)] bg-[var(--bg-canvas)] text-[var(--fg-primary)]"
                          }`}
                        >
                          {item.difficulty}
                        </span>
                      </td>
                      <td className="px-4 py-3 font-medium tabular-nums text-[var(--fg-primary)]">
                        <span className="inline-flex items-center gap-1">
                          <Sparkles className="h-3 w-3 text-[var(--accent)]" />+{item.xp_reward}
                        </span>
                      </td>
                      <td className="px-4 py-3 tabular-nums text-[var(--fg-secondary)]">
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
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] bg-[var(--bg-canvas)] px-4 py-3 font-mono text-xs text-[var(--text-muted)]">
          <span>
            Showing {data?.items.length ?? 0} of {data?.total ?? 0} problems
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={!data || page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex cursor-pointer items-center gap-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-2.5 py-1 text-xs text-[var(--text-primary)] disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Prev
            </button>
            <span className="font-mono text-xs tabular-nums text-[var(--text-primary)]">
              Page {data?.page ?? 1} of {data?.total_pages ?? 1}
            </span>
            <button
              type="button"
              disabled={!data || page >= data.total_pages}
              onClick={() => setPage((p) => p + 1)}
              className="inline-flex cursor-pointer items-center gap-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] px-2.5 py-1 text-xs text-[var(--text-primary)] disabled:cursor-not-allowed disabled:opacity-40"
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
