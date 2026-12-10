"""Daily 3-Question Decay Review Queue — deterministic sandbox-verified prediction variants."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Literal, cast
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import AttemptLog, LearnerBktState
from app.models.concept import ConceptNode, Question
from app.services.bkt_engine import compute_effective_mastery
from app.services.counterexample_finder import (
    _DEFAULT_CANDIDATES,
    _run_batch,
    outputs_match,
)
from app.services.domain_types import Language, TestCaseSpec
from app.services.league_engine import evaluate_card_league
from app.services.pack_loader import (
    get_question_counterexample_spec,
    get_question_pitfalls,
    load_all_tracks,
)
from app.services.state_mapper import get_or_create_bkt_state

DAILY_REVIEW_PREFIX = "cm:daily_review:"
DAILY_REVIEW_TTL_SEC = 86400


class DailyReviewItemPublicDTO(BaseModel):
    review_id: str
    slot_index: int
    concept_slug: str
    concept_title: str
    variant_kind: Literal["fresh_input_predict", "pitfall_trap_predict"]
    language: Language
    code: str
    stdin: str
    prompt: str
    completed: bool = False


class DailyReviewResponse(BaseModel):
    date_utc: str
    completed_count: int
    total_count: int
    items: list[DailyReviewItemPublicDTO] = Field(default_factory=list)


class DailyReviewSubmitRequest(BaseModel):
    review_id: str = Field(..., min_length=1, max_length=128)
    predicted_output: str = Field(..., max_length=8000)


class DailyReviewSubmitResponse(BaseModel):
    passed: bool
    expected_stdout: str
    explanation: str
    updated_effective_mastery: float
    completed_count: int
    total_count: int


def _utc_date_str(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")


def _to_public_response(date_utc: str, raw_items: list[dict[str, Any]]) -> DailyReviewResponse:
    public_items = [
        DailyReviewItemPublicDTO(
            review_id=str(it["review_id"]),
            slot_index=int(it["slot_index"]),
            concept_slug=str(it["concept_slug"]),
            concept_title=str(it["concept_title"]),
            variant_kind=cast(
                Literal["fresh_input_predict", "pitfall_trap_predict"],
                it["variant_kind"],
            ),
            language=cast(Language, it["language"]),
            code=str(it["code"]),
            stdin=str(it["stdin"]),
            prompt=str(it["prompt"]),
            completed=bool(it.get("completed", False)),
        )
        for it in raw_items
    ]
    completed_cnt = sum(1 for it in public_items if it.completed)
    return DailyReviewResponse(
        date_utc=date_utc,
        completed_count=completed_cnt,
        total_count=len(public_items),
        items=public_items,
    )


def _pick_fresh_stdin(
    question: Question,
    seen_stdins: set[str],
) -> str | None:
    spec = get_question_counterexample_spec(question.id)
    pool: list[str] = []
    if spec is not None:
        pool.extend(spec.candidate_inputs)
        pool.extend(_DEFAULT_CANDIDATES.get(spec.input_kind, []))
    for tc in (question.test_cases_json or []):
        s = str(tc.get("stdin", ""))
        if s:
            pool.append(s)

    for cand in pool:
        if cand.strip() not in seen_stdins:
            return cand
    return pool[-1] if pool else ""


def _pick_concept_pitfall(concept_slug: str):
    try:
        for pack in load_all_tracks():
            for c in pack.concepts:
                if c.slug == concept_slug:
                    for p in c.common_pitfalls:
                        if p.buggy_code and p.question_index is not None:
                            return p
    except Exception:
        pass
    return None


async def _build_review_item_for_concept(
    concept: ConceptNode,
    questions: list[Question],
    slot_index: int,
    seen_stdins: set[str],
) -> dict[str, Any] | None:
    code_questions = [
        q for q in questions if (getattr(q, "question_type", None) or "code") == "code"
    ]

    # Primary: fresh_input_predict using verified reference_solution
    for q in code_questions:
        refs = q.reference_solution_json or {}
        lang: Language | None = None
        if "python" in refs:
            lang = "python"
        elif refs:
            lang = cast(Language, next(iter(refs.keys())))
        if lang is None:
            continue

        spec = get_question_counterexample_spec(q.id)
        if spec is None and _pick_concept_pitfall(concept.slug) is not None:
            break

        fresh_stdin = _pick_fresh_stdin(q, seen_stdins)
        if fresh_stdin is None:
            continue

        try:
            res = await _run_batch(
                language=lang,
                source_code=refs[lang],
                specs=[TestCaseSpec(stdin=fresh_stdin, expected_stdout="", is_hidden=False)],
                time_limit_ms=min(1500, int(q.time_limit_ms or 1500)),
                memory_limit_mb=int(q.memory_limit_mb or 128),
            )
        except Exception:
            continue

        if res.phase == "run" and res.exit_code == 0 and not res.timed_out and res.test_results:
            expected_out = res.test_results[0].actual_stdout.strip()
            return {
                "review_id": f"rev-{uuid4().hex[:12]}",
                "slot_index": slot_index,
                "concept_slug": concept.slug,
                "concept_title": concept.title,
                "variant_kind": "fresh_input_predict",
                "language": lang,
                "code": refs[lang],
                "stdin": fresh_stdin,
                "prompt": f"Trace this {concept.title} solution on the fresh input below and predict its exact stdout:",
                "expected_stdout": expected_out,
                "explanation": f"Verified reference output for {q.title} on the given input is `{expected_out}`.",
                "completed": False,
            }

    # Fallback: pitfall_trap_predict using configured buggy_code
    pitfall = _pick_concept_pitfall(concept.slug)
    if pitfall is None and code_questions:
        for q in code_questions:
            p_list = get_question_pitfalls(q.id)
            if p_list and p_list[0].buggy_code:
                pitfall = p_list[0]
                break

    if pitfall is not None and pitfall.buggy_code:
        sample_stdin = ""
        if code_questions:
            idx = max(0, min(len(code_questions) - 1, (pitfall.question_index or 1) - 1))
            tcs = code_questions[idx].test_cases_json or []
            if tcs:
                sample_stdin = str(tcs[0].get("stdin", ""))
        try:
            res = await _run_batch(
                language=pitfall.buggy_language,
                source_code=pitfall.buggy_code,
                specs=[TestCaseSpec(stdin=sample_stdin, expected_stdout="", is_hidden=False)],
                time_limit_ms=1500,
                memory_limit_mb=128,
            )
            if res.phase == "run" and res.exit_code == 0 and not res.timed_out and res.test_results:
                expected_out = res.test_results[0].actual_stdout.strip()
                hint = pitfall.diagnostic_hint or pitfall.label
                return {
                    "review_id": f"rev-{uuid4().hex[:12]}",
                    "slot_index": slot_index,
                    "concept_slug": concept.slug,
                    "concept_title": concept.title,
                    "variant_kind": "pitfall_trap_predict",
                    "language": pitfall.buggy_language,
                    "code": pitfall.buggy_code,
                    "stdin": sample_stdin,
                    "prompt": "What output does this buggy snippet produce on the given input?",
                    "expected_stdout": expected_out,
                    "explanation": f"Pitfall ({pitfall.label}): {hint}",
                    "completed": False,
                }
        except Exception:
            pass

    return None


async def get_or_create_daily_review(
    db: AsyncSession,
    redis_client: aioredis.Redis,
    user_id: UUID,
    *,
    utc_date: str | None = None,
) -> DailyReviewResponse:
    """Return cached 3-question daily decay review deck for the user, generating if absent."""
    now = datetime.now(timezone.utc)
    date_str = utc_date or _utc_date_str(now)
    cache_key = f"{DAILY_REVIEW_PREFIX}{user_id}:{date_str}"

    try:
        cached_raw = await redis_client.get(cache_key)
        if cached_raw:
            cached_items = json.loads(cached_raw)
            if isinstance(cached_items, list):
                return _to_public_response(date_str, cached_items)
    except Exception:
        pass

    concepts = list(
        (
            await db.execute(
                select(ConceptNode).order_by(
                    ConceptNode.difficulty_tier.asc(), ConceptNode.slug.asc()
                )
            )
        ).scalars().all()
    )
    concept_by_id = {c.id: c for c in concepts}

    bkt_rows = list(
        (
            await db.execute(
                select(LearnerBktState).where(LearnerBktState.user_id == user_id)
            )
        ).scalars().all()
    )

    practiced_ranked: list[tuple[bool, float, str, ConceptNode]] = []
    practiced_ids: set[UUID] = set()
    for bkt in bkt_rows:
        if int(bkt.valid_attempts_count or 0) < 1:
            continue
        concept = concept_by_id.get(bkt.concept_node_id)
        if concept is None:
            continue
        practiced_ids.add(concept.id)
        raw_m = float(bkt.p_mastery)
        eff_m = compute_effective_mastery(raw_m, bkt.last_practiced_at, now=now)
        threshold = float(concept.mastery_threshold)
        needs_cal = (raw_m - eff_m) >= 0.05 or (raw_m >= threshold and eff_m < threshold)
        practiced_ranked.append((not needs_cal, eff_m, concept.slug, concept))

    practiced_ranked.sort(key=lambda t: (t[0], t[1], t[2]))
    selected_concepts: list[ConceptNode] = [t[3] for t in practiced_ranked[:3]]

    if len(selected_concepts) < 3:
        for c in concepts:
            if c.id not in practiced_ids and c not in selected_concepts:
                selected_concepts.append(c)
                if len(selected_concepts) >= 3:
                    break

    selected_ids = [c.id for c in selected_concepts]
    all_questions = list(
        (
            await db.execute(
                select(Question).where(Question.concept_node_id.in_(selected_ids))
            )
        ).scalars().all()
    ) if selected_ids else []
    questions_by_cid: dict[UUID, list[Question]] = {}
    for q in all_questions:
        questions_by_cid.setdefault(q.concept_node_id, []).append(q)

    # Collect stdins from prior attempts so we prefer fresh inputs
    prior_attempts = list(
        (
            await db.execute(
                select(AttemptLog.question_id).where(AttemptLog.user_id == user_id)
            )
        ).scalars().all()
    )
    seen_stdins: set[str] = set()
    attempted_qids = set(prior_attempts)
    for q in all_questions:
        if q.id in attempted_qids and q.test_cases_json:
            seen_stdins.add(str(q.test_cases_json[0].get("stdin", "")).strip())

    items: list[dict[str, Any]] = []
    for concept in selected_concepts:
        if len(items) >= 3:
            break
        item = await _build_review_item_for_concept(
            concept=concept,
            questions=questions_by_cid.get(concept.id, []),
            slot_index=len(items),
            seen_stdins=seen_stdins,
        )
        if item is not None:
            items.append(item)

    try:
        await redis_client.set(
            cache_key,
            json.dumps(items),
            ex=DAILY_REVIEW_TTL_SEC,
        )
    except Exception:
        pass

    return _to_public_response(date_str, items)


async def submit_daily_review_answer(
    db: AsyncSession,
    redis_client: aioredis.Redis,
    user_id: UUID,
    *,
    review_id: str,
    predicted_output: str,
    utc_date: str | None = None,
) -> DailyReviewSubmitResponse | None:
    """Grade a daily review prediction, refresh BKT last_practiced_at, and mark slot completed."""
    now = datetime.now(timezone.utc)
    date_str = utc_date or _utc_date_str(now)
    cache_key = f"{DAILY_REVIEW_PREFIX}{user_id}:{date_str}"

    raw = await redis_client.get(cache_key)
    if not raw:
        return None
    items: list[dict[str, Any]] = json.loads(raw)
    target = next((it for it in items if str(it.get("review_id")) == review_id), None)
    if target is None:
        return None

    already_completed = bool(target.get("completed", False))
    expected_stdout = str(target["expected_stdout"])
    explanation = str(target.get("explanation") or "")
    passed = outputs_match(expected_stdout, predicted_output, "exact")
    if not already_completed:
        target["completed"] = True
        await redis_client.set(cache_key, json.dumps(items), ex=DAILY_REVIEW_TTL_SEC)

    updated_eff = 0.0
    concept = (
        await db.execute(
            select(ConceptNode).where(ConceptNode.slug == str(target["concept_slug"]))
        )
    ).scalar_one_or_none()
    if concept is not None:
        state = await get_or_create_bkt_state(db, user_id, concept, for_update=not already_completed)
        if not already_completed:
            state.last_practiced_at = now
            if passed:
                state.p_mastery = min(0.99, round(float(state.p_mastery) + 0.04, 4))
                state.card_league = evaluate_card_league(
                    current_league=getattr(state, "card_league", "unranked"),
                    p_mastery=float(state.p_mastery),
                    solved_practice_count=int(state.valid_attempts_count or 0),
                    arena_wins=int(getattr(state, "arena_wins", 0) or 0),
                    arena_losses=int(getattr(state, "arena_losses", 0) or 0),
                    arena_high_elo_wins=int(getattr(state, "arena_high_elo_wins", 0) or 0),
                )
            updated_eff = compute_effective_mastery(float(state.p_mastery), now, now=now)
            await db.commit()
        else:
            updated_eff = compute_effective_mastery(
                float(state.p_mastery), state.last_practiced_at, now=now
            )

    completed_cnt = sum(1 for it in items if bool(it.get("completed", False)))
    return DailyReviewSubmitResponse(
        passed=passed,
        expected_stdout=expected_stdout,
        explanation=explanation,
        updated_effective_mastery=updated_eff,
        completed_count=completed_cnt,
        total_count=len(items),
    )
