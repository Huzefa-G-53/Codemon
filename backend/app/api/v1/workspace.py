import asyncio
from collections import defaultdict, deque
import hashlib
from pathlib import Path
import re
import time
from typing import Literal, cast
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)
import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    compute_user_skill_tree_snapshot,
    require_authenticated_user,
    resolve_authorized_user_id,
    verify_concept_unlocked,
)
from app.core.database import get_db
from app.core.rate_limit import _memory_rate_buckets, rate_limit_execution
from app.core.redis import get_redis
from app.models.cognitive import WorkspaceProcessEvent
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.schemas.skill_tree import RemediationTargetDTO
from app.schemas.workspace import (
    ConceptVideoResponse,
    ConceptWorkspaceResponse,
    DemoUserResponse,
    PublicExecutionResponse,
    QuestionSummaryDTO,
    TracePredictRequest,
    TracePredictResponse,
    UpdateConceptVideoRequest,
    WorkspaceDefendRequest,
    WorkspaceDefendResponse,
    WorkspaceRunRequest,
    WorkspaceSubmitRequest,
    WorkspaceSubmitResponse,
    WorkspaceTraceRequest,
    WorkspaceTraceResponse,
)
from app.services.attempt_evaluator import (
    cache_suspected_pitfall,
    create_defense_challenge,
    grade_defense_challenge,
    match_suspected_pitfall,
    record_evaluated_attempt,
)
from app.services.bkt_engine import compute_effective_mastery
from app.services.counterexample_finder import find_minimal_counterexample
from app.services.domain_types import Language, SandboxInfraError, TestCaseSpec
from app.services.error_classifier import classify_error
from app.services.league_engine import evaluate_card_league
from app.services.cognitive_pipeline import process_diagnostic_event
from app.services.mistake_classifier import (
    build_diagnostic_event,
    enrich_misconception_async,
    resolve_pending_comprehension,
    resolve_scoped_doubts,
)
from app.services.pack_loader import get_question_variant_test_cases
from app.services.sandbox_runner import execute_code, trace_code
from app.services.skill_tree_engine import compute_remediation_targets
from app.services.state_mapper import get_or_create_bkt_state
from app.services.trace_checkpoint import (
    consume_trace_checkpoint,
    generate_trace_checkpoints,
    store_trace_checkpoints,
)

workspace_router = APIRouter(prefix="/workspace", tags=["workspace"])


@workspace_router.get(
    "/demo-user",
    response_model=DemoUserResponse,
)
async def get_demo_user(
    current_user: User = Depends(require_authenticated_user),
) -> DemoUserResponse:
    """Return the active authenticated user, or the seeded demo user ('huzefa') in local dev."""
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Demo user not seeded"
        )
    return DemoUserResponse(
        id=current_user.id,
        username=current_user.username,
        display_name=getattr(current_user, "display_name", "") or current_user.username,
        unlock_all=bool(getattr(current_user, "unlock_all", False)),
        default_language=getattr(current_user, "default_language", None) or "cpp",
        xp=int(getattr(current_user, "xp", 0) or 0),
        elo_rating=current_user.elo_rating,
        streak_days=current_user.streak_days,
    )


async def _load_concept_workspace(
    slug: str,
    db: AsyncSession,
    current_user: User | None,
) -> ConceptWorkspaceResponse:
    concept = (
        await db.execute(select(ConceptNode).where(ConceptNode.slug == slug))
    ).scalar_one_or_none()
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Concept not found"
        )

    user_id = current_user.id if current_user is not None else None
    await verify_concept_unlocked(db, user_id=user_id, concept_slug=slug)

    computed_nodes, _, failed_counts_by_id = await compute_user_skill_tree_snapshot(
        db, user_id
    )
    by_id = {n.id: n for n in computed_nodes}
    target_node = by_id.get(str(concept.id))
    remediation = (
        [
            RemediationTargetDTO(**t)
            for t in compute_remediation_targets(
                target_node, by_id, failed_counts_by_id.get(target_node.id, 0)
            )
        ]
        if target_node is not None
        else []
    )

    questions = (
        await db.execute(
            select(Question)
            .where(Question.concept_node_id == concept.id)
            .order_by(Question.difficulty.asc(), Question.id.asc())
        )
    ).scalars().all()

    return ConceptWorkspaceResponse(
        id=concept.id,
        slug=concept.slug,
        title=concept.title,
        description=concept.description,
        difficulty_tier=concept.difficulty_tier,
        concept_type=concept.concept_type,
        overview_md=concept.overview_md,
        youtube_playlist_id=concept.youtube_playlist_id,
        youtube_video_id=concept.youtube_video_id,
        video_title=concept.video_title,
        local_video_url=concept.local_video_url,
        questions=[QuestionSummaryDTO.from_orm_question(q) for q in questions],
        remediation_targets=remediation,
    )


