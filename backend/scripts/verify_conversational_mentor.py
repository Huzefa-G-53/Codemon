"""Multi-turn & multi-persona verification for Speech-First Conversational Mentor + Pocket TTS."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.models.concept import ConceptNode  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.mentor_service import MentorLLMClient  # noqa: E402
from app.services import tts_service  # noqa: E402


async def _run_turn(
    client: AsyncClient,
    *,
    user_id: str,
    concept_slug: str,
    mode: str,
    persona: str,
    message: str,
    code_snapshot: str,
    stderr_snapshot: str | None = None,
    history: list[dict[str, str]] | None = None,
) -> dict[str, object]:
    t0 = time.perf_counter()
    sse_speech_ms: float | None = None
    visual_complete_ms: float | None = None
    speech_ev: dict[str, object] = {}
    visual_tokens: list[str] = []

    async with client.stream(
        "POST",
        "/api/v1/mentor/chat",
        json={
            "user_id": user_id,
            "concept_slug": concept_slug,
            "language": "c",
            "mode": mode,
            "persona": persona,
            "message": message,
            "history": history or [],
            "code_snapshot": code_snapshot,
            "stderr_snapshot": stderr_snapshot,
            "include_spoken_script": True,
            "stream": True,
        },
    ) as resp:
        resp.raise_for_status()
        async for line in resp.aiter_lines():
            if not line.startswith("data: "):
                continue
            payload = line[6:].strip()
            if payload == "[DONE]":
                visual_complete_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                break
            try:
                ev = json.loads(payload)
            except Exception:
                continue
            if ev.get("type") in {"speech_turn", "speech_script"} and sse_speech_ms is None:
                sse_speech_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                speech_ev = ev
            elif ev.get("type") == "token":
                visual_tokens.append(str(ev.get("content") or ""))

    tts_first_chunk_ms: float | None = None
    script = str(speech_ev.get("script") or "").strip()
    if script:
        t_tts0 = time.perf_counter()
        async with client.stream(
            "POST",
            "/api/v1/mentor/tts/stream",
            json={
                "text": script,
                "persona": persona,
                "emotion": str(speech_ev.get("emotion") or "encouraging"),
                "pace": str(speech_ev.get("pace") or "natural"),
            },
        ) as t_resp:
            t_resp.raise_for_status()
            async for chunk in t_resp.aiter_bytes():
                if chunk and tts_first_chunk_ms is None:
                    tts_first_chunk_ms = round((time.perf_counter() - t_tts0) * 1000.0, 1)

    return {
        "persona": persona,
        "mode": mode,
        "message": message,
        "sse_speech_turn_ms": sse_speech_ms,
        "tts_first_chunk_ms": tts_first_chunk_ms,
        "visual_complete_ms": visual_complete_ms,
        "speech_source": speech_ev.get("speech_source"),
        "turn_type": speech_ev.get("turn_type"),
        "spoken_script": script,
        "visual_preview": "".join(visual_tokens)[:160],
    }


async def main() -> None:
    await tts_service.prewarm_tts()
    engine = create_async_engine(settings.DATABASE_URL)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as session:
        user = (await session.execute(select(User).limit(1))).scalar_one_or_none()
        concept = (await session.execute(select(ConceptNode).limit(1))).scalar_one_or_none()
        if user is None or concept is None:
            uid = uuid4()
            cid = uuid4()
            user = User(id=uid, email=f"conv-{uid.hex[:6]}@example.com", username=f"conv_{uid.hex[:6]}", hashed_password="x")
            concept = ConceptNode(id=cid, slug="pointers-references", title="Pointers & References", description="Memory addresses", bkt_p_l0=0.3, bkt_p_t=0.2, bkt_p_g=0.2, bkt_p_s=0.1, mastery_threshold=0.85)
            session.add(user)
            session.add(concept)
            await session.commit()
        user_id = str(user.id)
        concept_slug = concept.slug

    app.state.mentor_client = MentorLLMClient(settings)
    app.state.session_factory = session_factory

    code_bug_11 = "\n".join(
        [f"int x{i} = {i};" for i in range(1, 11)]
        + ["int *p; *p = 42; // line 11 bug", "return 0;"]
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", timeout=60.0) as client:
        # Scenario A: Multi-turn Teach adaptation
        t1 = await _run_turn(client, user_id=user_id, concept_slug=concept_slug, mode="teach", persona="study_buddy", message="How does pointer indirection work?", code_snapshot=code_bug_11)
        t2 = await _run_turn(client, user_id=user_id, concept_slug=concept_slug, mode="teach", persona="study_buddy", message="Wait, I'm still confused about *p vs p.", code_snapshot=code_bug_11, history=[{"role": "user", "content": "How does pointer indirection work?"}, {"role": "assistant", "content": str(t1["spoken_script"])}])
        # Scenario B: Grounded Coach Nudge (line 11)
        t3 = await _run_turn(client, user_id=user_id, concept_slug=concept_slug, mode="coach", persona="systems_architect", message="Why does line 11 segfault?", code_snapshot=code_bug_11, stderr_snapshot="main.c:11:9: runtime error: store to null/uninitialized pointer")
        # Scenario C: Explicit Deep Dive
        t4 = await _run_turn(client, user_id=user_id, concept_slug=concept_slug, mode="teach", persona="storyteller_prof", message="Give me a detailed explanation of pointers and memory addresses.", code_snapshot=code_bug_11)
        # Scenario D: Persona Contrast
        t5 = await _run_turn(client, user_id=user_id, concept_slug=concept_slug, mode="coach", persona="oversmart_rival", message="I initialized p = &x1 and it passed!", code_snapshot=code_bug_11)

        for label, res in [("A1_teach", t1), ("A2_confusion", t2), ("B_coach_line11", t3), ("C_deep_dive", t4), ("D_rival_pass", t5)]:
            print(f"\n=== {label} ===")
            print(json.dumps(res, indent=2))

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
