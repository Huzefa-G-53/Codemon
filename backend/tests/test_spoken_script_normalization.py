import io
import wave

import numpy as np
import pytest

from app.core.config import Settings
from app.services.domain_types import ConceptSnapshot, LearnerStateSnapshot
from app.services.learner_profile import CrossConceptProfile
from app.services.mentor_service import (
    DualOutputStreamSplitter,
    MentorLLMClient,
    SPOKEN_SCRIPT_DELIMITER,
    SpokenSentenceStreamSplitter,
    _clean_voice_chunk,
)
from app.services.prompt_compiler import (
    compile_spoken_teacher_prompt,
    compile_whiteboard_prompt,
)
from app.services import tts_service
from app.services.tts_service import (
    PERSONA_POCKET_VOICES,
    normalize_code_for_speech,
    preprocess_kokoro_text,
    resolve_voice_for_persona,
    synthesize_speech_wav,
)


def test_pointer_declaration_and_swap_call_normalization():
    raw = "Change parameters to int *a, int *b and call swap(&x, &y);"
    expected = (
        "Change parameters to int pointer a, int pointer b "
        "and call swap of address of x, address of y"
    )
    assert normalize_code_for_speech(raw) == expected
    assert _clean_voice_chunk(raw) == expected
    assert preprocess_kokoro_text(raw) == expected
    assert "int a, int b" not in expected


def test_dereference_array_indexing_snake_case_and_operators():
    assert normalize_code_for_speech("*(arr + i)") == "dereferenced arr plus i"
    assert normalize_code_for_speech("arr[i]") == "arr of i"
    assert normalize_code_for_speech("null_deref") == "null deref"
    assert "nullderef" not in normalize_code_for_speech("You hit null_deref again.")

    assert normalize_code_for_speech("node->next != NULL && a == b") == (
        "node arrow next not equal to NULL and a equals b"
    )
    assert normalize_code_for_speech("std::vector and x <= y || x >= z") == (
        "std scope vector and x less than or equal to y or x greater than or equal to z"
    )
    assert normalize_code_for_speech("Pass **by value** not *ptr;") == (
        "Pass by value not dereferenced ptr"
    )
    assert normalize_code_for_speech("char *s versus char s[];") == (
        "char pointer s versus char s"
    )


def test_dual_output_stream_splitter_never_leaks_delimiter():
    full_stream = (
        "### Core Idea\n"
        "Use `int *a` so `swap(&x, &y)` mutates the caller.\n"
        f"\n{SPOKEN_SCRIPT_DELIMITER}\n"
        "Look at your swap function. Change the parameters to int *a, int *b and call swap(&x, &y);."
    )
    # Feed 5-char slices so the delimiter is split awkwardly across multiple chunks
    splitter = DualOutputStreamSplitter()
    visual_chunks: list[str] = []
    for i in range(0, len(full_stream), 5):
        visual_chunks.extend(splitter.feed(full_stream[i : i + 5]))
    rem_visual, raw_spoken = splitter.flush()
    visual_chunks.extend(rem_visual)

    visual_text = "".join(visual_chunks)
    assert "SPOKEN_SCRIPT" not in visual_text
    assert "---SPOKEN" not in visual_text
    assert "### Core Idea" in visual_text
    assert "swap(&x, &y)" in visual_text

    spoken_splitter = SpokenSentenceStreamSplitter()
    sentences = spoken_splitter.feed(raw_spoken) + spoken_splitter.flush()
    joined = " ".join(sentences)
    assert "int pointer a, int pointer b" in joined
    assert "swap of address of x, address of y" in joined


def test_speech_alias_coerced_to_basic_and_prompt_includes_delimiter():
    cfg = Settings(
        MENTOR_MODE="mock",
        OMNIROUTE_MODEL="Basic",
        MENTOR_CONVERSATIONAL_MODEL="speech",
    )
    client = MentorLLMClient(cfg)
    primary, fallback = client._resolve_models("teach")
    assert primary == "Basic"
    assert fallback is None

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
        p_mastery=0.4,
        error_taxonomy_counts={},
        consecutive_failures=0,
        valid_attempts_count=1,
        preferred_pedagogy="step_trace",
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag=None,
    )
    prompt = compile_whiteboard_prompt(
        concept=concept,
        state=state,
        language="c",
        code_snapshot=None,
        stderr_snapshot=None,
        active_error_tag=None,
        video_context=None,
        mode="coach",
        include_spoken_script=True,
    )
    assert SPOKEN_SCRIPT_DELIMITER in prompt
    assert "<dual_output_format>" in prompt


