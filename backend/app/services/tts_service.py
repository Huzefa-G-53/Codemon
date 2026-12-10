"""Local Kyutai Pocket TTS neural text-to-speech synthesis (CPU, single-worker queue, 24kHz PCM streaming & WAV)."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncGenerator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import importlib.util
import io
import logging
import os
import re
import threading
import time
from typing import Any
from uuid import uuid4
import wave

try:
    import numpy as np
except ImportError:  # pragma: no cover - optional TTS extra
    np = None  # type: ignore[assignment]

from app.services.domain_types import PersonaId

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

logger = logging.getLogger(__name__)


class TTSSynthesisError(RuntimeError):
    """Typed Pocket TTS error carrying an HTTP status, machine-readable code, and retryability."""

    def __init__(
        self,
        code: str,
        detail: str,
        *,
        http_status: int,
        retryable: bool,
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.http_status = http_status
        self.retryable = retryable

    def to_payload(self) -> dict[str, object]:
        return {
            "error_code": self.code,
            "detail": self.detail,
            "retryable": self.retryable,
        }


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

_PERSONA_ALIASES: dict[str, str] = {
    **PERSONA_POCKET_VOICES,
    "over_smart_rival": "javert",
}

PERSONA_NEURAL_VOICES: dict[PersonaId, NeuralVoiceProfile] = {
    persona: NeuralVoiceProfile(voice=voice)
    for persona, voice in PERSONA_POCKET_VOICES.items()
}

_DEFAULT_VOICE_NAME = PERSONA_POCKET_VOICES["study_buddy"]
_DEFAULT_SAMPLE_RATE = 24000
_TTS_TIMEOUT_SEC = 30.0
_INTER_CHUNK_TIMEOUT_SEC = 8.0
_MAX_TTS_CHARS = 2400
_COHERENT_TURN_MAX_CHARS = 650
_MAX_PENDING_QUEUE = 4

_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\uFE0F]+", flags=re.UNICODE
)


def resolve_voice_for_persona(persona: str | None) -> str:
    """Map a Mentor persona ID to its built-in Pocket TTS preset voice, with safe default."""
    if not persona:
        return _DEFAULT_VOICE_NAME
    return _PERSONA_ALIASES.get(persona.strip(), _DEFAULT_VOICE_NAME)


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

    # 5. Strip remaining Markdown formatting markers (preserve expressive punctuation: ..., —, --, :, !, ?)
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


_CONTROL_TAG_RE = re.compile(
    r"\[(?:curious|excited|encouraging|patient|reassuring|playfully\s+impressed|neutral|happy|sad|angry|pause|whisper|sigh)\]"
    r"|\((?:pause|beat|sigh|breath|laugh)\)"
    r"|</?(?:break|prosody|speak|emphasis|say-as)\b[^>]*>",
    re.IGNORECASE,
)


def prepare_speech_text(raw: str) -> str:
    """Normalize code tokens for speech, strip unsupported control tags, and preserve prosody punctuation (..., —, :, !, ?)."""
    stripped = _CONTROL_TAG_RE.sub(" ", raw or "")
    clean = sanitize_tts_text(stripped)
    if not clean:
        return ""
    clean = re.sub(r"\b(?:NULL|nullptr)\b", "null", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean


def split_into_coherent_turns(
    text: str,
    *,
    max_chars: int = _COHERENT_TURN_MAX_CHARS,
) -> list[str]:
    """Keep multi-sentence turns intact up to max_chars; only split at paragraph/sentence boundaries."""
    clean = prepare_speech_text(text)
    if not clean:
        return []
    if len(clean) <= max_chars:
        return [clean]

    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+|\n+", clean)
        if s.strip()
    ]
    turns: list[str] = []
    buf = ""
    for sent in sentences:
        if not buf:
            buf = sent
        elif len(buf) + 1 + len(sent) <= max_chars:
            buf = f"{buf} {sent}"
        else:
            turns.append(buf)
            buf = sent
    if buf:
        turns.append(buf)
    return turns


def preprocess_tts_text(raw: str) -> str:
    """Alias for prosody-preserving prepare_speech_text."""
    return prepare_speech_text(raw)


def preprocess_kokoro_text(raw: str, *, use_pause_markers: bool = False) -> str:
    """Backward-compatible alias for prepare_speech_text (Pocket TTS)."""
    _ = use_pause_markers
    return prepare_speech_text(raw)


# Dedicated single-worker CPU executor physically prevents concurrent Pocket TTS inferences
_TTS_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pocket-tts-worker")
_MODEL_LOCK = threading.Lock()
_STATE_LOCK = threading.Lock()

_TTS_MODEL: Any | None = None
_VOICE_STATES: dict[str, Any] = {}

_active_job_id: str | None = None
_active_session_id: str | None = None
_pending_queue_depth: int = 0
_cancelled_job_ids: set[str] = set()
_queued_jobs: dict[str, dict[str, Any]] = {}
_is_warming: bool = False
_readiness_state: str = "warming"
_verified_ready: bool = False
_total_completed: int = 0
_total_failed: int = 0
_total_cancelled: int = 0
_last_error_code: str | None = None
_last_error: str | None = None
_last_synth_ms: float | None = None
_last_ttfc_ms: float | None = None
_last_timings_ms: dict[str, float] | None = None
_synth_durations_ms: deque[float] = deque(maxlen=50)


def _cancel_job_locked(job_id: str, reason: str) -> None:
    """Mark a queued or active job cancelled under _STATE_LOCK."""
    _cancelled_job_ids.add(job_id)
    entry = _queued_jobs.get(job_id)
    if entry is not None:
        entry["cancel_reason"] = reason
        ev = entry.get("cancel_event")
        if ev is not None:
            ev.set()


def _supersede_session_jobs_locked(session_id: str | None) -> None:
    """Cancel any older queued or active jobs for the same client_session_id under _STATE_LOCK."""
    if not session_id:
        return
    for jid, entry in list(_queued_jobs.items()):
        if entry.get("session_id") == session_id:
            _cancel_job_locked(jid, "superseded_by_new_request")


def get_pocket_tts_model() -> Any:
    """Return the process-wide lazy-loaded Pocket TTSModel singleton (thread-safe)."""
    global _TTS_MODEL, _last_error
    if _TTS_MODEL is None:
        with _MODEL_LOCK:
            if _TTS_MODEL is None:
                try:
                    from pocket_tts import TTSModel
                    from app.core.config import settings

                    _TTS_MODEL = TTSModel.load_model(temp=settings.POCKET_TTS_TEMP)
                except Exception as exc:
                    _last_error = f"Model load failed: {exc}"
                    logger.exception("Failed to initialize Pocket TTSModel.load_model()")
                    raise TTSSynthesisError(
                        "TTS_UNAVAILABLE",
                        f"Pocket TTS model unavailable: {exc}",
                        http_status=503,
                        retryable=False,
                    ) from exc
    return _TTS_MODEL


def get_voice_state(
    voice_name: str,
    *,
    prompt_override: str | None = None,
) -> Any:
    """Return the cached voice_state for a preset voice or reference WAV path, encoding once per key (thread-safe)."""
    global _last_error
    cached = _VOICE_STATES.get(voice_name)
    if cached is not None:
        return cached
    model = get_pocket_tts_model()
    prompt_arg = prompt_override or voice_name
    with _MODEL_LOCK:
        cached = _VOICE_STATES.get(voice_name)
        if cached is None:
            try:
                cached = model.get_state_for_audio_prompt(prompt_arg)
            except Exception as exc:
                _last_error = f"Voice state load failed ({voice_name}): {exc}"
                logger.exception(
                    "Failed to load Pocket TTS voice state for '%s' (prompt=%s)",
                    voice_name,
                    prompt_arg,
                )
                raise TTSSynthesisError(
                    "TTS_UNAVAILABLE",
                    f"Pocket TTS voice '{voice_name}' unavailable: {exc}",
                    http_status=503,
                    retryable=False,
                ) from exc
            _VOICE_STATES[voice_name] = cached
        return cached


def _validate_and_encode_pcm16(raw_chunk: Any, sample_rate: int) -> tuple[np.ndarray, bytes]:
    """Validate 24kHz mono finite waveform and encode as even-length little-endian int16 PCM."""
    if sample_rate != _DEFAULT_SAMPLE_RATE:
        raise TTSSynthesisError(
            "INVALID_AUDIO_ENCODING",
            f"Unsupported TTS sample rate {sample_rate} Hz (expected {_DEFAULT_SAMPLE_RATE} Hz).",
            http_status=502,
            retryable=False,
        )
    if hasattr(raw_chunk, "detach"):
        arr = raw_chunk.detach().cpu().numpy()
    else:
        arr = np.asarray(raw_chunk)
    arr = np.asarray(arr, dtype=np.float32).squeeze()
    if arr.ndim != 1:
        raise TTSSynthesisError(
            "INVALID_AUDIO_ENCODING",
            f"Expected mono 1D waveform, got shape {arr.shape}.",
            http_status=502,
            retryable=False,
        )
    if arr.size == 0 or not bool(np.all(np.isfinite(arr))):
        raise TTSSynthesisError(
            "INVALID_AUDIO_ENCODING",
            "Pocket TTS produced empty or non-finite audio samples.",
            http_status=502,
            retryable=True,
        )
    pcm_bytes = _float32_to_pcm16le(arr)
    if not pcm_bytes or (len(pcm_bytes) % 2) != 0:
        raise TTSSynthesisError(
            "INVALID_AUDIO_ENCODING",
            "Encoded PCM16LE chunk has invalid byte length.",
            http_status=502,
            retryable=False,
        )
    return arr, pcm_bytes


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


def _float32_to_pcm16le(audio: np.ndarray) -> bytes:
    """Clip float32 samples to [-1, 1] and pack as 16-bit signed little-endian PCM bytes."""
    clipped = np.clip(audio, -1.0, 1.0)
    return (clipped * 32767.0).astype("<i2").tobytes()


def _trim_silence(
    audio: np.ndarray,
    sample_rate: int,
    *,
    threshold: float = 0.008,
    pad_ms: int = 35,
) -> np.ndarray:
    """Trim excessive leading and trailing silence for batch WAV clips only."""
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
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(_float32_to_pcm16le(audio))
    return buf.getvalue()


def _synthesize_sync(
    clean_text: str,
    voice_name: str,
    prompt_override: str | None = None,
) -> tuple[bytes, float]:
    """Run batch Pocket TTS synthesis on CPU, validate waveform & WAV header, and return (wav_bytes, audio_duration_ms)."""
    model = get_pocket_tts_model()
    voice_state = get_voice_state(voice_name, prompt_override=prompt_override)
    waveform = model.generate_audio(voice_state, clean_text)
    audio = _to_float32_mono(waveform)
    if (
        audio.size == 0
        or not bool(np.all(np.isfinite(audio)))
        or float(np.max(np.abs(audio))) <= 1e-6
    ):
        raise TTSSynthesisError(
            "EMPTY_AUDIO",
            "Pocket TTS produced empty or silent audio waveform.",
            http_status=502,
            retryable=True,
        )
    sample_rate = int(getattr(model, "sample_rate", _DEFAULT_SAMPLE_RATE) or _DEFAULT_SAMPLE_RATE)
    trimmed = _trim_silence(audio, sample_rate)
    wav_bytes = _encode_wav_bytes(trimmed, sample_rate)
    if len(wav_bytes) <= 44 or wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
        raise TTSSynthesisError(
            "EMPTY_AUDIO",
            "Pocket TTS produced invalid WAV bytes.",
            http_status=502,
            retryable=True,
        )
    audio_duration_ms = (trimmed.size / sample_rate) * 1000.0
    return wav_bytes, audio_duration_ms


def _run_worker_job(
    job_id: str,
    clean_text: str,
    voice_name: str,
    persona: str,
    enqueued_at: float,
    prompt_override: str | None = None,
) -> tuple[bytes, float]:
    """Execute one batch Pocket TTS job inside the dedicated single-worker executor."""
    global _active_job_id, _pending_queue_depth, _last_error, _last_synth_ms

    with _STATE_LOCK:
        _pending_queue_depth = max(0, _pending_queue_depth - 1)
        if job_id in _cancelled_job_ids:
            _cancelled_job_ids.discard(job_id)
            logger.info(
                "tts_request job_id=%s persona=%s char_len=%d queue_wait_ms=%.1f synth_ms=0.0 audio_duration_ms=0.0 rtf=0.000 status=cancelled_in_queue",
                job_id,
                persona,
                len(clean_text),
                (time.perf_counter() - enqueued_at) * 1000.0,
            )
            raise TTSSynthesisError(
                "TTS_TIMEOUT",
                "TTS job was cancelled before execution.",
                http_status=504,
                retryable=True,
            )
        _active_job_id = job_id

    queue_wait_ms = (time.perf_counter() - enqueued_at) * 1000.0
    synth_start = time.perf_counter()
    try:
        wav_bytes, audio_duration_ms = _synthesize_sync(
            clean_text, voice_name, prompt_override=prompt_override
        )
        synth_ms = (time.perf_counter() - synth_start) * 1000.0
        rtf = (synth_ms / audio_duration_ms) if audio_duration_ms > 0 else 0.0
        with _STATE_LOCK:
            _last_error = None
            _last_synth_ms = round(synth_ms, 2)
            _synth_durations_ms.append(synth_ms)
        logger.info(
            "tts_request job_id=%s persona=%s char_len=%d queue_wait_ms=%.1f synth_ms=%.1f audio_duration_ms=%.1f rtf=%.3f status=ok",
            job_id,
            persona,
            len(clean_text),
            queue_wait_ms,
            synth_ms,
            audio_duration_ms,
            rtf,
        )
        return wav_bytes, synth_ms
    except TTSSynthesisError as exc:
        synth_ms = (time.perf_counter() - synth_start) * 1000.0
        with _STATE_LOCK:
            _last_error = f"{exc.code}: {exc.detail}"
        logger.warning(
            "tts_request job_id=%s persona=%s char_len=%d queue_wait_ms=%.1f synth_ms=%.1f audio_duration_ms=0.0 rtf=0.000 status=%s",
            job_id,
            persona,
            len(clean_text),
            queue_wait_ms,
            synth_ms,
            exc.code,
        )
        raise
    except Exception as exc:
        synth_ms = (time.perf_counter() - synth_start) * 1000.0
        with _STATE_LOCK:
            _last_error = str(exc)
        logger.exception(
            "tts_request job_id=%s persona=%s char_len=%d queue_wait_ms=%.1f synth_ms=%.1f audio_duration_ms=0.0 rtf=0.000 status=error",
            job_id,
            persona,
            len(clean_text),
            queue_wait_ms,
            synth_ms,
        )
        raise TTSSynthesisError(
            "TTS_UNAVAILABLE",
            f"Pocket TTS synthesis error: {exc}",
            http_status=503,
            retryable=False,
        ) from exc
    finally:
        with _STATE_LOCK:
            if _active_job_id == job_id:
                _active_job_id = None
            _cancelled_job_ids.discard(job_id)


async def synthesize_speech_wav(
    text: str,
    persona: str | None = "study_buddy",
    *,
    timeout_sec: float = _TTS_TIMEOUT_SEC,
    voice_cache_key: str | None = None,
    voice_prompt_override: str | None = None,
) -> bytes:
    """Synthesize spoken 16-bit PCM WAV bytes on the dedicated single-worker Pocket TTS queue."""
    global _pending_queue_depth, _last_error

    clean_text = prepare_speech_text(text)
    if not clean_text:
        raise TTSSynthesisError(
            "INVALID_SPEECH_TEXT",
            "Speech text is empty or contains no speakable characters.",
            http_status=422,
            retryable=False,
        )

    voice_name = voice_cache_key or resolve_voice_for_persona(persona)
    persona_label = (persona or "study_buddy").strip() or "study_buddy"
    job_id = uuid4().hex[:10]
    enqueued_at = time.perf_counter()

    with _STATE_LOCK:
        if _is_warming and _TTS_MODEL is None:
            raise TTSSynthesisError(
                "TTS_WARMING_UP",
                "Voice engine is still warming up. Please retry in a moment.",
                http_status=503,
                retryable=True,
            )
        if _pending_queue_depth >= _MAX_PENDING_QUEUE:
            raise TTSSynthesisError(
                "TTS_BUSY",
                "Voice engine is busy processing earlier sentences. Retry shortly.",
                http_status=503,
                retryable=True,
            )
        _pending_queue_depth += 1

    loop = asyncio.get_running_loop()
    fut = loop.run_in_executor(
        _TTS_EXECUTOR,
        _run_worker_job,
        job_id,
        clean_text,
        voice_name,
        persona_label,
        enqueued_at,
        voice_prompt_override,
    )
    try:
        wav_bytes, _ = await asyncio.wait_for(asyncio.shield(fut), timeout=timeout_sec)
        return wav_bytes
    except (TimeoutError, asyncio.TimeoutError) as exc:
        with _STATE_LOCK:
            _cancelled_job_ids.add(job_id)
            _last_error = f"TTS_TIMEOUT: exceeded {timeout_sec:.1f}s"
        logger.warning(
            "tts_request job_id=%s persona=%s char_len=%d queue_wait_ms=%.1f synth_ms=0.0 audio_duration_ms=0.0 rtf=0.000 status=TTS_TIMEOUT",
            job_id,
            persona_label,
            len(clean_text),
            (time.perf_counter() - enqueued_at) * 1000.0,
        )
        raise TTSSynthesisError(
            "TTS_TIMEOUT",
            f"Voice synthesis timed out after {int(timeout_sec)}s.",
            http_status=504,
            retryable=True,
        ) from exc
    except asyncio.CancelledError:
        with _STATE_LOCK:
            _cancelled_job_ids.add(job_id)
        raise


def _push_stream_item(
    loop: asyncio.AbstractEventLoop,
    queue: asyncio.Queue[bytes | Exception | None],
    item: bytes | Exception | None,
    cancel_event: threading.Event,
) -> bool:
    """Thread-safe push into asyncio.Queue with backpressure while respecting cancel_event."""
    if loop.is_closed():
        return False
    if item is None or isinstance(item, Exception):
        def _put_terminal() -> None:
            try:
                queue.put_nowait(item)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                    queue.put_nowait(item)
                except Exception:
                    pass

        loop.call_soon_threadsafe(_put_terminal)
        return True

    fut = asyncio.run_coroutine_threadsafe(queue.put(item), loop)
    while not fut.done():
        if cancel_event.is_set() or loop.is_closed():
            fut.cancel()
            return False
        time.sleep(0.01)
    try:
        fut.result()
        return True
    except Exception:
        return False


def _stream_audio_iter(model: Any, voice_state: Any, turn_text: str, cancel_event: threading.Event):
    """Call model.generate_audio_stream with stop=cancel_event if supported, else without."""
    stream_fn = getattr(model, "generate_audio_stream", None)
    if callable(stream_fn):
        try:
            return stream_fn(voice_state, turn_text, stop=cancel_event)
        except TypeError:
            return stream_fn(voice_state, turn_text)
    return iter([model.generate_audio(voice_state, turn_text)])


def _run_stream_worker_job(
    job_id: str,
    turns: list[str],
    voice_name: str,
    persona: str,
    enqueued_at: float,
    loop: asyncio.AbstractEventLoop,
    queue: asyncio.Queue[bytes | Exception | None],
    cancel_event: threading.Event,
    prompt_override: str | None = None,
    *,
    request_id: str | None = None,
    session_id: str | None = None,
) -> None:
    """Execute one cooperative streaming Pocket TTS job inside the single-worker executor."""
    global _active_job_id, _active_session_id, _pending_queue_depth
    global _last_error_code, _last_error, _last_synth_ms, _last_ttfc_ms, _last_timings_ms
    global _total_completed, _total_failed, _total_cancelled

    req_id = request_id or job_id
    cancel_reason: str | None = None
    with _STATE_LOCK:
        _pending_queue_depth = max(0, _pending_queue_depth - 1)
        entry = _queued_jobs.get(job_id)
        if entry is not None:
            cancel_reason = entry.get("cancel_reason")
        if cancel_event.is_set() or job_id in _cancelled_job_ids:
            _cancelled_job_ids.discard(job_id)
            _queued_jobs.pop(job_id, None)
            _total_cancelled += 1
            logger.info(
                "tts_stream request_id=%s job_id=%s persona=%s voice=%s outcome=cancelled error_code=TTS_CANCELLED cancel_reason=%s queue_wait_ms=%.1f ttfc_ms=0.0 total_synth_ms=0.0 audio_duration_ms=0.0 rtf=0.000 chunks_sent=0 queue_depth=%d",
                req_id,
                job_id,
                persona,
                voice_name,
                cancel_reason or "cancelled_in_queue",
                (time.perf_counter() - enqueued_at) * 1000.0,
                _pending_queue_depth,
            )
            _push_stream_item(loop, queue, None, cancel_event)
            return
        _active_job_id = job_id
        _active_session_id = session_id

    queue_wait_ms = (time.perf_counter() - enqueued_at) * 1000.0
    synth_start = time.perf_counter()
    first_chunk_ms: float | None = None
    total_samples = 0
    chunks_sent = 0
    total_chars = sum(len(t) for t in turns)
    sample_rate = _DEFAULT_SAMPLE_RATE
    non_zero_seen = False

    try:
        model = get_pocket_tts_model()
        sample_rate = int(getattr(model, "sample_rate", _DEFAULT_SAMPLE_RATE) or _DEFAULT_SAMPLE_RATE)
        voice_state = get_voice_state(voice_name, prompt_override=prompt_override)

        for turn_text in turns:
            if cancel_event.is_set():
                break
            for raw_chunk in _stream_audio_iter(model, voice_state, turn_text, cancel_event):
                if cancel_event.is_set():
                    break
                audio, pcm_bytes = _validate_and_encode_pcm16(raw_chunk, sample_rate)
                if float(np.max(np.abs(audio))) > 1e-6:
                    non_zero_seen = True
                if first_chunk_ms is None:
                    first_chunk_ms = (time.perf_counter() - synth_start) * 1000.0
                total_samples += audio.size
                chunks_sent += 1
                if not _push_stream_item(loop, queue, pcm_bytes, cancel_event):
                    break
                if cancel_event.is_set():
                    break

        if not cancel_event.is_set() and (total_samples == 0 or not non_zero_seen):
            raise TTSSynthesisError(
                "EMPTY_AUDIO",
                "Pocket TTS stream produced zero or silent audio samples.",
                http_status=502,
                retryable=True,
            )

        total_synth_ms = (time.perf_counter() - synth_start) * 1000.0
        audio_duration_ms = (total_samples / sample_rate) * 1000.0 if sample_rate else 0.0
        rtf = (total_synth_ms / audio_duration_ms) if audio_duration_ms > 0 else 0.0
        was_cancelled = cancel_event.is_set()

        with _STATE_LOCK:
            entry = _queued_jobs.get(job_id)
            if entry is not None:
                cancel_reason = entry.get("cancel_reason") or cancel_reason
            if was_cancelled:
                _total_cancelled += 1
            else:
                _total_completed += 1
                _last_error_code = None
                _last_error = None
                _last_synth_ms = round(total_synth_ms, 2)
                _last_ttfc_ms = round(first_chunk_ms, 2) if first_chunk_ms is not None else None
                _last_timings_ms = {
                    "queue_wait": round(queue_wait_ms, 2),
                    "ttfc": round(first_chunk_ms or 0.0, 2),
                    "total_synth": round(total_synth_ms, 2),
                    "rtf": round(rtf, 3),
                }
                _synth_durations_ms.append(total_synth_ms)
            q_depth = _pending_queue_depth

        logger.info(
            "tts_stream request_id=%s job_id=%s persona=%s voice=%s char_len=%d turns=%d outcome=%s error_code=%s cancel_reason=%s queue_wait_ms=%.1f ttfc_ms=%.1f total_synth_ms=%.1f audio_duration_ms=%.1f rtf=%.3f chunks_sent=%d queue_depth=%d",
            req_id,
            job_id,
            persona,
            voice_name,
            total_chars,
            len(turns),
            "cancelled" if was_cancelled else "ok",
            "TTS_CANCELLED" if was_cancelled else "none",
            cancel_reason or "none",
            queue_wait_ms,
            first_chunk_ms or 0.0,
            total_synth_ms,
            audio_duration_ms,
            rtf,
            chunks_sent,
            q_depth,
        )
        _push_stream_item(loop, queue, None, cancel_event)
    except TTSSynthesisError as exc:
        with _STATE_LOCK:
            _total_failed += 1
            _last_error_code = exc.code
            _last_error = f"{exc.code}: {exc.detail}"
            q_depth = _pending_queue_depth
        logger.warning(
            "tts_stream request_id=%s job_id=%s persona=%s voice=%s char_len=%d outcome=error error_code=%s cancel_reason=none queue_wait_ms=%.1f ttfc_ms=%.1f total_synth_ms=%.1f audio_duration_ms=0.0 rtf=0.000 chunks_sent=%d queue_depth=%d",
            req_id,
            job_id,
            persona,
            voice_name,
            total_chars,
            exc.code,
            queue_wait_ms,
            first_chunk_ms or 0.0,
            (time.perf_counter() - synth_start) * 1000.0,
            chunks_sent,
            q_depth,
        )
        _push_stream_item(loop, queue, exc, cancel_event)
    except Exception as exc:
        with _STATE_LOCK:
            _total_failed += 1
            _last_error_code = "TTS_MIDSTREAM_ERROR" if chunks_sent > 0 else "TTS_UNAVAILABLE"
            _last_error = str(exc)
            q_depth = _pending_queue_depth
        logger.exception(
            "tts_stream request_id=%s job_id=%s persona=%s voice=%s char_len=%d outcome=error error_code=%s chunks_sent=%d queue_depth=%d",
            req_id,
            job_id,
            persona,
            voice_name,
            total_chars,
            _last_error_code,
            chunks_sent,
            q_depth,
        )
        _push_stream_item(
            loop,
            queue,
            TTSSynthesisError(
                _last_error_code,
                f"Pocket TTS stream error: {exc}",
                http_status=503,
                retryable=True,
            ),
            cancel_event,
        )
    finally:
        with _STATE_LOCK:
            if _active_job_id == job_id:
                _active_job_id = None
                _active_session_id = None
            _cancelled_job_ids.discard(job_id)
            _queued_jobs.pop(job_id, None)


async def stream_speech_pcm(
    text: str,
    persona: str | None = "study_buddy",
    *,
    inter_chunk_timeout_sec: float | None = None,
    first_chunk_timeout_sec: float | None = None,
    queue_wait_timeout_sec: float | None = None,
    cancel_event: threading.Event | None = None,
    voice_cache_key: str | None = None,
    voice_prompt_override: str | None = None,
    client_session_id: str | None = None,
    request_id: str | None = None,
) -> AsyncGenerator[bytes, None]:
    """Stream raw 24,000 Hz 16-bit mono little-endian PCM chunks from the single-worker Pocket TTS queue."""
    global _pending_queue_depth, _last_error, _last_error_code

    from app.core.config import settings

    turns = split_into_coherent_turns(text, max_chars=_COHERENT_TURN_MAX_CHARS)
    if not turns:
        raise TTSSynthesisError(
            "INVALID_SPEECH_TEXT",
            "Speech text is empty or contains no speakable characters.",
            http_status=422,
            retryable=False,
        )

    q_timeout = queue_wait_timeout_sec if queue_wait_timeout_sec is not None else settings.TTS_QUEUE_WAIT_TIMEOUT_S
    fc_timeout = first_chunk_timeout_sec if first_chunk_timeout_sec is not None else settings.TTS_FIRST_CHUNK_TIMEOUT_S
    ic_timeout = inter_chunk_timeout_sec if inter_chunk_timeout_sec is not None else settings.TTS_INTER_CHUNK_TIMEOUT_S

    voice_name = voice_cache_key or resolve_voice_for_persona(persona)
    persona_label = (persona or "study_buddy").strip() or "study_buddy"
    job_id = uuid4().hex[:10]
    req_id = request_id or job_id
    enqueued_at = time.perf_counter()
    ev = cancel_event if cancel_event is not None else threading.Event()

    with _STATE_LOCK:
        _supersede_session_jobs_locked(client_session_id)
        if _is_warming and _TTS_MODEL is None:
            raise TTSSynthesisError(
                "TTS_WARMING_UP",
                "Voice engine is still warming up. Please retry in a moment.",
                http_status=503,
                retryable=True,
            )
        if _pending_queue_depth >= _MAX_PENDING_QUEUE:
            raise TTSSynthesisError(
                "TTS_BUSY",
                "Voice engine is busy processing earlier turns. Retry shortly.",
                http_status=503,
                retryable=True,
            )
        _pending_queue_depth += 1
        _queued_jobs[job_id] = {
            "session_id": client_session_id,
            "cancel_event": ev,
            "cancel_reason": None,
            "enqueued_at": enqueued_at,
        }

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[bytes | Exception | None] = asyncio.Queue(maxsize=32)
    _TTS_EXECUTOR.submit(
        _run_stream_worker_job,
        job_id,
        turns,
        voice_name,
        persona_label,
        enqueued_at,
        loop,
        queue,
        ev,
        voice_prompt_override,
        request_id=req_id,
        session_id=client_session_id,
    )

    chunks_yielded = 0
    try:
        while True:
            if chunks_yielded == 0:
                with _STATE_LOCK:
                    in_queue = _active_job_id is not None and _active_job_id != job_id
                wait_timeout = q_timeout if in_queue else fc_timeout
            else:
                wait_timeout = ic_timeout

            try:
                item = await asyncio.wait_for(queue.get(), timeout=wait_timeout)
            except (TimeoutError, asyncio.TimeoutError) as exc:
                if chunks_yielded == 0:
                    with _STATE_LOCK:
                        still_queued = _active_job_id is not None and _active_job_id != job_id
                        reason = "queue_wait_timeout" if still_queued else "first_chunk_timeout"
                        code = "TTS_QUEUE_TIMEOUT" if still_queued else "TTS_FIRST_CHUNK_TIMEOUT"
                        _cancel_job_locked(job_id, reason)
                        _last_error_code = code
                        _last_error = f"{code}: exceeded {wait_timeout:.1f}s"
                    raise TTSSynthesisError(
                        code,
                        f"Voice stream timed out waiting ({wait_timeout:.1f}s).",
                        http_status=504,
                        retryable=True,
                    ) from exc
                with _STATE_LOCK:
                    _cancel_job_locked(job_id, "inter_chunk_timeout")
                    _last_error_code = "TTS_MIDSTREAM_TIMEOUT"
                    _last_error = f"TTS_MIDSTREAM_TIMEOUT: no PCM chunk for {wait_timeout:.1f}s"
                raise TTSSynthesisError(
                    "TTS_MIDSTREAM_TIMEOUT",
                    f"Voice stream stalled mid-turn ({wait_timeout:.1f}s).",
                    http_status=504,
                    retryable=True,
                ) from exc

            if item is None:
                return
            if isinstance(item, Exception):
                if chunks_yielded == 0:
                    raise item
                if isinstance(item, TTSSynthesisError):
                    raise TTSSynthesisError(
                        "TTS_MIDSTREAM_ERROR" if item.code == "TTS_UNAVAILABLE" else item.code,
                        item.detail,
                        http_status=item.http_status,
                        retryable=item.retryable,
                    ) from item
                raise TTSSynthesisError(
                    "TTS_MIDSTREAM_ERROR",
                    str(item),
                    http_status=502,
                    retryable=True,
                ) from item
            chunks_yielded += 1
            yield item
    finally:
        with _STATE_LOCK:
            entry = _queued_jobs.get(job_id)
            if entry is not None and not entry.get("cancel_reason"):
                _cancel_job_locked(job_id, "client_disconnect")
            else:
                ev.set()
                _cancelled_job_ids.add(job_id)


def get_tts_health() -> dict[str, object]:
    """Return read-only, non-blocking Pocket TTS readiness, voice state, queue depth, and latency telemetry."""
    from app.core.config import settings

    with _STATE_LOCK:
        active_job_id = _active_job_id
        active_jobs = 1 if active_job_id is not None else 0
        queue_depth = _pending_queue_depth
        last_error_code = _last_error_code
        last_error = _last_error
        last_synth_ms = _last_synth_ms
        last_ttfc_ms = _last_ttfc_ms
        last_timings_ms = dict(_last_timings_ms) if _last_timings_ms else None
        avg_synth_ms = (
            round(sum(_synth_durations_ms) / len(_synth_durations_ms), 2)
            if _synth_durations_ms
            else None
        )
        warming = _is_warming
        verified_ready = _verified_ready
        readiness_state = _readiness_state
        total_completed = _total_completed
        total_failed = _total_failed
        total_cancelled = _total_cancelled

    loaded_voices = sorted(_VOICE_STATES.keys())
    if _TTS_MODEL is not None and verified_ready:
        status_str = "ready"
    elif warming:
        status_str = "warming"
    elif last_error or readiness_state == "error":
        status_str = "error"
    elif _TTS_MODEL is not None:
        status_str = "ready"
    else:
        status_str = "warming"

    voice_cloning_supported = bool(getattr(_TTS_MODEL, "has_voice_cloning", False)) if _TTS_MODEL is not None else False
    has_ref_wav = any(k.endswith(("_patient", "_excited", "_curious", "_reassuring", "_encouraging")) for k in loaded_voices)
    if has_ref_wav and voice_cloning_supported:
        conditioning_mode = "reference_wav"
    elif abs(float(settings.POCKET_TTS_TEMP) - 0.3) > 1e-6:
        conditioning_mode = "preset_tuned"
    else:
        conditioning_mode = "preset_default"

    return {
        "status": status_str,
        "verified_ready": verified_ready,
        "engine": "pocket_tts",
        "sample_rate": _DEFAULT_SAMPLE_RATE,
        "active_provider": settings.TTS_PROVIDER,
        "cloud_fallback_enabled": settings.TTS_CLOUD_FALLBACK_TO_LOCAL,
        "conditioning_mode": conditioning_mode,
        "voice_cloning_supported": voice_cloning_supported,
        "pocket_tts_temp": settings.POCKET_TTS_TEMP,
        "loaded_voices": loaded_voices,
        "active_job_id": active_job_id,
        "active_jobs": active_jobs,
        "queue_depth": queue_depth,
        "total_completed": total_completed,
        "total_failed": total_failed,
        "total_cancelled": total_cancelled,
        "last_error_code": last_error_code,
        "last_error": last_error,
        "last_synth_ms": last_synth_ms,
        "last_ttfc_ms": last_ttfc_ms,
        "last_timings_ms": last_timings_ms,
        "avg_synth_ms": avg_synth_ms,
    }


def _prewarm_sync() -> None:
    """Load model, verify 24kHz sample rate, pre-encode all 4 voices, and run canary synthesis."""
    model = get_pocket_tts_model()
    sr = int(getattr(model, "sample_rate", _DEFAULT_SAMPLE_RATE) or _DEFAULT_SAMPLE_RATE)
    if sr != _DEFAULT_SAMPLE_RATE:
        raise TTSSynthesisError(
            "INVALID_AUDIO_ENCODING",
            f"Pocket TTS sample_rate {sr} != {_DEFAULT_SAMPLE_RATE}",
            http_status=503,
            retryable=False,
        )
    for voice in PERSONA_POCKET_VOICES.values():
        get_voice_state(voice)
    wav_bytes, dur_ms = _synthesize_sync("Ready.", _DEFAULT_VOICE_NAME)
    if len(wav_bytes) <= 44 or dur_ms <= 0.0:
        raise TTSSynthesisError(
            "EMPTY_AUDIO",
            "Startup canary synthesis produced empty audio.",
            http_status=503,
            retryable=False,
        )


async def prewarm_tts() -> None:
    """Startup pre-warm of Pocket TTS model, all 4 preset voices, and canary synthesis."""
    global _is_warming, _verified_ready, _readiness_state, _last_error, _last_error_code
    from app.core.config import settings

    if np is None or importlib.util.find_spec("pocket_tts") is None:
        with _STATE_LOCK:
            _is_warming = False
            _verified_ready = False
            _readiness_state = "unavailable"
            _last_error_code = "TTS_UNAVAILABLE"
            _last_error = "Optional pocket-tts stack not installed."
        logger.warning("Pocket TTS optional dependency not installed; voice synthesis disabled.")
        return

    with _STATE_LOCK:
        _is_warming = True
        _verified_ready = False
        _readiness_state = "warming"
    try:
        loop = asyncio.get_running_loop()
        await asyncio.wait_for(
            loop.run_in_executor(_TTS_EXECUTOR, _prewarm_sync),
            timeout=settings.TTS_INIT_TIMEOUT_S,
        )
        with _STATE_LOCK:
            _verified_ready = True
            _readiness_state = "ready"
            _last_error = None
            _last_error_code = None
    except Exception as exc:
        logger.exception("Pocket TTS startup pre-warm canary failed")
        with _STATE_LOCK:
            _verified_ready = False
            _readiness_state = "error"
            _last_error_code = getattr(exc, "code", "TTS_UNAVAILABLE")
            _last_error = f"Prewarm failed: {exc}"
    finally:
        with _STATE_LOCK:
            _is_warming = False


synthesize_speech = synthesize_speech_wav
prewarm_kokoro_tts = prewarm_tts
