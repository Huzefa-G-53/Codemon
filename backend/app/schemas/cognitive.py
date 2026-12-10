from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.services.domain_types import (
    ErrorTag,
    Language,
    MentorMode,
    PedagogyStrategy,
    PersonaId,
    Phase,
)


class EvaluateAttemptRequest(BaseModel):
    user_id: UUID
    concept_slug: str = Field(..., min_length=1, max_length=100)
    question_id: str = Field(..., min_length=1, max_length=100)
    language: Language
    phase: Phase
    source_code: str = Field(..., max_length=20000)
    exit_code: int
    stdout: str = Field(default="", max_length=10000)
    stderr: str = Field(default="", max_length=20000)
    timed_out: bool = False
    passed: bool

    @model_validator(mode="after")
    def validate_pass_consistency(self) -> "EvaluateAttemptRequest":
        if self.passed and (self.exit_code != 0 or self.timed_out):
            raise ValueError(
                "passed=True requires exit_code == 0 and timed_out == False"
            )
        return self


class EvaluateAttemptResponse(BaseModel):
    attempt_id: UUID
    concept_slug: str
    question_id: str
    p_mastery_before: float
    p_mastery_after: float
    predicted_p_correct: float
    newly_mastered: bool
    is_mastered: bool
    classified_error_tag: ErrorTag | None
    preferred_pedagogy: PedagogyStrategy
    consecutive_failures: int
    valid_attempts_count: int
    error_taxonomy_counts: dict[str, int]
    hint_assisted: bool
    is_repeat_question: bool
    raw_mastery: float = 0.0
    effective_mastery: float = 0.0
    transfer_passes_count: int = 0
    is_suspicious_paste: bool = False
    evidence_weight: float = 1.0
    needs_calibration: bool = False
    days_since_last_practice: int | None = None


class ChatHistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class MentorChatRequest(BaseModel):
    user_id: UUID | None = None
    concept_slug: str = Field(..., min_length=1, max_length=100)
    question_id: str | None = Field(default=None, max_length=100)
    language: Language = "cpp"
    phase: Phase = "run"
    exit_code: int | None = None
    message: str = Field(..., min_length=1, max_length=4000)
    history: list[ChatHistoryTurn] = Field(default_factory=list, max_length=12)
    code_snapshot: str | None = Field(default=None, max_length=20000)
    stderr_snapshot: str | None = Field(default=None, max_length=20000)
    video_context: str | None = Field(default=None, max_length=500)
    mode: MentorMode = "coach"
    persona: PersonaId | None = None
    spoken_context: str | None = Field(default=None, max_length=2000)
    active_lesson_subtopic: str | None = Field(default=None, max_length=200)
    active_beat_id: str | None = Field(default=None, max_length=100)
    active_beat_title: str | None = Field(default=None, max_length=200)
    include_spoken_script: bool = False
    stream: bool = True


class MentorPersonaUpdateRequest(BaseModel):
    persona: PersonaId


class MentorPersonaResponse(BaseModel):
    persona: PersonaId


class MentorTtsRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2400)
    persona: str | None = None
    emotion: str = Field(default="encouraging", max_length=32)
    pace: str = Field(default="natural", max_length=32)
    client_session_id: str | None = Field(default=None, max_length=128)


class SpeechScriptRequest(BaseModel):
    concept_slug: str = Field(..., min_length=1, max_length=100)
    stage: str = Field(default="learn", max_length=32)
    mode: MentorMode = "teach"
    persona: PersonaId = "study_buddy"
    user_message: str = Field(..., min_length=1, max_length=4000)
    assistant_reply: str | None = Field(default=None, max_length=8000)
    editor_code: str = Field(default="", max_length=20000)
    language: Language = "cpp"
    question_id: str | int | None = None
    trace_summary: str | None = Field(default=None, max_length=2000)
    user_id: UUID | None = None


class SpeechScriptResponse(BaseModel):
    sentences: list[str]
    full_script: str
    persona: PersonaId


class MentorChatResponse(BaseModel):
    concept_slug: str
    mode: MentorMode = "coach"
    persona_used: PersonaId = "study_buddy"
    strategy_used: str
    classified_error_tag: ErrorTag | None
    assistant_response: str
    leak_guard_triggered: bool = False


class CognitiveStateResponse(BaseModel):
    user_id: UUID
    concept_slug: str
    p_mastery: float
    mastery_threshold: float
    is_mastered: bool
    preferred_pedagogy: PedagogyStrategy
    consecutive_failures: int
    valid_attempts_count: int
    error_taxonomy_counts: dict[str, int]
    last_error_tag: ErrorTag | None
    last_strategy_used: PedagogyStrategy | None
    last_strategy_helped: bool | None
    raw_mastery: float = 0.0
    effective_mastery: float = 0.0
    transfer_passes_count: int = 0
    needs_calibration: bool = False
    days_since_last_practice: int | None = None
    is_suspicious_last_attempt: bool = False


class ErrorPatternItem(BaseModel):
    tag: str
    count: int


class OpenDoubtItem(BaseModel):
    doubt_id: UUID
    concept_slug: str
    concept_title: str
    doubt_tag: str
    summary: str
    doubt_summary: str
    category: str = "conceptual_gap"
    linked_error_tag: str | None = None
    confidence: float = 0.8
    status: str


LearnerDoubtDTO = OpenDoubtItem


class DoubtResolveResponse(BaseModel):
    doubt_id: UUID
    concept_slug: str
    concept_title: str
    doubt_tag: str
    summary: str
    doubt_summary: str
    category: str = "conceptual_gap"
    linked_error_tag: str | None = None
    confidence: float = 0.8
    status: str
    resolved_at: datetime | None = None


class CognitiveOverviewResponse(BaseModel):
    user_id: UUID
    username: str
    elo_rating: int
    streak_days: int
    average_mastery: float
    mastered_count: int
    total_concepts: int
    top_error_patterns: list[ErrorPatternItem]
    open_doubts_count: int
    recent_doubts: list[OpenDoubtItem]
    recommended_concept_slug: str
    recommended_concept_title: str
