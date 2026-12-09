"""Cognitive Speech Director: maps learner telemetry, immediate turn context, and persona into adaptive turn beats."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Literal, Sequence

TurnType = Literal[
    "micro_ack",
    "coach_nudge",
    "concept_beat",
    "deep_dive_beat",
    "celebration",
    "correction",
]

MentorIntent = Literal[
    "teach_full_topic",
    "teach_subtopic_or_followup",
    "compare_approaches",
    "clarify_confusion",
    "debug_coach",
    "micro_ack",
]

SpeechIntent = Literal[
    "patient_breakdown",
    "reassure_after_error",
    "rival_banter_praise",
    "celebrate_breakthrough",
    "guide_to_discovery",
    "introduce_concept",
]

SpeechEmotion = Literal[
    "neutral",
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
    turn_type: TurnType
    intent: SpeechIntent
    emotion: SpeechEmotion
    pace: SpeechPace
    target_min_words: int = 40
    target_max_words: int = 75
    hard_cap_words: int = 88
    visual_needed: bool = True
    await_student_response: bool = False
    suggested_replies: list[str] = field(default_factory=list)
    prosody_guidance: str = ""

    def to_sse_dict(self) -> dict[str, object]:
        return {
            "turn_type": self.turn_type,
            "intent": self.intent,
            "emotion": self.emotion,
            "pace": self.pace,
            "visual_needed": self.visual_needed,
            "await_student_response": self.await_student_response,
            "suggested_replies": list(self.suggested_replies[:3]),
        }


_PROSODY_GUIDANCE_BY_EMOTION: dict[SpeechEmotion, str] = {
    "neutral": "Speak clearly, concisely, and naturally without filler.",
    "patient": (
        "Speak slowly and calmly with brief pauses ('...'). Break the idea into one concrete step "
        "without rushing or sounding frustrated."
    ),
    "reassuring": (
        "Sound warm and grounded after a bug—normalize the slip briefly, point to the exact "
        "invariant, and invite a calm retry."
    ),
    "playfully_impressed": (
        "Deliver crisp, dry-witted rival respect acknowledging the clean fix, then challenge one "
        "concrete edge case directly."
    ),
    "excited": (
        "Sound genuinely upbeat celebrating the fix, name the exact habit that worked, "
        "and keep momentum moving."
    ),
    "curious": (
        "Use an inquisitive, collaborative tone nudging the learner toward noticing the invariant "
        "themselves."
    ),
    "encouraging": (
        "Sound clear, warm, and conversational—anchor on the core intuition and invite reaction "
        "when natural."
    ),
}

_MICRO_ACK_RE = re.compile(
    r"^(?:ok(?:ay)?|got\s+it|makes\s+sense|i\s+see|thanks?|thank\s+you|cool|nice|yep|yeah|alright|understood|clear)(?:[\s,]+(?:ok(?:ay)?|got\s+it|makes\s+sense|thanks?|thank\s+you|cool|nice|yep|yeah|alright))*[.!?\s]*$",
    re.IGNORECASE,
)

_COMPARE_INTENT_RE = re.compile(
    r"\b(?:compare|comparison|vs\.?|versus|difference\s+between|trade-?offs?|when\s+should\s+i\s+use)\b",
    re.IGNORECASE,
)

_CONFUSION_INTENT_RE = re.compile(
    r"(?:\bdon'?t\s+understand\b|\bnot\s+understand|\bconfused\b|\bnot\s+clear\b|\bstill\s+lost\b|\bwhy\s+do(?:es)?\s+we\b|\bwhy\s+do(?:es)?\b|\bwhat\s+does\s+line\b|\bhow\s+does\s+line\b)",
    re.IGNORECASE,
)

_FOLLOWUP_INTENT_RE = re.compile(
    r"\b(?:continue|next\s+subtopic|next\s+part|move\s+on|more\s+detail|go\s+deeper|trace\s+another|pitfalls?|common\s+mistakes?|quicksort|quickselect|merge\s*sort|dutch\s+national|partition(?:ing)?|follow-?up|example)\b",
    re.IGNORECASE,
)

_DEEP_DIVE_RE = re.compile(
    r"\b(?:deep\s*dive|in\s*detail|detailed|thorough(?:ly)?|full\s+explanation|walk\s+me\s+through\s+everything|explain\s+completely|step\s+by\s+step\s+from\s+scratch)\b",
    re.IGNORECASE,
)


def classify_mentor_intent(
    *,
    mode: str = "teach",
    user_message: str = "",
    code_snapshot: str | None = None,
    stderr_snapshot: str | None = None,
) -> MentorIntent:
    """Deterministically classify the student's request into one of 6 teaching intents."""
    msg = (user_message or "").strip()
    norm_mode = (mode or "teach").strip().lower()
    has_err = bool((stderr_snapshot or "").strip())

    if msg and _MICRO_ACK_RE.match(msg) and not has_err:
        return "micro_ack"
    if norm_mode == "coach" or has_err:
        return "debug_coach"
    if msg and _COMPARE_INTENT_RE.search(msg):
        return "compare_approaches"
    if msg and _CONFUSION_INTENT_RE.search(msg):
        return "clarify_confusion"
    if norm_mode == "teach" and msg and _FOLLOWUP_INTENT_RE.search(msg) and "teach me this topic" not in msg.lower():
        return "teach_subtopic_or_followup"
    return "teach_full_topic" if norm_mode == "teach" else "clarify_confusion"


