"""Cognitive Speech Director: maps learner telemetry, persona, and bandit strategy into vocal turn beats."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Literal

SpeechIntent = Literal[
    "patient_breakdown",
    "reassure_after_error",
    "rival_banter_praise",
    "celebrate_breakthrough",
    "guide_to_discovery",
    "introduce_concept",
]

SpeechEmotion = Literal[
    "patient",
    "reassuring",
    "playfully_impressed",
    "excited",
    "curious",
    "encouraging",
]

SpeechPace = Literal["slightly_slow", "natural", "energetic"]


@dataclass(frozen=True)
class SpeechDirectionPlan:
    intent: SpeechIntent
    emotion: SpeechEmotion
    pace: SpeechPace
    target_min_words: int = 20
    target_max_words: int = 40
    hard_cap_words: int = 48
    await_student_response: bool = True
    suggested_replies: list[str] = field(default_factory=list)
    prosody_guidance: str = ""

    def to_sse_dict(self) -> dict[str, object]:
        return {
            "intent": self.intent,
            "emotion": self.emotion,
            "pace": self.pace,
            "await_student_response": self.await_student_response,
            "suggested_replies": list(self.suggested_replies[:3]),
        }


_SUGGESTED_REPLIES_BY_INTENT: dict[SpeechIntent, list[str]] = {
    "patient_breakdown": [
        "Walk me through the failing line",
        "Try a quick analogy",
        "Show the trace step by step",
    ],
    "reassure_after_error": [
        "Walk me through line by line",
        "Give me one small hint",
        "Got it, let me retry",
    ],
    "rival_banter_praise": [
        "Bring on the next problem",
        "Test me on an edge case",
        "Why did that work so fast?",
    ],
    "celebrate_breakthrough": [
        "Ready for the next challenge",
        "Quiz me on an edge case",
        "Summarize the key invariant",
    ],
    "guide_to_discovery": [
        "Walk me through line 4",
        "Got it, let me try",
        "Give me a tiny hint",
    ],
    "introduce_concept": [
        "Trace the example step by step",
        "Got it, let me try coding",
        "Try a quick analogy",
    ],
}

_PROSODY_GUIDANCE_BY_EMOTION: dict[SpeechEmotion, str] = {
    "patient": (
        "Speak slowly and calmly with gentle pauses ('...'). Break the idea into one tiny concrete step "
        "without rushing or sounding frustrated."
    ),
    "reassuring": (
        "Sound warm and grounded after a bug—normalize the slip in one brief phrase, point to the exact "
        "invariant, and invite a calm retry."
    ),
    "playfully_impressed": (
        "Deliver crisp, witty rival banter acknowledging the clean pass, then immediately toss a playful "
        "edge-case or next-level challenge."
    ),
    "excited": (
        "Sound genuinely upbeat and energetic celebrating the breakthrough, name the exact habit that clicked, "
        "and invite the next step."
    ),
    "curious": (
        "Use an inquisitive, leaning-in tone ('Ooh, look closely...') that nudges the learner toward noticing "
        "the bug themselves and ends on a short Socratic question."
    ),
    "encouraging": (
        "Sound clear, inviting, and conversational—anchor on the single core intuition from the whiteboard "
        "and invite the learner to trace or test it."
    ),
}


def _normalize_persona(persona: str | None) -> str:
    p = (persona or "study_buddy").strip().lower()
    if p == "over_smart_rival":
        return "oversmart_rival"
    return p or "study_buddy"


class SpeechDirector:
    """Deterministic vocal performance director driven by cognitive telemetry."""

    @staticmethod
    def plan(
        *,
        persona: str = "study_buddy",
        mode: str = "teach",
        recent_outcome: str = "first_exposure",
        skill_classification: str = "unassessed",
        bandit_strategy: str = "analogy_first",
        consecutive_failures: int = 0,
    ) -> SpeechDirectionPlan:
        norm_persona = _normalize_persona(persona)
        norm_outcome = (recent_outcome or "first_exposure").strip().lower()
        norm_strategy = (bandit_strategy or "").strip().lower()
        norm_mode = (mode or "teach").strip().lower()
        _ = skill_classification

        if norm_outcome == "comprehension_miss" or consecutive_failures >= 2:
            intent: SpeechIntent = "patient_breakdown"
            emotion: SpeechEmotion = "patient"
            pace: SpeechPace = "slightly_slow"
        elif norm_outcome in {"fail", "timeout"}:
            intent = "reassure_after_error"
            emotion = "reassuring"
            pace = "natural"
        elif norm_outcome == "pass" and norm_persona == "oversmart_rival":
            intent = "rival_banter_praise"
            emotion = "playfully_impressed"
            pace = "energetic"
        elif norm_outcome == "pass":
            intent = "celebrate_breakthrough"
            emotion = "excited"
            pace = "energetic"
        elif norm_strategy == "socratic_guided" or norm_mode == "coach":
            intent = "guide_to_discovery"
            emotion = "curious"
            pace = "natural"
        else:
            intent = "introduce_concept"
            emotion = "encouraging"
            pace = "natural"

        replies = list(_SUGGESTED_REPLIES_BY_INTENT[intent])
        if norm_strategy == "analogy_first" and "Try a quick analogy" not in replies:
            replies[-1] = "Try a quick analogy"
        elif norm_strategy == "step_by_step_trace" and intent == "introduce_concept":
            replies[0] = "Trace the example step by step"

        return SpeechDirectionPlan(
            intent=intent,
            emotion=emotion,
            pace=pace,
            target_min_words=20,
            target_max_words=40,
            hard_cap_words=48,
            await_student_response=True,
            suggested_replies=replies[:3],
            prosody_guidance=_PROSODY_GUIDANCE_BY_EMOTION[emotion],
        )


def direct_speech_turn(
    *,
    persona: str = "study_buddy",
    mode: str = "teach",
    recent_outcome: str = "first_exposure",
    skill_classification: str = "unassessed",
    bandit_strategy: str = "analogy_first",
    consecutive_failures: int = 0,
) -> SpeechDirectionPlan:
    """Module-level helper returning a deterministic SpeechDirectionPlan."""
    return SpeechDirector.plan(
        persona=persona,
        mode=mode,
        recent_outcome=recent_outcome,
        skill_classification=skill_classification,
        bandit_strategy=bandit_strategy,
        consecutive_failures=consecutive_failures,
    )


def enforce_spoken_beat_word_cap(text: str, *, hard_cap_words: int = 48) -> str:
    """Ensure a spoken turn stays at or under hard_cap_words, preferring clean sentence boundaries."""
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if not cleaned:
        return ""
    words = cleaned.split()
    if len(words) <= hard_cap_words:
        return cleaned

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    kept: list[str] = []
    count = 0
    for sent in sentences:
        sw = sent.split()
        if count + len(sw) <= hard_cap_words:
            kept.append(sent)
            count += len(sw)
        else:
            break

    if kept and count >= 12:
        return " ".join(kept)

    trimmed = " ".join(words[:hard_cap_words]).rstrip(",;:-—")
    if trimmed and trimmed[-1] not in ".!?":
        trimmed += "."
    return trimmed
