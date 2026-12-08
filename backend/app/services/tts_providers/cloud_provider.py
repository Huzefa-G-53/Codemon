"""Optional expressive cloud TTS provider (ElevenLabs 24kHz PCM) with automatic local Pocket TTS failover."""

from __future__ import annotations

from collections.abc import AsyncIterator
import logging
import threading

import httpx
import numpy as np

from app.core.config import Settings, settings as default_settings
from app.services import tts_service
from app.services.tts_providers.base import BaseTTSProvider
from app.services.tts_providers.pocket_provider import PocketTTSProvider

logger = logging.getLogger(__name__)

_EMOTION_VOICE_SETTINGS: dict[str, dict[str, float]] = {
    "patient": {"stability": 0.72, "similarity_boost": 0.75, "style": 0.25},
    "reassuring": {"stability": 0.65, "similarity_boost": 0.75, "style": 0.35},
    "curious": {"stability": 0.48, "similarity_boost": 0.75, "style": 0.45},
    "encouraging": {"stability": 0.52, "similarity_boost": 0.75, "style": 0.45},
    "excited": {"stability": 0.38, "similarity_boost": 0.75, "style": 0.65},
    "playfully_impressed": {"stability": 0.42, "similarity_boost": 0.75, "style": 0.60},
}

_DELIVERY_TAGS: dict[str, str] = {
    "curious": "[curious]",
    "excited": "[excited]",
    "encouraging": "[encouraging]",
    "patient": "[patient]",
    "reassuring": "[reassuring]",
    "playfully_impressed": "[playfully impressed]",
}


class ExpressiveCloudTTSProvider(BaseTTSProvider):
    """ElevenLabs 24kHz PCM streaming provider with transparent Pocket TTS local failover."""

    provider_name = "elevenlabs"

    def __init__(
        self,
        *,
        cfg: Settings | None = None,
        fallback_provider: PocketTTSProvider | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._cfg = cfg or default_settings
        self._fallback = fallback_provider or PocketTTSProvider()
        self._http_client = http_client

    def _voice_id_for(self, persona: str) -> str:
        voice_map = self._cfg.ELEVENLABS_VOICE_MAP or {}
        key = (persona or "study_buddy").strip().lower()
        return voice_map.get(key) or voice_map.get("study_buddy") or "EXAVITQu4vr4xnSDxMaL"

    def _format_expressive_text(self, text: str, emotion: str, pace: str) -> str:
        _ = pace
        clean = tts_service.prepare_speech_text(text)
        tag = _DELIVERY_TAGS.get((emotion or "").strip().lower(), "")
        return f"{tag} {clean}".strip() if tag and clean else clean

    async def _stream_cloud_pcm(
        self,
        text: str,
        persona: str,
        emotion: str,
        pace: str,
        cancel_event: threading.Event,
    ) -> AsyncIterator[bytes]:
        api_key = (self._cfg.ELEVENLABS_API_KEY or "").strip()
        if not api_key:
            raise tts_service.TTSSynthesisError(
                "TTS_UNAVAILABLE",
                "ELEVENLABS_API_KEY is not configured.",
                http_status=503,
                retryable=False,
            )

        voice_id = self._voice_id_for(persona)
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream?output_format=pcm_24000"
        body = {
            "text": self._format_expressive_text(text, emotion, pace),
            "model_id": self._cfg.ELEVENLABS_MODEL_ID,
            "voice_settings": _EMOTION_VOICE_SETTINGS.get(
                emotion, _EMOTION_VOICE_SETTINGS["encouraging"]
            ),
        }
        headers = {
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/octet-stream",
        }

        owns_client = self._http_client is None
        client = self._http_client or httpx.AsyncClient(timeout=15.0)
        try:
            async with client.stream("POST", url, json=body, headers=headers) as resp:
                if resp.status_code >= 400:
                    err_text = (await resp.aread()).decode("utf-8", errors="ignore")[:240]
                    raise tts_service.TTSSynthesisError(
                        "TTS_UNAVAILABLE",
                        f"ElevenLabs HTTP {resp.status_code}: {err_text}",
                        http_status=503,
                        retryable=True,
                    )
                yielded = False
                async for chunk in resp.aiter_bytes(chunk_size=4096):
                    if cancel_event.is_set():
                        break
                    if chunk:
                        yielded = True
                        yield chunk
                if not yielded and not cancel_event.is_set():
                    raise tts_service.TTSSynthesisError(
                        "EMPTY_AUDIO",
                        "ElevenLabs returned zero PCM bytes.",
                        http_status=502,
                        retryable=True,
                    )
        finally:
            if owns_client:
                await client.aclose()

    async def stream_pcm_24khz(
        self,
        text: str,
        persona: str,
        emotion: str,
        pace: str,
        cancel_event: threading.Event,
    ) -> AsyncIterator[bytes]:
        try:
            async for chunk in self._stream_cloud_pcm(
                text, persona, emotion, pace, cancel_event
            ):
                yield chunk
            return
        except Exception as exc:
            if not self._cfg.TTS_CLOUD_FALLBACK_TO_LOCAL:
                raise
            logger.warning(
                "tts_cloud_failover provider=elevenlabs fallback=pocket_tts persona=%s error=%s",
                persona,
                exc,
            )
        async for chunk in self._fallback.stream_pcm_24khz(
            text, persona, emotion, pace, cancel_event
        ):
            yield chunk

    async def synthesize_wav(
        self,
        text: str,
        persona: str,
        emotion: str,
        pace: str,
    ) -> bytes:
        cancel_event = threading.Event()
        try:
            pcm_parts: list[bytes] = []
            async for chunk in self._stream_cloud_pcm(
                text, persona, emotion, pace, cancel_event
            ):
                pcm_parts.append(chunk)
            raw_pcm = b"".join(pcm_parts)
            usable = len(raw_pcm) - (len(raw_pcm) % 2)
            if usable <= 0:
                raise tts_service.TTSSynthesisError(
                    "EMPTY_AUDIO",
                    "ElevenLabs returned zero PCM samples.",
                    http_status=502,
                    retryable=True,
                )
            audio = np.frombuffer(raw_pcm[:usable], dtype="<i2").astype(np.float32) / 32768.0
            return tts_service._encode_wav_bytes(audio, 24000)
        except Exception as exc:
            if not self._cfg.TTS_CLOUD_FALLBACK_TO_LOCAL:
                raise
            logger.warning(
                "tts_cloud_failover_wav provider=elevenlabs fallback=pocket_tts persona=%s error=%s",
                persona,
                exc,
            )
            return await self._fallback.synthesize_wav(text, persona, emotion, pace)

    def health(self) -> dict[str, object]:
        local_health = self._fallback.health()
        has_key = bool((self._cfg.ELEVENLABS_API_KEY or "").strip())
        return {
            **local_health,
            "engine": "elevenlabs" if has_key else "pocket_tts",
            "active_provider": "elevenlabs" if has_key else "pocket_tts",
            "cloud_fallback_enabled": bool(self._cfg.TTS_CLOUD_FALLBACK_TO_LOCAL),
        }