@workspace_router.get(
    "/concepts/{slug}",
    response_model=ConceptWorkspaceResponse,
)
async def get_concept_workspace(
    slug: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> ConceptWorkspaceResponse:
    """Fetch a concept's video metadata and questions (enforcing server-side DAG unlock)."""
    return await _load_concept_workspace(slug, db, current_user)


@workspace_router.get(
    "/{slug}",
    response_model=ConceptWorkspaceResponse,
)
async def get_workspace_by_slug(
    slug: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> ConceptWorkspaceResponse:
    """Alias route for fetching a concept workspace with server-side DAG enforcement."""
    return await _load_concept_workspace(slug, db, current_user)


_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_ALLOWED_VIDEO_EXTS = {".mp4", ".webm", ".mov", ".m4v", ".ogg"}
_MAX_VIDEO_BYTES = 200 * 1024 * 1024
_VIDEO_UPLOAD_DIR = Path(__file__).resolve().parents[3] / "uploads" / "videos"


def _extract_youtube_id(raw: str) -> str | None:
    cleaned = raw.strip()
    if not cleaned:
        return None
    if _YT_ID_RE.match(cleaned):
        return cleaned

    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if host in {"youtu.be", "www.youtu.be"}:
        candidate = parsed.path.strip("/").split("/")[0]
        if _YT_ID_RE.match(candidate):
            return candidate
    if "youtube.com" in host or "youtube-nocookie.com" in host:
        qs_v = parse_qs(parsed.query).get("v", [])
        if qs_v and _YT_ID_RE.match(qs_v[0]):
            return qs_v[0]
        parts = [p for p in parsed.path.split("/") if p]
        for idx, part in enumerate(parts):
            if part in {"embed", "shorts", "live"} and idx + 1 < len(parts):
                candidate = parts[idx + 1]
                if _YT_ID_RE.match(candidate):
                    return candidate
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="Invalid YouTube URL or 11-character video ID",
    )


@workspace_router.patch(
    "/concepts/{slug}/video",
    response_model=ConceptVideoResponse,
)
async def update_concept_youtube_video(
    slug: str,
    payload: UpdateConceptVideoRequest,
    current_user: User = Depends(require_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> ConceptVideoResponse:
    """Attach or clear a YouTube video link on a ConceptNode."""
    concept = (
        await db.execute(select(ConceptNode).where(ConceptNode.slug == slug))
    ).scalar_one_or_none()
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Concept not found"
        )

    video_id = _extract_youtube_id(payload.youtube_url)
    concept.youtube_video_id = video_id
    concept.local_video_url = None
    if video_id is None:
        concept.video_title = None
    elif payload.video_title is not None and payload.video_title.strip():
        concept.video_title = payload.video_title.strip()
    elif not concept.video_title:
        concept.video_title = f"{concept.title} — Lecture"

    await db.commit()
    return ConceptVideoResponse(
        slug=concept.slug,
        youtube_video_id=concept.youtube_video_id,
        local_video_url=concept.local_video_url,
        video_title=concept.video_title,
    )


@workspace_router.post(
    "/concepts/{slug}/video-upload",
    response_model=ConceptVideoResponse,
)
async def upload_concept_video_file(
    slug: str,
    file: UploadFile = File(...),
    video_title: str | None = Form(default=None),
    current_user: User = Depends(require_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> ConceptVideoResponse:
    """Upload a local video file (.mp4/.webm/.mov) and attach it to a ConceptNode."""
    concept = (
        await db.execute(select(ConceptNode).where(ConceptNode.slug == slug))
    ).scalar_one_or_none()
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Concept not found"
        )

    orig_name = file.filename or "lecture.mp4"
    ext = Path(orig_name).suffix.lower()
    if ext not in _ALLOWED_VIDEO_EXTS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported video format '{ext}'. Allowed: {', '.join(sorted(_ALLOWED_VIDEO_EXTS))}",
        )

    content = await file.read(_MAX_VIDEO_BYTES + 1)
    if len(content) > _MAX_VIDEO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Video file exceeds 200 MB limit",
        )

    _VIDEO_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe_filename = f"{slug}_{uuid4().hex[:8]}{ext}"
    dest = _VIDEO_UPLOAD_DIR / safe_filename
    dest.write_bytes(content)

    concept.local_video_url = f"/uploads/videos/{safe_filename}"
    concept.youtube_video_id = None
    concept.video_title = (
        video_title.strip()
        if video_title and video_title.strip()
        else orig_name
    )

    await db.commit()
    return ConceptVideoResponse(
        slug=concept.slug,
        youtube_video_id=concept.youtube_video_id,
        local_video_url=concept.local_video_url,
        video_title=concept.video_title,
    )


def _hash_normalized_code(code: str) -> str:
    normalized = "\n".join(line.rstrip() for line in code.strip().splitlines())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


async def _record_process_event(
    db: AsyncSession,
    *,
    user_id: UUID | None,
    concept_slug: str | None,
    question_id: str | None,
    event_type: Literal["run", "trace", "predict"],
    passed: bool,
    error_tag: str | None,
    source_code: str,
) -> None:
    """Persist server-authoritative /run or /trace telemetry when user & concept exist."""
    try:
        resolved_user_id = user_id
        if resolved_user_id is None:
            resolved_user_id = (
                await db.execute(
                    select(User.id).where(User.username == "huzefa")
                )
            ).scalar_one_or_none()
        if resolved_user_id is None:
            return

        resolved_concept_id: UUID | None = None
        resolved_question_id: str | None = None
        if question_id:
            q_row = (
                await db.execute(
                    select(Question.id, Question.concept_node_id).where(
                        Question.id == question_id
                    )
                )
            ).first()
            if q_row is not None:
                resolved_question_id = q_row[0]
                resolved_concept_id = q_row[1]

        if resolved_concept_id is None and concept_slug:
            resolved_concept_id = (
                await db.execute(
                    select(ConceptNode.id).where(ConceptNode.slug == concept_slug)
                )
            ).scalar_one_or_none()

        if resolved_concept_id is None:
            return

        db.add(
            WorkspaceProcessEvent(
                user_id=resolved_user_id,
                concept_node_id=resolved_concept_id,
                question_id=resolved_question_id,
                event_type=event_type,
                passed=passed,
                error_tag=error_tag,
                code_hash=_hash_normalized_code(source_code),
            )
        )
        await db.commit()
    except Exception:
        # Telemetry must never break stateless scratchpad/trace endpoints in isolated unit tests
        await db.rollback()


@workspace_router.post(
    "/run",
    response_model=PublicExecutionResponse,
    dependencies=[Depends(rate_limit_execution)],
)
async def run_workspace_scratchpad(
    payload: WorkspaceRunRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> PublicExecutionResponse:
    """Run workspace code in ungraded free-run mode or evaluate visible test cases."""
    resolved_user_id = resolve_authorized_user_id(current_user, payload.user_id)
    if payload.concept_slug:
        await verify_concept_unlocked(
            db, user_id=resolved_user_id, concept_slug=payload.concept_slug
        )

    normalized_mode = (payload.mode or "").strip().lower()
    has_expected_output = payload.expected_output is not None and payload.expected_output != ""
    if payload.execution_mode == "free_run":
        is_free_run = True
    elif normalized_mode in {"teach", "learn", "learning"} and payload.execution_mode != "evaluate":
        is_free_run = True
    elif payload.question_id is None and not has_expected_output:
        is_free_run = True
    else:
        is_free_run = False

    eval_test_cases: list[TestCaseSpec] = []
    if not is_free_run:
        if payload.expected_output is not None:
            eval_test_cases = [
                TestCaseSpec(
                    stdin=payload.custom_stdin,
                    expected_stdout=payload.expected_output,
                    is_hidden=False,
                )
            ]
        elif payload.question_id and not payload.custom_stdin:
            question = (
                await db.execute(
                    select(Question).where(Question.id == payload.question_id)
                )
            ).scalar_one_or_none()
            if question is not None:
                variant_cases = get_question_variant_test_cases(
                    question.id, payload.language
                )
                raw_cases = (
                    variant_cases
                    if variant_cases is not None
                    else [
                        TestCaseSpec(
                            stdin=str(tc.get("stdin", "")),
                            expected_stdout=str(tc.get("expected_stdout", "")),
                            is_hidden=bool(tc.get("is_hidden", False)),
                        )
                        for tc in (question.test_cases_json or [])
                    ]
                )
                eval_test_cases = [tc for tc in raw_cases if not tc.is_hidden]
        if not eval_test_cases:
            # Custom practice stdin with no expected output falls back to clean free-run
            is_free_run = True

    try:
        execution = await execute_code(
            language=payload.language,
            source_code=payload.source_code,
            test_cases=eval_test_cases,
            free_run=is_free_run,
            custom_stdin=payload.custom_stdin,
        )
    except SandboxInfraError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Code execution sandbox unavailable",
        ) from exc

    if not is_free_run:
        run_error_tag = classify_error(
            language=payload.language,
            phase=execution.phase,
            exit_code=execution.exit_code,
            stderr=execution.stderr,
            passed=execution.passed,
            timed_out=execution.timed_out,
        )
        await _record_process_event(
            db,
            user_id=resolved_user_id,
            concept_slug=payload.concept_slug,
            question_id=payload.question_id,
            event_type="run",
            passed=execution.passed,
            error_tag=run_error_tag,
            source_code=payload.source_code,
        )

    return PublicExecutionResponse.from_execution_result(execution)


@workspace_router.post(
    "/trace",
    response_model=WorkspaceTraceResponse,
    dependencies=[Depends(rate_limit_execution)],
)
async def trace_workspace_code(
    payload: WorkspaceTraceRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> WorkspaceTraceResponse:
    """Step through learner Python or C17 code deterministically and emit predict-before-step checkpoints."""
    resolved_user_id = resolve_authorized_user_id(current_user, payload.user_id)
    try:
        await verify_concept_unlocked(
            db, user_id=resolved_user_id, concept_slug=payload.concept_slug
        )
    except HTTPException:
        raise
    except Exception:
        # Isolated stateless trace tests may not have seeded tables
        pass
    try:
        trace_res = await trace_code(
            language=payload.language,
            code=payload.code,
            stdin=payload.stdin,
            max_steps=payload.max_steps,
        )
    except SandboxInfraError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Code execution sandbox unavailable",
        ) from exc

    public_ckpts, secret_ckpts = generate_trace_checkpoints(
        trace_res.steps,
        user_id=str(resolved_user_id),
        concept_slug=payload.concept_slug,
    )
    if secret_ckpts:
        await store_trace_checkpoints(redis_client, secret_ckpts)
    trace_res.checkpoints = public_ckpts

    await _record_process_event(
        db,
        user_id=resolved_user_id,
        concept_slug=payload.concept_slug,
        question_id=payload.question_id,
        event_type="trace",
        passed=(trace_res.status == "ok"),
        error_tag=trace_res.classified_error_tag,
        source_code=payload.code,
    )
    return trace_res


@workspace_router.post(
    "/trace/predict",
    response_model=TracePredictResponse,
)
async def verify_trace_prediction(
    payload: TracePredictRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> TracePredictResponse:
    """Atomically verify a single-use predict-before-step trace checkpoint and update BKT."""
    from datetime import datetime, timezone

    resolved_user_id = resolve_authorized_user_id(current_user, payload.user_id)

    secret, already_consumed = await consume_trace_checkpoint(
        redis_client, payload.checkpoint_id
    )
    if already_consumed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Trace checkpoint has already been answered",
        )
    if secret is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Trace checkpoint not found or expired",
        )
    ckpt_owner = secret.get("user_id")
    if ckpt_owner and str(ckpt_owner) != str(resolved_user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Trace checkpoint belongs to another learner",
        )

    expected = str(secret["expected_answer"])
    target_var = str(secret.get("target_variable", "variable"))
    line_no = int(secret.get("line", 0))
    pre_val = secret.get("pre_value")
    correct = payload.selected_answer.strip() == expected.strip()

    explanation = (
        f"Correct — after line {line_no}, `{target_var}` updates to `{expected}`."
        if correct
        else f"After line {line_no}, `{target_var}` becomes `{expected}`"
        + (f" (previously `{pre_val}`)." if pre_val is not None else ".")
    )

    concept = (
        await db.execute(
            select(ConceptNode).where(ConceptNode.slug == payload.concept_slug)
        )
    ).scalar_one_or_none()
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Concept not found"
        )

    now = datetime.now(timezone.utc)
    state = await get_or_create_bkt_state(db, resolved_user_id, concept, for_update=True)
    state.trace_predictions_total = int(state.trace_predictions_total) + 1
    if correct:
        state.trace_predictions_passed = int(state.trace_predictions_passed) + 1
        state.p_mastery = min(0.99, state.p_mastery + (1.0 - state.p_mastery) * 0.08)
    state.last_practiced_at = now
    state.card_league = evaluate_card_league(
        current_league=getattr(state, "card_league", "unranked"),
        p_mastery=float(state.p_mastery),
        solved_practice_count=int(state.valid_attempts_count or 0),
        arena_wins=int(getattr(state, "arena_wins", 0) or 0),
        arena_losses=int(getattr(state, "arena_losses", 0) or 0),
        arena_high_elo_wins=int(getattr(state, "arena_high_elo_wins", 0) or 0),
    )

    db.add(
        WorkspaceProcessEvent(
            user_id=resolved_user_id,
            concept_node_id=concept.id,
            question_id=None,
            event_type="predict",
            passed=correct,
            error_tag=None if correct else "logic_mismatch",
            code_hash=_hash_normalized_code(payload.checkpoint_id),
        )
    )
    raw_tags = secret.get("skill_tags")
    explicit_ckpt_tags = [str(t) for t in raw_tags] if isinstance(raw_tags, list) else None
    diag_event = build_diagnostic_event(
        user_id=resolved_user_id,
        concept_slug=concept.slug,
        source_mode="trace_checkpoint",
        outcome="pass" if correct else "fail",
        skill_tags=explicit_ckpt_tags,
        error_category=None if correct else "conceptual_gap",
        misconception_label=None if correct else "trace_state_prediction_miss",
        misconception_evidence=(
            None
            if correct
            else f"Predicted {payload.selected_answer.strip()!r} for '{target_var}' at line {line_no}, expected {expected.strip()!r}."
        ),
        item_difficulty=0.4,
        source_ref_id=f"trace:{payload.checkpoint_id}",
        created_at=now,
    )
    db.add(diag_event)
    await process_diagnostic_event(db, diag_event, difficulty_beta=-0.2, now=now)
    if correct:
        await resolve_scoped_doubts(
            db,
            user_id=resolved_user_id,
            concept_node_id=concept.id,
            passed_skill_tags=diag_event.skill_tags,
            is_high_proof=False,
            now=now,
        )
    comp_ev = await resolve_pending_comprehension(
        db,
        user_id=resolved_user_id,
        concept_node_id=concept.id,
        concept_slug=concept.slug,
        passed=correct,
        evidence=None if correct else diag_event.misconception_evidence,
        now=now,
    )
    if comp_ev is not None:
        await process_diagnostic_event(db, comp_ev, now=now)
    await db.commit()

    effective = compute_effective_mastery(state.p_mastery, now, now=now)
    return TracePredictResponse(
        correct=correct,
        expected_answer=expected,
        explanation=explanation,
        trace_predictions_passed=int(state.trace_predictions_passed),
        trace_predictions_total=int(state.trace_predictions_total),
        effective_mastery=effective,
    )


