"""Local Kokoro-82M neural text-to-speech synthesis via pykokoro (CPU, zero API keys)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import io
import re
from typing import Any

import numpy as np
import soundfile as sf

from app.services.domain_types import PersonaId


@dataclass(frozen=True)
class NeuralVoiceProfile:
    voice: str
    speed: float
    lang: str


PERSONA_NEURAL_VOICES: dict[PersonaId, NeuralVoiceProfile] = {
    "systems_architect": NeuralVoiceProfile(
        voice="bm_george",
        speed=1.02,
        lang="en-gb",
    ),
    "study_buddy": NeuralVoiceProfile(
        voice="am_adam",
        speed=1.05,
        lang="en-us",
    ),
    "storyteller_prof": NeuralVoiceProfile(
        voice="af_heart",
        speed=0.98,
        lang="en-us",
    ),
    "oversmart_rival": NeuralVoiceProfile(
        voice="am_fenrir",
        speed=1.10,
        lang="en-us",
    ),
}

_DEFAULT_VOICE = PERSONA_NEURAL_VOICES["study_buddy"]
_DEFAULT_SAMPLE_RATE = 24000
_TTS_TIMEOUT_SEC = 45.0
_MAX_TTS_CHARS = 1200


_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\uFE0F]+", flags=re.UNICODE
)


def sanitize_tts_text(raw: str) -> str:
    """Strip markdown, code ticks, brackets, emojis, and XML tags; return speakable prose (empty if none)."""
    if not raw:
        return ""
    text = re.sub(r"```[\s\S]*?```", " ", raw)
    text = re.sub(r"</?(?:screen|voice)\b[^>]*>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\b0x[0-9a-fA-F]+\b", "that memory address", text)
    text = _EMOJI_RE.sub(" ", text)
    text = re.sub(r"[\[\]{}<>*_~#|]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text or not re.search(r"[A-Za-z0-9]", text):
        return ""
    return text[:_MAX_TTS_CHARS]


def preprocess_kokoro_text(raw: str, *, use_pause_markers: bool = False) -> str:
    """Clean spoken text and normalize human pauses (ellipses and em-dashes) for Kokoro."""
    clean = sanitize_tts_text(raw)
    if not clean:
        return ""
    if use_pause_markers:
        # Legacy pykokoro pause markers (...s sentence pause, ...c clause pause)
        clean = re.sub(r"\.{3,}|…", " ...s ", clean)
        clean = re.sub(r"\s*[—–]\s*", " ...c ", clean)
    else:
        # pykokoro 0.10.x KokoroSynthesizer uses natural punctuation cadence
        clean = re.sub(r"\.{3,}|…", ". ", clean)
        clean = re.sub(r"\s*[—–]\s*", ", ", clean)
    return re.sub(r"\s+", " ", clean).strip()


class KokoroPipeline:
    """Lazy-loaded singleton wrapper over pykokoro KokoroSynthesizer (CPU)."""

    def __init__(self, *, pause_variance: float = 0.06) -> None:
        self.pause_variance = pause_variance
        self._synthesizers: dict[str, Any] = {}

    def _get_synthesizer(self, profile: NeuralVoiceProfile) -> Any:
        key = f"{profile.voice}:{profile.speed:.2f}:{profile.lang}"
        syn = self._synthesizers.get(key)
        if syn is None:
            from pykokoro import GenerationConfig, SynthesisConfig
            from pykokoro.synthesizer import KokoroSynthesizer

            cfg = SynthesisConfig(
                voice=profile.voice,
                generation=GenerationConfig(
                    speed=profile.speed,
                    lang=profile.lang,
                ),
                model_quality="q8",
                provider="cpu",
            )
            syn = KokoroSynthesizer(cfg)
            self._synthesizers[key] = syn
        return syn

    def synthesize(
        self, text: str, profile: NeuralVoiceProfile
    ) -> tuple[np.ndarray, int]:
        syn = self._get_synthesizer(profile)
        rendered = syn.synthesize_text(
            text,
            language=profile.lang,
            voice=profile.voice,
        )
        audio = np.asarray(rendered.audio, dtype=np.float32)
        sr = int(getattr(rendered, "sample_rate", _DEFAULT_SAMPLE_RATE) or _DEFAULT_SAMPLE_RATE)
        return audio, sr


_PIPELINE_INSTANCE: KokoroPipeline | None = None
_SYNTH_LOCK: asyncio.Lock | None = None


def _get_synth_lock() -> asyncio.Lock:
    global _SYNTH_LOCK
    if _SYNTH_LOCK is None:
        _SYNTH_LOCK = asyncio.Lock()
    return _SYNTH_LOCK


def get_kokoro_pipeline() -> KokoroPipeline:
    """Return the process-wide lazy-loaded KokoroPipeline singleton."""
    global _PIPELINE_INSTANCE
    if _PIPELINE_INSTANCE is None:
        _PIPELINE_INSTANCE = KokoroPipeline(pause_variance=0.06)
    return _PIPELINE_INSTANCE


def _encode_wav_bytes(audio: np.ndarray, sample_rate: int = _DEFAULT_SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, audio, sample_rate, format="WAV")
    return buf.getvalue()


async def synthesize_speech_wav(
    text: str,
    persona: str = "study_buddy",
    *,
    timeout_sec: float = _TTS_TIMEOUT_SEC,
) -> bytes:
    """Synthesize spoken WAV bytes locally on CPU using Kokoro-82M without blocking the event loop."""
    clean_text = preprocess_kokoro_text(text)
    if not clean_text:
        return b""

    profile = PERSONA_NEURAL_VOICES.get(persona, _DEFAULT_VOICE)  # type: ignore[arg-type]
    pipeline = get_kokoro_pipeline()

    async def _run() -> bytes:
        async with _get_synth_lock():
            audio, sr = await asyncio.to_thread(pipeline.synthesize, clean_text, profile)
        if audio.size == 0:
            return b""
        return _encode_wav_bytes(audio, sr)

    return await asyncio.wait_for(_run(), timeout=timeout_sec)


async def prewarm_kokoro_tts() -> None:
    """Best-effort startup pre-warm of default Kokoro synthesizer so turn #1 does not stall."""
    try:
        await synthesize_speech_wav("Ready.", persona="study_buddy", timeout_sec=60.0)
    except Exception:
        pass
