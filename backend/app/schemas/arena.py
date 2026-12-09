from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.services.domain_types import Language
from app.services.league_engine import CardLeague, StatName


class MatchmakingEnqueueRequest(BaseModel):
    user_id: UUID | None = None
    prefer_bot: bool = False
    focus_concept_slug: str | None = None
    focus_skill_tag: str | None = None


class MatchmakingStatusResponse(BaseModel):
    status: Literal["idle", "queued", "matched"]
    ticket_id: str | None = None
    queue_wait_seconds: float = 0.0
    match_id: UUID | None = None
    is_bot_match: bool | None = None
    opponent_name: str | None = None
    opponent_elo: int | None = None
    drafted_concepts: list[str] = Field(default_factory=list)


class MatchmakingCancelResponse(BaseModel):
    cancelled: bool


class DraftedCardSnapshotDTO(BaseModel):
    concept_slug: str
    card_league: CardLeague
    logic: int
    efficiency: int
    memory: int
    debugging: int


class RankedRoundChallengeDTO(BaseModel):
    round_number: int
    concept_slug: str
    challenge_id: str
    title: str
    prompt: str
    language: Language
    buggy_code: str
    sample_input: str
    expected_output: str
    time_limit_seconds: int
    player1_passed: bool | None = None
    player1_time_ms: int | None = None
    player2_passed: bool | None = None
    player2_time_ms: int | None = None
    round_winner_id: UUID | None = None
    calibration_reason: str | None = None


class RankedMatchStateResponse(BaseModel):
    match_id: UUID
    status: Literal["active", "completed", "forfeited"]
    state_version: int = 1
    server_time: datetime
    round_started_at: datetime | None = None
    round_deadline_at: datetime | None = None
    settled_at: datetime | None = None
    is_bot_match: bool
    player1_id: UUID
    player2_id: UUID | None = None
    bot_name: str | None = None
    bot_elo: int | None = None
    player1_elo_before: int
    player2_elo_before: int
    player1_elo_after: int | None = None
    player2_elo_after: int | None = None
    winner_id: UUID | None = None
    current_round: int
    player1_score: int
    player2_score: int
    opponent_status: str = "Opponent coding..."
    drafted_concepts: list[str]
    player1_cards: list[DraftedCardSnapshotDTO]
    player2_cards: list[DraftedCardSnapshotDTO]
    rounds: list[RankedRoundChallengeDTO]
    settlement: "MatchSettlementDTO | None" = None
    created_at: datetime
    completed_at: datetime | None = None


class RoundSubmitRequest(BaseModel):
    user_id: UUID | None = None
    source_code: str = Field(..., min_length=1, max_length=20000)
    language: Language | None = None
    elapsed_ms: int | None = Field(default=None, ge=0, le=300000)


class RoundProgressionDeltaDTO(BaseModel):
    round_number: int
    concept_slug: str
    previous_league: CardLeague
    new_league: CardLeague
    promoted: bool
    stat_increased: StatName | None = None
    new_effective_stats: dict[str, int]
    p_mastery_before: float
    p_mastery_after: float
    bot_cap_reached: bool = False


class MatchSettlementDTO(BaseModel):
    winner_id: UUID | None = None
    player1_score: int
    player2_score: int
    player1_elo_before: int
    player1_elo_after: int
    elo_delta: int
    player2_elo_after: int | None = None
    player2_elo_delta: int | None = None
    round_deltas: list[RoundProgressionDeltaDTO] = Field(default_factory=list)


class RoundSubmitResponse(BaseModel):
    match_id: UUID
    round_number: int
    state_version: int = 1
    server_time: datetime
    passed: bool
    runtime_ms: int
    solve_time_ms: int = 0
    stderr: str
    round_resolved: bool
    round_winner_id: UUID | None = None
    match_status: Literal["active", "completed", "forfeited"]
    next_round: int | None = None
    settlement: MatchSettlementDTO | None = None


class ArenaDsaProblemSummaryDTO(BaseModel):
    slug: str
    question_id: int
    title: str
    difficulty: Literal["easy", "medium", "hard"]
    tags: list[str]
    mapped_concept_slugs: list[str]
    xp_reward: int
    solved: bool = False
    attempted: bool = False
    attempts_count: int = 0
    best_runtime_ms: int | None = None


class ArenaDsaProblemsListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    total_pages: int
    counts_by_difficulty: dict[str, int]
    solved_by_difficulty: dict[str, int]
    available_tags: list[str]
    items: list[ArenaDsaProblemSummaryDTO]


class ArenaDsaSampleCaseDTO(BaseModel):
    input: str
    output: str


class ArenaDsaProblemDetailResponse(BaseModel):
    slug: str
    question_id: int
    title: str
    difficulty: Literal["easy", "medium", "hard"]
    tags: list[str]
    mapped_concept_slugs: list[str]
    problem_description: str
    default_language: Literal["cpp", "python"] = "cpp"
    starter_code_by_language: dict[str, str]
    sample_cases: list[ArenaDsaSampleCaseDTO]
    xp_reward: int
    solved: bool = False
    best_runtime_ms: int | None = None
    explanation: str | None = None


class ArenaDsaCustomCaseInput(BaseModel):
    input: str = Field(..., min_length=1, max_length=8000)


class ArenaDsaRunRequest(BaseModel):
    language: Literal["cpp", "python"] = "cpp"
    code: str = Field(..., min_length=1, max_length=40000)
    custom_cases: list[ArenaDsaCustomCaseInput] | None = Field(default=None, max_length=5)


class ArenaDsaCaseResultDTO(BaseModel):
    case_index: int
    input: str
    stdout: str
    actual_output: str
    expected_output: str
    passed: bool
    runtime_ms: int
    error: str | None = None


class ArenaDsaRunResponse(BaseModel):
    all_passed: bool
    cases: list[ArenaDsaCaseResultDTO]
    compile_error: str | None = None


class ArenaDsaSubmitRequest(BaseModel):
    user_id: UUID | None = None
    language: Literal["cpp", "python"] = "cpp"
    code: str = Field(..., min_length=1, max_length=40000)


class ArenaDsaConceptImpactDTO(BaseModel):
    slug: str
    title: str
    role: Literal["primary", "detected_in_code"]
    old_score: float
    new_score: float
    delta: float


class ArenaDsaSubmitResponse(BaseModel):
    verdict: Literal[
        "Accepted",
        "Wrong Answer",
        "Time Limit Exceeded",
        "Runtime Error",
        "Compile Error",
    ]
    passed: bool
    runtime_ms: int
    tests_passed: int
    tests_total: int
    error_tag: str | None = None
    failing_detail: str | None = None
    stdout: str = ""
    xp_awarded: int
    elo_delta: int
    new_elo: int
    updated_concept_cards: list[ArenaDsaConceptImpactDTO] = Field(default_factory=list)
    explanation: str | None = None
