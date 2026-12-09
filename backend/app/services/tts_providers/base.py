"""Provider-independent TTS adapter interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
import threading


class BaseTTSProvider(ABC):
    """Abstract contract for 24,000 Hz streaming PCM and batch WAV TTS providers."""

    provider_name: str

    @abstractmethod
    def stream_pcm_24khz(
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
        """Yield raw 24,000 Hz 16-bit mono little-endian PCM chunks."""

    @abstractmethod
    async def synthesize_wav(
        self,
        text: str,
        persona: str,
        emotion: str,
        pace: str,
    ) -> bytes:
        """Return complete 24,000 Hz 16-bit mono WAV bytes."""

    @abstractmethod
    def health(self) -> dict[str, object]:
        """Return structured provider health and readiness telemetry."""
