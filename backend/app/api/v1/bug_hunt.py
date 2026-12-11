"""Bug Hunt ('Break the AI's Code') solo practice API endpoints."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
import difflib
import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
import redis.asyncio as aioredis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_authenticated_user
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import rate_limit_bug_hunt_probe
from app.core.redis import get_redis
from app.models.bug_hunt import BugHuntAttempt, BugHuntProbe
from app.models.cognitive import LearnerBktState
from app.models.concept import ConceptNode
from app.models.user import User
from app.schemas.bug_hunt import (
    BugHuntAbandonResponse,
    BugHuntAccuseRequest,
    BugHuntAccuseResponse,
    BugHuntAttemptCreateRequest,
    BugHuntAttemptRegenerateRequest,
    BugHuntAttemptResponse,
    BugHuntBootstrapResponse,
    BugHuntChallengeSummaryDTO,
    BugHuntConstraintsDTO,
    BugHuntHintResponse,
    BugHuntInputSpecDTO,
    BugHuntProbeRequest,
    BugHuntProbeResponse,
    BugHuntRegeneratePendingResponse,
    BugHuntSampleTestDTO,
    BugHuntScoreBreakdownDTO,
    BugHuntSourcePref,
    BugHuntSourcePreferenceRequest,
    BugHuntSourcePreferenceResponse,
    BugHuntSourceType,
)
from app.services.attempt_evaluator import to_concept_snapshot, to_learner_snapshot
from app.services.bkt_engine import default_error_counts, evaluate_learner_transition
from app.services.bug_hunt_judge import (
    PROBE_BUDGET,
    judge_probe,
    score_bug_hunt_attempt,
)
from app.services.bug_hunt_live_service import (
    claim_or_create_attempt_for_job,
    get_active_job_for_user_topic,
    get_job_state,
    load_challenge_by_id,
    load_learner_history_for_concept,
    orm_to_pack_spec,
    persist_generated_challenge,
    pop_buffered_challenge,
    resolve_concept_title_with_db,
    schedule_prefetch_for_user,
    set_job_source_mode,
    start_live_generation_job,
    subscribe_job_events,
    unsubscribe_job_events,
)
from app.services.bug_mutation import has_topic_problems
from app.services.cognitive_pipeline import process_diagnostic_event
from app.services.counterexample_finder import _candidate_sort_key
from app.services.domain_types import ErrorTag, SandboxInfraError
from app.services.league_engine import evaluate_card_league
from app.services.mistake_classifier import ErrorCategory, build_diagnostic_event
from app.services.pack_loader import (
    PackBugHuntChallengeSpec,
    get_bug_hunt_challenge,
    get_bug_hunt_pool,
    has_bug_hunt_pool,
    list_bug_hunt_challenges,
)
from app.services.pool_selector import select_next

bug_hunt_router = APIRouter(prefix="/bug-hunt", tags=["bug-hunt"])

_BUG_CLASS_CATEGORY: dict[str, ErrorCategory] = {
    "use_after_free": "memory_safety",
    "out_of_bounds": "memory_safety",
    "uninitialized_read": "memory_safety",
    "off_by_one": "logic_boundary",
    "boundary_condition": "logic_boundary",
    "empty_container_guard": "logic_boundary",
    "duplicate_handling": "logic_boundary",
    "aliasing_mutation": "logic_state_mutation",
    "wrong_operator": "logic_state_mutation",
    "integer_overflow": "logic_state_mutation",
    "missing_base_case": "algorithmic_complexity",
}


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def _load_challenge_or_404(
    db: AsyncSession,
    challenge_id: str,
) -> tuple[str, str, PackBugHuntChallengeSpec]:
    entry = await load_challenge_by_id(db, challenge_id)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bug Hunt challenge '{challenge_id}' not found",
        )
    slug, title, spec, _ = entry
    return slug, title, spec


def _compute_code_diff(reference_solution: str, ai_code: str) -> str | None:
    """Compute a compact unified diff between original reference code and mutated AI code."""
    diff_lines = list(
        difflib.unified_diff(
            (reference_solution or "").splitlines(),
            (ai_code or "").splitlines(),
            fromfile="original",
            tofile="mutated",
            lineterm="",
            n=2,
        )
    )
    if not diff_lines:
        return None
    return "\n".join(diff_lines)


async def _load_owned_attempt(
    db: AsyncSession, attempt_id: UUID, user_id: UUID
) -> BugHuntAttempt:
    attempt = (
        await db.execute(
            select(BugHuntAttempt).where(BugHuntAttempt.id == attempt_id)
        )
    ).scalar_one_or_none()
    if attempt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bug Hunt attempt not found",
        )
    if attempt.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: cannot access another learner's Bug Hunt attempt",
        )
    return attempt


async def _apply_bug_hunt_bkt_and_cognitive(
    db: AsyncSession,
    *,
    attempt: BugHuntAttempt,
    challenge: PackBugHuntChallengeSpec,
    passed: bool,
    discounted: bool,
    error_tag: ErrorTag | None,
    diag_outcome: str,
    now: datetime,
) -> tuple[float | None, dict[str, float]]:
    concept = (
        await db.execute(
            select(ConceptNode).where(ConceptNode.slug == attempt.concept_slug)
        )
    ).scalar_one_or_none()

    bkt_after: float | None = None
    if concept is not None:
        bkt = (
            await db.execute(
                select(LearnerBktState).where(
                    LearnerBktState.user_id == attempt.user_id,
                    LearnerBktState.concept_node_id == concept.id,
                )
            )
        ).scalar_one_or_none()
        if bkt is None:
            bkt = LearnerBktState(
                user_id=attempt.user_id,
                concept_node_id=concept.id,
                p_mastery=float(concept.bkt_p_l0),
                error_taxonomy_counts=default_error_counts(),
            )
            db.add(bkt)
            await db.flush()

        prior_solve_count = int(
            (
                await db.execute(
                    select(func.count(BugHuntAttempt.id)).where(
                        BugHuntAttempt.user_id == attempt.user_id,
                        BugHuntAttempt.challenge_id == attempt.challenge_id,
                        BugHuntAttempt.status == "broken",
                        BugHuntAttempt.completed_at.is_not(None),
                        BugHuntAttempt.id != attempt.id,
                    )
                )
            ).scalar_one()
        )
        is_repeat = passed and prior_solve_count > 0

        result = evaluate_learner_transition(
            concept=to_concept_snapshot(concept),
            state=to_learner_snapshot(bkt),
            passed=passed,
            error_tag=error_tag,
            is_repeat_question=is_repeat,
            hint_assisted=discounted,
            difficulty=2,
            keystroke_count=30,
            question_type="predict",
        )
        bkt.p_mastery = result.p_mastery_after
        bkt.consecutive_failures = result.consecutive_failures
        bkt.valid_attempts_count = result.valid_attempts_count
        bkt.transfer_passes_count = result.transfer_passes_count
        bkt.preferred_pedagogy = result.preferred_pedagogy
        bkt.error_taxonomy_counts = dict(result.error_taxonomy_counts)
        bkt.last_error_tag = None if passed else error_tag
        bkt.last_practiced_at = now
        bkt.card_league = evaluate_card_league(
            current_league=getattr(bkt, "card_league", "unranked"),
            p_mastery=float(bkt.p_mastery),
            solved_practice_count=int(bkt.valid_attempts_count or 0),
            arena_wins=int(getattr(bkt, "arena_wins", 0) or 0),
            arena_losses=int(getattr(bkt, "arena_losses", 0) or 0),
            arena_high_elo_wins=int(getattr(bkt, "arena_high_elo_wins", 0) or 0),
        )
        bkt_after = float(result.p_mastery_after)

    elapsed_ms = max(0, int((now - _as_utc(attempt.started_at)).total_seconds() * 1000))
    err_cat = None if passed else _BUG_CLASS_CATEGORY.get(challenge.bug_class, "logic_boundary")
    item_diff = round(max(0.0, min(1.0, (float(challenge.difficulty_beta) + 1.0) / 2.3)), 3)

    diag_event = build_diagnostic_event(
        user_id=attempt.user_id,
        concept_slug=attempt.concept_slug,
        source_mode="arena_bughunt",
        outcome=diag_outcome,  # type: ignore[arg-type]
        skill_tags=list(challenge.skill_tags),
        item_id=challenge.challenge_id,
        error_category=err_cat,
        error_tag=error_tag,
        misconception_label=None if passed else f"bughunt_{challenge.bug_class}",
        misconception_evidence=(
            None
            if passed
            else f"Abandoned Bug Hunt '{challenge.challenge_id}' after failing to isolate {challenge.bug_class}."
        ),
        item_difficulty=item_diff,
        time_spent_ms=elapsed_ms,
        hints_used=int(attempt.hints_used or 0),
        under_time_pressure=False,
        source_ref_id=f"bughunt:{attempt.id}",
        created_at=now,
    )
    db.add(diag_event)
    await db.flush()

    pipeline_res = await process_diagnostic_event(
        db,
        diag_event,
        difficulty_beta=float(challenge.difficulty_beta),
        now=now,
    )
    raw_deltas = pipeline_res.get("skill_deltas") or {}
    skill_deltas = {str(k): float(v) for k, v in raw_deltas.items()}  # type: ignore[union-attr]
    return bkt_after, skill_deltas


def _sanitize_public_skill_tags(tags: list[str]) -> list[str]:
    """Never expose internal subconcept tags in pre-completion public DTOs."""
    return [t for t in tags if not str(t).startswith("subconcept:")]


def _public_challenge_title(ch: PackBugHuntChallengeSpec) -> str:
    """Strip any parenthetical sub-concept suffix on generated challenge titles."""
    if ch.generated and " (" in ch.title and ch.title.endswith(")"):
        return ch.title.rsplit(" (", 1)[0].strip()
    return ch.title


def _normalize_source_pref(raw: str | None) -> BugHuntSourcePref:
    if raw in ("live", "pool", "auto"):
        return raw  # type: ignore[return-value]
    return "auto"


def _has_pool_or_live(concept_slug: str) -> bool:
    if has_bug_hunt_pool(concept_slug):
        return True
    return bool(settings.BUG_HUNT_LIVE_ENABLED and has_topic_problems(concept_slug))


def _build_attempt_response(
    *,
    attempt: BugHuntAttempt,
    concept_slug: str,
    concept_title: str,
    ch: PackBugHuntChallengeSpec,
    source: BugHuntSourceType,
    prefetched: bool = False,
    fallback_notice: str | None = None,
) -> BugHuntAttemptResponse:
    return BugHuntAttemptResponse(
        attempt_id=attempt.id,
        challenge_id=ch.challenge_id,
        concept_slug=concept_slug,
        concept_title=concept_title,
        title=_public_challenge_title(ch),
        language=ch.language,
        status="in_progress",
        task_markdown=ch.task_markdown,
        ai_code=ch.ai_code,
        input_spec=BugHuntInputSpecDTO(
            input_kind=ch.input_spec.input_kind,
            max_stdin_chars=ch.input_spec.max_stdin_chars,
            constraints=BugHuntConstraintsDTO(**ch.input_spec.constraints.model_dump()),
        ),
        comparison_mode=ch.comparison_mode,
        sample_tests=[
            BugHuntSampleTestDTO(stdin=tc.stdin, expected_stdout=tc.expected_stdout)
            for tc in ch.sample_tests
        ],
        probe_budget=PROBE_BUDGET,
        probes_used=0,
        probes_remaining=PROBE_BUDGET,
        hints_used=0,
        total_hints=len(ch.hint_ladder),
        hints_revealed=[],
        can_accuse=False,
        started_at=attempt.started_at,
        generated=bool(ch.generated),
        has_pool=_has_pool_or_live(concept_slug),
        generated_live=bool(getattr(ch, "generated_live", False)),
        llm_model=getattr(ch, "llm_model", None),
        generation_ms=getattr(ch, "generation_ms", None),
        source=source,
        prefetched=prefetched,
        fallback_notice=fallback_notice,
    )


async def _start_attempt_for_challenge(
    db: AsyncSession,
    *,
    current_user: User,
    concept_slug: str,
    concept_title: str,
    ch: PackBugHuntChallengeSpec,
    generated_challenge_id: UUID | None = None,
    source: BugHuntSourceType = "pool",
    prefetched: bool = False,
    fallback_notice: str | None = None,
) -> BugHuntAttemptResponse:
    now = datetime.now(timezone.utc)
    attempt = BugHuntAttempt(
        user_id=current_user.id,
        challenge_id=ch.challenge_id,
        generated_challenge_id=generated_challenge_id,
        concept_slug=concept_slug,
        mode="practice",
        status="in_progress",
        probes_used=0,
        hints_used=0,
        started_at=now,
    )
    db.add(attempt)
    await db.commit()
    await db.refresh(attempt)

    return _build_attempt_response(
        attempt=attempt,
        concept_slug=concept_slug,
        concept_title=concept_title,
        ch=ch,
        source=source,
        prefetched=prefetched,
        fallback_notice=fallback_notice,
    )


async def _build_catalog_summaries(
    db: AsyncSession,
    user_id: UUID,
    concept_slug: str | None = None,
) -> list[BugHuntChallengeSummaryDTO]:
    items = list_bug_hunt_challenges(concept_slug=concept_slug)
    rows = (
        await db.execute(
            select(
                BugHuntAttempt.challenge_id,
                func.max(BugHuntAttempt.score),
            )
            .where(
                BugHuntAttempt.user_id == user_id,
                BugHuntAttempt.status == "broken",
                BugHuntAttempt.completed_at.is_not(None),
            )
            .group_by(BugHuntAttempt.challenge_id)
        )
    ).all()
    best_by_id: dict[str, int | None] = {cid: best for cid, best in rows}

    return [
        BugHuntChallengeSummaryDTO(
            challenge_id=ch.challenge_id,
            concept_slug=slug,
            concept_title=title,
            title=_public_challenge_title(ch),
            language=ch.language,
            difficulty_beta=float(ch.difficulty_beta),
            skill_tags=_sanitize_public_skill_tags(list(ch.skill_tags)),
            input_kind=ch.input_spec.input_kind,
            user_best_score=best_by_id.get(ch.challenge_id),
            user_solved=(ch.challenge_id in best_by_id),
            generated=bool(ch.generated),
            has_pool=_has_pool_or_live(slug),
        )
        for slug, title, ch in items
    ]


@bug_hunt_router.get("/challenges", response_model=list[BugHuntChallengeSummaryDTO])
async def list_bug_hunt_catalog(
    concept_slug: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> list[BugHuntChallengeSummaryDTO]:
    """List Bug Hunt challenges (metadata only — never leaks ai_code or answers)."""
    return await _build_catalog_summaries(db, current_user.id, concept_slug=concept_slug)


@bug_hunt_router.get("/bootstrap", response_model=BugHuntBootstrapResponse)
async def get_bug_hunt_bootstrap(
    concept_slug: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> BugHuntBootstrapResponse:
    """Return Bug Hunt catalog, saved learner source preference, and live feature flag."""
    challenges = await _build_catalog_summaries(
        db, current_user.id, concept_slug=concept_slug
    )
    pref = _normalize_source_pref(getattr(current_user, "bug_hunt_source_pref", None))
    return BugHuntBootstrapResponse(
        challenges=challenges,
        bug_hunt_source_pref=pref,
        live_enabled=bool(settings.BUG_HUNT_LIVE_ENABLED),
    )


@bug_hunt_router.put("/preferences", response_model=BugHuntSourcePreferenceResponse)
async def update_bug_hunt_preferences(
    payload: BugHuntSourcePreferenceRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> BugHuntSourcePreferenceResponse:
    """Persist learner's Bug Hunt challenge source preference (live | pool | auto)."""
    current_user.bug_hunt_source_pref = payload.bug_hunt_source_pref
    db.add(current_user)
    await db.commit()
    return BugHuntSourcePreferenceResponse(
        bug_hunt_source_pref=payload.bug_hunt_source_pref
    )


