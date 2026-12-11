from typing import Literal, cast
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.concept import Question
from app.schemas.cognitive import EvaluateAttemptResponse
from app.schemas.skill_tree import RemediationTargetDTO
from app.services.domain_types import ExecutionResult, Language, Phase


class DemoUserResponse(BaseModel):
    id: UUID
    username: str
    display_name: str = ""
    unlock_all: bool = False
    default_language: str = "cpp"
    xp: int = 0
    elo_rating: int
    streak_days: int


class SampleTestCaseDTO(BaseModel):
    index: int
    stdin: str
    expected_stdout: str


class QuestionSummaryDTO(BaseModel):
    id: str
    title: str
    difficulty: int
    question_type: Literal["code", "mcq", "predict"] = "code"
    options: list[str] | None = None
    supported_languages: list[Language]
    prompt_markdown: str
    starter_code_json: dict[str, str]
    time_limit_ms: int
    memory_limit_mb: int
    sample_test_cases: list[SampleTestCaseDTO]

    @classmethod
    def from_orm_question(cls, question: Question) -> "QuestionSummaryDTO":
        samples: list[SampleTestCaseDTO] = []
        for idx, tc in enumerate(question.test_cases_json or []):
            if bool(tc.get("is_hidden", False)):
                continue
            samples.append(
                SampleTestCaseDTO(
                    index=idx,
                    stdin=str(tc.get("stdin", "")),
                    expected_stdout=str(tc.get("expected_stdout", "")),
                )
            )

        q_type = cast(
            Literal["code", "mcq", "predict"],
            getattr(question, "question_type", None) or "code",
        )
        raw_options = getattr(question, "options_json", None)

        return cls(
            id=question.id,
            title=question.title,
            difficulty=question.difficulty,
            question_type=q_type,
            options=list(raw_options) if raw_options is not None else None,
            supported_languages=[
                cast(Language, lang) for lang in (question.supported_languages or [])
            ],
            prompt_markdown=question.prompt_markdown,
            starter_code_json=dict(question.starter_code_json or {}),
            time_limit_ms=question.time_limit_ms,
            memory_limit_mb=question.memory_limit_mb,
            sample_test_cases=samples,
        )


class ConceptWorkspaceResponse(BaseModel):
    id: UUID
    slug: str
    title: str
    description: str
    difficulty_tier: int
    concept_type: str
    overview_md: str | None
    youtube_playlist_id: str | None
    youtube_video_id: str | None
    video_title: str | None
    local_video_url: str | None = None
    questions: list[QuestionSummaryDTO]
    remediation_targets: list[RemediationTargetDTO] = Field(default_factory=list)


class PublicTestCaseResultDTO(BaseModel):
    index: int
    passed: bool
    is_hidden: bool
    actual_stdout: str | None
    expected_stdout: str | None
    stderr: str | None
    runtime_ms: int


ExecutionVerdict = Literal[
    "ran",
    "passed",
    "failed",
    "compile_error",
    "runtime_error",
    "timeout",
]


class PublicExecutionResponse(BaseModel):
    phase: Phase
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool
    runtime_ms: int
    passed: bool
    execution_mode: Literal["free_run", "evaluate"] = "evaluate"
    status: ExecutionVerdict = "failed"
    passed_cases: int = 0
    total_cases: int = 0
    test_results: list[PublicTestCaseResultDTO]
    sanitizer_triggered: bool = False
    sanitizer_summary: str | None = None
    output_truncated: bool = False

    @classmethod
    def from_execution_result(
        cls, result: ExecutionResult
    ) -> "PublicExecutionResponse":
        is_free_run = result.execution_mode == "free_run"
        public_results: list[PublicTestCaseResultDTO] = []
        first_failing_hidden = False
        found_first_failure = False

        if not is_free_run:
            for tc in result.test_results:
                if not tc.passed and not found_first_failure:
                    found_first_failure = True
                    first_failing_hidden = tc.is_hidden

                if tc.is_hidden:
                    public_results.append(
                        PublicTestCaseResultDTO(
                            index=tc.index,
                            passed=tc.passed,
                            is_hidden=True,
                            actual_stdout=None,
                            expected_stdout=None,
                            stderr=None,
                            runtime_ms=tc.runtime_ms,
                        )
                    )
                else:
                    public_results.append(
                        PublicTestCaseResultDTO(
                            index=tc.index,
                            passed=tc.passed,
                            is_hidden=False,
                            actual_stdout=tc.actual_stdout,
                            expected_stdout=tc.expected_stdout,
                            stderr=tc.stderr,
                            runtime_ms=tc.runtime_ms,
                        )
                    )

        top_stdout = result.stdout
        top_stderr = result.stderr
        if not is_free_run and not result.passed and first_failing_hidden:
            top_stdout = ""
            top_stderr = "Hidden test case failed"

        total_cases = 0 if is_free_run else len(public_results)
        passed_cases = (
            0 if is_free_run else sum(1 for tc in public_results if tc.passed)
        )
        if result.phase == "compile":
            verdict: ExecutionVerdict = "compile_error"
        elif result.timed_out:
            verdict = "timeout"
        elif is_free_run:
            verdict = "ran" if result.passed else "runtime_error"
        else:
            verdict = "passed" if result.passed else "failed"

        return cls(
            phase=result.phase,
            exit_code=result.exit_code,
            stdout=top_stdout,
            stderr=top_stderr,
            timed_out=result.timed_out,
            runtime_ms=result.runtime_ms,
            passed=result.passed,
            execution_mode=result.execution_mode,
            status=verdict,
            passed_cases=passed_cases,
            total_cases=total_cases,
            test_results=public_results,
            sanitizer_triggered=result.sanitizer_triggered,
            sanitizer_summary=result.sanitizer_summary,
            output_truncated=result.output_truncated,
        )


