import asyncio
from collections import defaultdict, deque
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from fastapi import (
    APIRouter,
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

from app.core.database import get_db
from app.core.redis import get_redis
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.schemas.workspace import (
    ConceptVideoResponse,
    ConceptWorkspaceResponse,
    DemoUserResponse,
    PublicExecutionResponse,
    QuestionSummaryDTO,
    UpdateConceptVideoRequest,
    WorkspaceRunRequest,
    WorkspaceSubmitRequest,
    WorkspaceSubmitResponse,
    WorkspaceTraceRequest,
    WorkspaceTraceResponse,
)
from app.services.attempt_evaluator import record_evaluated_attempt
from app.services.domain_types import SandboxInfraError, TestCaseSpec
from app.services.sandbox_runner import execute_code, trace_code

workspace_router = APIRouter(prefix="/workspace", tags=["workspace"])

_RATE_LIMIT_MAX = 20
_RATE_LIMIT_WINDOW_SEC = 60.0
_memory_rate_buckets: dict[str, deque[float]] = defaultdict(deque)
_memory_rate_lock = asyncio.Lock()


async def rate_limit_execution(
    request: Request,
    redis_client: aioredis.Redis = Depends(get_redis),
) -> None:
    """Sliding-window rate guard: max 20 sandbox executions per 60s per client."""
    client_host = request.client.host if request.client else "unknown"
    key = f"codemon:rl:exec:{client_host}"
    now = time.time()
    cutoff = now - _RATE_LIMIT_WINDOW_SEC

    try:
        pipe = redis_client.pipeline(transaction=True)
        pipe.zremrangebyscore(key, 0, cutoff)
        pipe.zcard(key)
        pipe.zadd(key, {f"{now}:{uuid4().hex}": now})
        pipe.expire(key, int(_RATE_LIMIT_WINDOW_SEC) + 5)
        results = await pipe.execute()
        current_count = int(results[1])
        if current_count >= _RATE_LIMIT_MAX:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Execution rate limit exceeded (max 20 per 60s)",
            )
        return
    except HTTPException:
        raise
    except Exception:
        # Fallback to in-memory sliding window when Redis is unavailable/mocked
        async with _memory_rate_lock:
            bucket = _memory_rate_buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= _RATE_LIMIT_MAX:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Execution rate limit exceeded (max 20 per 60s)",
                )
            bucket.append(now)


@workspace_router.get(
    "/demo-user",
    response_model=DemoUserResponse,
)
async def get_demo_user(
    db: AsyncSession = Depends(get_db),
) -> DemoUserResponse:
    """Return the seeded demo user ('huzefa') for local v1 workspace initialization."""
    user = (
        await db.execute(select(User).where(User.username == "huzefa"))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Demo user not seeded"
        )
    return DemoUserResponse(
        id=user.id,
        username=user.username,
        elo_rating=user.elo_rating,
        streak_days=user.streak_days,
    )


@workspace_router.get(
    "/concepts/{slug}",
    response_model=ConceptWorkspaceResponse,
)
async def get_concept_workspace(
    slug: str,
    db: AsyncSession = Depends(get_db),
) -> ConceptWorkspaceResponse:
    """Fetch a concept's video metadata and questions (without hidden tests or solutions)."""
    concept = (
        await db.execute(select(ConceptNode).where(ConceptNode.slug == slug))
    ).scalar_one_or_none()
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Concept not found"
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
    )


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


@workspace_router.post(
    "/run",
    response_model=PublicExecutionResponse,
    dependencies=[Depends(rate_limit_execution)],
)
async def run_workspace_scratchpad(
    payload: WorkspaceRunRequest,
) -> PublicExecutionResponse:
    """Run arbitrary scratchpad code against custom stdin without affecting BKT state."""
    try:
        execution = await execute_code(
            language=payload.language,
            source_code=payload.source_code,
            test_cases=[
                TestCaseSpec(
                    stdin=payload.custom_stdin,
                    expected_stdout="",
                    is_hidden=False,
                )
            ],
        )
    except SandboxInfraError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Code execution sandbox unavailable",
        ) from exc

    return PublicExecutionResponse.from_execution_result(execution)


@workspace_router.post(
    "/trace",
    response_model=WorkspaceTraceResponse,
    dependencies=[Depends(rate_limit_execution)],
)
async def trace_workspace_code(
    payload: WorkspaceTraceRequest,
) -> WorkspaceTraceResponse:
    """Step through learner Python or C17 code deterministically without mutating BKT."""
    try:
        return await trace_code(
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


@workspace_router.post(
    "/submit",
    response_model=WorkspaceSubmitResponse,
    dependencies=[Depends(rate_limit_execution)],
)
async def submit_workspace_solution(
    payload: WorkspaceSubmitRequest,
    db: AsyncSession = Depends(get_db),
) -> WorkspaceSubmitResponse:
    """Grade submission in sandbox (zero DB locks held), mask hidden tests, and update BKT."""
    user = (
        await db.execute(select(User).where(User.id == payload.user_id))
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

    if payload.language not in (question.supported_languages or []):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Language '{payload.language}' is not supported for question '{question.id}'",
        )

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

    # Release read transaction before running sandbox so zero DB locks/connections are held
    await db.commit()

    try:
        execution = await execute_code(
            language=payload.language,
            source_code=payload.source_code,
            test_cases=test_cases,
            time_limit_ms=time_limit_ms,
            memory_limit_mb=memory_limit_mb,
        )
    except SandboxInfraError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Code execution sandbox unavailable",
        ) from exc

    public_execution = PublicExecutionResponse.from_execution_result(execution)
    cognitive = await record_evaluated_attempt(
        db=db,
        user_id=user.id,
        concept=concept,
        question=question,
        language=payload.language,
        phase=execution.phase,
        source_code=payload.source_code,
        exit_code=execution.exit_code,
        stderr=execution.stderr,
        timed_out=execution.timed_out,
        passed=execution.passed,
    )

    return WorkspaceSubmitResponse(
        execution=public_execution,
        cognitive=cognitive,
    )