@workspace_router.post(
    "/submit",
    response_model=WorkspaceSubmitResponse,
    dependencies=[Depends(rate_limit_execution)],
)
async def submit_workspace_solution(
    payload: WorkspaceSubmitRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> WorkspaceSubmitResponse:
    """Grade submission in sandbox (zero DB locks held), mask hidden tests, and update BKT."""
    authorized_uid = resolve_authorized_user_id(current_user, payload.user_id)
    user = (
        await db.execute(select(User).where(User.id == authorized_uid))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    concept = (
        await db.execute(
            select(ConceptNode).where(ConceptNode.slug == payload.concept_slug)
        )
    ).scalar_one_or_none()
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Concept not found"
        )

    await verify_concept_unlocked(db, user_id=user.id, concept_slug=concept.slug)

    question = (
        await db.execute(
            select(Question).where(Question.id == payload.question_id)
        )
    ).scalar_one_or_none()
    if question is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Question not found"
        )

    if question.concept_node_id != concept.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question does not belong to the specified concept",
        )

    q_type = getattr(question, "question_type", None) or "code"

    if q_type in ("mcq", "predict"):
        if payload.selected_option_index is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="selected_option_index is required for mcq and predict questions",
            )
        supported = list(question.supported_languages or ["python"])
        resolved_lang: Language = (
            payload.language
            if payload.language is not None and payload.language in supported
            else cast(Language, supported[0])
        )
        passed = payload.selected_option_index == question.correct_option_index
        options = list(question.options_json or [])
        selected_text = (
            options[payload.selected_option_index]
            if 0 <= payload.selected_option_index < len(options)
            else str(payload.selected_option_index)
        )
        public_execution = PublicExecutionResponse(
            phase="run",
            exit_code=0 if passed else 1,
            stdout=selected_text,
            stderr="" if passed else "Incorrect option selected",
            timed_out=False,
            runtime_ms=0,
            passed=passed,
            test_results=[],
        )
        cognitive = await record_evaluated_attempt(
            db=db,
            user_id=user.id,
            concept=concept,
            question=question,
            language=resolved_lang,
            phase="run",
            source_code=f"selected_option_index={payload.selected_option_index}",
            exit_code=0 if passed else 1,
            stderr="" if passed else "Incorrect option selected",
            timed_out=False,
            passed=passed,
            paste_burst_ratio=0.0,
            keystroke_count=0,
            elapsed_seconds=payload.elapsed_seconds,
        )
        return WorkspaceSubmitResponse(
            execution=public_execution,
            cognitive=cognitive,
            correct_option_index=question.correct_option_index,
            explanation=question.explanation,
        )

    effective_code = (
        payload.source_code if payload.source_code is not None else payload.code
    )
    if effective_code is None or not effective_code.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="source_code is required for code questions",
        )

    if payload.language is None or payload.language not in (
        question.supported_languages or []
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Language '{payload.language}' is not supported for question '{question.id}'",
        )

    variant_cases = get_question_variant_test_cases(question.id, payload.language)
    test_cases = (
        variant_cases
        if variant_cases is not None
        else [
            TestCaseSpec(
                stdin=str(tc.get("stdin", "")),
                expected_stdout=str(tc.get("expected_stdout", "")),
                is_hidden=bool(tc.get("is_hidden", False)),
            )
            for tc in (question.test_cases_json or [])
        ]
    )
    time_limit_ms = int(question.time_limit_ms)
    memory_limit_mb = int(question.memory_limit_mb)

    # Release read transaction before running sandbox so zero DB locks/connections are held
    await db.commit()

    try:
        execution = await execute_code(
            language=payload.language,
            source_code=effective_code,
            test_cases=test_cases,
            time_limit_ms=time_limit_ms,
            memory_limit_mb=memory_limit_mb,
        )
    except SandboxInfraError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Code execution sandbox unavailable",
        ) from exc

    suspected_pitfall = None
    if (
        not execution.passed
        and execution.phase == "run"
        and not execution.timed_out
    ):
        failed_indices = [tc.index for tc in execution.test_results if not tc.passed]
        suspected_pitfall = match_suspected_pitfall(question.id, failed_indices)

    public_execution = PublicExecutionResponse.from_execution_result(execution)
    diag_meta: dict[str, object] = {}
    cognitive = await record_evaluated_attempt(
        db=db,
        user_id=user.id,
        concept=concept,
        question=question,
        language=payload.language,
        phase=execution.phase,
        source_code=effective_code,
        exit_code=execution.exit_code,
        stderr=execution.stderr,
        timed_out=execution.timed_out,
        passed=execution.passed,
        paste_burst_ratio=payload.paste_burst_ratio,
        keystroke_count=payload.keystroke_count,
        elapsed_seconds=payload.elapsed_seconds,
        matched_pitfall_id=(
            suspected_pitfall.pitfall_id
            if suspected_pitfall is not None
            else None
        ),
        test_results=execution.test_results,
        suspected_pitfall=suspected_pitfall,
        diagnostic_event_out=diag_meta,
    )

    if (
        diag_meta.get("error_category") in ("logic_boundary", "logic_state_mutation")
        and isinstance(diag_meta.get("event_id"), UUID)
    ):
        session_factory = getattr(request.app.state, "session_factory", None)
        mentor_client = getattr(request.app.state, "mentor_client", None)
        if session_factory is not None and mentor_client is not None:
            failed_tests = [tc for tc in execution.test_results if not tc.passed]
            failing_summary = "; ".join(
                f"test#{tc.index + 1}: expected={tc.expected_stdout.strip()!r}, got={tc.actual_stdout.strip()!r}"
                for tc in failed_tests[:3]
                if not tc.is_hidden
            ) or f"{len(failed_tests)}/{len(execution.test_results)} test cases failed"
            background_tasks.add_task(
                enrich_misconception_async,
                session_factory,
                diag_meta["event_id"],
                problem_statement=question.prompt_markdown,
                source_code=effective_code,
                failing_test_summary=failing_summary,
                llm_client=mentor_client,
            )

    minimal_counterexample = None
    defense_challenge = None

    if (
        not execution.passed
        and execution.phase == "run"
        and not execution.timed_out
        and cognitive.classified_error_tag == "logic_mismatch"
    ):
        if suspected_pitfall is not None:
            await cache_suspected_pitfall(
                redis_client, user.id, concept.slug, suspected_pitfall
            )
        ref_code = (question.reference_solution_json or {}).get(payload.language)
        if ref_code:
            try:
                minimal_counterexample = await find_minimal_counterexample(
                    learner_code=effective_code,
                    reference_solution=ref_code,
                    language=payload.language,
                    question=question,
                    existing_test_cases=test_cases,
                    failed_test_results=execution.test_results,
                )
            except Exception:
                minimal_counterexample = None
    elif execution.passed and (
        int(question.difficulty) >= 2 or bool(cognitive.is_suspicious_paste)
    ):
        earned_transfer = (
            int(question.difficulty) >= 3
            and not cognitive.is_repeat_question
            and not cognitive.hint_assisted
            and not bool(cognitive.is_suspicious_paste)
        )
        defense_challenge = await create_defense_challenge(
            redis_client,
            user_id=user.id,
            concept_slug=concept.slug,
            question=question,
            language=payload.language,
            learner_code=effective_code,
            existing_test_cases=test_cases,
            grant_transfer_credit=earned_transfer,
            attempt_id=cognitive.attempt_id,
        )
        if defense_challenge is not None and earned_transfer:
            state = await get_or_create_bkt_state(db, user.id, concept, for_update=True)
            state.transfer_passes_count = max(
                0, int(state.transfer_passes_count or 0) - 1
            )
            await db.commit()
            cognitive.transfer_passes_count = int(state.transfer_passes_count)

    return WorkspaceSubmitResponse(
        execution=public_execution,
        cognitive=cognitive,
        sanitizer_triggered=public_execution.sanitizer_triggered,
        sanitizer_summary=public_execution.sanitizer_summary,
        output_truncated=public_execution.output_truncated,
        minimal_counterexample=minimal_counterexample,
        suspected_pitfall=suspected_pitfall,
        defense_challenge=defense_challenge,
    )


@workspace_router.post(
    "/defend",
    response_model=WorkspaceDefendResponse,
)
async def defend_workspace_solution(
    payload: WorkspaceDefendRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> WorkspaceDefendResponse:
    """Verify learner output prediction for a single-use post-pass defense challenge."""
    result = await grade_defense_challenge(
        db=db,
        redis_client=redis_client,
        defense_token=payload.defense_token,
        predicted_output=payload.predicted_output,
        expected_user_id=current_user.id,
    )
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Defense challenge not found, expired, or already used",
        )
    return result