WorkspaceRunResponse = PublicExecutionResponse


class WorkspaceRunRequest(BaseModel):
    language: Language
    source_code: str = Field(..., min_length=1, max_length=20000)
    custom_stdin: str = Field(default="", max_length=10000)
    user_id: UUID | None = None
    concept_slug: str | None = Field(default=None, max_length=100)
    question_id: str | None = Field(default=None, max_length=100)
    execution_mode: Literal["free_run", "evaluate"] | None = None
    mode: str | None = Field(default=None, max_length=32)
    expected_output: str | None = Field(default=None, max_length=10000)


class WorkspaceSubmitRequest(BaseModel):
    user_id: UUID | None = None
    concept_slug: str = Field(..., min_length=1, max_length=100)
    question_id: str = Field(..., min_length=1, max_length=100)
    language: Language | None = None
    source_code: str | None = Field(default=None, max_length=20000)
    code: str | None = Field(default=None, max_length=20000)
    selected_option_index: int | None = Field(default=None, ge=0, le=3)
    paste_burst_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    keystroke_count: int = Field(default=0, ge=0, le=200000)
    elapsed_seconds: int | None = Field(default=None, ge=0, le=86400)


class MinimalCounterexampleDTO(BaseModel):
    stdin: str
    expected_output: str
    actual_output: str
    input_size_label: str


class SuspectedPitfallDTO(BaseModel):
    pitfall_id: str
    label: str
    diagnostic_hint: str | None = None
    confidence: float


class DefenseChallengeDTO(BaseModel):
    defense_token: str
    question_id: str
    stdin: str
    prompt: str = "Predict the exact output your code will produce on this input:"


class WorkspaceDefendRequest(BaseModel):
    defense_token: str = Field(..., min_length=1, max_length=128)
    predicted_output: str = Field(..., max_length=8000)


class WorkspaceDefendResponse(BaseModel):
    defended: bool
    expected_output: str
    mastery_delta: float = 0.0


class WorkspaceSubmitResponse(BaseModel):
    execution: PublicExecutionResponse
    cognitive: EvaluateAttemptResponse
    sanitizer_triggered: bool = False
    sanitizer_summary: str | None = None
    output_truncated: bool = False
    correct_option_index: int | None = None
    explanation: str | None = None
    minimal_counterexample: MinimalCounterexampleDTO | None = None
    suspected_pitfall: SuspectedPitfallDTO | None = None
    defense_challenge: DefenseChallengeDTO | None = None


class UpdateConceptVideoRequest(BaseModel):
    youtube_url: str = Field(default="", max_length=500)
    video_title: str | None = Field(default=None, max_length=200)


class ConceptVideoResponse(BaseModel):
    slug: str
    youtube_video_id: str | None
    local_video_url: str | None
    video_title: str | None


class WorkspaceTraceRequest(BaseModel):
    concept_slug: str = Field(..., min_length=1, max_length=100)
    language: Language
    code: str = Field(..., min_length=1, max_length=16000)
    stdin: str = Field(default="", max_length=4000)
    max_steps: int = Field(default=120, ge=1, le=250)
    user_id: UUID | None = None
    question_id: str | None = Field(default=None, max_length=100)


class TraceStructField(BaseModel):
    name: str
    type_name: str
    value: str
    points_to: str | None = None


class TraceVariable(BaseModel):
    name: str
    type_name: str
    value: str
    address: str | None = None
    points_to: str | None = None
    changed: bool = False
    unsupported: bool = False
    fields: list[TraceStructField] = Field(default_factory=list)


class TraceStackFrame(BaseModel):
    function: str
    variables: list[TraceVariable]


class TraceHeapBlock(BaseModel):
    address: str
    size_bytes: int
    type_label: str | None = None
    alloc_line: int
    freed: bool = False
    freed_line: int | None = None
    leaked: bool = False
    preview: str | None = None
    fields: list[TraceStructField] = Field(default_factory=list)


class TraceStep(BaseModel):
    step_index: int
    line: int
    function: str
    frames: list[TraceStackFrame]
    stdout: str
    heap_blocks: list[TraceHeapBlock] = Field(default_factory=list)


class TraceCheckpointPublic(BaseModel):
    checkpoint_id: str
    step_index: int
    next_line: int
    target_variable: str
    prompt: str
    options: list[str]


class WorkspaceTraceResponse(BaseModel):
    status: Literal["ok", "compile_error", "runtime_error", "timeout"]
    error_message: str | None = None
    error_line: int | None = None
    classified_error_tag: str | None = None
    truncated: bool = False
    steps: list[TraceStep] = Field(default_factory=list)
    leaked_bytes: int = 0
    heap_error: str | None = None
    checkpoints: list[TraceCheckpointPublic] = Field(default_factory=list)


class TracePredictRequest(BaseModel):
    checkpoint_id: str = Field(..., min_length=1, max_length=128)
    selected_answer: str = Field(..., min_length=1, max_length=256)
    user_id: UUID | None = None
    concept_slug: str = Field(..., min_length=1, max_length=100)


class TracePredictResponse(BaseModel):
    correct: bool
    expected_answer: str
    explanation: str
    trace_predictions_passed: int
    trace_predictions_total: int
    effective_mastery: float
