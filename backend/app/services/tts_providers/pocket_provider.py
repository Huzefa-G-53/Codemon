"""Default local Kyutai Pocket TTS provider with optional emotion-conditioned reference clips."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
import threading

from app.services import tts_service
from app.services.tts_providers.base import BaseTTSProvider

_VOICES_ASSETS_DIR = Path(__file__).resolve().parents[3] / "assets" / "voices"


def _normalize_persona_key(persona: str | None) -> str:
    p = (persona or "study_buddy").strip().lower()
    if p == "oversmart_rival":
        return "over_smart_rival"
    return p or "study_buddy"


def resolve_pocket_voice_prompt(
    persona: str | None,
    emotion: str | None = None,
    *,
    assets_dir: Path = _VOICES_ASSETS_DIR,
) -> tuple[str, str]:
    """Return (cache_key, audio_prompt_arg) preferring assets/voices/{persona}_{emotion}.wav if present."""
    norm_persona = _normalize_persona_key(persona)
    norm_emotion = (emotion or "").strip().lower()
    if norm_emotion:
        for candidate_persona in (norm_persona, (persona or "").strip().lower()):
            if not candidate_persona:
                continue
            clip_path = assets_dir / f"{candidate_persona}_{norm_emotion}.wav"
            if clip_path.is_file():
                return f"{candidate_persona}_{norm_emotion}", str(clip_path)
    preset = tts_service.resolve_voice_for_persona(persona)
    return preset, preset


def shape_text_for_prosody(text: str, emotion: str, pace: str) -> str:
    """Apply light, natural punctuation shaping without flattening expressive ellipses or dashes."""
    cleaned = tts_service.prepare_speech_text(text)
    if not cleaned:
        return ""
    if (pace == "slightly_slow" or emotion == "patient") and "..." not in cleaned:
        # Preserve gentle cadence after first sentence break for patient breakdowns
        cleaned = cleaned.replace(". ", "... ", 1)
    return cleaned


class PocketTTSProvider(BaseTTSProvider):
    """Local CPU Kyutai Pocket TTS provider (default)."""

    provider_name = "pocket_tts"

    def __init__(self, *, assets_dir: Path = _VOICES_ASSETS_DIR) -> None:
        self._assets_dir = assets_dir

    def _resolve_prompt(self, persona: str, emotion: str) -> tuple[str, str]:
        return resolve_pocket_voice_prompt(
            persona, emotion, assets_dir=self._assets_dir
        )

    async def stream_pcm_24khz(
        self,
        text: str,
        persona: str,
        emotion: str,
        pace: str,
        cancel_event: threading.Event,
        *,
        client_session_id: str | None = None,
        request_id: str | None = None,
    ) -> AsyncIterator[bytes]:
        shaped = shape_text_for_prosody(text, emotion, pace)
        cache_key, prompt_arg = self._resolve_prompt(persona, emotion)
        async for chunk in tts_service.stream_speech_pcm(
            shaped,
            persona=persona,
            cancel_event=cancel_event,
            voice_cache_key=cache_key,
            voice_prompt_override=prompt_arg,
            client_session_id=client_session_id,
            request_id=request_id,
        ):
            yield chunk

    async def synthesize_wav(
        self,
        text: str,
        persona: str,
        emotion: str,
        pace: str,
    ) -> bytes:
        shaped = shape_text_for_prosody(text, emotion, pace)
        cache_key, prompt_arg = self._resolve_prompt(persona, emotion)
        return await tts_service.synthesize_speech_wav(
            shaped,
            persona=persona,
            voice_cache_key=cache_key,
            voice_prompt_override=prompt_arg,
        )

    def health(self) -> dict[str, object]:
        return tts_service.get_tts_health()
