"""Background prefetch, Redis buffer, concurrency control, and job streaming for Bug Hunt Live."""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
import json
import logging
import time
from typing import Any
from uuid import UUID, uuid4

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import database as core_db
from app.core.config import settings
from app.core.redis import redis_pool
from app.models.bug_hunt import BugHuntAttempt, BugHuntGeneratedChallenge
from app.models.concept import ConceptNode
from app.services.bug_hunt_live_generator import (
    GeneratedChallenge,
    generate_live_challenge,
)
from app.services.bug_mutation import has_topic_problems
from app.services.pack_loader import (
    BugHuntConstraintsSpec,
    BugHuntInputSpec,
    PackBugHuntChallengeSpec,
    PackTestCaseSpec,
    get_bug_hunt_challenge,
    get_bug_hunt_pool,
    has_bug_hunt_pool,
    load_all_tracks,
)
from app.services.pool_selector import select_next

logger = logging.getLogger(__name__)

BUFFER_TTL_SECONDS = 1800  # 30 minutes
JOB_TTL_SECONDS = 300
USER_LOCK_TTL_SECONDS = 45

_GLOBAL_GEN_SEMAPHORE = asyncio.Semaphore(max(1, settings.BUG_HUNT_LIVE_MAX_CONCURRENT))

# In-process coordination state (also mirrored to Redis when available)
_USER_ACTIVE_TASKS: dict[UUID, asyncio.Task[None]] = {}
_USER_ACTIVE_JOB_KEY: dict[tuple[UUID, str], str] = {}
_JOB_STATES: dict[str, dict[str, Any]] = {}
_JOB_SUBSCRIBERS: dict[str, list[asyncio.Queue[dict[str, Any]]]] = {}
_JOB_CLAIM_LOCKS: dict[str, asyncio.Lock] = {}
_IN_MEMORY_BUFFERS: dict[tuple[UUID, str], tuple[float, dict[str, Any]]] = {}


def _buffer_key(user_id: UUID, concept_slug: str) -> str:
    return f"bughunt:live:buffer:{user_id}:{concept_slug}"


def _active_job_key(user_id: UUID, concept_slug: str) -> str:
    return f"bughunt:live:active_job:{user_id}:{concept_slug}"


def _user_lock_key(user_id: UUID) -> str:
    return f"bughunt:live:user_lock:{user_id}"


def _job_key(job_id: str) -> str:
    return f"bughunt:live:job:{job_id}"


def _new_redis_client() -> aioredis.Redis:
    return aioredis.Redis(connection_pool=redis_pool)


def generated_to_dict(ch: GeneratedChallenge) -> dict[str, Any]:
    return asdict(ch)


def dict_to_generated(data: dict[str, Any]) -> GeneratedChallenge:
    return GeneratedChallenge(
        challenge_id=str(data["challenge_id"]),
        concept_slug=str(data["concept_slug"]),
        problem_id=str(data["problem_id"]),
        title=str(data["title"]),
        language=data["language"],
        task_markdown=str(data["task_markdown"]),
        ai_code=str(data["ai_code"]),
        reference_solution=str(data["reference_solution"]),
        bug_lines=[int(x) for x in data["bug_lines"]],
        bug_class=data["bug_class"],
        error_tag=data["error_tag"],
        subconcept=str(data["subconcept"]),
        input_spec=dict(data["input_spec"]),
        comparison_mode=data.get("comparison_mode", "exact"),
        sample_tests=list(data["sample_tests"]),
        known_breaking_inputs=[str(x) for x in data["known_breaking_inputs"]],
        hint_ladder=[str(x) for x in data["hint_ladder"]],
        explanation_markdown=str(data["explanation_markdown"]),
        difficulty_beta=float(data.get("difficulty_beta", 0.4)),
        skill_tags=[str(x) for x in data["skill_tags"]],
        solution_style=str(data["solution_style"]),
        llm_model=str(data["llm_model"]),
        generation_ms=int(data["generation_ms"]),
        generated=bool(data.get("generated", True)),
        generated_live=bool(data.get("generated_live", True)),
    )


