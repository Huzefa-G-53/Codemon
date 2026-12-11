"""Pydantic DTOs for Bug Hunt solo practice API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.services.bug_hunt_judge import BugHuntVerdictType
from app.services.domain_types import BugClass, ErrorTag, Language


class BugHuntChallengeSummaryDTO(BaseModel):
    challenge_id: str
    concept_slug: str
    concept_title: str
    title: str
    language: Language
    difficulty_beta: float
    skill_tags: list[str]
    input_kind: Literal["int_list", "int_pair", "single_int", "string", "matrix_2d"]
    user_best_score: int | None = None
    user_solved: bool = False
    generated: bool = False
    has_pool: bool = False


class BugHuntConstraintsDTO(BaseModel):
    min_value: int | None = None
    max_value: int | None = None
    min_length: int | None = None
    max_length: int | None = None
    min_rows: int | None = None
    max_rows: int | None = None
    min_cols: int | None = None
    max_cols: int | None = None
    allowed_charset: str | None = None
    sorted: bool = False
    distinct: bool = False
    extra_header_ints: int = 0
    extra_min_value: int | None = None
    extra_max_value: int | None = None


class BugHuntInputSpecDTO(BaseModel):
    input_kind: Literal["int_list", "int_pair", "single_int", "string", "matrix_2d"]
    max_stdin_chars: int
    constraints: BugHuntConstraintsDTO


class BugHuntSampleTestDTO(BaseModel):
    stdin: str
    expected_stdout: str


class BugHuntAttemptCreateRequest(BaseModel):
    challenge_id: str = Field(..., min_length=1, max_length=100)


class BugHuntAttemptRegenerateRequest(BaseModel):
    concept_slug: str = Field(..., min_length=1, max_length=100)


class BugHuntAttemptResponse(BaseModel):
    attempt_id: UUID
    challenge_id: str
    concept_slug: str
    concept_title: str
    title: str
    language: Language
    status: Literal["in_progress", "broken", "abandoned"]
    task_markdown: str
    ai_code: str
    input_spec: BugHuntInputSpecDTO
    comparison_mode: Literal["exact", "float_tol", "unordered_lines"]
    sample_tests: list[BugHuntSampleTestDTO]
    probe_budget: int
    probes_used: int
    probes_remaining: int
    hints_used: int
    total_hints: int
    hints_revealed: list[str]
    can_accuse: bool
    started_at: datetime
    generated: bool = False
    has_pool: bool = False


class BugHuntProbeRequest(BaseModel):
    stdin: str = Field(..., max_length=16384)


class BugHuntProbeResponse(BaseModel):
    verdict: BugHuntVerdictType
    expected_stdout: str
    actual_stdout: str
    stderr_excerpt: str
    error_tag: ErrorTag | None = None
    sanitizer_summary: str | None = None
    reason: str | None = None
    runtime_ms: int = 0
    probe_consumed: bool
    probes_used: int
    probes_remaining: int
    status: Literal["in_progress", "broken", "abandoned"]
    can_accuse: bool


class BugHuntHintResponse(BaseModel):
    hint_index: int
    hint: str
    hints_used: int
    hints_remaining: int
    hints_revealed: list[str]


class BugHuntAccuseRequest(BaseModel):
    line: int = Field(..., ge=1)
    bug_class: BugClass


class BugHuntScoreBreakdownDTO(BaseModel):
    break_points: int
    locate_points: int
    class_points: int
    minimal_bonus: int
    raw_total: int
    hint_multiplier: float
    final_score: int
    located_correct: bool
    class_correct: bool


class BugHuntAccuseResponse(BaseModel):
    attempt_id: UUID
    status: Literal["broken"]
    score_breakdown: BugHuntScoreBreakdownDTO
    bug_lines: list[int]
    bug_class: BugClass
    subconcept: str | None = None
    breaking_stdin: str
    explanation_markdown: str
    bkt_mastery_after: float | None = None
    skill_deltas: dict[str, float] = Field(default_factory=dict)


class BugHuntAbandonResponse(BaseModel):
    attempt_id: UUID
    status: Literal["abandoned"]
    revealed_breaking_input: str
    bug_lines: list[int]
    bug_class: BugClass
    subconcept: str | None = None
    explanation_markdown: str
    bkt_penalty_applied: bool = False
