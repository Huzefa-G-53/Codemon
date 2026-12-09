"""Tests for combo-safe OmniRoute request plumbing and 8-module de-conflicted prompt compiler."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.config import Settings
from app.services.bkt_engine import default_error_counts
from app.services.domain_types import ConceptSnapshot, CrossConceptProfile, LearnerStateSnapshot
from app.services.mentor_service import MentorLLMClient
from app.services.prompt_compiler import compile_mentor_system_prompt, derive_subtopic_progress
from app.services.speech_director import classify_mentor_intent


def _sample_concept() -> ConceptSnapshot:
    return ConceptSnapshot(
        slug="sorting-algorithms",
        title="Divide & Conquer Sorting & Partitioning",
        description="Merge sort, quicksort, and partitioning",
        mastery_threshold=0.80,
        bkt_p_t=0.08,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
        concept_type="recursive_abstraction",
        subtopics=[
            "Divide & Conquer Mental Model (Merge Sort vs. Quicksort contrast)",
            "Merge Sort (Splitting, Merging & Half-Open Bounds)",
            "Quicksort & Partitioning (Lomuto / Hoare & Pivot Choice)",
        ],
        lecture_excerpt="Merge Sort splits in O(1) and sorts during combine.",
        core_invariants=["Half-open bounds [left, mid) prevent off-by-one errors."],
        common_pitfalls=["Copying into arr[0..len-1] instead of arr[left..right]."],
        verified_facts=["Allocating per merge performs O(n) allocation operations."],
    )


def _sample_state() -> LearnerStateSnapshot:
    return LearnerStateSnapshot(
        p_mastery=0.35,
        error_taxonomy_counts=default_error_counts(),
        consecutive_failures=0,
        valid_attempts_count=1,
        preferred_pedagogy="minimal_code_example",
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag=None,
    )


def test_intent_classifier_all_6_intents() -> None:
    assert classify_mentor_intent(mode="teach", user_message="Teach me this topic step by step") == "teach_full_topic"
    assert classify_mentor_intent(mode="teach", user_message="Move on to Quicksort partitioning") == "teach_subtopic_or_followup"
    assert classify_mentor_intent(mode="teach", user_message="Compare Merge Sort vs Quicksort") == "compare_approaches"
    assert classify_mentor_intent(mode="teach", user_message="I still don't understand why we need prev") == "clarify_confusion"
    assert classify_mentor_intent(mode="coach", user_message="Why does this crash?") == "debug_coach"
    assert classify_mentor_intent(mode="teach", user_message="Got it, thanks!") == "micro_ack"


def test_prompt_compiler_no_contradictions_advisory_bandit_and_subtopic_progress() -> None:
    concept = _sample_concept()
    state = _sample_state()
    profile = CrossConceptProfile(
        is_cold_start=False,
        mastered_topics=["Recursion"],
        weak_topics=[],
        prior_concept_status=[],
        top_error_patterns=[],
        best_pedagogy="step_trace",
        pedagogy_confidence="medium",
        open_doubts=[],
    )
    prompt = compile_mentor_system_prompt(
        concept=concept,
        state=state,
        language="c",
        code_snapshot=None,
        stderr_snapshot=None,
        active_error_tag=None,
        video_context=None,
        mode="teach",
        cross_profile=profile,
        persona="systems_architect",
        pedagogical_directives={"chosen_strategy": "minimal_code_example"},
        include_spoken_script=True,
        user_message="Teach me this topic step by step",
    )

    assert '<output_contract format="coordinated_lesson_beats">' in prompt
    assert "Recommended pedagogical preference from learner history" in prompt
    assert "NEVER let it force raw code before conceptual intuition" in prompt
    assert "HARD CAP 48 words" not in prompt
    assert "1. Plain-English Intuition, 2. Under the Hood" not in prompt
    assert "Experienced systems engineer who teaches through clear cause-and-effect reasoning" in prompt

    covered, active, remaining = derive_subtopic_progress(
        concept.subtopics,
        [("assistant", "## Intro\n<!--CODEMON_BEAT_META:{\"active_subtopic\": \"Divide & Conquer Mental Model (Merge Sort vs. Quicksort contrast)\"}-->")],
        user_message="Continue to the next part",
    )
    assert covered == ["Divide & Conquer Mental Model (Merge Sort vs. Quicksort contrast)"]
    assert active == "Merge Sort (Splitting, Merging & Half-Open Bounds)"
    assert remaining == ["Quicksort & Partitioning (Lomuto / Hoare & Pivot Choice)"]


@pytest.mark.asyncio
async def test_mentor_llm_client_omits_reasoning_effort_and_respects_config_tokens() -> None:
    settings = Settings(
        MENTOR_MODE="live",
        OMNIROUTE_API_KEY="test-key",
        OMNIROUTE_MODEL="Basic",
        OMNIROUTE_TEACH_MAX_TOKENS=6144,
        OMNIROUTE_COACH_MAX_TOKENS=2400,
        OMNIROUTE_TEMPERATURE=0.55,
    )
    client = MentorLLMClient(settings)

    async def _fake_stream():
        yield SimpleNamespace(
            model="nemotron-3-ultra",
            usage=None,
            choices=[SimpleNamespace(delta=SimpleNamespace(content="ok"), finish_reason="stop")],
        )

    create_mock = AsyncMock(return_value=_fake_stream())
    client._client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create_mock))
    )

    out = [
        c
        async for c in client.stream_chat(
            system_prompt="sys",
            user_message="Teach me",
            strategy="analogy_first",
            concept_title="Sorting",
            mode="teach",
        )
    ]
    assert "".join(out) == "ok"
    kwargs = create_mock.call_args.kwargs
    assert "reasoning_effort" not in kwargs
    assert kwargs["max_tokens"] == 6144
    assert kwargs["temperature"] == 0.55
    assert client.last_call_metadata["resolved_upstream_model"] == "nemotron-3-ultra"

    create_mock.reset_mock()
    create_mock.return_value = _fake_stream()
    _ = [
        c
        async for c in client.stream_chat(
            system_prompt="sys",
            user_message="Help",
            strategy="socratic_hint",
            concept_title="Sorting",
            mode="coach",
        )
    ]
    assert create_mock.call_args.kwargs["max_tokens"] == 2400
    assert "reasoning_effort" not in create_mock.call_args.kwargs
