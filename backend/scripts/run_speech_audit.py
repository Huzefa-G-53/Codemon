"""Focused Diagnostic Audit & Reproducible Baseline Benchmark for CodeMon's local Kyutai Pocket TTS.

Generates:
  - backend/artifacts/speech_audit_baseline/01_standalone_<voice>.wav
  - backend/artifacts/speech_audit_baseline/02_backend_<voice>.wav
  - backend/artifacts/speech_audit_baseline/03_integrated_<voice>.wav
  - backend/artifacts/speech_audit_baseline/04_expr_<persona>_<cue>.wav
  - backend/artifacts/speech_audit_baseline/metrics.json

Usage:
    cd d:\\codemon\\backend
    .\\.venv\\Scripts\\python.exe scripts\\run_speech_audit.py
"""

from __future__ import annotations

import asyncio
import ctypes
from ctypes import wintypes
import json
import math
import os
from pathlib import Path
import re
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

OUT_DIR = BACKEND_ROOT / "artifacts" / "speech_audit_baseline"

MATRIX_A_SCRIPT = (
    "Oh, wait... Look at line four for a second. Where is that pointer actually "
    "pointing right now? Think about it! You haven't initialized it yet—that's "
    "why your program crashes with a segmentation fault."
)

MATRIX_B_CASES: list[tuple[str, str, str, str]] = [
    (
        "study_buddy",
        "cosette",
        "neutral_explanation",
        "A pointer is just a variable that holds the memory address of another variable.",
    ),
    (
        "study_buddy",
        "cosette",
        "hesitation_pause",
        "Wait... let us pause right here on line four... and trace what p actually holds.",
    ),
    (
        "study_buddy",
        "cosette",
        "encouragement",
        "Nice catch! You guarded against null before dereferencing—that fixed the crash.",
    ),
    (
        "over_smart_rival",
        "javert",
        "socratic_question",
        "If x lives at that address, what happens the instant you overwrite the pointer?",
    ),
    (
        "over_smart_rival",
        "javert",
        "corrective_feedback",
        "You passed x by value again—the swap only mutated a local copy, not main.",
    ),
    (
        "over_smart_rival",
        "javert",
        "playful_excitement",
        "Zero warnings, zero leaks, clean pass! Ready for the edge-case boss?",
    ),
    (
        "storyteller_prof",
        "fantine",
        "neutral_explanation",
        "Picture RAM as a row of numbered lockers, where each pointer stores a locker number.",
    ),
    (
        "storyteller_prof",
        "fantine",
        "excitement",
        "Aha! The moment you connected those two nodes, the whole linked list clicked!",
    ),
    (
        "systems_architect",
        "marius",
        "corrective_feedback",
        "Line six dereferences an uninitialized pointer; initialize it to null or a valid address.",
    ),
    (
        "systems_architect",
        "marius",
        "socratic_question",
        "Which stack frame owns that buffer, and when does its lifetime end?",
    ),
]


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _get_rss_mb() -> float:
    counters = _PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(counters)
    handle = ctypes.windll.kernel32.GetCurrentProcess()
    if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
        return counters.WorkingSetSize / (1024.0 * 1024.0)
    return 0.0


