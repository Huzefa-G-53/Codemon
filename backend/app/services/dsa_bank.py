"""SQLite reader & query service for the 250-problem Arena DSA Practice bank."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

DSA_BANK_DB_PATH = Path(__file__).resolve().parents[2] / "content" / "arena" / "dsa_bank.sqlite"

XP_BY_DIFFICULTY: dict[str, int] = {
    "easy": 50,
    "medium": 120,
    "hard": 250,
}

ELO_RATING_BY_DIFFICULTY: dict[str, int] = {
    "easy": 1100,
    "medium": 1450,
    "hard": 1800,
}

DIFFICULTY_BETA: dict[str, float] = {
    "easy": 0.25,
    "medium": 0.55,
    "hard": 0.85,
}

DIFFICULTY_INT: dict[str, int] = {
    "easy": 1,
    "medium": 2,
    "hard": 3,
}


@dataclass(frozen=True)
class DsaProblem:
    slug: str
    question_id: int
    title: str
    difficulty: str
    tags: list[str]
    mapped_concept_slugs: list[str]
    problem_description: str
    starter_code: str
    cpp_starter_code: str
    signature_meta: dict[str, Any]
    prompt_preamble: str
    entry_point: str
    test_harness: str
    input_output: list[dict[str, str]]
    reference_solution: str
    explanation: str

    @property
    def xp_reward(self) -> int:
        return XP_BY_DIFFICULTY.get(self.difficulty, 50)


def _connect(db_path: Path = DSA_BANK_DB_PATH) -> sqlite3.Connection:
    if not db_path.exists():
        raise FileNotFoundError(
            f"DSA problem bank not found at {db_path}. Run backend/scripts/import_leetcode_dataset.py."
        )
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _row_to_problem(row: sqlite3.Row) -> DsaProblem:
    return DsaProblem(
        slug=str(row["slug"]),
        question_id=int(row["question_id"]),
        title=str(row["title"]),
        difficulty=str(row["difficulty"]).lower(),
        tags=list(json.loads(row["tags"] or "[]")),
        mapped_concept_slugs=list(json.loads(row["mapped_concept_slugs"] or "[]")),
        problem_description=str(row["problem_description"]),
        starter_code=str(row["starter_code"]),
        cpp_starter_code=str(row["cpp_starter_code"]),
        signature_meta=dict(json.loads(row["signature_meta"] or "{}")),
        prompt_preamble=str(row["prompt_preamble"]),
        entry_point=str(row["entry_point"]),
        test_harness=str(row["test_harness"]),
        input_output=list(json.loads(row["input_output"] or "[]")),
        reference_solution=str(row["reference_solution"]),
        explanation=str(row["explanation"] or ""),
    )


def get_dsa_problem(slug: str, *, db_path: Path = DSA_BANK_DB_PATH) -> DsaProblem | None:
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM dsa_problems WHERE slug = ?",
            (slug,),
        ).fetchone()
        return _row_to_problem(row) if row is not None else None
    finally:
        conn.close()


def list_all_dsa_problems(*, db_path: Path = DSA_BANK_DB_PATH) -> list[DsaProblem]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM dsa_problems ORDER BY question_id ASC, slug ASC"
        ).fetchall()
        return [_row_to_problem(r) for r in rows]
    finally:
        conn.close()


def query_dsa_problems_page(
    *,
    difficulty: str = "all",
    tag: str | None = None,
    search: str | None = None,
    status_filter: str = "all",
    page: int = 1,
    page_size: int = 25,
    user_attempt_stats: dict[str, dict[str, Any]] | None = None,
    db_path: Path = DSA_BANK_DB_PATH,
) -> dict[str, Any]:
    """Query filtered, paginated Arena DSA problems merged with per-user attempt stats."""
    all_problems = list_all_dsa_problems(db_path=db_path)
    stats_map = user_attempt_stats or {}

    counts_by_difficulty = {"all": len(all_problems), "easy": 0, "medium": 0, "hard": 0}
    solved_by_difficulty = {"all": 0, "easy": 0, "medium": 0, "hard": 0}
    tag_set: set[str] = set()

    for p in all_problems:
        if p.difficulty in counts_by_difficulty:
            counts_by_difficulty[p.difficulty] += 1
        st = stats_map.get(p.slug)
        if st and st.get("solved"):
            solved_by_difficulty["all"] += 1
            if p.difficulty in solved_by_difficulty:
                solved_by_difficulty[p.difficulty] += 1
        for t in p.tags:
            tag_set.add(t)

    norm_diff = (difficulty or "all").strip().lower()
    norm_tag = (tag or "").strip().lower()
    norm_search = (search or "").strip().lower()
    norm_status = (status_filter or "all").strip().lower()

    filtered: list[dict[str, Any]] = []
    for p in all_problems:
        if norm_diff != "all" and p.difficulty != norm_diff:
            continue
        if norm_tag and norm_tag != "all":
            if not any(t.lower() == norm_tag for t in p.tags):
                continue
        if norm_search:
            hay = f"{p.question_id} {p.slug} {p.title} {' '.join(p.tags)}".lower()
            if norm_search not in hay:
                continue

        st = stats_map.get(p.slug, {})
        solved = bool(st.get("solved", False))
        attempts_count = int(st.get("attempts_count", 0))
        attempted = attempts_count > 0
        if norm_status == "solved" and not solved:
            continue
        if norm_status == "attempted" and (solved or not attempted):
            continue
        if norm_status == "unsolved" and attempted:
            continue

        filtered.append(
            {
                "slug": p.slug,
                "question_id": p.question_id,
                "title": p.title,
                "difficulty": p.difficulty,
                "tags": p.tags,
                "mapped_concept_slugs": p.mapped_concept_slugs,
                "xp_reward": p.xp_reward,
                "solved": solved,
                "attempted": attempted,
                "attempts_count": attempts_count,
                "best_runtime_ms": st.get("best_runtime_ms"),
            }
        )

    safe_size = max(1, min(100, int(page_size)))
    total = len(filtered)
    total_pages = max(1, (total + safe_size - 1) // safe_size)
    safe_page = max(1, min(total_pages, int(page)))
    start = (safe_page - 1) * safe_size
    items = filtered[start : start + safe_size]

    return {
        "total": total,
        "page": safe_page,
        "page_size": safe_size,
        "total_pages": total_pages,
        "counts_by_difficulty": counts_by_difficulty,
        "solved_by_difficulty": solved_by_difficulty,
        "available_tags": sorted(tag_set),
        "items": items,
    }


_TABLE_INITIALIZED = False


async def ensure_arena_dsa_table(db: AsyncSession) -> None:
    """Ensure arena_dsa_attempts exists in both PostgreSQL and SQLite test DBs."""
    global _TABLE_INITIALIZED
    if _TABLE_INITIALIZED:
        return
    await db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS arena_dsa_attempts (
                id UUID PRIMARY KEY,
                user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                dsa_slug VARCHAR(120) NOT NULL,
                question_id INTEGER NOT NULL,
                difficulty VARCHAR(16) NOT NULL,
                language VARCHAR(16) NOT NULL,
                verdict VARCHAR(32) NOT NULL,
                passed BOOLEAN NOT NULL DEFAULT FALSE,
                runtime_ms INTEGER NOT NULL DEFAULT 0,
                tests_passed INTEGER NOT NULL DEFAULT 0,
                tests_total INTEGER NOT NULL DEFAULT 0,
                error_tag VARCHAR(32),
                xp_awarded INTEGER NOT NULL DEFAULT 0,
                elo_delta INTEGER NOT NULL DEFAULT 0,
                primary_concepts_json JSON NOT NULL DEFAULT '[]',
                detected_concepts_json JSON NOT NULL DEFAULT '[]',
                code_snapshot TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    )
    await db.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_arena_dsa_attempts_user_slug "
            "ON arena_dsa_attempts (user_id, dsa_slug)"
        )
    )
    await db.commit()
    _TABLE_INITIALIZED = True
