"""Arena DSA grading orchestration: Concept Card BKT/League, M-Elo/FSRS, AttemptLog & Elo updates."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, cast
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import (
    ArenaDsaAttempt,
    AttemptLog,
    LearnerBktState,
)
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.services.bkt_engine import compute_bkt_step, default_error_counts, get_difficulty_params
from app.services.cognitive_pipeline import process_diagnostic_event
from app.services.domain_types import ErrorTag
from app.services.dsa_bank import (
    DIFFICULTY_BETA,
    DIFFICULTY_INT,
    ELO_RATING_BY_DIFFICULTY,
    DsaProblem,
    ensure_arena_dsa_table,
    get_dsa_problem,
)
from app.services.dsa_concept_mapper import detect_code_concepts
from app.services.dsa_cpp_harness import DsaSubmitResult, submit_dsa_all_cases
from app.services.league_engine import compute_ranked_elo_update, evaluate_card_league
from app.services.mistake_classifier import build_diagnostic_event, resolve_skill_tags

_DSA_TO_BKT_ERROR_TAG: dict[str, ErrorTag] = {
    "compile_error": "syntax_error",
    "tle": "infinite_loop",
    "out_of_bounds": "out_of_bounds",
    "null_deref": "null_deref",
    "segfault": "memory_corruption",
    "recursion_limit": "recursion_overflow",
    "logic_mismatch": "logic_mismatch",
    "runtime_error": "logic_mismatch",
}

_DSA_TO_ERROR_CATEGORY: dict[str, str] = {
    "compile_error": "syntax_compile",
    "tle": "timeout_pressure",
    "out_of_bounds": "memory_safety",
    "null_deref": "memory_safety",
    "segfault": "memory_safety",
    "recursion_limit": "logic_boundary",
    "logic_mismatch": "logic_boundary",
    "runtime_error": "logic_state_mutation",
}


async def _get_or_create_bkt_row(
    db: AsyncSession,
    *,
    user_id: UUID,
    concept: ConceptNode,
) -> LearnerBktState:
    row = (
        await db.execute(
            select(LearnerBktState).where(
                LearnerBktState.user_id == user_id,
                LearnerBktState.concept_node_id == concept.id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = LearnerBktState(
            user_id=user_id,
            concept_node_id=concept.id,
            p_mastery=float(concept.bkt_p_l0),
            error_taxonomy_counts=default_error_counts(),
            consecutive_failures=0,
            valid_attempts_count=0,
            preferred_pedagogy="analogy_first",
        )
        db.add(row)
        await db.flush()
    return row


async def _ensure_dsa_question_stub(
    db: AsyncSession,
    *,
    problem: DsaProblem,
    primary_concept: ConceptNode,
) -> str:
    qid = f"dsa:{problem.slug}"
    existing = (
        await db.execute(select(Question).where(Question.id == qid))
    ).scalar_one_or_none()
    if existing is None:
        db.add(
            Question(
                id=qid,
                concept_node_id=primary_concept.id,
                title=f"[DSA] {problem.title}",
                difficulty=DIFFICULTY_INT.get(problem.difficulty, 2),
                question_type="code",
                supported_languages=["cpp", "python"],
                prompt_markdown=problem.problem_description[:4000],
                starter_code_json={
                    "cpp": problem.cpp_starter_code,
                    "python": problem.starter_code,
                },
                reference_solution_json={},
                time_limit_ms=2000,
                memory_limit_mb=256,
                test_cases_json=[],
            )
        )
        await db.flush()
    return qid


async def fetch_user_dsa_attempt_stats(
    db: AsyncSession,
    user_id: UUID | None,
) -> dict[str, dict[str, Any]]:
    if user_id is None:
        return {}
    await ensure_arena_dsa_table(db)
    rows = (
        await db.execute(
            select(ArenaDsaAttempt).where(ArenaDsaAttempt.user_id == user_id)
        )
    ).scalars().all()
    stats: dict[str, dict[str, Any]] = {}
    for row in rows:
        bucket = stats.setdefault(
            row.dsa_slug,
            {"solved": False, "attempts_count": 0, "best_runtime_ms": None},
        )
        bucket["attempts_count"] += 1
        if row.passed:
            bucket["solved"] = True
            prev_best = bucket["best_runtime_ms"]
            if prev_best is None or row.runtime_ms < prev_best:
                bucket["best_runtime_ms"] = int(row.runtime_ms)
    return stats


async def grade_and_record_dsa_submission(
    db: AsyncSession,
    *,
    user_id: UUID,
    slug: str,
    language: Literal["cpp", "python"],
    code: str,
) -> dict[str, Any]:
    problem = get_dsa_problem(slug)
    if problem is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"DSA problem '{slug}' not found",
        )

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    await ensure_arena_dsa_table(db)
    now = datetime.now(timezone.utc)

    prev_solve = (
        await db.execute(
            select(ArenaDsaAttempt.id)
            .where(
                ArenaDsaAttempt.user_id == user_id,
                ArenaDsaAttempt.dsa_slug == slug,
                ArenaDsaAttempt.passed.is_(True),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    previously_solved = prev_solve is not None

    submit_res: DsaSubmitResult = await submit_dsa_all_cases(
        problem, language=language, code=code
    )
    passed = submit_res.passed

    all_db_concepts = list((await db.execute(select(ConceptNode))).scalars().all())
    concept_by_slug = {c.slug: c for c in all_db_concepts}
    valid_slugs = set(concept_by_slug.keys())

    primary_slugs = [s for s in problem.mapped_concept_slugs if s in valid_slugs]
    if not primary_slugs and concept_by_slug:
        fallback_slug = "variables-control-flow" if "variables-control-flow" in concept_by_slug else next(iter(concept_by_slug))
        primary_slugs = [fallback_slug]

    method_name = str((problem.signature_meta or {}).get("method_name") or "") or None
    detected_slugs = detect_code_concepts(
        code,
        language=language,
        primary_concepts=primary_slugs,
        entry_method=method_name,
        valid_slugs=valid_slugs,
    )

    bkt_error_tag: ErrorTag | None = (
        None if passed else _DSA_TO_BKT_ERROR_TAG.get(submit_res.error_tag or "runtime_error", "logic_mismatch")
    )
    err_category = (
        None if passed else _DSA_TO_ERROR_CATEGORY.get(submit_res.error_tag or "runtime_error", "logic_boundary")
    )

    # Identify construct-specific fault concepts when a non-primary runtime/bounds/recursion error occurs
    fault_extra_slugs: list[str] = []
    if not passed:
        if submit_res.error_tag in ("out_of_bounds", "segfault", "null_deref"):
            for candidate in ("arrays-memory-layout", "pointers-references"):
                if candidate in valid_slugs and candidate not in primary_slugs:
                    fault_extra_slugs.append(candidate)
        elif submit_res.error_tag == "recursion_limit":
            if "recursion-base-cases" in valid_slugs and "recursion-base-cases" not in primary_slugs:
                fault_extra_slugs.append("recursion-base-cases")

    diff_int = DIFFICULTY_INT.get(problem.difficulty, 2)
    diff_beta = DIFFICULTY_BETA.get(problem.difficulty, 0.55)
    p_guess, p_slip = get_difficulty_params(diff_int)
    attempt_id = uuid4()
    updated_cards: list[dict[str, Any]] = []

    primary_before = 0.25
    primary_after = 0.25
    primary_concept = concept_by_slug[primary_slugs[0]]

    # 1. Update Primary Concept Cards (1.0x first pass, 0.25x repeat refresh, 0.75x / 0.15x on failure)
    for idx, c_slug in enumerate(primary_slugs):
        concept = concept_by_slug[c_slug]
        state = await _get_or_create_bkt_row(db, user_id=user_id, concept=concept)
        old_p = float(state.p_mastery)
        old_score = round(old_p * 100.0, 2)

        if passed:
            weight = 0.25 if previously_solved else 1.0
            new_p = compute_bkt_step(
                old_p,
                True,
                p_t=float(concept.bkt_p_t),
                p_g=p_guess,
                p_s=p_slip,
                weight=weight,
            )
            state.consecutive_failures = 0
            if not previously_solved:
                state.valid_attempts_count = int(state.valid_attempts_count or 0) + 1
            state.arena_patches_passed = int(state.arena_patches_passed or 0) + 1
        else:
            fail_weight = 0.15 if submit_res.error_tag == "compile_error" else 0.75
            new_p = compute_bkt_step(
                old_p,
                False,
                p_t=float(concept.bkt_p_t),
                p_g=p_guess,
                p_s=p_slip,
                error_tag=bkt_error_tag,
                weight=fail_weight,
            )
            state.consecutive_failures = int(state.consecutive_failures or 0) + 1
            counts = dict(state.error_taxonomy_counts or default_error_counts())
            if bkt_error_tag:
                counts[bkt_error_tag] = int(counts.get(bkt_error_tag, 0)) + 1
                state.error_taxonomy_counts = counts
                state.last_error_tag = bkt_error_tag

        state.arena_patches_total = int(state.arena_patches_total or 0) + 1
        state.p_mastery = round(new_p, 4)
        state.last_practiced_at = now
        state.card_league = evaluate_card_league(
            current_league=getattr(state, "card_league", "unranked"),
            p_mastery=float(state.p_mastery),
            solved_practice_count=int(state.valid_attempts_count or 0),
            arena_wins=int(getattr(state, "arena_wins", 0) or 0),
            arena_losses=int(getattr(state, "arena_losses", 0) or 0),
            arena_high_elo_wins=int(getattr(state, "arena_high_elo_wins", 0) or 0),
        )
        new_score = round(float(state.p_mastery) * 100.0, 2)
        if idx == 0:
            primary_before = round(old_p, 4)
            primary_after = round(float(state.p_mastery), 4)

        updated_cards.append(
            {
                "slug": c_slug,
                "title": concept.title,
                "role": "primary",
                "old_score": old_score,
                "new_score": new_score,
                "delta": round(new_score - old_score, 2),
            }
        )

        # Update Unified Cognitive Pipeline (M-Elo + FSRS-6 + Misconception Fingerprints)
        diag_outcome = "timeout" if submit_res.error_tag == "tle" else ("pass" if passed else "fail")
        diag_event = build_diagnostic_event(
            user_id=user_id,
            concept_slug=c_slug,
            source_mode="arena_dsa",
            outcome=cast(Any, diag_outcome),
            skill_tags=resolve_skill_tags(c_slug, error_category=err_category, error_tag=bkt_error_tag),
            item_id=f"dsa:{slug}",
            error_category=cast(Any, err_category),
            error_tag=bkt_error_tag,
            misconception_label=None if passed else (submit_res.error_tag or "wrong_answer"),
            misconception_evidence=submit_res.failing_detail,
            item_difficulty=diff_beta,
            time_spent_ms=submit_res.runtime_ms,
            hints_used=0,
            under_time_pressure=False,
            strategy_used="arena_dsa",
            source_ref_id=f"dsa:{attempt_id}:{c_slug}",
            created_at=now,
        )
        db.add(diag_event)
        await db.flush()
        await process_diagnostic_event(db, diag_event, difficulty_beta=-0.5 + 1.5 * diff_beta, now=now)

    # 2. Code-Detected Concept Cards (0.25x reinforcing weight on first Accepted; fault tracking on failure)
    if passed and not previously_solved:
        for c_slug in detected_slugs:
            concept = concept_by_slug[c_slug]
            state = await _get_or_create_bkt_row(db, user_id=user_id, concept=concept)
            old_p = float(state.p_mastery)
            old_score = round(old_p * 100.0, 2)
            new_p = compute_bkt_step(
                old_p,
                True,
                p_t=float(concept.bkt_p_t),
                p_g=p_guess,
                p_s=p_slip,
                weight=0.25,
            )
            state.p_mastery = round(new_p, 4)
            state.last_practiced_at = now
            state.card_league = evaluate_card_league(
                current_league=getattr(state, "card_league", "unranked"),
                p_mastery=float(state.p_mastery),
                solved_practice_count=int(state.valid_attempts_count or 0),
                arena_wins=int(getattr(state, "arena_wins", 0) or 0),
                arena_losses=int(getattr(state, "arena_losses", 0) or 0),
                arena_high_elo_wins=int(getattr(state, "arena_high_elo_wins", 0) or 0),
            )
            new_score = round(float(state.p_mastery) * 100.0, 2)
            updated_cards.append(
                {
                    "slug": c_slug,
                    "title": concept.title,
                    "role": "detected_in_code",
                    "old_score": old_score,
                    "new_score": new_score,
                    "delta": round(new_score - old_score, 2),
                }
            )
            diag_ev = build_diagnostic_event(
                user_id=user_id,
                concept_slug=c_slug,
                source_mode="arena_dsa",
                outcome="pass",
                skill_tags=resolve_skill_tags(c_slug),
                item_id=f"dsa:{slug}",
                item_difficulty=0.25,
                time_spent_ms=submit_res.runtime_ms,
                strategy_used="arena_dsa_reinforce",
                source_ref_id=f"dsa:{attempt_id}:{c_slug}",
                created_at=now,
            )
            db.add(diag_ev)
            await db.flush()
            await process_diagnostic_event(db, diag_ev, difficulty_beta=-0.5, now=now)
    elif not passed:
        for c_slug in fault_extra_slugs:
            concept = concept_by_slug[c_slug]
            state = await _get_or_create_bkt_row(db, user_id=user_id, concept=concept)
            old_p = float(state.p_mastery)
            old_score = round(old_p * 100.0, 2)
            counts = dict(state.error_taxonomy_counts or default_error_counts())
            if bkt_error_tag:
                counts[bkt_error_tag] = int(counts.get(bkt_error_tag, 0)) + 1
                state.error_taxonomy_counts = counts
                state.last_error_tag = bkt_error_tag
            new_p = compute_bkt_step(
                old_p,
                False,
                p_t=float(concept.bkt_p_t),
                p_g=p_guess,
                p_s=p_slip,
                error_tag=bkt_error_tag,
                weight=0.25,
            )
            state.p_mastery = round(new_p, 4)
            state.last_practiced_at = now
            new_score = round(float(state.p_mastery) * 100.0, 2)
            updated_cards.append(
                {
                    "slug": c_slug,
                    "title": concept.title,
                    "role": "detected_in_code",
                    "old_score": old_score,
                    "new_score": new_score,
                    "delta": round(new_score - old_score, 2),
                }
            )
            diag_ev = build_diagnostic_event(
                user_id=user_id,
                concept_slug=c_slug,
                source_mode="arena_dsa",
                outcome="fail",
                skill_tags=resolve_skill_tags(c_slug, error_category=err_category, error_tag=bkt_error_tag),
                item_id=f"dsa:{slug}",
                error_category=cast(Any, err_category),
                error_tag=bkt_error_tag,
                misconception_label=submit_res.error_tag or "runtime_error",
                misconception_evidence=submit_res.failing_detail,
                item_difficulty=diff_beta,
                time_spent_ms=submit_res.runtime_ms,
                strategy_used="arena_dsa",
                source_ref_id=f"dsa:{attempt_id}:{c_slug}",
                created_at=now,
            )
            db.add(diag_ev)
            await db.flush()
            await process_diagnostic_event(db, diag_ev, difficulty_beta=-0.25, now=now)

    # 3. Elo & XP scoring (anti-farming on repeat solves)
    if previously_solved and passed:
        new_elo = int(user.elo_rating)
        elo_delta = 0
        xp_awarded = 0
    else:
        opp_elo = ELO_RATING_BY_DIFFICULTY.get(problem.difficulty, 1450)
        new_elo, elo_delta = compute_ranked_elo_update(
            int(user.elo_rating),
            opp_elo,
            1.0 if passed else 0.0,
            is_bot_match=False,
        )
        user.elo_rating = new_elo
        xp_awarded = problem.xp_reward if passed else 0

    # 4. Persist AttemptLog + ArenaDsaAttempt
    qid = await _ensure_dsa_question_stub(db, problem=problem, primary_concept=primary_concept)
    db.add(
        AttemptLog(
            id=attempt_id,
            user_id=user_id,
            concept_node_id=primary_concept.id,
            question_id=qid,
            language=language,
            phase="run" if submit_res.verdict != "Compile Error" else "compile",
            source_code=code,
            exit_code=0 if passed else 1,
            stderr=submit_res.failing_detail or "",
            timed_out=(submit_res.verdict == "Time Limit Exceeded"),
            passed=passed,
            hint_assisted=False,
            is_repeat_question=previously_solved,
            classified_error_tag=bkt_error_tag,
            strategy_at_attempt="arena_dsa",
            predicted_p_correct=round(primary_before, 4),
            p_mastery_before=primary_before,
            p_mastery_after=primary_after,
            created_at=now,
        )
    )
    db.add(
        ArenaDsaAttempt(
            user_id=user_id,
            dsa_slug=slug,
            question_id=problem.question_id,
            difficulty=problem.difficulty,
            language=language,
            verdict=submit_res.verdict,
            passed=passed,
            runtime_ms=submit_res.runtime_ms,
            tests_passed=submit_res.tests_passed,
            tests_total=submit_res.tests_total,
            error_tag=submit_res.error_tag,
            xp_awarded=xp_awarded,
            elo_delta=elo_delta,
            primary_concepts_json=primary_slugs,
            detected_concepts_json=detected_slugs,
            code_snapshot=code,
            created_at=now,
        )
    )

    await db.commit()

    return {
        "verdict": submit_res.verdict,
        "passed": passed,
        "runtime_ms": submit_res.runtime_ms,
        "tests_passed": submit_res.tests_passed,
        "tests_total": submit_res.tests_total,
        "error_tag": submit_res.error_tag,
        "failing_detail": submit_res.failing_detail,
        "stdout": submit_res.stdout,
        "xp_awarded": xp_awarded,
        "elo_delta": elo_delta,
        "new_elo": int(user.elo_rating),
        "updated_concept_cards": updated_cards,
        "explanation": problem.explanation if passed else None,
    }