@pytest.mark.asyncio
async def test_pocket_tts_persona_routing_caching_and_wav_output(
    monkeypatch: pytest.MonkeyPatch,
):
    prompt_calls: list[str] = []
    generate_calls: list[tuple[str, str]] = []

    class _MockPocketModel:
        sample_rate = 24000

        def get_state_for_audio_prompt(self, voice_name: str):
            prompt_calls.append(voice_name)
            return {"cached_voice": voice_name}

        def generate_audio(self, voice_state, text: str):
            generate_calls.append((voice_state["cached_voice"], text))
            t = np.linspace(0, 0.15, 3600, endpoint=False, dtype=np.float32)
            # Include leading/trailing silence to exercise trimming
            tone = (0.4 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
            return np.concatenate([np.zeros(2400, dtype=np.float32), tone, np.zeros(2400, dtype=np.float32)])

    monkeypatch.setattr(tts_service, "_TTS_MODEL", _MockPocketModel())
    monkeypatch.setattr(tts_service, "_VOICE_STATES", {})

    assert resolve_voice_for_persona(None) == PERSONA_POCKET_VOICES["study_buddy"]
    assert resolve_voice_for_persona("unknown_persona") == PERSONA_POCKET_VOICES["study_buddy"]

    sample = "Change parameters to int *a, int *b and call swap(&x, &y);"
    for persona, expected_voice in PERSONA_POCKET_VOICES.items():
        wav_bytes = await synthesize_speech_wav(sample, persona=persona)
        assert wav_bytes[:4] == b"RIFF"
        assert wav_bytes[8:12] == b"WAVE"
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 24000
            assert wf.getnframes() > 0
        assert generate_calls[-1][0] == expected_voice
        assert "int pointer a, int pointer b" in generate_calls[-1][1]

    # Second call for an already-cached persona must reuse _VOICE_STATES without re-encoding
    calls_before = len(prompt_calls)
    wav_again = await synthesize_speech_wav("Pointer check.", persona="study_buddy")
    assert wav_again[:4] == b"RIFF"
    assert len(prompt_calls) == calls_before


def test_teach_prompt_enforces_5_part_blueprint_and_expanded_spoken_budget():
    concept = ConceptSnapshot(
        slug="pointers-references",
        title="Pointers & References",
        description="Memory addresses, indirection, and safe dereferencing",
        mastery_threshold=0.85,
        bkt_p_t=0.25,
        bkt_p_g=0.2,
        bkt_p_s=0.1,
    )
    state = LearnerStateSnapshot(
        p_mastery=0.35,
        error_taxonomy_counts={"null_deref": 2},
        consecutive_failures=1,
        valid_attempts_count=2,
        preferred_pedagogy="step_trace",
        last_strategy_used="step_trace",
        last_strategy_helped=None,
        last_error_tag="null_deref",
    )
    cross_profile = CrossConceptProfile(
        is_cold_start=False,
        mastered_topics=["Variables & Control Flow"],
        weak_topics=["Pointers & References"],
        prior_concept_status=[("Variables & Control Flow", 0.9)],
        top_error_patterns=[("null_deref", 2)],
        best_pedagogy="step_trace",
        pedagogy_confidence="medium",
        open_doubts=[("pointer_mental_model", "Why does *p crash when p is NULL?")],
    )

    teach_prompt = compile_whiteboard_prompt(
        concept=concept,
        state=state,
        language="c",
        code_snapshot=None,
        stderr_snapshot=None,
        active_error_tag="null_deref",
        video_context=None,
        mode="teach",
        cross_profile=cross_profile,
        include_spoken_script=True,
    )
    assert "<mandatory_5_part_blueprint>" in teach_prompt
    assert "Plain-English Intuition (Why This Exists)" in teach_prompt
    assert "How It Actually Works Under the Hood" in teach_prompt
    assert "Complete Runnable Walkthrough" in teach_prompt
    assert "Step-by-Step Execution Trace" in teach_prompt
    assert "Common Trap: Broken vs. Fixed" in teach_prompt
    assert "3 Key Rules of Thumb" in teach_prompt
    assert "foo()/bar()" in teach_prompt
    assert "under ~700 words" not in teach_prompt
    assert "20-40 words, HARD CAP 48 words" in teach_prompt
    assert SPOKEN_SCRIPT_DELIMITER in teach_prompt

    spoken_teach = compile_spoken_teacher_prompt(
        concept=concept,
        state=state,
        language="c",
        code_snapshot=None,
        stderr_snapshot=None,
        active_error_tag="null_deref",
        video_context=None,
        mode="teach",
        cross_profile=cross_profile,
    )
    assert "20-40 words, HARD CAP 48 words" in spoken_teach
    assert "visual whiteboard" in spoken_teach

    coach_prompt = compile_whiteboard_prompt(
        concept=concept,
        state=state,
        language="c",
        code_snapshot=None,
        stderr_snapshot=None,
        active_error_tag="null_deref",
        video_context=None,
        mode="coach",
        include_spoken_script=True,
    )
    assert "20-40 words, HARD CAP 48 words" in coach_prompt
    assert "NEVER output a complete working code solution" in coach_prompt