@bug_hunt_router.post(
    "/attempts",
    response_model=BugHuntAttemptResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_bug_hunt_attempt(
    payload: BugHuntAttemptCreateRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> BugHuntAttemptResponse:
    """Start a new solo Bug Hunt attempt for a challenge without leaking oracle/answers."""
    entry = await load_challenge_by_id(db, payload.challenge_id)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bug Hunt challenge '{payload.challenge_id}' not found",
        )
    concept_slug, concept_title, ch, gen_uuid = entry
    source: BugHuntSourceType = (
        "live" if getattr(ch, "generated_live", False) else "pool"
    )
    resp = await _start_attempt_for_challenge(
        db,
        current_user=current_user,
        concept_slug=concept_slug,
        concept_title=concept_title,
        ch=ch,
        generated_challenge_id=gen_uuid,
        source=source,
    )
    pref = _normalize_source_pref(getattr(current_user, "bug_hunt_source_pref", None))
    if (
        settings.BUG_HUNT_LIVE_ENABLED
        and has_topic_problems(concept_slug)
        and pref in ("live", "auto")
    ):
        _, recent_subconcepts, seen_problem_ids = await load_learner_history_for_concept(
            db, current_user.id, concept_slug
        )
        await schedule_prefetch_for_user(
            user_id=current_user.id,
            concept_slug=concept_slug,
            recent_subconcepts=recent_subconcepts,
            seen_problem_ids=seen_problem_ids,
            redis_client=redis_client,
        )
    return resp


@bug_hunt_router.post(
    "/attempts/regenerate",
    response_model=BugHuntAttemptResponse | BugHuntRegeneratePendingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def regenerate_bug_hunt_attempt(
    payload: BugHuntAttemptRegenerateRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> BugHuntAttemptResponse | JSONResponse:
    """Serve next Bug Hunt challenge respecting learner's source choice (live | pool | auto)."""
    concept_slug = payload.concept_slug
    requested_mode: BugHuntSourcePref = payload.source or _normalize_source_pref(
        getattr(current_user, "bug_hunt_source_pref", None)
    )

    async def _serve_from_pool(
        *, source: BugHuntSourceType, fallback_notice: str | None = None
    ) -> BugHuntAttemptResponse:
        pool_entries = get_bug_hunt_pool(concept_slug)
        if not pool_entries:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No Bug Hunt pool found for concept '{concept_slug}'",
            )
        seen_ids, recent_subconcepts, seen_problem_ids = (
            await load_learner_history_for_concept(db, current_user.id, concept_slug)
        )
        pool_items = [
            {
                "challenge_id": bh.challenge_id,
                "subconcept": bh.subconcept,
                "problem_id": bh.problem_id,
            }
            for _, _, bh in pool_entries
        ]
        chosen = select_next(
            pool_items,
            seen_ids,
            recent_subconcepts[-3:],
            last_problem_id=(seen_problem_ids[-1] if seen_problem_ids else None),
        )
        p_slug, p_title, p_ch = await _load_challenge_or_404(
            db, str(chosen["challenge_id"])
        )
        return await _start_attempt_for_challenge(
            db,
            current_user=current_user,
            concept_slug=p_slug,
            concept_title=p_title,
            ch=p_ch,
            source=source,
            fallback_notice=fallback_notice,
        )

    if not settings.BUG_HUNT_LIVE_ENABLED or requested_mode == "pool":
        return await _serve_from_pool(source="pool")

    if not has_topic_problems(concept_slug):
        notice = (
            "Live generation failed, here's one from the pool"
            if requested_mode == "live"
            else None
        )
        return await _serve_from_pool(
            source="pool_fallback" if requested_mode == "live" else "pool",
            fallback_notice=notice,
        )

    # 1. Check prefetched Redis buffer (background prefetch runs for live & auto)
    buffered = await pop_buffered_challenge(redis_client, current_user.id, concept_slug)
    if buffered is not None:
        row = await persist_generated_challenge(
            db, buffered, user_id=current_user.id
        )
        concept_title = await resolve_concept_title_with_db(db, concept_slug)
        spec = orm_to_pack_spec(row)
        resp = await _start_attempt_for_challenge(
            db,
            current_user=current_user,
            concept_slug=concept_slug,
            concept_title=concept_title,
            ch=spec,
            generated_challenge_id=row.id,
            source="live",
            prefetched=True,
        )
        _, recent_subconcepts, seen_problem_ids = await load_learner_history_for_concept(
            db, current_user.id, concept_slug
        )
        await schedule_prefetch_for_user(
            user_id=current_user.id,
            concept_slug=concept_slug,
            recent_subconcepts=recent_subconcepts,
            seen_problem_ids=seen_problem_ids,
            redis_client=redis_client,
        )
        return resp

    # 2. If buffer generation is already in flight for this user + topic, attach to it
    active_job_id = get_active_job_for_user_topic(current_user.id, concept_slug)
    if active_job_id is not None:
        await set_job_source_mode(
            active_job_id, requested_mode, redis_client=redis_client
        )
        pending = BugHuntRegeneratePendingResponse(
            status="generating",
            job_id=active_job_id,
            concept_slug=concept_slug,
        )
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content=pending.model_dump(mode="json"),
        )

    # 3. Nothing buffered or in flight -> start a live generation job
    _, recent_subconcepts, seen_problem_ids = await load_learner_history_for_concept(
        db, current_user.id, concept_slug
    )
    job_id = await start_live_generation_job(
        user_id=current_user.id,
        concept_slug=concept_slug,
        recent_subconcepts=recent_subconcepts,
        seen_problem_ids=seen_problem_ids,
        is_prefetch=False,
        source_mode=requested_mode,
        redis_client=redis_client,
    )
    if job_id is None:
        notice = (
            "Live generation failed, here's one from the pool"
            if requested_mode == "live"
            else None
        )
        return await _serve_from_pool(source="pool_fallback", fallback_notice=notice)

    pending = BugHuntRegeneratePendingResponse(
        status="generating",
        job_id=job_id,
        concept_slug=concept_slug,
    )
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content=pending.model_dump(mode="json"),
    )


