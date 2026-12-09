"""Live Kyutai Pocket TTS reliability verification against FastAPI ASGI app (no mocks).

Verifies:
  1. Startup canary prewarm passes and /api/v1/mentor/tts/health returns verified_ready=True with all 4 voices.
  2. Real conversational turn streams META -> AUDIO_PCM (valid 24kHz pcm_s16le) -> COMPLETE.
  3. Live mid-stream client disconnect after chunk 2 cleans up queue_depth == 0 and recovers cleanly.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import struct
import sys
import time

import httpx
import numpy as np

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.services import tts_service  # noqa: E402


def _demux_frames(raw: bytes) -> list[tuple[int, bytes]]:
    frames: list[tuple[int, bytes]] = []
    offset = 0
    while len(raw) - offset >= 5:
        ftype, flen = struct.unpack(">BI", raw[offset : offset + 5])
        payload = raw[offset + 5 : offset + 5 + flen]
        frames.append((ftype, payload))
        offset += 5 + flen
    assert offset == len(raw), f"Trailing unparsed bytes: {len(raw) - offset}"
    return frames


async def main() -> None:
    await tts_service.prewarm_tts()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        timeout=60.0,
    ) as client:
        # 1. Health check
        r_health = await client.get("/api/v1/mentor/tts/health")
        assert r_health.status_code == 200
        health = r_health.json()
        assert health["verified_ready"] is True, f"Expected verified_ready=True, got {health}"
        assert health["status"] == "ready"
        assert set(["cosette", "javert", "fantine", "marius"]).issubset(set(health["loaded_voices"]))
        print("[1/3] Health OK:", json.dumps({k: health[k] for k in ("status", "verified_ready", "loaded_voices", "queue_depth")}))

        # 2. Full framed stream
        t0 = time.perf_counter()
        r_stream = await client.post(
            "/api/v1/mentor/tts/stream",
            json={
                "text": "Look at line four. Where is that pointer pointing right now?",
                "persona": "study_buddy",
                "client_session_id": "live-verify-1",
            },
        )
        total_ms = (time.perf_counter() - t0) * 1000.0
        assert r_stream.status_code == 200
        assert "application/vnd.codemon.tts-stream+bin" in r_stream.headers["content-type"]
        frames = _demux_frames(r_stream.content)
        assert frames[0][0] == 0x02, "First frame must be META"
        assert frames[-1][0] == 0x03, "Last frame must be COMPLETE"
        pcm_bytes = b"".join(p for t, p in frames if t == 0x01)
        assert len(pcm_bytes) > 0 and len(pcm_bytes) % 2 == 0
        samples = np.frombuffer(pcm_bytes, dtype="<i2")
        assert np.max(np.abs(samples)) > 0
        dur_ms = (samples.size / 24000.0) * 1000.0
        rtf = total_ms / dur_ms
        print(f"[2/3] Framed Stream OK: frames={len(frames)} pcm_bytes={len(pcm_bytes)} dur_ms={dur_ms:.1f} total_ms={total_ms:.1f} rtf={rtf:.3f}")

        # 3. Mid-stream client disconnect + clean recovery
        async with client.stream(
            "POST",
            "/api/v1/mentor/tts/stream",
            json={
                "text": "Wait... pause right here and trace every single variable in memory.",
                "persona": "over_smart_rival",
                "client_session_id": "live-verify-2",
            },
        ) as resp:
            assert resp.status_code == 200
            seen = 0
            async for chunk in resp.aiter_bytes():
                seen += len(chunk)
                if seen > 4096:
                    break

        await asyncio.sleep(0.5)
        h_after = (await client.get("/api/v1/mentor/tts/health")).json()
        assert h_after["queue_depth"] == 0, f"Queue leaked after disconnect: {h_after}"

        r_recover = await client.post(
            "/api/v1/mentor/tts/stream",
            json={"text": "Recovered cleanly.", "persona": "study_buddy", "client_session_id": "live-verify-3"},
        )
        assert r_recover.status_code == 200
        rec_frames = _demux_frames(r_recover.content)
        assert rec_frames[-1][0] == 0x03
        print("[3/3] Disconnect cleanup & recovery OK: queue_depth=0, recovery COMPLETE received.")


if __name__ == "__main__":
    asyncio.run(main())
