"""Regression tests for vocal expression guards, Pocket TTS temp tuning, and honest conditioning reporting."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.core.config import settings
from app.main import app
from app.services import tts_service
from app.services.tts_providers.pocket_provider import resolve_pocket_voice_prompt


def test_prepare_speech_text_strips_unsupported_control_tags_and_preserves_prosody():
    raw = (
        '[excited] Yes! That fixed it—now <break time="300ms"/> '
        "(pause) Wait... look at *ptr and arr[i]."
    )
    cleaned = tts_service.prepare_speech_text(raw)
    assert "[excited]" not in cleaned
    assert "<break" not in cleaned
    assert "(pause)" not in cleaned
    assert "..." in cleaned
    assert "—" in cleaned
    assert "dereferenced ptr" in cleaned
    assert "arr of i" in cleaned


def test_health_reports_honest_conditioning_mode_and_cloning_support(
    monkeypatch: pytest.MonkeyPatch,
):
    class _NoCloneModel:
        has_voice_cloning = False

    monkeypatch.setattr(tts_service, "_TTS_MODEL", _NoCloneModel())
    monkeypatch.setattr(tts_service, "_VOICE_STATES", {"cosette": object()})
    monkeypatch.setattr(settings, "POCKET_TTS_TEMP", 0.65)

    client = TestClient(app)
    resp = client.get("/api/v1/mentor/tts/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["conditioning_mode"] == "preset_tuned"
    assert data["voice_cloning_supported"] is False
    assert data["pocket_tts_temp"] == 0.65

    monkeypatch.setattr(settings, "POCKET_TTS_TEMP", 0.3)
    resp2 = client.get("/api/v1/mentor/tts/health")
    assert resp2.json()["conditioning_mode"] == "preset_default"


def test_resolve_pocket_voice_prompt_fallback_when_assets_missing(tmp_path: Path):
    key, arg = resolve_pocket_voice_prompt("study_buddy", "curious", assets_dir=tmp_path)
    assert key == "cosette"
    assert arg == "cosette"
