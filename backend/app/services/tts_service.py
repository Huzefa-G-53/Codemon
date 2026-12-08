"""Local Kyutai Pocket TTS neural text-to-speech synthesis (CPU, zero API keys)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import io
import logging
import os
import re
import threading
from typing import Any
import wave

import numpy as np

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

logger = logging.getLogger(__name__)

from app.services.domain_types import PersonaId


@dataclass(frozen=True)
class NeuralVoiceProfile:
    voice: str
    speed: float = 1.0
    lang: str = "en-us"


PERSONA_POCKET_VOICES: dict[PersonaId, str] = {
    "study_buddy": "cosette",
    "oversmart_rival": "javert",
    "storyteller_prof": "fantine",
    "systems_architect": "marius",
}

PERSONA_NEURAL_VOICES: dict[PersonaId, NeuralVoiceProfile] = {
    persona: NeuralVoiceProfile(voice=voice)
    for persona, voice in PERSONA_POCKET_VOICES.items()
}

_DEFAULT_VOICE_NAME = PERSONA_POCKET_VOICES["study_buddy"]
_DEFAULT_SAMPLE_RATE = 24000
_TTS_TIMEOUT_SEC = 45.0
_MAX_TTS_CHARS = 1200

_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\uFE0F]+", flags=re.UNICODE
)


def resolve_voice_for_persona(persona: str | None) -> str:
    """Map a Mentor persona ID to its built-in Pocket TTS preset voice, with safe default."""
    if not persona:
        return _DEFAULT_VOICE_NAME
    return PERSONA_POCKET_VOICES.get(persona.strip(), _DEFAULT_VOICE_NAME)  # type: ignore[arg-type]


def normalize_code_for_speech(raw: str) -> str:
    """Convert C/C++/Python pointer, operator, and identifier syntax into natural spoken English before Markdown stripping."""
    if not raw:
        return ""
    text = re.sub(r"```[\s\S]*?```", " ", raw)
    text = re.sub(r"</?(?:screen|voice)\b[^>]*>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\b0x[0-9a-fA-F]+\b", "that memory address", text)
    text = _EMOJI_RE.sub(" ", text)

    # Unwrap Markdown bold **...** before dereference rules so **word** is never treated as *word
    text = re.sub(r"\*\*([^*\n]+?)\*\*", r"\1", text)

    # 1. Pointer declarations & dereferences (must run BEFORE removing '*')
    text = re.sub(
        r"\b(int|char|float|double|void|long|short|struct\s+\w+|\w+_t)\s*\*\s*([A-Za-z_]\w*)",
        r"\1 pointer \2",
        text,
    )
    text = re.sub(r"\*\(([^)]+)\)", r"dereferenced \1", text)
    text = re.sub(r"(?<!\*)\*([A-Za-z_]\w*)(?!\*)", r"dereferenced \1", text)

    # 2. Address-of, references & operators
    text = re.sub(r"(?<!&)&([A-Za-z_]\w*)", r"address of \1", text)
    text = text.replace("->", " arrow ")
    text = text.replace("::", " scope ")
    text = text.replace("!=", " not equal to ")
    text = text.replace("==", " equals ")
    text = text.replace("<=", " less than or equal to ")
    text = text.replace(">=", " greater than or equal to ")
    text = text.replace("&&", " and ")
    text = text.replace("||", " or ")
    text = re.sub(r"(?<=[A-Za-z0-9])\s*\+\s*(?=[A-Za-z0-9])", " plus ", text)

    # 3. Array indexing & function calls
    text = re.sub(r"\b([A-Za-z_]\w*)\[([^\]]+)\]", r"\1 of \2", text)
    text = re.sub(r"\b([A-Za-z_]\w*)\(([^()]+)\)", r"\1 of \2", text)

    # 4. Snake_case identifiers & stray C punctuation (must run BEFORE removing '_')
    while re.search(r"([A-Za-z0-9])_([A-Za-z0-9])", text):
        text = re.sub(r"([A-Za-z0-9])_([A-Za-z0-9])", r"\1 \2", text)
    text = re.sub(r"\[\s*\]", "", text)
    text = re.sub(r";+", "", text)

    # 5. Strip remaining Markdown formatting markers
    text = re.sub(r"^\s*[-*+#>]+\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"[\[\]{}<>*_~#|`]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def sanitize_tts_text(raw: str) -> str:
    """Normalize code symbols and strip markdown/emojis/XML; return speakable prose (empty if none)."""
    text = normalize_code_for_speech(raw)
    if not text or not re.search(r"[A-Za-z0-9]", text):
        return ""
    return text[:_MAX_TTS_CHARS]


def preprocess_tts_text(raw: str) -> str:
    """Normalize code symbols and punctuation pauses for Pocket TTS synthesis."""
    clean = sanitize_tts_text(raw)
    if not clean:
        return ""
    clean = re.sub(r"\.{3,}|…", ". ", clean)
    clean = re.sub(r"\s*[—–]\s*", ", ", clean)
    clean = re.sub(r"\s*[:;]\s*", ", ", clean)
    return re.sub(r"\s+", " ", clean).strip()


def preprocess_kokoro_text(raw: str, *, use_pause_markers: bool = False) -> str:
    """Backward-compatible alias for preprocess_tts_text."""
    _ = use_pause_markers
    return preprocess_tts_text(raw)


_MODEL_LOCK = threading.Lock()
_TTS_MODEL: Any | None = None
_VOICE_STATES: dict[str, Any] = {}
_SYNTH_LOCK: asyncio.Lock | None = None


def _get_synth_lock() -> asyncio.Lock:
    global _SYNTH_LOCK
    if _SYNTH_LOCK is None:
        _SYNTH_LOCK = asyncio.Lock()
    return _SYNTH_LOCK


def get_pocket_tts_model() -> Any:
    """Return the process-wide lazy-loaded Pocket TTSModel singleton (thread-safe)."""
    global _TTS_MODEL
    if _TTS_MODEL is None:
        with _MODEL_LOCK:
            if _TTS_MODEL is None:
                try:
                    from pocket_tts import TTSModel

                    _TTS_MODEL = TTSModel.load_model()
                except Exception:
                    logger.exception("Failed to initialize Pocket TTSModel.load_model()")
                    raise
    return _TTS_MODEL


def get_voice_state(voice_name: str) -> Any:
    """Return the cached voice_state for a preset voice, encoding it once per voice (thread-safe)."""
    cached = _VOICE_STATES.get(voice_name)
    if cached is not None:
        return cached
    model = get_pocket_tts_model()
    with _MODEL_LOCK:
        cached = _VOICE_STATES.get(voice_name)
        if cached is None:
            try:
                cached = model.get_state_for_audio_prompt(voice_name)
            except Exception:
                logger.exception(
                    "Failed to load Pocket TTS voice state for preset '%s'", voice_name
                )
                raise
            _VOICE_STATES[voice_name] = cached
        return cached


def _to_float32_mono(waveform: Any) -> np.ndarray:
    """Convert a Pocket TTS torch.Tensor or numpy array into a contiguous 1D float32 array."""
    if hasattr(waveform, "detach"):
        arr = waveform.detach().cpu().numpy()
    else:
        arr = np.asarray(waveform)
    arr = np.asarray(arr, dtype=np.float32).squeeze()
    if arr.ndim > 1:
        arr = arr.reshape(-1)
    return arr


def _trim_silence(
    audio: np.ndarray,
    sample_rate: int,
    *,
    threshold: float = 0.008,
    pad_ms: int = 35,
) -> np.ndarray:
    """Trim excessive leading and trailing silence while preserving a short natural pad."""
    if audio.size == 0:
        return audio
    non_silent = np.flatnonzero(np.abs(audio) > threshold)
    if non_silent.size == 0:
        return audio
    pad = max(0, int(sample_rate * pad_ms / 1000))
    start = max(0, int(non_silent[0]) - pad)
    end = min(audio.size, int(non_silent[-1]) + 1 + pad)
    return audio[start:end]


def _encode_wav_bytes(audio: np.ndarray, sample_rate: int = _DEFAULT_SAMPLE_RATE) -> bytes:
    """Encode 1D float32 waveform in [-1, 1] as standard 16-bit PCM WAV bytes."""
    clipped = np.clip(audio, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def _synthesize_sync(clean_text: str, voice_name: str) -> bytes:
    model = get_pocket_tts_model()
    voice_state = get_voice_state(voice_name)
    waveform = model.generate_audio(voice_state, clean_text)
    audio = _to_float32_mono(waveform)
    if audio.size == 0:
        return b""
    sample_rate = int(getattr(model, "sample_rate", _DEFAULT_SAMPLE_RATE) or _DEFAULT_SAMPLE_RATE)
    trimmed = _trim_silence(audio, sample_rate)
    return _encode_wav_bytes(trimmed, sample_rate)


async def synthesize_speech_wav(
    text: str,
    persona: str | None = "study_buddy",
    *,
    timeout_sec: float = _TTS_TIMEOUT_SEC,
) -> bytes:
    """Synthesize spoken 16-bit PCM WAV bytes locally on CPU using Kyutai Pocket TTS."""
    clean_text = preprocess_tts_text(text)
    if not clean_text:
        return b""

    voice_name = resolve_voice_for_persona(persona)

    async def _run() -> bytes:
        async with _get_synth_lock():
            return await asyncio.to_thread(_synthesize_sync, clean_text, voice_name)

    return await asyncio.wait_for(_run(), timeout=timeout_sec)


async def prewarm_tts() -> None:
    """Best-effort startup pre-warm of Pocket TTS model and default voice state."""
    try:
        await synthesize_speech_wav("Ready.", persona="study_buddy", timeout_sec=120.0)
    except Exception:
        logger.exception("Pocket TTS startup pre-warm failed")


synthesize_speech = synthesize_speech_wav
prewarm_kokoro_tts = prewarm_tts
