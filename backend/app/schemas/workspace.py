from typing import Literal, cast
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.concept import Question
from app.schemas.cognitive import EvaluateAttemptResponse
from app.services.domain_types import ExecutionResult, Language, Phase


class DemoUserResponse(BaseModel):
    id: UUID
    username: str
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

        return cls(
            id=question.id,
            title=question.title,
            difficulty=question.difficulty,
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


class PublicTestCaseResultDTO(BaseModel):
    index: int
    passed: bool
    is_hidden: bool
    actual_stdout: str | None
    expected_stdout: str | None
    stderr: str | None
    runtime_ms: int


class PublicExecutionResponse(BaseModel):
    phase: Phase
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool
    runtime_ms: int
    passed: bool
    test_results: list[PublicTestCaseResultDTO]

    @classmethod
    def from_execution_result(
        cls, result: ExecutionResult
    ) -> "PublicExecutionResponse":
        public_results: list[PublicTestCaseResultDTO] = []
        first_failing_hidden = False
        found_first_failure = False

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
        if not result.passed and first_failing_hidden:
            top_stdout = ""
            top_stderr = "Hidden test case failed"

        return cls(
            phase=result.phase,
            exit_code=result.exit_code,
            stdout=top_stdout,
            stderr=top_stderr,
            timed_out=result.timed_out,
            runtime_ms=result.runtime_ms,
            passed=result.passed,
            test_results=public_results,
        )


class WorkspaceRunRequest(BaseModel):
    language: Language
    source_code: str = Field(..., min_length=1, max_length=20000)
    custom_stdin: str = Field(default="", max_length=10000)


class WorkspaceSubmitRequest(BaseModel):
    user_id: UUID
    concept_slug: str = Field(..., min_length=1, max_length=100)
    question_id: str = Field(..., min_length=1, max_length=100)
    language: Language
    source_code: str = Field(..., min_length=1, max_length=20000)


class WorkspaceSubmitResponse(BaseModel):
    execution: PublicExecutionResponse
    cognitive: EvaluateAttemptResponse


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
    language: Literal["python", "c"]
    code: str = Field(..., min_length=1, max_length=16000)
    stdin: str = Field(default="", max_length=4000)
    max_steps: int = Field(default=30, ge=1, le=50)


class TraceVariable(BaseModel):
    name: str
    type_name: str
    value: str
    address: str | None = None
    points_to: str | None = None
    changed: bool = False


class TraceStackFrame(BaseModel):
    function: str
    variables: list[TraceVariable]


class TraceStep(BaseModel):
    step_index: int
    line: int
    function: str
    frames: list[TraceStackFrame]
    stdout: str


class WorkspaceTraceResponse(BaseModel):
    status: Literal["ok", "compile_error", "runtime_error", "timeout"]
    error_message: str | None = None
    classified_error_tag: str | None = None
    truncated: bool = False
    steps: list[TraceStep] = Field(default_factory=list)
