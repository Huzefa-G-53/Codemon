"""TTS provider factory selecting PocketTTSProvider (default) or ExpressiveCloudTTSProvider."""

from __future__ import annotations

from app.core.config import Settings, settings as default_settings
from app.services.tts_providers.base import BaseTTSProvider
from app.services.tts_providers.cloud_provider import ExpressiveCloudTTSProvider
from app.services.tts_providers.pocket_provider import PocketTTSProvider

_POCKET_SINGLETON = PocketTTSProvider()


def get_active_tts_provider(cfg: Settings | None = None) -> BaseTTSProvider:
    """Return the active TTS provider configured by settings.TTS_PROVIDER."""
    resolved = cfg or default_settings
    if (resolved.TTS_PROVIDER or "pocket_tts").strip().lower() == "elevenlabs":
        return ExpressiveCloudTTSProvider(cfg=resolved, fallback_provider=_POCKET_SINGLETON)
    return _POCKET_SINGLETON


__all__ = [
    "BaseTTSProvider",
    "ExpressiveCloudTTSProvider",
    "PocketTTSProvider",
    "get_active_tts_provider",
]
