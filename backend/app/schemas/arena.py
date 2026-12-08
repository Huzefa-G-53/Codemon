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
