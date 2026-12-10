"""Tests for combo-proof <LESSON_BEATS_JSON> parsing, deterministic repair, fallback, and SSE emission."""

from __future__ import annotations

from collections.abc import AsyncGenerator
import json
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from app.models.concept import ConceptNode
from app.models.user import User
from app.services.mentor_service import MentorLLMClient, parse_coordinated_lesson_plan
from tests.conftest import auth_headers


def test_parse_coordinated_lesson_plan_valid_and_deterministic_repair() -> None:
    valid_payload = {
        "lesson_title": "Merge Sort Basics",
        "active_subtopic": "Merge Sort (Splitting, Merging & Half-Open Bounds)",
        "subtopics_remaining": ["Quicksort"],
        "beats": [
            {
                "id": "beat_1",
                "title": "Intuition",
                "speech": "Think of splitting a deck until each pile has one card, then merging sorted piles smoothly.",
                "emotion": "encouraging",
                "pace": "natural",
                "visual": {
                    "type": "concept_card",
                    "heading": "Why Split in Half?",
                    "body_markdown": "Single-element arrays are already sorted.",
                },
            }
        ],
        "check_in": {
            "question": "Ready to trace [5, 2, 8, 1]?",
            "suggested_replies": ["Yes, trace it", "Show code"],
        },
    }
    plan, mode, err = parse_coordinated_lesson_plan(
        f"<LESSON_BEATS_JSON>\n{json.dumps(valid_payload)}\n</LESSON_BEATS_JSON>"
    )
    assert err is None
    assert mode == "coordinated_beats"
    assert plan is not None
    assert plan.beats[0].id == "beat_1"

    # Malformed Lightning-style JSON: code fence + trailing comma + literal newline inside code string
    malformed = """<LESSON_BEATS_JSON>
```json
{
  "lesson_title": "Repaired Lesson",
  "active_subtopic": "Merge Sort",
  "beats": [
    {
      "id": "beat_1",
      "title": "Code",
      "speech": "Trace the four integers in main cleanly.",
      "visual": {
        "type": "code_snippet",
        "heading": "C17 Sample",
        "language": "c",
        "code": "#include <stdio.h>
int main(void) { return 0; }",
      },
    },
  ],
}
```
</LESSON_BEATS_JSON>"""
    rep_plan, rep_mode, rep_err = parse_coordinated_lesson_plan(malformed)
    assert rep_err is None
    assert rep_mode == "repaired_beats"
    assert rep_plan is not None
    assert "int main(void)" in (rep_plan.beats[0].visual.code or "")

    # Irrecoverable text degrades gracefully to fallback_markdown
    bad_plan, bad_mode, bad_err = parse_coordinated_lesson_plan("## Just Markdown\nNo JSON here.")
    assert bad_plan is None
    assert bad_mode == "fallback_markdown"
    assert bad_err is not None


class _OfflineRedis:
    def pipeline(self, transaction: bool = True):
        raise ConnectionError("offline")

    async def get(self, *args, **kwargs):
        return None


@pytest_asyncio.fixture
async def beats_sse_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[tuple[AsyncClient, User, ConceptNode], None]:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    monkeypatch.setattr(settings, "MENTOR_MODE", "mock")
    monkeypatch.setattr(settings, "CODEMON_UNLOCK_ALL_NODES", True)

    base, _, _ = settings.DATABASE_URL.rpartition("/")
    engine: AsyncEngine = create_async_engine(f"{base}/codemon_test", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as db:
        user = User(username=f"beat_u_{uuid.uuid4().hex[:6]}", email=f"b_{uuid.uuid4().hex[:6]}@x.dev")
        concept = ConceptNode(
            slug="sorting-algorithms",
            title="Divide & Conquer Sorting & Partitioning",
            description="Merge sort and quicksort",
            difficulty_tier=4,
            concept_type="recursive_abstraction",
        )
        db.add_all([user, concept])
        await db.commit()
        await db.refresh(user)
        await db.refresh(concept)

    app.state.session_factory = session_factory
    app.state.mentor_client = MentorLLMClient(settings)

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    async def _override_redis():
        return _OfflineRedis()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis] = _override_redis
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
            headers=auth_headers(user.id),
        ) as client:
            yield client, user, concept
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_mentor_chat_emits_verified_lesson_beats_sse(beats_sse_env) -> None:
    client, user, concept = beats_sse_env
    resp = await client.post(
        "/api/v1/mentor/chat",
        json={
            "user_id": str(user.id),
            "concept_slug": concept.slug,
            "language": "cpp",
            "mode": "teach",
            "message": "Teach me this topic step by step",
            "include_spoken_script": True,
            "stream": True,
        },
    )
    assert resp.status_code == 200
    events = []
    for line in resp.text.splitlines():
        if line.startswith("data: ") and line != "data: [DONE]":
            events.append(json.loads(line[6:]))

    beat_events = [e for e in events if e.get("type") == "lesson_beats"]
    assert len(beat_events) == 1
    ev = beat_events[0]
    assert len(ev["lesson_plan"]["beats"]) == 3
    assert ev["verification_summary"]["code_verified"] is True
    assert ev["verification_summary"]["input_consistent"] is True
    assert ev["verification_summary"]["array_conserved"] is True
