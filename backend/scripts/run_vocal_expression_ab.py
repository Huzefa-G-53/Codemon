"""Phase 2 & Phase 4 Controlled Vocal Naturalness & Emotional Conditioning A/B Study.

Saves all WAVs and ab_metrics.json to backend/artifacts/vocal_expression_study/.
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
import wave

import httpx
import numpy as np

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402
from app.services import tts_service  # noqa: E402

OUT_DIR = BACKEND_ROOT / "artifacts" / "vocal_expression_study"

AB_SCRIPTS: dict[str, str] = {
    "question": "Wait... look closely at that condition. Why does the loop stop one element early?",
    "celebration": "Yes! That fixed the boundary check cleanly—now your traversal handles the empty list too.",
    "reassurance": "Close, don't worry—that pointer just moved before we saved the next node. Let's trace that line together.",
}

PERSONA_SAMPLES: dict[str, str] = {
    "teach": "Think of a pointer as a locker number rather than the item inside it.",
    "question": "If you overwrite that pointer before saving the next node, what happens to the rest of the list?",
}


def _write_wav_i16(path: Path, pcm16_bytes: bytes, sr: int = 24000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16_bytes)


def _estimate_f0_and_metrics(pcm16_bytes: bytes, text: str, sr: int = 24000) -> dict[str, object]:
    i16 = np.frombuffer(pcm16_bytes, dtype="<i2")
    if i16.size == 0:
        return {}
    audio = i16.astype(np.float32) / 32768.0
    dur_ms = (audio.size / sr) * 1000.0
    peak = float(np.max(np.abs(audio)))
    rms = float(np.sqrt(np.mean(audio * audio)))
    peak_dbfs = round(20.0 * math.log10(max(peak, 1e-6)), 2)
    rms_dbfs = round(20.0 * math.log10(max(rms, 1e-6)), 2)
    clipped = int(np.sum(np.abs(i16) >= 32767))

    # Frame-level RMS dynamics (25ms frames, 10ms hop)
    win = int(sr * 0.025)
    hop = int(sr * 0.010)
    frame_rms_db: list[float] = []
    f0_vals: list[float] = []
    min_lag = int(sr / 400.0)
    max_lag = int(sr / 75.0)
    for start in range(0, max(0, audio.size - win), hop):
        frame = audio[start : start + win]
        fr_rms = float(np.sqrt(np.mean(frame * frame)))
        if fr_rms > 0.01:
            frame_rms_db.append(20.0 * math.log10(fr_rms))
            # Autocorrelation F0 estimate on voiced frames
            f_zero = frame - np.mean(frame)
            ac = np.correlate(f_zero, f_zero, mode="full")[win - 1 :]
            if ac[0] > 1e-6:
                seg = ac[min_lag : min(max_lag, ac.size)]
                if seg.size > 0:
                    lag = int(np.argmax(seg)) + min_lag
                    if ac[lag] / ac[0] > 0.45:
                        f0_vals.append(sr / lag)

    f0_arr = np.asarray(f0_vals, dtype=np.float64)
    rms_std_db = round(float(np.std(frame_rms_db)), 2) if frame_rms_db else 0.0

    # Pauses > 150ms
    thresh = 0.008
    non_sil = np.flatnonzero(np.abs(audio) > thresh)
    pause_count = 0
    total_pause_ms = 0.0
    if non_sil.size > 0:
        interior = np.abs(audio[int(non_sil[0]) : int(non_sil[-1]) + 1]) <= thresh
        min_gap = int(sr * 0.15)
        run = 0
        for is_sil in interior:
            if is_sil:
                run += 1
            else:
                if run > min_gap:
                    pause_count += 1
                    total_pause_ms += (run / sr) * 1000.0
                run = 0

    words = max(1, len(text.split()))
    wpm = round((words / max(dur_ms / 60000.0, 1e-4)), 1)

    # 32-bin spectral envelope for speaker consistency proxy
    spec = np.abs(np.fft.rfft(audio * np.hanning(audio.size)))
    bins = np.array_split(spec[: max(32, spec.size // 2)], 32)
    spec_vec = np.asarray([float(np.mean(b)) for b in bins], dtype=np.float64)

    return {
        "f0_mean_hz": round(float(np.mean(f0_arr)), 1) if f0_arr.size else 0.0,
        "f0_std_hz": round(float(np.std(f0_arr)), 1) if f0_arr.size else 0.0,
        "f0_range_hz": round(float(np.percentile(f0_arr, 95) - np.percentile(f0_arr, 5)), 1) if f0_arr.size >= 5 else 0.0,
        "rms_dbfs": rms_dbfs,
        "rms_std_db": rms_std_db,
        "peak_dbfs": peak_dbfs,
        "clipped_samples": clipped,
        "audio_duration_ms": round(dur_ms, 1),
        "speaking_rate_wpm": wpm,
        "pause_count_over_150ms": pause_count,
        "total_pause_ms": round(total_pause_ms, 1),
        "_spec_vec": spec_vec,
    }


def _cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na <= 1e-9 or nb <= 1e-9:
        return 0.0
    return round(float(np.dot(a, b) / (na * nb)), 4)


def _synth_standalone(model, voice_state, text: str) -> tuple[bytes, float, float]:
    t0 = time.perf_counter()
    ttfc_ms = 0.0
    pcm_parts: list[bytes] = []
    for chunk in model.generate_audio_stream(voice_state, text):
        if not pcm_parts:
            ttfc_ms = (time.perf_counter() - t0) * 1000.0
        arr = tts_service._to_float32_mono(chunk)
        pcm_parts.append(tts_service._float32_to_pcm16le(arr))
    total_ms = (time.perf_counter() - t0) * 1000.0
    return b"".join(pcm_parts), round(ttfc_ms, 1), round(total_ms, 1)


async def _synth_endpoint(client: httpx.AsyncClient, text: str, persona: str) -> tuple[bytes, float, float]:
    t0 = time.perf_counter()
    resp = await client.post(
        "/api/v1/mentor/tts/stream",
        json={"text": text, "persona": persona},
    )
    resp.raise_for_status()
    total_ms = (time.perf_counter() - t0) * 1000.0
    raw = resp.content
    pcm_parts: list[bytes] = []
    off = 0
    while len(raw) - off >= 5:
        offset_end = off + 5
        ftype, flen = struct.unpack(">BI", raw[off:offset_end])
        payload = raw[offset_end : offset_end + flen]
        if ftype == 0x01:
            pcm_parts.append(payload)
        off = offset_end + flen
    return b"".join(pcm_parts), round(total_ms, 1), round(total_ms, 1)


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    from pocket_tts import TTSModel

    model_t03 = TTSModel.load_model(temp=0.3)
    model_t065 = TTSModel.load_model(temp=0.65)
    model_t085 = TTSModel.load_model(temp=0.85)
    sr = int(getattr(model_t03, "sample_rate", 24000) or 24000)

    voices = {v: model_t03.get_state_for_audio_prompt(v) for v in ("cosette", "javert", "fantine", "marius", "alba", "charles")}
    tts_service._TTS_MODEL = model_t065
    tts_service._VOICE_STATES.update({k: v for k, v in voices.items()})

    records: list[dict[str, object]] = []
    ref_spec_cosette: np.ndarray | None = None

    # Track A: Identical scripts across temp=0.3, temp=0.65, temp=0.85
    for cond, mdl in (("temp_0.30", model_t03), ("temp_0.65", model_t065), ("temp_0.85", model_t085)):
        for script_key, script_text in AB_SCRIPTS.items():
            pcm, ttfc, tot = _synth_standalone(mdl, voices["cosette"], script_text)
            fname = f"trackA_cosette_{cond}_{script_key}.wav"
            _write_wav_i16(OUT_DIR / fname, pcm, sr)
            m = _estimate_f0_and_metrics(pcm, script_text, sr)
            spec_vec = m.pop("_spec_vec")
            if ref_spec_cosette is None and cond == "temp_0.30" and script_key == "question":
                ref_spec_cosette = spec_vec  # type: ignore[assignment]
            sim = _cosine_sim(spec_vec, ref_spec_cosette) if ref_spec_cosette is not None else 1.0  # type: ignore[arg-type]
            records.append(
                {
                    "track": "A_temp_ab",
                    "condition": cond,
                    "voice": "cosette",
                    "script_key": script_key,
                    "file": fname,
                    "ttfc_ms": ttfc,
                    "total_synth_ms": tot,
                    "rtf": round(tot / max(float(m["audio_duration_ms"]), 1.0), 3),
                    "spectral_cosine_sim_vs_neutral": sim,
                    **m,
                }
            )

    # Track A2: Over-sanitized (stripped pauses) vs expressive punctuation
    stripped_q = "Wait. Look closely at that condition. Why does the loop stop one element early?"
    pcm_strip, ttfc_s, tot_s = _synth_standalone(model_t065, voices["cosette"], stripped_q)
    _write_wav_i16(OUT_DIR / "trackA_cosette_stripped_punct_question.wav", pcm_strip, sr)
    m_strip = _estimate_f0_and_metrics(pcm_strip, stripped_q, sr)
    m_strip.pop("_spec_vec")
    records.append(
        {
            "track": "A_punct_ab",
            "condition": "stripped_punct",
            "voice": "cosette",
            "script_key": "question",
            "file": "trackA_cosette_stripped_punct_question.wav",
            "ttfc_ms": ttfc_s,
            "total_synth_ms": tot_s,
            "rtf": round(tot_s / max(float(m_strip["audio_duration_ms"]), 1.0), 3),
            "spectral_cosine_sim_vs_neutral": 1.0,
            **m_strip,
        }
    )

    # Track C: Integrated endpoint parity check
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=60.0) as client:
        pcm_ep, ttfc_ep, tot_ep = await _synth_endpoint(client, AB_SCRIPTS["celebration"], "study_buddy")
        _write_wav_i16(OUT_DIR / "trackC_endpoint_cosette_celebration.wav", pcm_ep, sr)
        m_ep = _estimate_f0_and_metrics(pcm_ep, AB_SCRIPTS["celebration"], sr)
        m_ep.pop("_spec_vec")
        records.append(
            {
                "track": "C_endpoint_parity",
                "condition": "backend_stream_endpoint",
                "voice": "cosette",
                "script_key": "celebration",
                "file": "trackC_endpoint_cosette_celebration.wav",
                "ttfc_ms": ttfc_ep,
                "total_synth_ms": tot_ep,
                "rtf": round(tot_ep / max(float(m_ep["audio_duration_ms"]), 1.0), 3),
                "spectral_cosine_sim_vs_neutral": 1.0,
                **m_ep,
            }
        )

    # Phase 4: 4 active personas + 2 built-in candidates (alba, charles)
    for voice in ("cosette", "javert", "fantine", "marius", "alba", "charles"):
        for sample_key, sample_text in PERSONA_SAMPLES.items():
            pcm_p, ttfc_p, tot_p = _synth_standalone(model_t065, voices[voice], sample_text)
            fname_p = f"phase4_{voice}_{sample_key}.wav"
            _write_wav_i16(OUT_DIR / fname_p, pcm_p, sr)
            m_p = _estimate_f0_and_metrics(pcm_p, sample_text, sr)
            m_p.pop("_spec_vec")
            records.append(
                {
                    "track": "Phase4_persona_audit",
                    "condition": "temp_0.65",
                    "voice": voice,
                    "script_key": sample_key,
                    "file": fname_p,
                    "ttfc_ms": ttfc_p,
                    "total_synth_ms": tot_p,
                    "rtf": round(tot_p / max(float(m_p["audio_duration_ms"]), 1.0), 3),
                    "spectral_cosine_sim_vs_neutral": 1.0,
                    **m_p,
                }
            )

    (OUT_DIR / "ab_metrics.json").write_text(json.dumps({"clips": records}, indent=2), encoding="utf-8")
    print(f"Wrote {len(records)} WAV clips and ab_metrics.json to {OUT_DIR}")


if __name__ == "__main__":
    asyncio.run(main())