def orm_to_pack_spec(row: BugHuntGeneratedChallenge) -> PackBugHuntChallengeSpec:
    """Convert a persisted BugHuntGeneratedChallenge ORM row into PackBugHuntChallengeSpec."""
    raw_spec = dict(row.input_spec_json or {})
    raw_constraints = dict(raw_spec.get("constraints") or {})
    return PackBugHuntChallengeSpec(
        challenge_id=row.challenge_id,
        title=row.title,
        language=row.language,  # type: ignore[arg-type]
        task_markdown=row.task_markdown,
        ai_code=row.ai_code,
        reference_solution=row.reference_solution,
        bug_lines=[int(x) for x in (row.bug_lines_json or [])],
        bug_class=row.bug_class,  # type: ignore[arg-type]
        error_tag=row.error_tag,  # type: ignore[arg-type]
        input_spec=BugHuntInputSpec(
            input_kind=raw_spec.get("input_kind", "single_int"),
            max_stdin_chars=int(raw_spec.get("max_stdin_chars", 512)),
            constraints=BugHuntConstraintsSpec(**raw_constraints),
        ),
        comparison_mode=row.comparison_mode,  # type: ignore[arg-type]
        sample_tests=[
            PackTestCaseSpec(
                stdin=str(tc["stdin"]),
                expected_stdout=str(tc["expected_stdout"]),
                is_hidden=bool(tc.get("is_hidden", False)),
            )
            for tc in (row.sample_tests_json or [])
        ],
        known_breaking_inputs=[str(x) for x in (row.known_breaking_inputs_json or [])],
        hint_ladder=[str(x) for x in (row.hint_ladder_json or [])],
        explanation_markdown=row.explanation_markdown,
        difficulty_beta=float(row.difficulty_beta),
        skill_tags=[str(x) for x in (row.skill_tags_json or [])],
        subconcept=row.subconcept,
        problem_id=row.problem_id,
        solution_style=row.solution_style,
        generated=True,
        generator="live-llm+mutation",
        generated_live=bool(row.generated_live),
        llm_model=row.llm_model,
        generation_ms=int(row.generation_ms),
    )


def generated_to_pack_spec(ch: GeneratedChallenge) -> PackBugHuntChallengeSpec:
    raw_constraints = dict((ch.input_spec or {}).get("constraints") or {})
    return PackBugHuntChallengeSpec(
        challenge_id=ch.challenge_id,
        title=ch.title,
        language=ch.language,
        task_markdown=ch.task_markdown,
        ai_code=ch.ai_code,
        reference_solution=ch.reference_solution,
        bug_lines=list(ch.bug_lines),
        bug_class=ch.bug_class,
        error_tag=ch.error_tag,
        input_spec=BugHuntInputSpec(
            input_kind=ch.input_spec.get("input_kind", "single_int"),
            max_stdin_chars=int(ch.input_spec.get("max_stdin_chars", 512)),
            constraints=BugHuntConstraintsSpec(**raw_constraints),
        ),
        comparison_mode=ch.comparison_mode,
        sample_tests=[
            PackTestCaseSpec(
                stdin=str(tc["stdin"]),
                expected_stdout=str(tc["expected_stdout"]),
                is_hidden=bool(tc.get("is_hidden", False)),
            )
            for tc in ch.sample_tests
        ],
        known_breaking_inputs=list(ch.known_breaking_inputs),
        hint_ladder=list(ch.hint_ladder),
        explanation_markdown=ch.explanation_markdown,
        difficulty_beta=float(ch.difficulty_beta),
        skill_tags=list(ch.skill_tags),
        subconcept=ch.subconcept,
        problem_id=ch.problem_id,
        solution_style=ch.solution_style,
        generated=True,
        generator="live-llm+mutation",
        generated_live=True,
        llm_model=ch.llm_model,
        generation_ms=ch.generation_ms,
    )


