import asyncio
from contextlib import asynccontextmanager
import logging
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import async_session_factory
from app.services.bug_hunt_live_service import shutdown_live_generation_tasks
from app.services.demo_seed import ensure_demo_users_seeded
from app.services.guest_cleanup import run_periodic_guest_cleanup
from app.services.mentor_service import MentorLLMClient
from app.services.tts_service import prewarm_tts


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage shared session factory, OmniRoute LLM client, and Pocket TTS pre-warm."""
    if settings.ENV == "production":
        if settings.SANDBOX_MODE == "mock":
            raise RuntimeError("SANDBOX_MODE='mock' is forbidden when ENV='production'")
        if (
            not settings.SECRET_KEY
            or settings.SECRET_KEY == "codemon-dev-secret-key-change-in-production"
            or len(settings.SECRET_KEY) < 32
        ):
            raise RuntimeError(
                "Insecure SECRET_KEY in production: set a secret of at least 32 characters"
            )
    app.state.session_factory = async_session_factory
    mentor_client = MentorLLMClient(settings)
    app.state.mentor_client = mentor_client
    prewarm_task: asyncio.Task[None] | None = None
    guest_cleanup_task: asyncio.Task[None] | None = None
    if settings.ENV != "test":
        async with async_session_factory() as seed_db:
            await ensure_demo_users_seeded(seed_db)
        prewarm_task = asyncio.create_task(prewarm_tts())
        guest_cleanup_task = asyncio.create_task(run_periodic_guest_cleanup())
    try:
        yield
    finally:
        for bg_task in (prewarm_task, guest_cleanup_task):
            if bg_task is not None and not bg_task.done():
                bg_task.cancel()
        await shutdown_live_generation_tasks()
        await mentor_client.close()


app = FastAPI(
    title="Codemon API",
    version="0.1.0",
    description="Cognitive-Adaptive Programming Platform Backend",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api/v1")

_logger = logging.getLogger(__name__)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Return structured JSON for unexpected unhandled server faults instead of raw 500 text."""
    request_id = uuid4().hex[:12]
    _logger.exception(
        "Unhandled server error request_id=%s path=%s", request_id, request.url.path
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected internal error occurred.",
            "request_id": request_id,
        },
    )


UPLOADS_DIR = Path(__file__).resolve().parents[1] / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")
