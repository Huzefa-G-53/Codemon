from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.services.domain_types import (
    ErrorTag,
    Language,
    MentorMode,
    PedagogyStrategy,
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


class ChatHistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class MentorChatRequest(BaseModel):
    user_id: UUID
    concept_slug: str = Field(..., min_length=1, max_length=100)
    language: Language
    phase: Phase = "run"
    exit_code: int | None = None
    message: str = Field(..., min_length=1, max_length=4000)
    history: list[ChatHistoryTurn] = Field(default_factory=list, max_length=12)
    code_snapshot: str | None = Field(default=None, max_length=20000)
    stderr_snapshot: str | None = Field(default=None, max_length=20000)
    video_context: str | None = Field(default=None, max_length=500)
    mode: MentorMode = "coach"
    stream: bool = True


class MentorChatResponse(BaseModel):
    concept_slug: str
    mode: MentorMode = "coach"
    strategy_used: PedagogyStrategy
    classified_error_tag: ErrorTag | None
    assistant_response: str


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
    status: str


class DoubtResolveResponse(BaseModel):
    doubt_id: UUID
    concept_slug: str
    concept_title: str
    doubt_tag: str
    summary: str
    doubt_summary: str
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
