from datetime import datetime, timezone
import json
import time
from typing import Any, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Body, Depends, HTTPException, status
import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    compute_user_skill_tree_snapshot,
    require_authenticated_user,
    resolve_authorized_user_id,
)
from app.core.database import get_db
from app.core.rate_limit import rate_limit_execution
from app.core.redis import get_redis
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.models.user import User
from app.schemas.skill_tree import (
    ConceptCardStatsDTO,
    RemediationTargetDTO,
    SkillTreeEdgeDTO,
    SkillTreeNodeDTO,
    SkillTreeResponse,
    SkillTreeSummaryDTO,
    TestOutStartRequest,
    TestOutStartResponse,
    TestOutSubmitRequest,
    TestOutSubmitResponse,
)
from app.services.domain_types import Language, SandboxInfraError, TestCaseSpec
from app.services.error_classifier import classify_error
from app.services.league_engine import (
    compute_base_four_stats,
    compute_effective_stats,
    compute_next_league_info,
    is_arena_eligible,
    normalize_league,
)
from app.services.sandbox_runner import _scrub_trace_error, execute_code
from app.services.skill_tree_engine import compute_remediation_targets
from app.services.state_mapper import get_or_create_bkt_state

skill_tree_router = APIRouter(prefix="/skill-tree", tags=["skill-tree"])

TESTOUT_TTL_SECONDS = 240
TESTOUT_MAX_ELAPSED_SECONDS = 195
_MEMORY_TESTOUT_STORE: dict[str, tuple[float, dict[str, Any]]] = {}
_MEMORY_TESTOUT_USED: dict[str, float] = {}


def _testout_key(token: str) -> str:
    return f"cm:testout:{token}"


def _testout_used_key(token: str) -> str:
    return f"cm:testout_used:{token}"


async def _store_testout_token(
    redis_client: aioredis.Redis, token: str, payload: dict[str, Any]
) -> None:
    try:
        await redis_client.set(
            _testout_key(token), json.dumps(payload), ex=TESTOUT_TTL_SECONDS
        )
        return
    except Exception:
        _MEMORY_TESTOUT_STORE[token] = (time.time() + TESTOUT_TTL_SECONDS, payload)


async def _consume_testout_token(
    redis_client: aioredis.Redis, token: str
) -> tuple[dict[str, Any] | None, bool]:
    key = _testout_key(token)
    used_key = _testout_used_key(token)
    try:
        raw = await redis_client.getdel(key)
        if raw is not None:
            await redis_client.set(used_key, "1", ex=TESTOUT_TTL_SECONDS)
            decoded = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
            return json.loads(decoded), False
        was_used = await redis_client.exists(used_key)
        return None, bool(was_used)
    except Exception:
        now = time.time()
        entry = _MEMORY_TESTOUT_STORE.pop(token, None)
        if entry is not None:
            exp, data = entry
            if exp >= now:
                _MEMORY_TESTOUT_USED[token] = now + TESTOUT_TTL_SECONDS
                return data, False
        used_exp = _MEMORY_TESTOUT_USED.get(token)
        if used_exp is not None and used_exp >= now:
            return None, True
        return None, False