def _frontend_sanitize_mirror(raw: str) -> str:
    """Mirror frontend/src/lib/speechSanitizer.ts sanitizeForSpeech()."""
    if not raw:
        return ""
    text = re.sub(r"```[\s\S]*?```", " ", raw)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"</?(?:screen|voice)\b[^>]*>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b0x[0-9a-fA-F]+\b", "that memory address", text)
    text = re.sub(r"\*\*([^*\n]+?)\*\*", r"\1", text)
    text = re.sub(r"^\s*[-*+#>]+\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"[\[\]{}<>*_~#|`]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _write_wav_pcm16(path: Path, pcm16_bytes: bytes, sample_rate: int = 24000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16_bytes)


def _analyze_pcm16(pcm16_bytes: bytes, sample_rate: int = 24000) -> dict[str, object]:
    samples_i16 = np.frombuffer(pcm16_bytes, dtype="<i2")
    if samples_i16.size == 0:
        return {
            "sample_rate": sample_rate,
            "channels": 1,
            "peak_dbfs": -120.0,
            "rms_dbfs": -120.0,
            "clipped_samples": 0,
            "leading_silence_ms": 0.0,
            "trailing_silence_ms": 0.0,
            "internal_silence_gaps_over_150ms": 0,
            "audio_duration_ms": 0.0,
        }
    audio = samples_i16.astype(np.float32) / 32768.0
    peak = float(np.max(np.abs(audio)))
    rms = float(np.sqrt(np.mean(audio * audio)))
    peak_dbfs = round(20.0 * math.log10(max(peak, 1e-6)), 2)
    rms_dbfs = round(20.0 * math.log10(max(rms, 1e-6)), 2)
    clipped_samples = int(np.sum(np.abs(samples_i16) >= 32767))

    thresh = 0.008
    non_silent = np.flatnonzero(np.abs(audio) > thresh)
    if non_silent.size == 0:
        leading_ms = round((audio.size / sample_rate) * 1000.0, 2)
        trailing_ms = 0.0
        internal_gaps = 0
    else:
        first_idx = int(non_silent[0])
        last_idx = int(non_silent[-1])
        leading_ms = round((first_idx / sample_rate) * 1000.0, 2)
        trailing_ms = round(((audio.size - 1 - last_idx) / sample_rate) * 1000.0, 2)

        # Count internal silent runs > 150ms
        min_gap_samples = int(sample_rate * 0.15)
        interior = np.abs(audio[first_idx : last_idx + 1]) <= thresh
        internal_gaps = 0
        run = 0
        for is_sil in interior:
            if is_sil:
                run += 1
            else:
                if run > min_gap_samples:
                    internal_gaps += 1
                run = 0

    return {
        "sample_rate": sample_rate,
        "channels": 1,
        "peak_dbfs": peak_dbfs,
        "rms_dbfs": rms_dbfs,
        "clipped_samples": clipped_samples,
        "leading_silence_ms": leading_ms,
        "trailing_silence_ms": trailing_ms,
        "internal_silence_gaps_over_150ms": internal_gaps,
        "audio_duration_ms": round((audio.size / sample_rate) * 1000.0, 2),
    }


def _chunk_timing_stats(inter_chunk_ms: list[float]) -> dict[str, float]:
    if not inter_chunk_ms:
        return {"inter_chunk_mean_ms": 0.0, "inter_chunk_p95_ms": 0.0, "inter_chunk_max_ms": 0.0}
    arr = np.asarray(inter_chunk_ms, dtype=np.float64)
    return {
        "inter_chunk_mean_ms": round(float(np.mean(arr)), 2),
        "inter_chunk_p95_ms": round(float(np.percentile(arr, 95)), 2),
        "inter_chunk_max_ms": round(float(np.max(arr)), 2),
    }


def _text_diff_record(raw_input: str) -> dict[str, object]:
    after_backend = tts_service.prepare_speech_text(raw_input)
    after_frontend = _frontend_sanitize_mirror(after_backend)
    turns = tts_service.split_into_coherent_turns(after_frontend)
    sent_to_model = " ".join(turns)
    lost_pauses = []
    for token in ("...", "—", ":", "?", "!"):
        if raw_input.count(token) > sent_to_model.count(token):
            lost_pauses.append(token)
    return {
        "raw_input": raw_input,
        "after_backend_preprocess": after_backend,
        "after_frontend_sanitize": after_frontend,
        "sent_to_model": sent_to_model,
        "lost_pauses": lost_pauses,
    }


async def _stream_via_endpoint(
    client: httpx.AsyncClient,
    text: str,
    persona: str,
) -> tuple[bytes, float, float, int, list[float]]:
    t0 = time.perf_counter()
    prev_t = t0
    ttfc_ms = 0.0
    inter_chunk_ms: list[float] = []
    chunks: list[bytes] = []
    async with client.stream(
        "POST",
        "/api/v1/mentor/tts/stream",
        json={"text": text, "persona": persona},
    ) as resp:
        resp.raise_for_status()
        async for chunk in resp.aiter_bytes():
            if not chunk:
                continue
            now = time.perf_counter()
            if not chunks:
                ttfc_ms = (now - t0) * 1000.0
            else:
                inter_chunk_ms.append((now - prev_t) * 1000.0)
            prev_t = now
            chunks.append(chunk)
    total_ms = (time.perf_counter() - t0) * 1000.0
    return b"".join(chunks), ttfc_ms, total_ms, len(chunks), inter_chunk_ms


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    from pocket_tts import TTSModel

    rss_start = _get_rss_mb()
    t_cold0 = time.perf_counter()
    model = TTSModel.load_model()
    cold_start_ms = round((time.perf_counter() - t_cold0) * 1000.0, 2)
    sample_rate = int(getattr(model, "sample_rate", 24000) or 24000)

    warm_voice_ms: dict[str, float] = {}
    voice_states: dict[str, object] = {}
    for voice in ("cosette", "javert", "fantine", "marius"):
        t_v0 = time.perf_counter()
        voice_states[voice] = model.get_state_for_audio_prompt(voice)
        warm_voice_ms[voice] = round((time.perf_counter() - t_v0) * 1000.0, 2)

    # Share loaded model & voice states with tts_service for Stage 2/3 & Matrix B
    tts_service._TTS_MODEL = model
    tts_service._VOICE_STATES.update(voice_states)

    results: list[dict[str, object]] = []
    standalone_dur_by_voice: dict[str, float] = {}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        timeout=60.0,
    ) as client:
        # Matrix A: 2 voices x 3 stages
        for persona, voice in (("study_buddy", "cosette"), ("over_smart_rival", "javert")):
            # Stage 1: Standalone Pocket TTS
            rss_before = _get_rss_mb()
            t0 = time.perf_counter()
            prev_t = t0
            ttfc_ms = 0.0
            inter_chunk_ms: list[float] = []
            pcm_parts: list[bytes] = []
            for raw_chunk in model.generate_audio_stream(voice_states[voice], MATRIX_A_SCRIPT):
                now = time.perf_counter()
                if not pcm_parts:
                    ttfc_ms = (now - t0) * 1000.0
                else:
                    inter_chunk_ms.append((now - prev_t) * 1000.0)
                prev_t = now
                arr = tts_service._to_float32_mono(raw_chunk)
                pcm_parts.append(tts_service._float32_to_pcm16le(arr))
            total_ms = (time.perf_counter() - t0) * 1000.0
            pcm16 = b"".join(pcm_parts)
            fname1 = f"01_standalone_{voice}.wav"
            _write_wav_pcm16(OUT_DIR / fname1, pcm16, sample_rate)
            sig1 = _analyze_pcm16(pcm16, sample_rate)
            standalone_dur_by_voice[voice] = float(sig1["audio_duration_ms"])
            results.append(
                {
                    "matrix": "A",
                    "stage": "1_standalone",
                    "persona": persona,
                    "voice": voice,
                    "file": fname1,
                    "cold_start_ms": cold_start_ms,
                    "warm_start_ms": warm_voice_ms[voice],
                    "ttfc_ms": round(ttfc_ms, 2),
                    "total_synth_ms": round(total_ms, 2),
                    "rtf": round(total_ms / max(float(sig1["audio_duration_ms"]), 1.0), 3),
                    "chunk_count": len(pcm_parts),
                    **_chunk_timing_stats(inter_chunk_ms),
                    "rss_memory_delta_mb": round(_get_rss_mb() - rss_before, 2),
                    **sig1,
                    "duration_delta_vs_standalone_ms": 0.0,
                    "text_diff": {
                        "raw_input": MATRIX_A_SCRIPT,
                        "after_backend_preprocess": MATRIX_A_SCRIPT,
                        "after_frontend_sanitize": MATRIX_A_SCRIPT,
                        "sent_to_model": MATRIX_A_SCRIPT,
                        "lost_pauses": [],
                    },
                }
            )

            # Stage 2: Backend TTS Endpoint (/api/v1/mentor/tts/stream)
            rss_before = _get_rss_mb()
            pcm2, ttfc2, total2, chunks2, ic2 = await _stream_via_endpoint(
                client, MATRIX_A_SCRIPT, persona
            )
            fname2 = f"02_backend_{voice}.wav"
            _write_wav_pcm16(OUT_DIR / fname2, pcm2, sample_rate)
            sig2 = _analyze_pcm16(pcm2, sample_rate)
            results.append(
                {
                    "matrix": "A",
                    "stage": "2_backend_endpoint",
                    "persona": persona,
                    "voice": voice,
                    "file": fname2,
                    "cold_start_ms": 0.0,
                    "warm_start_ms": 0.0,
                    "ttfc_ms": round(ttfc2, 2),
                    "total_synth_ms": round(total2, 2),
                    "rtf": round(total2 / max(float(sig2["audio_duration_ms"]), 1.0), 3),
                    "chunk_count": chunks2,
                    **_chunk_timing_stats(ic2),
                    "rss_memory_delta_mb": round(_get_rss_mb() - rss_before, 2),
                    **sig2,
                    "duration_delta_vs_standalone_ms": round(
                        float(sig2["audio_duration_ms"]) - standalone_dur_by_voice[voice], 2
                    ),
                    "text_diff": _text_diff_record(MATRIX_A_SCRIPT),
                }
            )

            # Stage 3: Integrated Application Pipeline (frontend sanitize -> endpoint -> WebAudio PCM)
            diff3 = _text_diff_record(MATRIX_A_SCRIPT)
            rss_before = _get_rss_mb()
            pcm3, ttfc3, total3, chunks3, ic3 = await _stream_via_endpoint(
                client, str(diff3["after_frontend_sanitize"]), persona
            )
            fname3 = f"03_integrated_{voice}.wav"
            _write_wav_pcm16(OUT_DIR / fname3, pcm3, sample_rate)
            sig3 = _analyze_pcm16(pcm3, sample_rate)
            results.append(
                {
                    "matrix": "A",
                    "stage": "3_integrated_pipeline",
                    "persona": persona,
                    "voice": voice,
                    "file": fname3,
                    "cold_start_ms": 0.0,
                    "warm_start_ms": 0.0,
                    "ttfc_ms": round(ttfc3, 2),
                    "total_synth_ms": round(total3, 2),
                    "rtf": round(total3 / max(float(sig3["audio_duration_ms"]), 1.0), 3),
                    "chunk_count": chunks3,
                    **_chunk_timing_stats(ic3),
                    "rss_memory_delta_mb": round(_get_rss_mb() - rss_before, 2),
                    **sig3,
                    "duration_delta_vs_standalone_ms": round(
                        float(sig3["audio_duration_ms"]) - standalone_dur_by_voice[voice], 2
                    ),
                    "text_diff": diff3,
                }
            )

        # Matrix B: 4 Personas x 6 Emotional Cues (10 Clips)
        for persona, voice, cue, script in MATRIX_B_CASES:
            diff_b = _text_diff_record(script)
            rss_before = _get_rss_mb()
            pcm_b, ttfc_b, total_b, chunks_b, ic_b = await _stream_via_endpoint(
                client, str(diff_b["after_frontend_sanitize"]), persona
            )
            fname_b = f"04_expr_{persona}_{cue}.wav"
            _write_wav_pcm16(OUT_DIR / fname_b, pcm_b, sample_rate)
            sig_b = _analyze_pcm16(pcm_b, sample_rate)
            results.append(
                {
                    "matrix": "B",
                    "stage": "expressive_cue",
                    "persona": persona,
                    "voice": voice,
                    "cue": cue,
                    "file": fname_b,
                    "cold_start_ms": 0.0,
                    "warm_start_ms": warm_voice_ms[voice],
                    "ttfc_ms": round(ttfc_b, 2),
                    "total_synth_ms": round(total_b, 2),
                    "rtf": round(total_b / max(float(sig_b["audio_duration_ms"]), 1.0), 3),
                    "chunk_count": chunks_b,
                    **_chunk_timing_stats(ic_b),
                    "rss_memory_delta_mb": round(_get_rss_mb() - rss_before, 2),
                    **sig_b,
                    "duration_delta_vs_standalone_ms": 0.0,
                    "text_diff": diff_b,
                }
            )

    summary = {
        "cold_start_ms": cold_start_ms,
        "warm_voice_ms": warm_voice_ms,
        "sample_rate": sample_rate,
        "rss_start_mb": round(rss_start, 2),
        "rss_end_mb": round(_get_rss_mb(), 2),
        "clips": results,
    }
    (OUT_DIR / "metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Wrote {len(results)} WAV clips and metrics.json to {OUT_DIR}")


if __name__ == "__main__":
    asyncio.run(main())
