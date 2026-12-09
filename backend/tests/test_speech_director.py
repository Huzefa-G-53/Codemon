"""Unit tests for Cognitive Speech Director, conversational beat budgets, and TTS providers."""

from __future__ import annotations

from pathlib import Path
import threading

import httpx
import numpy as np
import pytest

from app.core.config import Settings
from app.services import tts_service
from app.services.domain_types import ConceptSnapshot, LearnerStateSnapshot
from app.services.learner_profile import CrossConceptProfile
from app.services.prompt_compiler import compile_whiteboard_prompt
from app.services.speech_director import (
    SpeechDirector,
    direct_speech_turn,
    enforce_spoken_beat_word_cap,
)
from app.services.tts_providers.cloud_provider import ExpressiveCloudTTSProvider
from app.services.tts_providers.pocket_provider import (
    PocketTTSProvider,
    resolve_pocket_voice_prompt,
)


def test_speech_director_matrix_across_outcomes_and_personas():
    # Comprehension miss -> patient breakdown, slightly slow
    miss_plan = direct_speech_turn(
        persona="study_buddy",
        mode="teach",
        recent_outcome="comprehension_miss",
        consecutive_failures=0,
    )
    assert miss_plan.intent == "patient_breakdown"
    assert miss_plan.emotion == "patient"
    assert miss_plan.pace == "slightly_slow"
    assert miss_plan.turn_type == "concept_beat"

    # Repeated failures -> patient breakdown even on coach mode
    repeat_fail = SpeechDirector.plan(
        persona="oversmart_rival",
        mode="coach",
        recent_outcome="fail",
        consecutive_failures=2,
    )
    assert repeat_fail.intent == "patient_breakdown"
    assert repeat_fail.emotion == "patient"
    assert repeat_fail.pace == "slightly_slow"

    # Single failure -> reassure_after_error
    single_fail = SpeechDirector.plan(
        persona="study_buddy",
        mode="coach",
        recent_outcome="fail",
        consecutive_failures=1,
    )
    assert single_fail.intent == "reassure_after_error"
    assert single_fail.emotion == "reassuring"
    assert single_fail.pace == "natural"

    # Pass for study_buddy -> celebrate_breakthrough (excited)
    buddy_pass = SpeechDirector.plan(
        persona="study_buddy",
        mode="coach",
        recent_outcome="pass",
    )
    assert buddy_pass.intent == "celebrate_breakthrough"
    assert buddy_pass.emotion == "excited"
    assert buddy_pass.pace == "energetic"

    # Pass for over_smart_rival -> rival_banter_praise (playfully_impressed)
    rival_pass = SpeechDirector.plan(
        persona="over_smart_rival",
        mode="coach",
        recent_outcome="pass",
    )
    assert rival_pass.intent == "rival_banter_praise"
    assert rival_pass.emotion == "playfully_impressed"
    assert rival_pass.pace == "energetic"

    # Socratic guided -> guide_to_discovery (curious)
    socratic = SpeechDirector.plan(
        persona="systems_architect",
        mode="teach",
        recent_outcome="first_exposure",
        bandit_strategy="socratic_guided",
    )
    assert socratic.intent == "guide_to_discovery"
    assert socratic.emotion == "curious"
    assert socratic.pace == "natural"

    # Default teach intro -> introduce_concept (encouraging)
    intro = SpeechDirector.plan(
        persona="storyteller_prof",
        mode="teach",
        recent_outcome="first_exposure",
        bandit_strategy="analogy_first",
    )
    assert intro.intent == "introduce_concept"
    assert intro.emotion == "encouraging"
    assert intro.pace == "natural"


def test_spoken_beat_word_cap_and_full_visual_teach_preserved():
    long_spoken = (
        "Pointers store memory addresses instead of raw values. "
        "When you pass address of x into swap, both functions reach the exact same box in RAM. "
        "That is why changing dereferenced a updates x back in main right away. "
        "Notice how line four guards against null before dereferencing anything. "
        "If you forget that guard, the program crashes immediately with a segmentation fault. "
        "Does that pointer box picture make sense before we trace line six?"
    )
    assert len(long_spoken.split()) > 48
    capped = enforce_spoken_beat_word_cap(long_spoken, hard_cap_words=48)
    assert len(capped.split()) <= 48
    assert capped.endswith((".", "!", "?"))

    # Teach prompt keeps full 5-part visual whiteboard while capping spoken beat to 20-40 words
    concept = ConceptSnapshot(
        slug="pointers-references",
        title="Pointers & References",
        description="Memory addresses and indirection",
        mastery_threshold=0.85,
        bkt_p_t=0.25,
        bkt_p_g=0.2,
        bkt_p_s=0.1,
    )
    state = LearnerStateSnapshot(
        p_mastery=0.35,
        error_taxonomy_counts={},
        consecutive_failures=0,
        valid_attempts_count=0,
        preferred_pedagogy="analogy_first",
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag=None,
    )
    cross_profile = CrossConceptProfile(
        is_cold_start=True,
        mastered_topics=[],
        weak_topics=["Pointers & References"],
        prior_concept_status=[],
        top_error_patterns=[],
        best_pedagogy="analogy_first",
        pedagogy_confidence="low",
        open_doubts=[],
    )
    direction = direct_speech_turn(
        persona="study_buddy",
        mode="teach",
        recent_outcome="first_exposure",
        bandit_strategy="analogy_first",
    )
    prompt = compile_whiteboard_prompt(
        concept=concept,
        state=state,
        language="c",
        code_snapshot=None,
        stderr_snapshot=None,
        active_error_tag=None,
        video_context=None,
        mode="teach",
        cross_profile=cross_profile,
        include_spoken_script=True,
        speech_direction=direction,
    )
    assert "<immediate_turn_context" in prompt
    assert "<background_learner_profile" in prompt
    assert '<output_contract format="coordinated_lesson_beats">' in prompt
    assert "<LESSON_BEATS_JSON>" in prompt

    coach_prompt = compile_whiteboard_prompt(
        concept=concept,
        state=state,
        language="c",
        code_snapshot="int *p = NULL;\n*p = 5;",
        stderr_snapshot="SIGSEGV",
        active_error_tag="null_deref",
        video_context=None,
        mode="coach",
        cross_profile=cross_profile,
        include_spoken_script=True,
        speech_direction=direct_speech_turn(
            persona="study_buddy",
            mode="coach",
            recent_outcome="fail",
            has_active_error=True,
        ),
    )
    assert '<output_contract format="speech_first_envelope">' in coach_prompt
    assert "<MENTOR_TURN_JSON>" in coach_prompt