@bug_hunt_router.get("/live/jobs/{job_id}")
async def stream_or_get_live_bug_hunt_job(
    job_id: str,
    request: Request,
    stream: bool = Query(default=True),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
):
    """Stream live Bug Hunt generation stages (SSE) or return JSON snapshot without holding a DB session."""
    state = await get_job_state(job_id, redis_client=redis_client)
    if state is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bug Hunt live job not found",
        )
    if str(state.get("user_id")) != str(current_user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: cannot access another learner's generation job",
        )

    accept = (request.headers.get("accept") or "").lower()
    wants_sse = stream and ("application/json" not in accept or "text/event-stream" in accept)

    async def _finalize_payload(final_state: dict) -> dict:
        claimed = await claim_or_create_attempt_for_job(job_id, current_user.id)
        if claimed is None:
            return {
                "status": "error",
                "source": "pool_fallback",
                "detail": "No fallback pool available for this concept",
            }
        source_val, attempt, slug, title, spec = claimed
        latest_state = await get_job_state(job_id) or final_state
        source_mode = str(latest_state.get("source_mode") or "auto")
        fallback_notice = (
            "Live generation failed, here's one from the pool"
            if source_val == "pool_fallback" and source_mode == "live"
            else None
        )
        attempt_dto = _build_attempt_response(
            attempt=attempt,
            concept_slug=slug,
            concept_title=title,
            ch=spec,
            source=source_val,  # type: ignore[arg-type]
            fallback_notice=fallback_notice,
        )
        # Prefetch next challenge after serving a live one (only for live/auto)
        if (
            source_val == "live"
            and settings.BUG_HUNT_LIVE_ENABLED
            and has_topic_problems(slug)
            and source_mode in ("live", "auto")
        ):
            from app.core import database as core_db

            async with core_db.async_session_factory() as p_db:
                _, rec_subs, seen_pids = await load_learner_history_for_concept(
                    p_db, current_user.id, slug
                )
            await schedule_prefetch_for_user(
                user_id=current_user.id,
                concept_slug=slug,
                recent_subconcepts=rec_subs,
                seen_problem_ids=seen_pids,
            )
        return {
            "status": "ready" if source_val == "live" else "fallback",
            "source": source_val,
            "fallback_notice": fallback_notice,
            "stages": list(final_state.get("stages") or []),
            "attempt": attempt_dto.model_dump(mode="json"),
        }

    if not wants_sse:
        latest = await get_job_state(job_id, redis_client=redis_client) or state
        if latest.get("status") in ("ready", "fallback"):
            return await _finalize_payload(latest)
        return {
            "job_id": job_id,
            "status": latest.get("status", "generating"),
            "stage": latest.get("stage", "queued"),
            "stages": list(latest.get("stages") or []),
        }

    def _sse(event_name: str, data: dict) -> str:
        return f"event: {event_name}\ndata: {json.dumps(data)}\n\n"

    async def _event_stream() -> AsyncGenerator[str, None]:
        queue = subscribe_job_events(job_id)
        try:
            snap = await get_job_state(job_id) or state
            emitted_stages = 0
            for st in list(snap.get("stages") or []):
                yield _sse(
                    "stage",
                    {
                        "job_id": job_id,
                        "stage": st["stage"],
                        "elapsed_ms": st.get("elapsed_ms", 0),
                        "stages": list(snap.get("stages") or []),
                    },
                )
                emitted_stages += 1

            current = snap
            deadline_wait = float(settings.BUG_HUNT_LIVE_DEADLINE_S) + 5.0
            loop = asyncio.get_running_loop()
            end_by = loop.time() + deadline_wait

            while current.get("status") not in ("ready", "fallback"):
                rem = end_by - loop.time()
                if rem <= 0:
                    current = {"status": "fallback", "stages": current.get("stages", [])}
                    yield _sse(
                        "stage",
                        {"job_id": job_id, "stage": "fallback", "elapsed_ms": int(deadline_wait * 1000)},
                    )
                    break
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=min(1.0, rem))
                    ev_stages = list(ev.get("stages") or [])
                    if len(ev_stages) >= emitted_stages:
                        emitted_stages = len(ev_stages)
                        yield _sse("stage", ev)
                    if ev.get("stage") in ("ready", "fallback"):
                        current = (await get_job_state(job_id)) or {
                            "status": ev.get("stage"),
                            "stages": ev_stages,
                        }
                        break
                except asyncio.TimeoutError:
                    polled = await get_job_state(job_id)
                    if polled is not None:
                        polled_stages = list(polled.get("stages") or [])
                        while emitted_stages < len(polled_stages):
                            st = polled_stages[emitted_stages]
                            yield _sse(
                                "stage",
                                {
                                    "job_id": job_id,
                                    "stage": st["stage"],
                                    "elapsed_ms": st.get("elapsed_ms", 0),
                                    "stages": polled_stages,
                                },
                            )
                            emitted_stages += 1
                        current = polled

            final_data = await _finalize_payload(current)
            if final_data.get("status") == "error":
                yield _sse("error", final_data)
            else:
                yield _sse("complete", final_data)
        except Exception as exc:
            yield _sse(
                "error",
                {
                    "status": "error",
                    "detail": f"Live challenge stream error: {type(exc).__name__}",
                },
            )
        finally:
            unsubscribe_job_events(job_id, queue)

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@bug_hunt_router.post(
    "/attempts/{attempt_id}/probe",
    response_model=BugHuntProbeResponse,
    dependencies=[Depends(rate_limit_bug_hunt_probe)],
)
async def submit_bug_hunt_probe(
    attempt_id: UUID,
    payload: BugHuntProbeRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> BugHuntProbeResponse:
    """Run learner's stdin probe in sandbox (Zero-Lock) and persist verdict if valid."""
    attempt = await _load_owned_attempt(db, attempt_id, current_user.id)
    if attempt.completed_at is not None or attempt.status == "abandoned":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bug Hunt attempt is already finished",
        )
    if int(attempt.probes_used or 0) >= PROBE_BUDGET:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Probe budget exhausted ({PROBE_BUDGET}/{PROBE_BUDGET})",
        )

    _, _, ch = await _load_challenge_or_404(db, attempt.challenge_id)
    caller_user_id = current_user.id
    current_probes_used = int(attempt.probes_used or 0)
    current_status = attempt.status

    # Zero-Lock: close read transaction before sandbox execution
    await db.rollback()

    try:
        verdict = await judge_probe(ch, payload.stdin)
    except SandboxInfraError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Code execution sandbox unavailable",
        ) from exc

    if verdict.verdict == "INVALID_INPUT":
        return BugHuntProbeResponse(
            verdict=verdict.verdict,
            expected_stdout="",
            actual_stdout="",
            stderr_excerpt="",
            error_tag=None,
            sanitizer_summary=None,
            reason=verdict.reason,
            runtime_ms=verdict.runtime_ms,
            probe_consumed=False,
            probes_used=current_probes_used,
            probes_remaining=max(0, PROBE_BUDGET - current_probes_used),
            status=current_status,  # type: ignore[arg-type]
            can_accuse=(current_status == "broken"),
        )

    # Short transaction to persist probe and update attempt
    async with db.begin():
        fresh = await _load_owned_attempt(db, attempt_id, caller_user_id)
        if fresh.completed_at is not None or fresh.status == "abandoned":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Bug Hunt attempt is already finished",
            )
        if int(fresh.probes_used or 0) >= PROBE_BUDGET:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Probe budget exhausted ({PROBE_BUDGET}/{PROBE_BUDGET})",
            )

        stored_stdin = (verdict.normalized_stdin or payload.stdin)[
            : ch.input_spec.max_stdin_chars
        ]
        probe_row = BugHuntProbe(
            attempt_id=fresh.id,
            stdin=stored_stdin,
            verdict=verdict.verdict,
            error_tag=verdict.error_tag,
        )
        db.add(probe_row)
        fresh.probes_used = int(fresh.probes_used or 0) + 1

        if verdict.verdict in ("BROKEN_OUTPUT", "BROKEN_CRASH", "BROKEN_TIMEOUT"):
            fresh.status = "broken"
            if fresh.breaking_stdin is None or (
                _candidate_sort_key(stored_stdin)
                < _candidate_sort_key(fresh.breaking_stdin)
            ):
                fresh.breaking_stdin = stored_stdin

        updated_probes_used = int(fresh.probes_used)
        updated_status = fresh.status

    return BugHuntProbeResponse(
        verdict=verdict.verdict,
        expected_stdout=verdict.expected_stdout,
        actual_stdout=verdict.actual_stdout,
        stderr_excerpt=verdict.stderr_excerpt,
        error_tag=verdict.error_tag,
        sanitizer_summary=verdict.sanitizer_summary,
        reason=verdict.reason,
        runtime_ms=verdict.runtime_ms,
        probe_consumed=True,
        probes_used=updated_probes_used,
        probes_remaining=max(0, PROBE_BUDGET - updated_probes_used),
        status=updated_status,  # type: ignore[arg-type]
        can_accuse=(updated_status == "broken"),
    )


