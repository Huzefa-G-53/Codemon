import threading
import time
from types import SimpleNamespace
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
import numpy as np
import pytest

from app.api.deps import get_current_user
from app.main import app
from app.services import tts_service


def _reset_tts(monkeypatch: pytest.MonkeyPatch, model) -> None:
    monkeypatch.setattr(tts_service, "_TTS_MODEL", model)
    monkeypatch.setattr(tts_service, "_VOICE_STATES", {})
    monkeypatch.setattr(tts_service, "_active_job_id", None)
    monkeypatch.setattr(tts_service, "_pending_queue_depth", 0)
    monkeypatch.setattr(tts_service, "_cancelled_job_ids", set())
    monkeypatch.setattr(tts_service, "_is_warming", False)
    monkeypatch.setattr(tts_service, "_last_error", None)
    monkeypatch.setattr(tts_service, "_last_synth_ms", None)
    monkeypatch.setattr(tts_service, "_last_ttfc_ms", None)


def test_prepare_speech_text_preserves_prosody_and_expands_operators() -> None:
    raw = "Oh, wait... Look at line 4—see `ptr->next`?"
    prepared = tts_service.prepare_speech_text(raw)
    assert "..." in prepared
    assert "—" in prepared
    assert prepared.endswith("?")
    assert "ptr arrow next" in prepared
    assert "`" not in prepared

    null_check = tts_service.prepare_speech_text("Check `p != nullptr && q != NULL`: safe!")
    assert "null" in null_check
    assert "NULL" not in null_check
    assert "nullptr" not in null_check
    assert ":" in null_check
    assert "!" in null_check


@pytest.mark.asyncio
async def test_tts_stream_endpoint_returns_exact_24khz_pcm16le(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/mentor/tts/stream yields 5 float32 chunks as exact 16-bit LE PCM with headers."""
    chunks_in = [
        np.full(480, 0.25 * (i + 1) / 5.0, dtype=np.float32) for i in range(5)
    ]
    total_samples = sum(c.size for c in chunks_in)

    class _StreamModel:
        sample_rate = 24000

        def get_state_for_audio_prompt(self, voice_name: str):
            return {"voice": voice_name}

        def generate_audio_stream(self, voice_state, text: str, stop=None):
            for c in chunks_in:
                yield c

    _reset_tts(monkeypatch, _StreamModel())

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid4(), username="tts_stream_tester", is_guest=False
    )
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/mentor/tts/stream",
                json={"text": "Oh, wait... Look at line 4.", "persona": "study_buddy"},
            )
            assert resp.status_code == 200
            assert resp.headers["content-type"].startswith(
                "application/vnd.codemon.tts-stream+bin"
            )
            assert resp.headers["x-audio-sample-rate"] == "24000"
            assert resp.headers["x-audio-channels"] == "1"
            assert resp.headers["x-audio-bit-depth"] == "16"
            assert resp.headers["x-tts-persona"] == "cosette"
            assert resp.headers["cache-control"] == "no-store"

            import struct

            raw = resp.content
            frames = []
            off = 0
            while len(raw) - off >= 5:
                ftype, flen = struct.unpack(">BI", raw[off : off + 5])
                frames.append((ftype, raw[off + 5 : off + 5 + flen]))
                off += 5 + flen
            assert off == len(raw)
            assert frames[0][0] == 0x02  # META
            assert frames[-1][0] == 0x03  # COMPLETE
            raw_bytes = b"".join(p for t, p in frames if t == 0x01)
            assert len(raw_bytes) == total_samples * 2
            decoded = np.frombuffer(raw_bytes, dtype="<i2")
            assert decoded.size == total_samples
            expected = np.concatenate(
                [(np.clip(c, -1.0, 1.0) * 32767.0).astype("<i2") for c in chunks_in]
            )
            assert np.array_equal(decoded, expected)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_stream_cooperative_cancellation_stops_before_chunk_3(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Client disconnect / cancel after chunk 1 sets cancel_event before chunk 3 runs."""
    chunks_generated = 0

    class _SlowStreamModel:
        sample_rate = 24000

        def get_state_for_audio_prompt(self, voice_name: str):
            return {"voice": voice_name}

        def generate_audio_stream(self, voice_state, text: str, stop=None):
            nonlocal chunks_generated
            for i in range(6):
                if stop is not None and stop.is_set():
                    break
                chunks_generated += 1
                yield np.full(480, 0.2, dtype=np.float32)
                time.sleep(0.06)

    _reset_tts(monkeypatch, _SlowStreamModel())
    cancel_ev = threading.Event()
    gen = tts_service.stream_speech_pcm(
        "Streaming cancellation test.",
        persona="study_buddy",
        inter_chunk_timeout_sec=2.0,
        cancel_event=cancel_ev,
    )
    first = await gen.__anext__()
    assert len(first) == 480 * 2
    cancel_ev.set()
    await gen.aclose()
    time.sleep(0.15)
    assert cancel_ev.is_set()
    assert chunks_generated < 3


@pytest.mark.asyncio
async def test_stream_inter_chunk_idle_timeout_does_not_leak_worker_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stalled stream aborts cleanly on inter_chunk_timeout_sec and next stream still runs cleanly."""
    class _StallThenFastModel:
        sample_rate = 24000

        def get_state_for_audio_prompt(self, voice_name: str):
            return {"voice": voice_name}

        def generate_audio_stream(self, voice_state, text: str, stop=None):
            if "STALLNOW" in text:
                time.sleep(0.35)
                yield np.full(480, 0.2, dtype=np.float32)
            else:
                yield np.full(480, 0.3, dtype=np.float32)

    _reset_tts(monkeypatch, _StallThenFastModel())

    gen1 = tts_service.stream_speech_pcm(
        "STALLNOW test",
        persona="study_buddy",
        first_chunk_timeout_sec=0.12,
        inter_chunk_timeout_sec=0.12,
    )
    with pytest.raises(tts_service.TTSSynthesisError) as exc_info:
        await gen1.__anext__()
    assert exc_info.value.code == "TTS_FIRST_CHUNK_TIMEOUT"
    assert exc_info.value.http_status == 504
    await gen1.aclose()

    # Wait briefly for worker thread to exit, then verify next request succeeds cleanly
    gen2 = tts_service.stream_speech_pcm(
        "FASTNEXT test",
        persona="study_buddy",
        inter_chunk_timeout_sec=2.0,
    )
    received = [chunk async for chunk in gen2]
    assert sum(len(c) for c in received) == 480 * 2
    assert tts_service.get_tts_health()["active_jobs"] == 0
