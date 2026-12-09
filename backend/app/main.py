import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import async_session_factory
from app.services.demo_seed import ensure_demo_users_seeded
from app.services.mentor_service import MentorLLMClient
from app.services.tts_service import prewarm_tts


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage shared session factory, OmniRoute LLM client, and Pocket TTS pre-warm."""
    if settings.ENV == "production" and settings.SANDBOX_MODE == "mock":
        raise RuntimeError("SANDBOX_MODE='mock' is forbidden when ENV='production'")
    app.state.session_factory = async_session_factory
    mentor_client = MentorLLMClient(settings)
    app.state.mentor_client = mentor_client
    prewarm_task: asyncio.Task[None] | None = None
    if settings.ENV != "test":
        async with async_session_factory() as seed_db:
            await ensure_demo_users_seeded(seed_db)
        prewarm_task = asyncio.create_task(prewarm_tts())
    try:
        yield
    finally:
        if prewarm_task is not None and not prewarm_task.done():
            prewarm_task.cancel()
        await mentor_client.close()


app = FastAPI(
    title="Codemon API",
    version="0.1.0",
    description="Cognitive-Adaptive Programming Platform Backend",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api/v1")

UPLOADS_DIR = Path(__file__).resolve().parents[1] / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")