@bug_hunt_router.post(
    "/attempts/{attempt_id}/hint",
    response_model=BugHuntHintResponse,
)
async def request_bug_hunt_hint(
    attempt_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> BugHuntHintResponse:
    """Reveal the next escalating hint (-25% score multiplier per hint)."""
    attempt = await _load_owned_attempt(db, attempt_id, current_user.id)
    if attempt.completed_at is not None or attempt.status == "abandoned":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bug Hunt attempt is already finished",
        )

    _, _, ch = await _load_challenge_or_404(db, attempt.challenge_id)
    used = int(attempt.hints_used or 0)
    if used >= len(ch.hint_ladder):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="All hints have already been revealed",
        )

    attempt.hints_used = used + 1
    await db.commit()
    revealed = list(ch.hint_ladder[: attempt.hints_used])
    return BugHuntHintResponse(
        hint_index=attempt.hints_used,
        hint=revealed[-1],
        hints_used=attempt.hints_used,
        hints_remaining=len(ch.hint_ladder) - attempt.hints_used,
        hints_revealed=revealed,
    )


@bug_hunt_router.post(
    "/attempts/{attempt_id}/accuse",
    response_model=BugHuntAccuseResponse,
)
async def accuse_bug_hunt_attempt(
    attempt_id: UUID,
    payload: BugHuntAccuseRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> BugHuntAccuseResponse:
    """Submit line + bug class accusation after breaking the AI code."""
    attempt = await _load_owned_attempt(db, attempt_id, current_user.id)
    if attempt.completed_at is not None or attempt.status == "abandoned":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bug Hunt attempt is already finished",
        )
    if attempt.status != "broken" or not attempt.breaking_stdin:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot accuse before breaking the AI code with a probe",
        )

    _, _, ch = await _load_challenge_or_404(db, attempt.challenge_id)
    total_lines = len(ch.ai_code.splitlines())
    if payload.line > total_lines:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Line {payload.line} is outside ai_code line range 1..{total_lines}",
        )

    survived_probes = int(
        (
            await db.execute(
                select(func.count(BugHuntProbe.id)).where(
                    BugHuntProbe.attempt_id == attempt.id,
                    BugHuntProbe.verdict == "SURVIVED",
                )
            )
        ).scalar_one()
    )

    score = score_bug_hunt_attempt(
        broke=True,
        survived_probes=survived_probes,
        located_line=payload.line,
        bug_lines=list(ch.bug_lines),
        bug_class_guess=payload.bug_class,
        expected_bug_class=ch.bug_class,
        breaking_stdin=attempt.breaking_stdin,
        known_breaking_inputs=list(ch.known_breaking_inputs),
        hints_used=int(attempt.hints_used or 0),
    )

    now = datetime.now(timezone.utc)
    attempt.located_line = payload.line
    attempt.bug_class_guess = payload.bug_class
    attempt.score = score.final_score
    attempt.completed_at = now

    is_clean = score.located_correct and int(attempt.hints_used or 0) == 0
    bkt_after, skill_deltas = await _apply_bug_hunt_bkt_and_cognitive(
        db,
        attempt=attempt,
        challenge=ch,
        passed=True,
        discounted=not is_clean,
        error_tag=None if score.located_correct else ch.error_tag,
        diag_outcome="pass" if is_clean else "hint_assisted_pass",
        now=now,
    )
    await db.commit()

    return BugHuntAccuseResponse(
        attempt_id=attempt.id,
        status="broken",
        score_breakdown=BugHuntScoreBreakdownDTO(
            break_points=score.break_points,
            locate_points=score.locate_points,
            class_points=score.class_points,
            minimal_bonus=score.minimal_bonus,
            raw_total=score.raw_total,
            hint_multiplier=score.hint_multiplier,
            final_score=score.final_score,
            located_correct=score.located_correct,
            class_correct=score.class_correct,
        ),
        bug_lines=list(ch.bug_lines),
        bug_class=ch.bug_class,
        subconcept=ch.subconcept,
        solution_style=ch.solution_style,
        code_diff=_compute_code_diff(ch.reference_solution, ch.ai_code),
        breaking_stdin=attempt.breaking_stdin,
        explanation_markdown=ch.explanation_markdown,
        bkt_mastery_after=bkt_after,
        skill_deltas=skill_deltas,
    )


