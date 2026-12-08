"""Idempotent curriculum & demo-user seeder backed by declarative YAML packs."""

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import py_compile
import subprocess
import sys
import tempfile
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import settings
from app.core.database import async_session_factory
from app.models.cognitive import BattleMatch, LearnerBktState, LearnerDoubt
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.models.user import User
from app.services.bkt_engine import default_error_counts
from app.services.domain_types import Language, TestCaseSpec
from app.services.pack_loader import load_all_tracks
from app.services.sandbox_runner import execute_code


def _build_seed_collections() -> tuple[
    list[dict[str, Any]],
    list[tuple[str, str]],
    list[dict[str, Any]],
]:
    concepts: list[dict[str, Any]] = []
    edges: list[tuple[str, str]] = []
    questions: list[dict[str, Any]] = []

    for pack in load_all_tracks():
        edges.extend(pack.prerequisite_edges)
        for c in pack.concepts:
            concepts.append(
                {
                    "slug": c.slug,
                    "title": c.title,
                    "description": c.description,
                    "difficulty_tier": c.tier,
                    "mastery_threshold": c.mastery_threshold,
                    "bkt_p_l0": c.bkt_p_l0,
                    "bkt_p_t": c.bkt_p_t,
                    "bkt_p_g": c.bkt_p_g,
                    "bkt_p_s": c.bkt_p_s,
                    "youtube_playlist_id": c.youtube_playlist_id,
                    "youtube_video_id": c.youtube_video_id,
                    "video_title": c.video_title,
                    "concept_type": c.concept_type,
                    "overview_md": c.lecture_markdown,
                }
            )
            for q in c.questions:
                questions.append(
                    {
                        "id": q.id,
                        "concept_slug": c.slug,
                        "title": q.title,
                        "difficulty": q.difficulty,
                        "question_type": q.question_type,
                        "options_json": list(q.options) if q.options is not None else None,
                        "correct_option_index": q.correct_option_index,
                        "explanation": q.explanation,
                        "supported_languages": list(q.supported_languages),
                        "prompt_markdown": q.prompt_markdown,
                        "starter_code_json": dict(q.starter_code_json),
                        "reference_solution_json": dict(q.reference_solution_json),
                        "time_limit_ms": q.time_limit_ms,
                        "memory_limit_mb": q.memory_limit_mb,
                        "test_cases_json": [
                            {
                                "stdin": tc.stdin,
                                "expected_stdout": tc.expected_stdout,
                                "is_hidden": tc.is_hidden,
                            }
                            for tc in q.test_cases
                        ],
                    }
                )
    return concepts, edges, questions


SEED_CONCEPTS, SEED_PREREQUISITE_EDGES, SEED_QUESTIONS = _build_seed_collections()


def _docker_image_available() -> bool:
    try:
        res = subprocess.run(
            ["docker", "image", "inspect", settings.SANDBOX_DOCKER_IMAGE],
            capture_output=True,
            check=False,
        )
        return res.returncode == 0
    except FileNotFoundError:
        return False