def test_pocket_provider_custom_emotion_wav_resolution_and_fallback(tmp_path: Path):
    # Without custom clip -> falls back to built-in preset
    key_fallback, arg_fallback = resolve_pocket_voice_prompt(
        "study_buddy", "excited", assets_dir=tmp_path
    )
    assert key_fallback == "cosette"
    assert arg_fallback == "cosette"

    # With custom clip assets/voices/{persona}_{emotion}.wav -> resolves to clip path
    clip = tmp_path / "study_buddy_excited.wav"
    clip.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")
    key_custom, arg_custom = resolve_pocket_voice_prompt(
        "study_buddy", "excited", assets_dir=tmp_path
    )
    assert key_custom == "study_buddy_excited"
    assert arg_custom == str(clip)


@pytest.mark.asyncio
async def test_cloud_provider_streams_24khz_pcm_and_falls_back_on_error(
    monkeypatch: pytest.MonkeyPatch,
):
    pcm_payload = (np.ones(2400, dtype="<i2") * 1200).tobytes()

    def _ok_transport(request: httpx.Request) -> httpx.Response:
        assert "output_format=pcm_24000" in str(request.url)
        assert request.headers.get("xi-api-key") == "test-xi-key"
        return httpx.Response(200, content=pcm_payload)

    cfg = Settings(
        TTS_PROVIDER="elevenlabs",
        ELEVENLABS_API_KEY="test-xi-key",
        ELEVENLABS_MODEL_ID="eleven_flash_v2_5",
        TTS_CLOUD_FALLBACK_TO_LOCAL=True,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(_ok_transport)) as ok_client:
        provider = ExpressiveCloudTTSProvider(
            cfg=cfg,
            http_client=ok_client,
        )
        cancel = threading.Event()
        chunks = [
            c
            async for c in provider.stream_pcm_24khz(
                "Great job fixing that pointer!",
                "study_buddy",
                "excited",
                "energetic",
                cancel,
            )
        ]
    assert b"".join(chunks) == pcm_payload

    # Mock local fallback pocket model for failover tests
    class _MockPocketModel:
        sample_rate = 24000

        def get_state_for_audio_prompt(self, voice_name: str):
            return {"voice": voice_name}

        def generate_audio_stream(self, voice_state, text: str):
            yield np.full(1200, 0.25, dtype=np.float32)

    monkeypatch.setattr(tts_service, "_TTS_MODEL", _MockPocketModel())
    monkeypatch.setattr(tts_service, "_VOICE_STATES", {})

    # Failover on HTTP 500 from ElevenLabs -> automatically streams from PocketTTSProvider
    def _err_500_transport(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="upstream down")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(_err_500_transport)
    ) as err_client:
        provider_500 = ExpressiveCloudTTSProvider(
            cfg=cfg,
            fallback_provider=PocketTTSProvider(),
            http_client=err_client,
        )
        fallback_chunks = [
            c
            async for c in provider_500.stream_pcm_24khz(
                "Let us trace line four slowly.",
                "study_buddy",
                "patient",
                "slightly_slow",
                threading.Event(),
            )
        ]
    assert sum(len(c) for c in fallback_chunks) == 1200 * 2

    # Failover when API key is missing -> automatically streams from PocketTTSProvider
    cfg_no_key = Settings(
        TTS_PROVIDER="elevenlabs",
        ELEVENLABS_API_KEY="",
        TTS_CLOUD_FALLBACK_TO_LOCAL=True,
    )
    provider_no_key = ExpressiveCloudTTSProvider(
        cfg=cfg_no_key,
        fallback_provider=PocketTTSProvider(),
    )
    no_key_chunks = [
        c
        async for c in provider_no_key.stream_pcm_24khz(
            "Fallback works without API key.",
            "systems_architect",
            "curious",
            "natural",
            threading.Event(),
        )
    ]
    assert sum(len(c) for c in no_key_chunks) == 1200 * 2