@bug_hunt_router.post(
    "/attempts/{attempt_id}/abandon",
    response_model=BugHuntAbandonResponse,
)
async def abandon_bug_hunt_attempt(
    attempt_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> BugHuntAbandonResponse:
    """Abandon an active Bug Hunt attempt, revealing one breaking input and the explanation."""
    attempt = await _load_owned_attempt(db, attempt_id, current_user.id)
    if attempt.completed_at is not None or attempt.status == "abandoned":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bug Hunt attempt is already finished",
        )

    _, _, ch = await _load_challenge_or_404(db, attempt.challenge_id)
    survived_probes = int(
        (
            await db.execute(
                select(func.count(BugHuntProbe.id)).where(
                    BugHuntProbe.attempt_id == attempt.id,
                    BugHuntProbe.verdict == "SURVIVED",
                )
            )
        ).scalar_one()
    )

    now = datetime.now(timezone.utc)
    attempt.status = "abandoned"
    attempt.score = 0
    attempt.completed_at = now

    bkt_penalty_applied = survived_probes >= 3
    if bkt_penalty_applied:
        await _apply_bug_hunt_bkt_and_cognitive(
            db,
            attempt=attempt,
            challenge=ch,
            passed=False,
            discounted=False,
            error_tag="logic_mismatch",
            diag_outcome="fail",
            now=now,
        )

    await db.commit()
    return BugHuntAbandonResponse(
        attempt_id=attempt.id,
        status="abandoned",
        revealed_breaking_input=ch.known_breaking_inputs[0],
        bug_lines=list(ch.bug_lines),
        bug_class=ch.bug_class,
        subconcept=ch.subconcept,
        solution_style=ch.solution_style,
        code_diff=_compute_code_diff(ch.reference_solution, ch.ai_code),
        explanation_markdown=ch.explanation_markdown,
        bkt_penalty_applied=bkt_penalty_applied,
    )
