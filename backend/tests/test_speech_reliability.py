import asyncio
import json
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
import numpy as np
import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from app.models.concept import ConceptNode
from app.models.user import User
from app.services import tts_service
from app.services.mentor_service import extract_or_synthesize_spoken_script
from tests.conftest import auth_headers


class _OfflineRedis:
    async def get(self, key: str):
        return None

    async def set(self, key: str, value: str, ex: int | None = None):
        return True

    async def delete(self, *keys: str):
        return 0

    def pipeline(self):
        return self

    async def execute(self):
        return []


def _reset_tts_state(monkeypatch: pytest.MonkeyPatch, fake_model=None) -> None:
    monkeypatch.setattr(tts_service, "_TTS_MODEL", fake_model)
    monkeypatch.setattr(tts_service, "_VOICE_STATES", {})
    monkeypatch.setattr(tts_service, "_active_job_id", None)
    monkeypatch.setattr(tts_service, "_pending_queue_depth", 0)
    monkeypatch.setattr(tts_service, "_cancelled_job_ids", set())
    monkeypatch.setattr(tts_service, "_is_warming", False)
    monkeypatch.setattr(tts_service, "_last_error", None)
    monkeypatch.setattr(tts_service, "_last_synth_ms", None)


@pytest.mark.asyncio
async def test_single_worker_no_cpu_lock_leak_after_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Timing out Request A and immediately sending Request B must never overlap on CPU (max_concurrent_in_flight == 1)."""
    in_flight = 0
    max_concurrent = 0
    counter_lock = threading.Lock()
    job_a_started = threading.Event()
    job_a_finished = threading.Event()

    class _SlowModel:
        sample_rate = 24000

        def get_state_for_audio_prompt(self, voice_name: str):
            return {"voice": voice_name}

        def generate_audio(self, voice_state, text: str):
            nonlocal in_flight, max_concurrent
            with counter_lock:
                in_flight += 1
                max_concurrent = max(max_concurrent, in_flight)
            try:
                if "SLOWJOBA" in text:
                    job_a_started.set()
                    time.sleep(0.28)
                else:
                    time.sleep(0.03)
                t = np.linspace(0, 0.08, 1920, endpoint=False, dtype=np.float32)
                return (0.4 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
            finally:
                with counter_lock:
                    in_flight -= 1
                if "SLOWJOBA" in text:
                    job_a_finished.set()

    _reset_tts_state(monkeypatch, _SlowModel())

    with pytest.raises(tts_service.TTSSynthesisError) as exc_info:
        await tts_service.synthesize_speech_wav(
            "SLOWJOBA sentence", persona="study_buddy", timeout_sec=0.08
        )
    assert exc_info.value.code == "TTS_TIMEOUT"
    assert exc_info.value.http_status == 504
    assert job_a_started.is_set()

    # Immediately send Request B while Job A is still running on the worker thread
    wav_b = await tts_service.synthesize_speech_wav(
        "FAST_JOB_B sentence", persona="study_buddy", timeout_sec=5.0
    )
    assert wav_b[:4] == b"RIFF"
    assert job_a_finished.is_set()
    assert max_concurrent == 1


@pytest.mark.asyncio
async def test_typed_tts_errors_and_health_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify HTTP 503 (TTS_WARMING_UP, TTS_BUSY), 504 (TTS_TIMEOUT), 502 (EMPTY_AUDIO), 422, and /tts/health."""
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid4(), username="tts_tester", is_guest=False
    )
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 1. TTS_WARMING_UP -> 503
            _reset_tts_state(monkeypatch, None)
            monkeypatch.setattr(tts_service, "_is_warming", True)
            r_warm = await client.post("/api/v1/mentor/tts", json={"text": "Hello.", "persona": "study_buddy"})
            assert r_warm.status_code == 503
            assert r_warm.json()["error_code"] == "TTS_WARMING_UP"
            assert r_warm.json()["retryable"] is True

            h_warm = await client.get("/api/v1/mentor/tts/health")
            assert h_warm.status_code == 200
            assert h_warm.json()["status"] == "warming"
            assert h_warm.json()["engine"] == "pocket_tts"

            # 2. TTS_BUSY -> 503 when queue depth >= 4
            class _HealthyModel:
                sample_rate = 24000

                def get_state_for_audio_prompt(self, voice_name: str):
                    return {"voice": voice_name}

                def generate_audio(self, voice_state, text: str):
                    t = np.linspace(0, 0.08, 1920, endpoint=False, dtype=np.float32)
                    return (0.4 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)

            _reset_tts_state(monkeypatch, _HealthyModel())
            monkeypatch.setattr(tts_service, "_pending_queue_depth", 4)
            r_busy = await client.post("/api/v1/mentor/tts", json={"text": "Hello.", "persona": "study_buddy"})
            assert r_busy.status_code == 503
            assert r_busy.json()["error_code"] == "TTS_BUSY"
            assert r_busy.json()["retryable"] is True

            # 3. INVALID_SPEECH_TEXT -> 422
            _reset_tts_state(monkeypatch, _HealthyModel())
            r_invalid = await client.post("/api/v1/mentor/tts", json={"text": "   *** 🚀 ", "persona": "study_buddy"})
            assert r_invalid.status_code == 422
            assert r_invalid.json()["error_code"] == "INVALID_SPEECH_TEXT"
            assert r_invalid.json()["retryable"] is False

            # 4. EMPTY_AUDIO -> 502
            class _SilentModel:
                sample_rate = 24000

                def get_state_for_audio_prompt(self, voice_name: str):
                    return {"voice": voice_name}

                def generate_audio(self, voice_state, text: str):
                    return np.zeros(1200, dtype=np.float32)

            _reset_tts_state(monkeypatch, _SilentModel())
            r_empty = await client.post("/api/v1/mentor/tts", json={"text": "Hello.", "persona": "study_buddy"})
            assert r_empty.status_code == 502
            assert r_empty.json()["error_code"] == "EMPTY_AUDIO"
            assert r_empty.json()["retryable"] is True

            # 5. TTS_TIMEOUT -> 504
            async def _fake_timeout(*args, **kwargs):
                raise tts_service.TTSSynthesisError(
                    "TTS_TIMEOUT", "Timed out", http_status=504, retryable=True
                )

            monkeypatch.setattr(tts_service, "synthesize_speech_wav", _fake_timeout)
            r_to = await client.post("/api/v1/mentor/tts", json={"text": "Hello.", "persona": "study_buddy"})
            assert r_to.status_code == 504
            assert r_to.json()["error_code"] == "TTS_TIMEOUT"
            assert r_to.json()["retryable"] is True

            # 6. Ready health check
            _reset_tts_state(monkeypatch, _HealthyModel())
            tts_service.get_voice_state("cosette")
            h_ready = await client.get("/api/v1/mentor/tts/health")
            assert h_ready.status_code == 200
            hdata = h_ready.json()
            assert hdata["status"] == "ready"
            assert hdata["engine"] == "pocket_tts"
            assert "cosette" in hdata["loaded_voices"]
            assert hdata["active_jobs"] == 0
            assert hdata["queue_depth"] == 0
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_delimiter_fallback_helper_and_sse_emission() -> None:
    """Missing/truncated ---SPOKEN_SCRIPT--- still emits speech_script SSE with fallback_extracted and zero code fences."""
    visual_md = (
        "### 1. Plain-English Intuition\n"
        "A pointer stores the memory address of another variable rather than copying its value. "
        "When you dereference `*ptr`, the CPU jumps straight to that address.\n\n"
        "```c\nint x = 10;\nint *p = &x;\nprintf(\"%d\", *p);\n```\n\n"
        "Always check `p != NULL` before reading it."
    )
    script, source = extract_or_synthesize_spoken_script("", visual_md, "study_buddy")
    assert source == "fallback_extracted"
    assert script
    assert "```" not in script
    assert "printf" not in script
    assert "dereferenced ptr" in script

    # Tolerate drifted delimiter like "**--- SPOKEN_SCRIPT ---**"
    drifted, source2 = extract_or_synthesize_spoken_script(
        "**--- SPOKEN_SCRIPT ---**\nHere is your spoken walkthrough.", visual_md, "study_buddy"
    )
    assert source2 == "generated"
    assert drifted == "Here is your spoken walkthrough."

    # Pure code-only or empty -> unavailable
    unusable, source3 = extract_or_synthesize_spoken_script("", "```c\nint x = 1;\n```", "study_buddy")
    assert source3 == "unavailable"
    assert unusable == ""

    # End-to-end SSE /mentor/chat when upstream model omits ---SPOKEN_SCRIPT---
    engine = create_async_engine(settings.DATABASE_URL)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    user_id = uuid4()
    concept_id = uuid4()
    slug = f"pointers-fallback-{uuid4().hex[:8]}"
    async with session_factory() as db:
        db.add(User(id=user_id, username=f"sf_{uuid4().hex[:8]}", email=f"sf_{uuid4().hex[:8]}@example.com"))
        db.add(
            ConceptNode(
                id=concept_id,
                slug=slug,
                title="Pointers Fallback Test",
                description="Pointer basics",
                difficulty_tier=1,
                concept_type="memory_and_pointers",
            )
        )
        await db.commit()

    class _NoDelimiterMentorClient:
        def _resolve_models(self, mode):
            return ("Basic", None)

        async def stream_chat(self, **kwargs):
            yield visual_md

    async def override_get_db():
        async with session_factory() as session:
            yield session

    async def override_get_redis():
        yield _OfflineRedis()

    orig_client = getattr(app.state, "mentor_client", None)
    orig_sf = getattr(app.state, "session_factory", None)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    app.state.mentor_client = _NoDelimiterMentorClient()
    app.state.session_factory = session_factory

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=auth_headers(user_id),
        ) as client:
            resp = await client.post(
                "/api/v1/mentor/chat",
                json={
                    "user_id": str(user_id),
                    "concept_slug": slug,
                    "language": "c",
                    "message": "Explain pointers",
                    "mode": "teach",
                    "include_spoken_script": True,
                    "stream": True,
                },
            )
            assert resp.status_code == 200
            frames = [
                line[6:]
                for line in resp.text.splitlines()
                if line.startswith("data: ") and line != "data: [DONE]"
            ]
            events = [json.loads(f) for f in frames]
            speech_events = [e for e in events if e.get("type") in {"speech_turn", "speech_script"}]
            assert len(speech_events) == 1
            ev = speech_events[0]
            assert ev["speech_source"] == "fallback_extracted"
            assert ev["script"]
            assert "```" not in ev["script"]
            assert ev["speech_status"] == "fallback_extracted"
    finally:
        app.dependency_overrides.clear()
        if orig_client is not None:
            app.state.mentor_client = orig_client
        if orig_sf is not None:
            app.state.session_factory = orig_sf
        async with session_factory() as cleanup_db:
            await cleanup_db.execute(delete(ConceptNode).where(ConceptNode.id == concept_id))
            await cleanup_db.execute(delete(User).where(User.id == user_id))
            await cleanup_db.commit()
        await engine.dispose()
