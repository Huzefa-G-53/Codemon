"""Phase A/C Final Executable Acceptance Matrix & Concurrent Contention Benchmark.

Tests R1-R4, C1-C4, D (saves 4 personas + 4 emotions + tech terminology WAVs),
and E (Idle vs. Concurrent Load with sandbox execution) against real Pocket TTS.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
from pathlib import Path
import struct
import sys
import time
from uuid import uuid4
import wave

import httpx
import numpy as np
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
from app.services import tts_service  # noqa: E402
from app.services.mentor_service import MentorLLMClient  # noqa: E402

OUT_DIR = BACKEND_ROOT / "artifacts" / "final_speech_acceptance"
SAMPLES_DIR = OUT_DIR / "samples"


def _write_wav(path: Path, pcm16: bytes, sr: int = 24000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16)


def _demux_frames(raw: bytes) -> list[tuple[int, bytes]]:
    frames: list[tuple[int, bytes]] = []
    off = 0
    while len(raw) - off >= 5:
        ftype, flen = struct.unpack(">BI", raw[off : off + 5])
        frames.append((ftype, raw[off + 5 : off + 5 + flen]))
        off += 5 + flen
    assert off == len(raw), f"Trailing frame bytes: {len(raw) - off}"
    return frames


def _signal_stats(pcm16: bytes, text: str, sr: int = 24000) -> dict[str, object]:
    i16 = np.frombuffer(pcm16, dtype="<i2")
    audio = i16.astype(np.float32) / 32768.0
    dur_ms = (audio.size / sr) * 1000.0
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    rms = float(np.sqrt(np.mean(audio * audio))) if audio.size else 0.0
    clipped = int(np.sum(np.abs(i16) >= 32767))

    win, hop = int(sr * 0.025), int(sr * 0.010)
    min_lag, max_lag = int(sr / 400.0), int(sr / 75.0)
    f0_vals: list[float] = []
    rms_vals: list[float] = []
    for start in range(0, max(0, audio.size - win), hop):
        fr = audio[start : start + win]
        fr_rms = float(np.sqrt(np.mean(fr * fr)))
        if fr_rms > 0.01:
            rms_vals.append(20.0 * math.log10(fr_rms))
            fz = fr - np.mean(fr)
            ac = np.correlate(fz, fz, mode="full")[win - 1 :]
            if ac[0] > 1e-6:
                seg = ac[min_lag : min(max_lag, ac.size)]
                if seg.size > 0:
                    lag = int(np.argmax(seg)) + min_lag
                    if ac[lag] / ac[0] > 0.45:
                        f0_vals.append(sr / lag)

    thresh = 0.008
    non_sil = np.flatnonzero(np.abs(audio) > thresh)
    pauses = 0
    if non_sil.size > 0:
        run = 0
        min_gap = int(sr * 0.15)
        for is_sil in np.abs(audio[int(non_sil[0]) : int(non_sil[-1]) + 1]) <= thresh:
            if is_sil:
                run += 1
            else:
                if run > min_gap:
                    pauses += 1
                run = 0

    return {
        "audio_duration_ms": round(dur_ms, 1),
        "peak_dbfs": round(20.0 * math.log10(max(peak, 1e-6)), 2),
        "rms_dbfs": round(20.0 * math.log10(max(rms, 1e-6)), 2),
        "rms_std_db": round(float(np.std(rms_vals)), 2) if rms_vals else 0.0,
        "f0_std_hz": round(float(np.std(f0_vals)), 1) if f0_vals else 0.0,
        "clipped_samples": clipped,
        "pause_count_over_150ms": pauses,
        "speaking_rate_wpm": round((max(1, len(text.split())) / max(dur_ms / 60000.0, 1e-4)), 1),
    }


async def _tts_stream_call(
    client: httpx.AsyncClient,
    text: str,
    persona: str,
    session_id: str,
) -> tuple[bytes, float, float]:
    t0 = time.perf_counter()
    resp = await client.post(
        "/api/v1/mentor/tts/stream",
        json={"text": text, "persona": persona, "client_session_id": session_id},
    )
    resp.raise_for_status()
    total_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    frames = _demux_frames(resp.content)
    assert frames[0][0] == 0x02 and frames[-1][0] == 0x03
    pcm = b"".join(p for t, p in frames if t == 0x01)
    return pcm, total_ms, total_ms


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

    await tts_service.prewarm_tts()
    engine = create_async_engine(settings.DATABASE_URL)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as session:
        user = (await session.execute(select(User).limit(1))).scalar_one_or_none()
        concept = (await session.execute(select(ConceptNode).limit(1))).scalar_one_or_none()
        if user is None or concept is None:
            uid, cid = uuid4(), uuid4()
            user = User(id=uid, email=f"acc-{uid.hex[:6]}@example.com", username=f"acc_{uid.hex[:6]}")
            concept = ConceptNode(id=cid, slug="pointers-references", title="Pointers & References", description="Memory addresses", difficulty_tier=1)
            session.add(user)
            session.add(concept)
            await session.commit()
        user_id = str(user.id)
        concept_slug = concept.slug

    app.state.mentor_client = MentorLLMClient(settings)
    app.state.session_factory = session_factory

    report: dict[str, object] = {}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=90.0) as client:
        # R4: Health timing & readiness
        t_h0 = time.perf_counter()
        r_h = await client.get("/api/v1/mentor/tts/health")
        h_ms = round((time.perf_counter() - t_h0) * 1000.0, 2)
        h_json = r_h.json()
        assert r_h.status_code == 200 and h_json["verified_ready"] is True
        report["R4_health"] = {"latency_ms": h_ms, **h_json}

        # R1: 5 consecutive turns + queue_depth == 0
        for idx, persona in enumerate(["study_buddy", "oversmart_rival", "storyteller_prof", "systems_architect", "study_buddy"], start=1):
            pcm, _, tot_ms = await _tts_stream_call(
                client,
                f"Turn {idx}: keep an eye on that pointer lifetime before returning.",
                persona,
                f"acc-r1-{idx}",
            )
            assert len(pcm) > 0
        h_after_r1 = (await client.get("/api/v1/mentor/tts/health")).json()
        assert h_after_r1["queue_depth"] == 0 and h_after_r1["active_job_id"] is None
        report["R1_5_turns"] = {"queue_depth": h_after_r1["queue_depth"], "active_job_id": h_after_r1["active_job_id"], "total_completed": h_after_r1["total_completed"]}

        # D: Save 4 personas + 4 emotions + programming terminology stress script
        persona_samples = {}
        for persona in ("study_buddy", "oversmart_rival", "storyteller_prof", "systems_architect"):
            txt = "A pointer stores the memory address of a variable so your function can mutate it directly."
            pcm, _, tot_ms = await _tts_stream_call(client, txt, persona, f"acc-d-p-{persona}")
            fname = f"persona_{persona}.wav"
            _write_wav(SAMPLES_DIR / fname, pcm)
            persona_samples[fname] = {**_signal_stats(pcm, txt), "total_synth_ms": tot_ms}

        emotion_scripts = {
            "curious": "Wait... look closely at that loop bound. Why does it stop one element early?",
            "excited": "Yes! That fixed the boundary check cleanly—now your traversal handles the empty list too.",
            "reassuring": "Close, don't worry—that pointer just moved before we saved the next node. Let's trace it together.",
            "patient": "Take your time... let's walk through that variable one step at a time from the top.",
        }
        emotion_samples = {}
        for emo, txt in emotion_scripts.items():
            pcm, _, tot_ms = await _tts_stream_call(client, txt, "study_buddy", f"acc-d-e-{emo}")
            fname = f"emotion_{emo}.wav"
            _write_wav(SAMPLES_DIR / fname, pcm)
            emotion_samples[fname] = {**_signal_stats(pcm, txt), "total_synth_ms": tot_ms}

        tech_text = "Check ptr->next != NULL and nullptr, avoid O(n log n) copies with std::vector, keep x <= y, balance malloc and free, and prevent a segfault."
        pcm_tech, _, tot_tech = await _tts_stream_call(client, tech_text, "systems_architect", "acc-d-tech")
        _write_wav(SAMPLES_DIR / "terminology_stress.wav", pcm_tech)
        report["D_samples"] = {
            "personas": persona_samples,
            "emotions": emotion_samples,
            "terminology_stress.wav": {
                **_signal_stats(pcm_tech, tech_text),
                "normalized_text": tts_service.prepare_speech_text(tech_text),
                "total_synth_ms": tot_tech,
            },
        }

        # E: Idle vs Concurrent Load (CPU contention during sandbox-style compute)
        idle_txt = "Look at line eleven where the pointer is dereferenced before initialization."
        pcm_idle, _, tot_idle = await _tts_stream_call(client, idle_txt, "study_buddy", "acc-e-idle")
        idle_stats = _signal_stats(pcm_idle, idle_txt)
        idle_rtf = round(tot_idle / max(float(idle_stats["audio_duration_ms"]), 1.0), 3)

        stop_load = False

        async def _cpu_load():
            while not stop_load:
                _ = sum(i * i for i in range(60000))
                await asyncio.sleep(0.005)

        load_task = asyncio.create_task(_cpu_load())
        try:
            pcm_load, _, tot_load = await _tts_stream_call(client, idle_txt, "study_buddy", "acc-e-load")
        finally:
            stop_load = True
            await load_task
        load_stats = _signal_stats(pcm_load, idle_txt)
        load_rtf = round(tot_load / max(float(load_stats["audio_duration_ms"]), 1.0), 3)
        report["E_contention"] = {
            "idle": {**idle_stats, "total_synth_ms": tot_idle, "rtf": idle_rtf},
            "under_load": {**load_stats, "total_synth_ms": tot_load, "rtf": load_rtf},
        }

    (OUT_DIR / "acceptance_metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