@skill_tree_router.get("/{user_id}", response_model=SkillTreeResponse)
async def get_skill_tree(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> SkillTreeResponse:
    """Compute and return the learner's Concept-Node Dependency Skill Tree DAG."""
    authorized_uid = resolve_authorized_user_id(current_user, user_id)
    user = (
        await db.execute(select(User).where(User.id == authorized_uid))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    computed_nodes, edges, failed_counts_by_id = await compute_user_skill_tree_snapshot(
        db, user.id
    )
    status_by_id = {n.id: n.status for n in computed_nodes}
    nodes_by_id = {n.id: n for n in computed_nodes}

    node_dtos: list[SkillTreeNodeDTO] = []
    for n in computed_nodes:
        lg = normalize_league(n.card_league)
        base_s = compute_base_four_stats(
            n.concept_type, n.difficulty_tier, slug=n.slug
        )
        eff_s = compute_effective_stats(
            base_s,
            lg,
            bonus_logic=n.bonus_logic,
            bonus_efficiency=n.bonus_efficiency,
            bonus_memory=n.bonus_memory,
            bonus_debugging=n.bonus_debugging,
        )
        next_lg, next_req = compute_next_league_info(
            lg,
            p_mastery=n.p_mastery,
            solved_practice_count=n.valid_attempts_count,
            arena_wins=n.arena_wins,
            arena_losses=n.arena_losses,
            arena_high_elo_wins=n.arena_high_elo_wins,
        )
        node_dtos.append(
            SkillTreeNodeDTO(
                id=n.id,
                slug=n.slug,
                title=n.title,
                description=n.description,
                concept_type=n.concept_type,
                difficulty_tier=n.difficulty_tier,
                mastery_threshold=n.mastery_threshold,
                p_mastery=n.p_mastery,
                valid_attempts_count=n.valid_attempts_count,
                preferred_pedagogy=n.preferred_pedagogy,
                status=n.status,
                prerequisite_ids=n.prerequisite_ids,
                missing_prerequisite_titles=n.missing_prerequisite_titles,
                unlock_progress=n.unlock_progress,
                raw_mastery=n.raw_mastery,
                effective_mastery=n.effective_mastery,
                transfer_passes_count=n.transfer_passes_count,
                needs_calibration=n.needs_calibration,
                days_since_last_practice=n.days_since_last_practice,
                remediation_targets=[
                    RemediationTargetDTO(**t)
                    for t in compute_remediation_targets(
                        n, nodes_by_id, failed_counts_by_id.get(n.id, 0)
                    )
                ],
                card_league=lg,
                arena_eligible=is_arena_eligible(lg),
                arena_wins=n.arena_wins,
                arena_losses=n.arena_losses,
                base_stats=ConceptCardStatsDTO(
                    logic=base_s.logic,
                    efficiency=base_s.efficiency,
                    memory=base_s.memory,
                    debugging=base_s.debugging,
                ),
                effective_stats=ConceptCardStatsDTO(
                    logic=eff_s.logic,
                    efficiency=eff_s.efficiency,
                    memory=eff_s.memory,
                    debugging=eff_s.debugging,
                ),
                next_league=next_lg,
                next_league_requirements=next_req,
            )
        )

    edge_dtos = [
        SkillTreeEdgeDTO(
            id=str(e.id),
            source=str(e.parent_node_id),
            target=str(e.child_node_id),
            is_satisfied=(status_by_id.get(str(e.parent_node_id)) == "MASTERED"),
        )
        for e in edges
    ]

    mastered_count = sum(1 for n in computed_nodes if n.status == "MASTERED")
    unlocked_count = sum(1 for n in computed_nodes if n.status == "UNLOCKED")
    locked_count = sum(1 for n in computed_nodes if n.status == "LOCKED")

    return SkillTreeResponse(
        user_id=user.id,
        nodes=node_dtos,
        edges=edge_dtos,
        summary=SkillTreeSummaryDTO(
            total_nodes=len(computed_nodes),
            mastered_count=mastered_count,
            unlocked_count=unlocked_count,
            locked_count=locked_count,
        ),
    )


@skill_tree_router.post(
    "/{slug}/test-out/start",
    response_model=TestOutStartResponse,
)
async def start_diagnostic_test_out(
    slug: str,
    payload: TestOutStartRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> TestOutStartResponse:
    """Issue a single-use timed Diagnostic Test-Out Q4 challenge for a concept."""
    resolved_user_id = resolve_authorized_user_id(
        current_user, payload.user_id if payload else None
    )

    concept = (
        await db.execute(select(ConceptNode).where(ConceptNode.slug == slug))
    ).scalar_one_or_none()
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Concept not found"
        )

    question = (
        await db.execute(
            select(Question)
            .where(Question.concept_node_id == concept.id)
            .order_by(Question.difficulty.desc(), Question.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if question is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No test-out challenge available for this concept",
        )

    supported = list(question.supported_languages or ["python"])
    requested_lang = payload.language if payload else None
    lang: Language = (
        requested_lang
        if requested_lang and requested_lang in supported
        else cast(Language, supported[0])
    )
    starter_code = str((question.starter_code_json or {}).get(lang, ""))
    visible_tc = next(
        (tc for tc in (question.test_cases_json or []) if not bool(tc.get("is_hidden", False))),
        (question.test_cases_json or [{}])[0],
    )

    token = f"to_{uuid4().hex[:16]}"
    await _store_testout_token(
        redis_client,
        token,
        {
            "user_id": str(resolved_user_id),
            "concept_slug": concept.slug,
            "question_id": question.id,
            "language": lang,
            "started_at": time.time(),
        },
    )

    return TestOutStartResponse(
        test_out_token=token,
        concept_slug=concept.slug,
        title=question.title,
        prompt=question.prompt_markdown,
        starter_code=starter_code,
        language=lang,
        sample_input=str(visible_tc.get("stdin", "")),
        expected_output=str(visible_tc.get("expected_stdout", "")),
        time_limit_seconds=180,
    )


@skill_tree_router.post(
    "/{slug}/test-out/submit",
    response_model=TestOutSubmitResponse,
    dependencies=[Depends(rate_limit_execution)],
)
async def submit_diagnostic_test_out(
    slug: str,
    payload: TestOutSubmitRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> TestOutSubmitResponse:
    """Atomically verify a Diagnostic Test-Out Q4 submission and promote to MASTERED on pass."""
    secret, already_used = await _consume_testout_token(
        redis_client, payload.test_out_token
    )
    if already_used:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Diagnostic Test-Out token has already been used",
        )
    if secret is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Diagnostic Test-Out token not found or expired",
        )
    if str(secret.get("concept_slug")) != slug:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Test-Out token does not match requested concept",
        )

    user_id = UUID(str(secret["user_id"]))
    if user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Test-Out token belongs to another learner",
        )
    question_id = str(secret["question_id"])
    elapsed = time.time() - float(secret.get("started_at", 0.0))

    concept = (
        await db.execute(select(ConceptNode).where(ConceptNode.slug == slug))
    ).scalar_one_or_none()
    question = (
        await db.execute(select(Question).where(Question.id == question_id))
    ).scalar_one_or_none()
    if concept is None or question is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Concept or question not found",
        )

    if elapsed > TESTOUT_MAX_ELAPSED_SECONDS:
        return TestOutSubmitResponse(
            passed=False,
            error_tag="recursion_or_loop",
            feedback="Diagnostic Test-Out time limit (180s) exceeded.",
        )

    if payload.paste_burst_ratio >= 0.70:
        return TestOutSubmitResponse(
            passed=False,
            error_tag="logic_mismatch",
            feedback="Bulk paste detected — Diagnostic Test-Out requires authentic direct typing.",
        )

    lang: Language = payload.language or cast(Language, secret.get("language", "python"))
    test_cases = [
        TestCaseSpec(
            stdin=str(tc.get("stdin", "")),
            expected_stdout=str(tc.get("expected_stdout", "")),
            is_hidden=bool(tc.get("is_hidden", False)),
        )
        for tc in (question.test_cases_json or [])
    ]
    time_limit_ms = int(question.time_limit_ms)
    memory_limit_mb = int(question.memory_limit_mb)
    await db.commit()

    try:
        execution = await execute_code(
            language=lang,
            source_code=payload.submitted_code,
            test_cases=test_cases,
            time_limit_ms=time_limit_ms,
            memory_limit_mb=memory_limit_mb,
            sanitize=True,
        )
    except SandboxInfraError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Code execution sandbox unavailable",
        ) from exc

    now = datetime.now(timezone.utc)
    state = await get_or_create_bkt_state(db, user_id, concept, for_update=True)

    if execution.passed:
        state.p_mastery = max(float(state.p_mastery), 0.85)
        state.valid_attempts_count = max(int(state.valid_attempts_count), 4)
        state.transfer_passes_count = max(int(state.transfer_passes_count), 1)
        state.last_practiced_at = now
        state.last_error_tag = None
        await db.commit()

        computed_nodes, edges, _ = await compute_user_skill_tree_snapshot(db, user_id)
        by_id = {n.id: n for n in computed_nodes}
        child_ids = [
            str(e.child_node_id)
            for e in edges
            if str(e.parent_node_id) == str(concept.id)
        ]
        unlocked_children = [
            by_id[cid].slug
            for cid in child_ids
            if cid in by_id and by_id[cid].status in ("UNLOCKED", "MASTERED")
        ]
        return TestOutSubmitResponse(
            passed=True,
            unlocked_children=unlocked_children,
            feedback=f"Diagnostic Test-Out passed! {concept.title} promoted to MASTERED.",
        )

    error_tag = classify_error(
        language=lang,
        phase=execution.phase,
        exit_code=execution.exit_code,
        stderr=execution.stderr,
        passed=False,
        timed_out=execution.timed_out,
    )
    if error_tag is not None:
        counts = dict(state.error_taxonomy_counts or {})
        counts[error_tag] = int(counts.get(error_tag, 0)) + 1
        state.error_taxonomy_counts = counts
        state.last_error_tag = error_tag
    await db.commit()

    feedback = (
        execution.sanitizer_summary
        or _scrub_trace_error(execution.stderr)
        or "One or more test cases failed. Try practicing this chapter first."
    )
    return TestOutSubmitResponse(
        passed=False,
        error_tag=error_tag,
        feedback=feedback[:500],
    )