def _normalize_persona(persona: str | None) -> str:
    p = (persona or "study_buddy").strip().lower()
    if p == "over_smart_rival":
        return "oversmart_rival"
    return p or "study_buddy"


def validate_referenced_lines(
    lines: Sequence[int] | None,
    total_code_lines: int,
) -> list[int]:
    """Strip any cited line numbers outside 1..total_code_lines."""
    if not lines or total_code_lines <= 0:
        return []
    valid: list[int] = []
    seen: set[int] = set()
    for ln in lines:
        if isinstance(ln, int) and 1 <= ln <= total_code_lines and ln not in seen:
            seen.add(ln)
            valid.append(ln)
    return valid


def extract_recent_mentor_openers(
    history: Sequence[tuple[str, str]] | None,
    *,
    limit: int = 3,
) -> list[str]:
    """Extract the opening 4-6 words of the most recent assistant turns for anti-repetition."""
    if not history:
        return []
    openers: list[str] = []
    for role, content in reversed(history):
        if role != "assistant":
            continue
        cleaned = re.sub(r"^\s*#+\s*", "", (content or "").strip())
        words = cleaned.split()
        if words:
            openers.append(" ".join(words[:6]))
        if len(openers) >= limit:
            break
    openers.reverse()
    return openers


class SpeechDirector:
    """Deterministic adaptive turn & vocal performance director driven by immediate context + telemetry."""

    @staticmethod
    def plan(
        *,
        persona: str = "study_buddy",
        mode: str = "teach",
        recent_outcome: str = "first_exposure",
        skill_classification: str = "unassessed",
        bandit_strategy: str = "analogy_first",
        consecutive_failures: int = 0,
        user_message: str = "",
        has_active_error: bool = False,
    ) -> SpeechDirectionPlan:
        norm_persona = _normalize_persona(persona)
        norm_outcome = (recent_outcome or "first_exposure").strip().lower()
        norm_strategy = (bandit_strategy or "").strip().lower()
        norm_mode = (mode or "teach").strip().lower()
        msg = (user_message or "").strip()
        _ = skill_classification

        # 1. Emotion, Intent & Pace
        if norm_outcome == "comprehension_miss" or consecutive_failures >= 2:
            intent: SpeechIntent = "patient_breakdown"
            emotion: SpeechEmotion = "patient"
            pace: SpeechPace = "slightly_slow"
        elif norm_outcome in {"fail", "timeout"} or has_active_error:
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

        # 2. Context-dependent Turn Mode & Word Budget
        if msg and _MICRO_ACK_RE.match(msg) and not has_active_error:
            return SpeechDirectionPlan(
                turn_type="micro_ack",
                intent=intent,
                emotion="neutral" if norm_outcome != "pass" else emotion,
                pace="natural",
                target_min_words=8,
                target_max_words=18,
                hard_cap_words=24,
                visual_needed=False,
                await_student_response=False,
                suggested_replies=[],
                prosody_guidance=_PROSODY_GUIDANCE_BY_EMOTION["neutral"],
            )

        if msg and _DEEP_DIVE_RE.search(msg):
            return SpeechDirectionPlan(
                turn_type="deep_dive_beat",
                intent=intent,
                emotion=emotion,
                pace=pace,
                target_min_words=65,
                target_max_words=110,
                hard_cap_words=125,
                visual_needed=True,
                await_student_response=False,
                suggested_replies=[],
                prosody_guidance=_PROSODY_GUIDANCE_BY_EMOTION[emotion],
            )

        if norm_outcome == "pass":
            return SpeechDirectionPlan(
                turn_type="celebration",
                intent=intent,
                emotion=emotion,
                pace=pace,
                target_min_words=18,
                target_max_words=45,
                hard_cap_words=55,
                visual_needed=True,
                await_student_response=False,
                suggested_replies=[],
                prosody_guidance=_PROSODY_GUIDANCE_BY_EMOTION[emotion],
            )

        if norm_mode == "coach" or has_active_error or norm_outcome in {"fail", "timeout"}:
            return SpeechDirectionPlan(
                turn_type="correction" if has_active_error else "coach_nudge",
                intent=intent,
                emotion=emotion,
                pace=pace,
                target_min_words=18,
                target_max_words=45,
                hard_cap_words=55,
                visual_needed=True,
                await_student_response=False,
                suggested_replies=[],
                prosody_guidance=_PROSODY_GUIDANCE_BY_EMOTION[emotion],
            )

        return SpeechDirectionPlan(
            turn_type="concept_beat",
            intent=intent,
            emotion=emotion,
            pace=pace,
            target_min_words=40,
            target_max_words=75,
            hard_cap_words=88,
            visual_needed=True,
            await_student_response=False,
            suggested_replies=[],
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
    user_message: str = "",
    has_active_error: bool = False,
) -> SpeechDirectionPlan:
    """Module-level helper returning a deterministic adaptive SpeechDirectionPlan."""
    return SpeechDirector.plan(
        persona=persona,
        mode=mode,
        recent_outcome=recent_outcome,
        skill_classification=skill_classification,
        bandit_strategy=bandit_strategy,
        consecutive_failures=consecutive_failures,
        user_message=user_message,
        has_active_error=has_active_error,
    )


def enforce_spoken_beat_word_cap(text: str, *, hard_cap_words: int = 88) -> str:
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

    if kept and count >= 8:
        return " ".join(kept)

    trimmed = " ".join(words[:hard_cap_words]).rstrip(",;:-—")
    if trimmed and trimmed[-1] not in ".!?":
        trimmed += "."
    return trimmed