async def persist_generated_challenge(
    db: AsyncSession,
    challenge: GeneratedChallenge,
    *,
    user_id: UUID | None = None,
) -> BugHuntGeneratedChallenge:
    """Persist a verified GeneratedChallenge into bug_hunt_generated_challenges."""
    existing = (
        await db.execute(
            select(BugHuntGeneratedChallenge).where(
                BugHuntGeneratedChallenge.challenge_id == challenge.challenge_id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    row = BugHuntGeneratedChallenge(
        challenge_id=challenge.challenge_id,
        concept_slug=challenge.concept_slug,
        problem_id=challenge.problem_id,
        title=challenge.title,
        language=challenge.language,
        task_markdown=challenge.task_markdown,
        ai_code=challenge.ai_code,
        reference_solution=challenge.reference_solution,
        bug_lines_json=list(challenge.bug_lines),
        bug_class=challenge.bug_class,
        error_tag=challenge.error_tag,
        subconcept=challenge.subconcept,
        input_spec_json=dict(challenge.input_spec),
        comparison_mode=challenge.comparison_mode,
        sample_tests_json=list(challenge.sample_tests),
        known_breaking_inputs_json=list(challenge.known_breaking_inputs),
        hint_ladder_json=list(challenge.hint_ladder),
        explanation_markdown=challenge.explanation_markdown,
        difficulty_beta=float(challenge.difficulty_beta),
        skill_tags_json=list(challenge.skill_tags),
        generated_live=True,
        llm_model=challenge.llm_model,
        solution_style=challenge.solution_style,
        generation_ms=int(challenge.generation_ms),
        created_by_user_id=user_id,
    )
    db.add(row)
    await db.flush()
    return row


def resolve_concept_title(concept_slug: str) -> str:
    """Resolve human-readable title for a concept slug from loaded packs."""
    try:
        for pack in load_all_tracks():
            for concept in pack.concepts:
                if concept.slug == concept_slug:
                    return concept.title
    except Exception:
        pass
    return concept_slug.replace("-", " ").title()


async def resolve_concept_title_with_db(db: AsyncSession, concept_slug: str) -> str:
    node = (
        await db.execute(
            select(ConceptNode.title).where(ConceptNode.slug == concept_slug)
        )
    ).scalar_one_or_none()
    if node:
        return str(node)
    return resolve_concept_title(concept_slug)


async def load_challenge_by_id(
    db: AsyncSession, challenge_id: str
) -> tuple[str, str, PackBugHuntChallengeSpec, UUID | None] | None:
    """Load challenge from YAML packs/pools first, then bug_hunt_generated_challenges."""
    static_entry = get_bug_hunt_challenge(challenge_id)
    if static_entry is not None:
        slug, title, spec = static_entry
        return slug, title, spec, None

    row = (
        await db.execute(
            select(BugHuntGeneratedChallenge).where(
                BugHuntGeneratedChallenge.challenge_id == challenge_id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    title = await resolve_concept_title_with_db(db, row.concept_slug)
    return row.concept_slug, title, orm_to_pack_spec(row), row.id


async def load_learner_history_for_concept(
    db: AsyncSession,
    user_id: UUID,
    concept_slug: str,
) -> tuple[list[str], list[str], list[str]]:
    """Return (seen_challenge_ids, recent_subconcepts, seen_problem_ids) ordered oldest->newest."""
    prior_cids = list(
        (
            await db.execute(
                select(BugHuntAttempt.challenge_id)
                .where(
                    BugHuntAttempt.user_id == user_id,
                    BugHuntAttempt.concept_slug == concept_slug,
                )
                .order_by(BugHuntAttempt.started_at.asc(), BugHuntAttempt.id.asc())
            )
        )
        .scalars()
        .all()
    )

    missing_cids = [cid for cid in prior_cids if get_bug_hunt_challenge(cid) is None]
    gen_by_cid: dict[str, BugHuntGeneratedChallenge] = {}
    if missing_cids:
        gen_rows = (
            await db.execute(
                select(BugHuntGeneratedChallenge).where(
                    BugHuntGeneratedChallenge.challenge_id.in_(missing_cids)
                )
            )
        ).scalars().all()
        gen_by_cid = {r.challenge_id: r for r in gen_rows}

    recent_subconcepts: list[str] = []
    seen_problem_ids: list[str] = []
    for cid in prior_cids:
        static_entry = get_bug_hunt_challenge(cid)
        if static_entry is not None:
            spec = static_entry[2]
            if spec.subconcept:
                recent_subconcepts.append(spec.subconcept)
            if spec.problem_id:
                seen_problem_ids.append(spec.problem_id)
        elif cid in gen_by_cid:
            grow = gen_by_cid[cid]
            if grow.subconcept:
                recent_subconcepts.append(grow.subconcept)
            if grow.problem_id:
                seen_problem_ids.append(grow.problem_id)

    return prior_cids, recent_subconcepts, seen_problem_ids


async def _buffer_exists(
    redis_client: aioredis.Redis | None,
    user_id: UUID,
    concept_slug: str,
) -> bool:
    now = time.monotonic()
    mem_entry = _IN_MEMORY_BUFFERS.get((user_id, concept_slug))
    if mem_entry is not None:
        exp, _ = mem_entry
        if exp > now:
            return True
        _IN_MEMORY_BUFFERS.pop((user_id, concept_slug), None)

    if redis_client is not None:
        try:
            raw = await redis_client.get(_buffer_key(user_id, concept_slug))
            if raw:
                return True
        except Exception:
            pass
    return False


async def _store_buffer(
    redis_client: aioredis.Redis | None,
    user_id: UUID,
    concept_slug: str,
    challenge: GeneratedChallenge,
) -> None:
    payload_dict = generated_to_dict(challenge)
    _IN_MEMORY_BUFFERS[(user_id, concept_slug)] = (
        time.monotonic() + BUFFER_TTL_SECONDS,
        payload_dict,
    )
    if redis_client is not None:
        try:
            await redis_client.set(
                _buffer_key(user_id, concept_slug),
                json.dumps(payload_dict),
                ex=BUFFER_TTL_SECONDS,
            )
        except Exception:
            pass


async def pop_buffered_challenge(
    redis_client: aioredis.Redis | None,
    user_id: UUID,
    concept_slug: str,
) -> GeneratedChallenge | None:
    """Atomically retrieve and clear the user's prefetched challenge for `concept_slug`, if any."""
    now = time.monotonic()
    if redis_client is not None:
        try:
            key = _buffer_key(user_id, concept_slug)
            raw: str | None = None
            if hasattr(redis_client, "getdel"):
                raw = await redis_client.getdel(key)
            else:
                raw = await redis_client.get(key)
                if raw is not None:
                    await redis_client.delete(key)
            if raw:
                _IN_MEMORY_BUFFERS.pop((user_id, concept_slug), None)
                return dict_to_generated(json.loads(raw))
        except Exception:
            pass

    mem_entry = _IN_MEMORY_BUFFERS.pop((user_id, concept_slug), None)
    if mem_entry is not None:
        exp, data = mem_entry
        if exp > now:
            return dict_to_generated(data)
    return None


async def _save_job_state(
    redis_client: aioredis.Redis | None,
    state: dict[str, Any],
) -> None:
    job_id = str(state["job_id"])
    _JOB_STATES[job_id] = dict(state)
    if redis_client is not None:
        try:
            await redis_client.set(
                _job_key(job_id),
                json.dumps(state),
                ex=JOB_TTL_SECONDS,
            )
        except Exception:
            pass


async def get_job_state(
    job_id: str,
    redis_client: aioredis.Redis | None = None,
) -> dict[str, Any] | None:
    if job_id in _JOB_STATES:
        return dict(_JOB_STATES[job_id])
    client = redis_client or _new_redis_client()
    try:
        raw = await client.get(_job_key(job_id))
        if raw:
            parsed = json.loads(raw)
            _JOB_STATES[job_id] = parsed
            return dict(parsed)
    except Exception:
        pass
    finally:
        if redis_client is None:
            try:
                await client.aclose()
            except Exception:
                pass
    return None


async def set_job_source_mode(
    job_id: str,
    source_mode: str,
    redis_client: aioredis.Redis | None = None,
) -> None:
    """Update the source_mode of an active generation job in memory and Redis."""
    state = _JOB_STATES.get(job_id)
    if state is None:
        state = await get_job_state(job_id, redis_client=redis_client)
    if state is None:
        return
    state["source_mode"] = source_mode
    await _save_job_state(redis_client, state)


def _publish_job_event(job_id: str, event: dict[str, Any]) -> None:
    for q in list(_JOB_SUBSCRIBERS.get(job_id, [])):
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            pass


def subscribe_job_events(job_id: str) -> asyncio.Queue[dict[str, Any]]:
    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
    _JOB_SUBSCRIBERS.setdefault(job_id, []).append(q)
    return q


def unsubscribe_job_events(
    job_id: str, q: asyncio.Queue[dict[str, Any]]
) -> None:
    subs = _JOB_SUBSCRIBERS.get(job_id)
    if not subs:
        return
    try:
        subs.remove(q)
    except ValueError:
        pass
    if not subs:
        _JOB_SUBSCRIBERS.pop(job_id, None)


def get_active_job_for_user_topic(
    user_id: UUID, concept_slug: str
) -> str | None:
    task = _USER_ACTIVE_TASKS.get(user_id)
    if task is None or task.done():
        return None
    job_id = _USER_ACTIVE_JOB_KEY.get((user_id, concept_slug))
    if not job_id:
        return None
    state = _JOB_STATES.get(job_id)
    if state and state.get("status") == "generating":
        return job_id
    return None


async def _run_generation_job(
    *,
    job_id: str,
    user_id: UUID,
    concept_slug: str,
    recent_subconcepts: list[str],
    seen_problem_ids: list[str],
    store_in_buffer_on_complete: bool,
    deadline_s: float,
) -> None:
    redis_client = _new_redis_client()
    start_ts = time.monotonic()

    async def _publish_terminal(stage: str, elapsed_ms: int) -> None:
        state = _JOB_STATES.get(job_id)
        if state is None:
            return
        stages = list(state.get("stages") or [])
        stages.append({"stage": stage, "elapsed_ms": elapsed_ms})
        state["stage"] = stage
        state["stages"] = stages
        state["status"] = stage
        await _save_job_state(redis_client, state)
        _publish_job_event(
            job_id,
            {
                "type": "stage",
                "job_id": job_id,
                "stage": stage,
                "elapsed_ms": elapsed_ms,
                "stages": stages,
            },
        )

    async def _on_stage(stage: str, payload: dict[str, Any]) -> None:
        # Defer publishing terminal 'ready'/'fallback' until DB persistence and buffer state are finalized.
        if stage in ("ready", "fallback"):
            return
        state = _JOB_STATES.get(job_id)
        if state is None:
            return
        stages = list(state.get("stages") or [])
        stages.append({"stage": stage, "elapsed_ms": payload.get("elapsed_ms", 0)})
        state["stage"] = stage
        state["stages"] = stages
        await _save_job_state(redis_client, state)
        _publish_job_event(
            job_id,
            {
                "type": "stage",
                "job_id": job_id,
                "stage": stage,
                "elapsed_ms": payload.get("elapsed_ms", 0),
                "stages": stages,
            },
        )

    acquired_sem = False
    try:
        try:
            await redis_client.set(
                _user_lock_key(user_id), job_id, ex=USER_LOCK_TTL_SECONDS
            )
            await redis_client.set(
                _active_job_key(user_id, concept_slug),
                job_id,
                ex=USER_LOCK_TTL_SECONDS,
            )
        except Exception:
            pass

        try:
            await asyncio.wait_for(
                _GLOBAL_GEN_SEMAPHORE.acquire(),
                timeout=max(0.1, deadline_s),
            )
            acquired_sem = True
        except asyncio.TimeoutError:
            await _publish_terminal(
                "fallback", int((time.monotonic() - start_ts) * 1000)
            )
            return

        remaining = max(0.1, deadline_s - (time.monotonic() - start_ts))
        challenge = await generate_live_challenge(
            concept_slug,
            recent_subconcepts,
            seen_problem_ids,
            deadline_s=remaining,
            redis_client=redis_client,
            on_stage=_on_stage,
        )

        if challenge is not None:
            async with core_db.async_session_factory() as db:
                row = await persist_generated_challenge(
                    db, challenge, user_id=user_id
                )
                await db.commit()
                generated_uuid = str(row.id)

            state = _JOB_STATES.get(job_id, {})
            state["challenge"] = generated_to_dict(challenge)
            state["challenge_id"] = challenge.challenge_id
            state["generated_challenge_id"] = generated_uuid
            if store_in_buffer_on_complete and not state.get("claimed"):
                await _store_buffer(redis_client, user_id, concept_slug, challenge)
            await _publish_terminal(
                "ready", int((time.monotonic() - start_ts) * 1000)
            )
        else:
            state = _JOB_STATES.get(job_id, {})
            if state.get("status") == "generating":
                await _publish_terminal(
                    "fallback", int((time.monotonic() - start_ts) * 1000)
                )

    except asyncio.CancelledError:
        state = _JOB_STATES.get(job_id)
        if state and state.get("status") == "generating":
            await _publish_terminal(
                "fallback", int((time.monotonic() - start_ts) * 1000)
            )
        raise
    except Exception as exc:
        logger.warning(
            "Background Bug Hunt live job %s failed: %s",
            job_id,
            type(exc).__name__,
        )
        state = _JOB_STATES.get(job_id)
        if state and state.get("status") == "generating":
            await _publish_terminal(
                "fallback", int((time.monotonic() - start_ts) * 1000)
            )
    finally:
        if acquired_sem:
            _GLOBAL_GEN_SEMAPHORE.release()
        _USER_ACTIVE_TASKS.pop(user_id, None)
        if _USER_ACTIVE_JOB_KEY.get((user_id, concept_slug)) == job_id:
            _USER_ACTIVE_JOB_KEY.pop((user_id, concept_slug), None)
        try:
            await redis_client.delete(_user_lock_key(user_id))
            await redis_client.delete(_active_job_key(user_id, concept_slug))
        except Exception:
            pass
        try:
            await redis_client.aclose()
        except Exception:
            pass


async def start_live_generation_job(
    *,
    user_id: UUID,
    concept_slug: str,
    recent_subconcepts: list[str],
    seen_problem_ids: list[str],
    is_prefetch: bool,
    source_mode: str = "auto",
    redis_client: aioredis.Redis | None = None,
    deadline_s: float | None = None,
) -> str | None:
    """Start a live generation job enforcing 1 job per user at a time."""
    if not settings.BUG_HUNT_LIVE_ENABLED or not has_topic_problems(concept_slug):
        return None

    if is_prefetch and await _buffer_exists(redis_client, user_id, concept_slug):
        return None

    existing_task = _USER_ACTIVE_TASKS.get(user_id)
    if existing_task is not None and not existing_task.done():
        if is_prefetch:
            return None
        existing_job_id = _USER_ACTIVE_JOB_KEY.get((user_id, concept_slug))
        if existing_job_id:
            await set_job_source_mode(
                existing_job_id, source_mode, redis_client=redis_client
            )
            return existing_job_id
        # User explicitly clicked Regenerate on a different topic: cancel stale prefetch
        existing_task.cancel()
        try:
            await existing_task
        except (asyncio.CancelledError, Exception):
            pass

    job_id = uuid4().hex
    initial_state: dict[str, Any] = {
        "job_id": job_id,
        "user_id": str(user_id),
        "concept_slug": concept_slug,
        "status": "generating",
        "stage": "queued",
        "stages": [],
        "is_prefetch": is_prefetch,
        "source_mode": source_mode,
        "claimed": False,
        "challenge_id": None,
        "generated_challenge_id": None,
        "challenge": None,
        "attempt_id": None,
        "source": None,
    }
    await _save_job_state(redis_client, initial_state)
    _USER_ACTIVE_JOB_KEY[(user_id, concept_slug)] = job_id

    task = asyncio.create_task(
        _run_generation_job(
            job_id=job_id,
            user_id=user_id,
            concept_slug=concept_slug,
            recent_subconcepts=list(recent_subconcepts),
            seen_problem_ids=list(seen_problem_ids),
            store_in_buffer_on_complete=is_prefetch,
            deadline_s=float(deadline_s or settings.BUG_HUNT_LIVE_DEADLINE_S),
        )
    )
    _USER_ACTIVE_TASKS[user_id] = task
    return job_id


async def schedule_prefetch_for_user(
    *,
    user_id: UUID,
    concept_slug: str,
    recent_subconcepts: list[str],
    seen_problem_ids: list[str],
    redis_client: aioredis.Redis | None = None,
) -> str | None:
    """Schedule background prefetch for next challenge if enabled and buffer is empty."""
    return await start_live_generation_job(
        user_id=user_id,
        concept_slug=concept_slug,
        recent_subconcepts=recent_subconcepts,
        seen_problem_ids=seen_problem_ids,
        is_prefetch=True,
        redis_client=redis_client,
    )


async def claim_or_create_attempt_for_job(
    job_id: str,
    user_id: UUID,
) -> tuple[
    str,
    BugHuntAttempt,
    str,
    str,
    PackBugHuntChallengeSpec,
] | None:
    """Idempotently claim a completed job (ready or fallback) and create its BugHuntAttempt."""
    lock = _JOB_CLAIM_LOCKS.setdefault(job_id, asyncio.Lock())
    async with lock:
        state = await get_job_state(job_id)
        if state is None:
            return None

        concept_slug = str(state["concept_slug"])
        status_val = str(state.get("status") or "fallback")
        redis_client = _new_redis_client()
        try:
            async with core_db.async_session_factory() as db:
                # If already claimed, reload existing attempt
                existing_attempt_id = state.get("attempt_id")
                if existing_attempt_id:
                    existing_attempt = (
                        await db.execute(
                            select(BugHuntAttempt).where(
                                BugHuntAttempt.id == UUID(str(existing_attempt_id))
                            )
                        )
                    ).scalar_one_or_none()
                    if existing_attempt is not None:
                        loaded = await load_challenge_by_id(
                            db, existing_attempt.challenge_id
                        )
                        if loaded is not None:
                            slug, title, spec, _ = loaded
                            return (
                                str(state.get("source") or "live"),
                                existing_attempt,
                                slug,
                                title,
                                spec,
                            )

                if status_val == "ready" and state.get("challenge"):
                    ch = dict_to_generated(state["challenge"])
                    row = await persist_generated_challenge(db, ch, user_id=user_id)
                    spec = orm_to_pack_spec(row)
                    concept_title = await resolve_concept_title_with_db(db, concept_slug)
                    attempt = BugHuntAttempt(
                        user_id=user_id,
                        challenge_id=spec.challenge_id,
                        generated_challenge_id=row.id,
                        concept_slug=concept_slug,
                        mode="practice",
                        status="in_progress",
                        probes_used=0,
                        hints_used=0,
                        started_at=datetime.now(timezone.utc),
                    )
                    db.add(attempt)
                    await db.commit()
                    await db.refresh(attempt)

                    # Clear from buffer if it was also stored there so it's not served twice
                    _IN_MEMORY_BUFFERS.pop((user_id, concept_slug), None)
                    try:
                        await redis_client.delete(_buffer_key(user_id, concept_slug))
                    except Exception:
                        pass

                    state["claimed"] = True
                    state["attempt_id"] = str(attempt.id)
                    state["source"] = "live"
                    await _save_job_state(redis_client, state)
                    return "live", attempt, concept_slug, concept_title, spec

                # Fallback to pool
                pool_entries = get_bug_hunt_pool(concept_slug)
                if not pool_entries:
                    return None
                seen_ids, recent_subconcepts, seen_problem_ids = (
                    await load_learner_history_for_concept(db, user_id, concept_slug)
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
                static_entry = get_bug_hunt_challenge(str(chosen["challenge_id"]))
                if static_entry is None:
                    return None
                slug, title, spec = static_entry
                attempt = BugHuntAttempt(
                    user_id=user_id,
                    challenge_id=spec.challenge_id,
                    concept_slug=slug,
                    mode="practice",
                    status="in_progress",
                    probes_used=0,
                    hints_used=0,
                    started_at=datetime.now(timezone.utc),
                )
                db.add(attempt)
                await db.commit()
                await db.refresh(attempt)

                state["claimed"] = True
                state["attempt_id"] = str(attempt.id)
                state["source"] = "pool_fallback"
                await _save_job_state(redis_client, state)
                return "pool_fallback", attempt, slug, title, spec
        finally:
            try:
                await redis_client.aclose()
            except Exception:
                pass


async def shutdown_live_generation_tasks() -> None:
    """Cancel any in-flight background generation tasks cleanly on server shutdown."""
    tasks = [t for t in _USER_ACTIVE_TASKS.values() if not t.done()]
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
    _USER_ACTIVE_TASKS.clear()
    _USER_ACTIVE_JOB_KEY.clear()