def _validate_syntax_offline(language: Language, source_code: str) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        if language == "python":
            target = tmp / "main.py"
            target.write_text(source_code, encoding="utf-8")
            py_compile.compile(str(target), doraise=True)
        elif language == "c":
            target = tmp / "main.c"
            target.write_text(source_code, encoding="utf-8")
            res = subprocess.run(
                ["gcc", "-fsyntax-only", "-std=c17", str(target)],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                raise RuntimeError(f"C syntax check failed: {res.stderr}")
        elif language == "cpp":
            target = tmp / "main.cpp"
            target.write_text(source_code, encoding="utf-8")
            res = subprocess.run(
                ["g++", "-fsyntax-only", "-std=c++20", str(target)],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                raise RuntimeError(f"C++20 syntax check failed: {res.stderr}")
        elif language == "java":
            target = tmp / "Main.java"
            target.write_text(source_code, encoding="utf-8")
            res = subprocess.run(
                ["javac", "-d", str(tmp), str(target)],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                raise RuntimeError(f"Java syntax check failed: {res.stderr}")


async def verify_seed_content(*, run_sandbox: bool = False) -> None:
    """Verify seeded questions have matching keys, sections, and test cases.

    Pass run_sandbox=True (or `python -m app.seed --verify`) to also execute all
    reference solutions in the sandbox (use `validate_pack --run-sandbox` for full CI checks).
    """
    use_docker = run_sandbox and _docker_image_available() and settings.SANDBOX_MODE == "docker"
    sem = asyncio.Semaphore(3)
    tasks: list[Any] = []

    async def _verify_one(
        q_id: str, lang: str, code: str, test_specs: list[TestCaseSpec], time_limit_ms: int, memory_limit_mb: int
    ) -> None:
        if use_docker:
            async with sem:
                exec_res = await execute_code(
                    language=lang,  # type: ignore[arg-type]
                    source_code=code,
                    test_cases=test_specs,
                    time_limit_ms=time_limit_ms,
                    memory_limit_mb=memory_limit_mb,
                )
            assert exec_res.passed, (
                f"{q_id} ({lang}) failed reference execution: {exec_res.stderr}"
            )
        else:
            _validate_syntax_offline(lang, code)  # type: ignore[arg-type]

    for q in SEED_QUESTIONS:
        q_id = str(q["id"])
        q_type = str(q.get("question_type", "code"))
        if q_type in ("mcq", "predict"):
            opts = q.get("options_json")
            c_idx = q.get("correct_option_index")
            assert isinstance(opts, list) and len(opts) == 4, (
                f"{q_id}: {q_type} expected 4 options"
            )
            assert isinstance(c_idx, int) and 0 <= c_idx < 4, (
                f"{q_id}: {q_type} invalid correct_option_index"
            )
            continue

        langs = list(q["supported_languages"])
        starter = dict(q["starter_code_json"])
        solutions = dict(q["reference_solution_json"])
        prompt = str(q["prompt_markdown"])
        raw_cases = list(q["test_cases_json"])

        assert set(starter.keys()) == set(langs), f"{q_id}: starter keys mismatch"
        assert set(solutions.keys()) == set(langs), f"{q_id}: solution keys mismatch"
        assert "## Problem" in prompt, f"{q_id}: missing ## Problem"
        assert "## Input Format" in prompt, f"{q_id}: missing ## Input Format"
        assert "## Output Format" in prompt, f"{q_id}: missing ## Output Format"
        assert len(raw_cases) == 3, f"{q_id}: expected 3 test cases"
        assert sum(1 for c in raw_cases if c.get("is_hidden")) == 1, (
            f"{q_id}: expected 1 hidden test case"
        )

        if not run_sandbox:
            continue

        test_specs = [
            TestCaseSpec(
                stdin=str(c["stdin"]),
                expected_stdout=str(c["expected_stdout"]),
                is_hidden=bool(c.get("is_hidden", False)),
            )
            for c in raw_cases
        ]

        for lang in langs:
            tasks.append(
                _verify_one(
                    q_id,
                    lang,
                    str(solutions[lang]),
                    test_specs,
                    int(q.get("time_limit_ms", 2000)),
                    int(q.get("memory_limit_mb", 128)),
                )
            )

    if tasks:
        await asyncio.gather(*tasks)


async def run_seed() -> None:
    """Idempotently upsert demo user, curriculum pack concepts, questions, and BKT states."""
    concepts_data, edges_data, questions_data = _build_seed_collections()

    async with async_session_factory() as session:
        async with session.begin():
            user_stmt = (
                pg_insert(User)
                .values(
                    username="huzefa",
                    email="huzefa@codemon.dev",
                    elo_rating=1000,
                    streak_days=1,
                )
                .on_conflict_do_update(
                    index_elements=[User.username],
                    set_={"email": "huzefa@codemon.dev"},
                )
            )
            await session.execute(user_stmt)

            demo_user = (
                await session.execute(select(User).where(User.username == "huzefa"))
            ).scalar_one()

            for concept_data in concepts_data:
                concept_stmt = (
                    pg_insert(ConceptNode)
                    .values(**concept_data)
                    .on_conflict_do_update(
                        index_elements=[ConceptNode.slug],
                        set_={
                            "title": concept_data["title"],
                            "description": concept_data["description"],
                            "difficulty_tier": concept_data["difficulty_tier"],
                            "mastery_threshold": concept_data["mastery_threshold"],
                            "bkt_p_l0": concept_data["bkt_p_l0"],
                            "bkt_p_t": concept_data["bkt_p_t"],
                            "bkt_p_g": concept_data["bkt_p_g"],
                            "bkt_p_s": concept_data["bkt_p_s"],
                            "youtube_playlist_id": concept_data["youtube_playlist_id"],
                            "youtube_video_id": concept_data["youtube_video_id"],
                            "video_title": concept_data["video_title"],
                            "concept_type": concept_data["concept_type"],
                            "overview_md": concept_data["overview_md"],
                        },
                    )
                )
                await session.execute(concept_stmt)

            concepts = (await session.execute(select(ConceptNode))).scalars().all()
            concept_by_slug = {c.slug: c for c in concepts}

            for parent_slug, child_slug in edges_data:
                parent_node = concept_by_slug[parent_slug]
                child_node = concept_by_slug[child_slug]
                edge_stmt = (
                    pg_insert(PrerequisiteEdge)
                    .values(
                        parent_node_id=parent_node.id,
                        child_node_id=child_node.id,
                    )
                    .on_conflict_do_nothing(constraint="uq_prerequisite_edge")
                )
                await session.execute(edge_stmt)

            for q in questions_data:
                concept = concept_by_slug[str(q["concept_slug"])]
                question_stmt = (
                    pg_insert(Question)
                    .values(
                        id=q["id"],
                        concept_node_id=concept.id,
                        title=q["title"],
                        difficulty=q["difficulty"],
                        supported_languages=q["supported_languages"],
                        prompt_markdown=q["prompt_markdown"],
                        starter_code_json=q["starter_code_json"],
                        reference_solution_json=q["reference_solution_json"],
                        test_cases_json=q["test_cases_json"],
                        time_limit_ms=int(q.get("time_limit_ms", 2000)),
                        memory_limit_mb=int(q.get("memory_limit_mb", 128)),
                        question_type=str(q.get("question_type", "code")),
                        options_json=q.get("options_json"),
                        correct_option_index=q.get("correct_option_index"),
                        explanation=q.get("explanation"),
                    )
                    .on_conflict_do_update(
                        index_elements=[Question.id],
                        set_={
                            "concept_node_id": concept.id,
                            "title": q["title"],
                            "difficulty": q["difficulty"],
                            "supported_languages": q["supported_languages"],
                            "prompt_markdown": q["prompt_markdown"],
                            "starter_code_json": q["starter_code_json"],
                            "reference_solution_json": q["reference_solution_json"],
                            "test_cases_json": q["test_cases_json"],
                            "time_limit_ms": int(q.get("time_limit_ms", 2000)),
                            "memory_limit_mb": int(q.get("memory_limit_mb", 128)),
                            "question_type": str(q.get("question_type", "code")),
                            "options_json": q.get("options_json"),
                            "correct_option_index": q.get("correct_option_index"),
                            "explanation": q.get("explanation"),
                        },
                    )
                )
                await session.execute(question_stmt)

            for concept in concepts:
                bkt_stmt = (
                    pg_insert(LearnerBktState)
                    .values(
                        user_id=demo_user.id,
                        concept_node_id=concept.id,
                        p_mastery=concept.bkt_p_l0,
                        error_taxonomy_counts=default_error_counts(),
                    )
                    .on_conflict_do_nothing(constraint="uq_user_concept_bkt")
                )
                await session.execute(bkt_stmt)

            await session.execute(
                update(LearnerDoubt)
                .where(LearnerDoubt.status == "RESOLVED")
                .values(status="resolved")
            )

            user_count = (
                await session.execute(select(func.count(User.id)))
            ).scalar_one()
            if user_count < 4:
                rival_profiles = [
                    {
                        "username": "aarav_c",
                        "email": "aarav_c@codemon.dev",
                        "elo_rating": 1265,
                        "streak_days": 14,
                        "mastered_slugs": [
                            "variables-control-flow",
                            "functions-call-stack",
                            "arrays-memory-layout",
                            "pointers-references",
                        ],
                        "wins": 7,
                        "losses": 2,
                    },
                    {
                        "username": "meera_py",
                        "email": "meera_py@codemon.dev",
                        "elo_rating": 1215,
                        "streak_days": 9,
                        "mastered_slugs": [
                            "variables-control-flow",
                            "functions-call-stack",
                            "recursion-base-cases",
                        ],
                        "wins": 5,
                        "losses": 2,
                    },
                    {
                        "username": "rohan_ds",
                        "email": "rohan_ds@codemon.dev",
                        "elo_rating": 1170,
                        "streak_days": 5,
                        "mastered_slugs": [
                            "variables-control-flow",
                            "arrays-memory-layout",
                        ],
                        "wins": 3,
                        "losses": 1,
                    },
                ]
                for rival in rival_profiles:
                    rival_stmt = (
                        pg_insert(User)
                        .values(
                            username=rival["username"],
                            email=rival["email"],
                            elo_rating=rival["elo_rating"],
                            streak_days=rival["streak_days"],
                        )
                        .on_conflict_do_nothing(index_elements=[User.username])
                    )
                    await session.execute(rival_stmt)

                    rival_user = (
                        await session.execute(
                            select(User).where(User.username == rival["username"])
                        )
                    ).scalar_one()

                    mastered_set = set(rival["mastered_slugs"])  # type: ignore[arg-type]
                    for concept in concepts:
                        is_mastered = concept.slug in mastered_set
                        rival_bkt_stmt = (
                            pg_insert(LearnerBktState)
                            .values(
                                user_id=rival_user.id,
                                concept_node_id=concept.id,
                                p_mastery=0.91 if is_mastered else 0.42,
                                valid_attempts_count=5 if is_mastered else 1,
                                transfer_passes_count=1 if is_mastered else 0,
                                last_practiced_at=(
                                    datetime.now(timezone.utc) if is_mastered else None
                                ),
                                error_taxonomy_counts=default_error_counts(),
                            )
                            .on_conflict_do_nothing(constraint="uq_user_concept_bkt")
                        )
                        await session.execute(rival_bkt_stmt)

                    existing_matches = (
                        await session.execute(
                            select(func.count(BattleMatch.id)).where(
                                BattleMatch.user_id == rival_user.id
                            )
                        )
                    ).scalar_one()
                    if existing_matches == 0:
                        total_wins = int(rival["wins"])  # type: ignore[arg-type]
                        total_losses = int(rival["losses"])  # type: ignore[arg-type]
                        for idx in range(total_wins + total_losses):
                            outcome = "WIN" if idx < total_wins else "LOSS"
                            session.add(
                                BattleMatch(
                                    user_id=rival_user.id,
                                    boss_slug="null-sentinel",
                                    boss_name="Null Sentinel",
                                    boss_elo=1100,
                                    outcome=outcome,
                                    turns_taken=4,
                                    elo_before=int(rival["elo_rating"]) - 12,  # type: ignore[arg-type]
                                    elo_after=int(rival["elo_rating"]),  # type: ignore[arg-type]
                                    elo_delta=12 if outcome == "WIN" else -10,
                                )
                            )


if __name__ == "__main__":
    run_sandbox = "--verify" in sys.argv
    asyncio.run(run_seed())
    asyncio.run(verify_seed_content(run_sandbox=run_sandbox))
    suffix = " (with sandbox verification)" if run_sandbox else " (structural checks only; pass --verify for sandbox)"
    print(f"Seed completed successfully{suffix}.")
