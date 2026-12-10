from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.services.battle_engine import CardRarity
from app.services.domain_types import ConceptType, Language
from app.services.league_engine import CardLeague


class CardFourStatsDTO(BaseModel):
    logic: int
    efficiency: int
    memory: int
    debugging: int


class SynergyBonusDTO(BaseModel):
    id: str
    name: str
    description: str
    bonus_type: Literal["shield", "crit", "flat_damage"]
    value: float


class CardStatsDTO(BaseModel):
    ovr: int
    rarity: CardRarity
    logic: int
    memory: int
    syntax: int
    debug: int
    tracing: int
    power: int


class BattleCardDTO(BaseModel):
    concept_id: str
    slug: str
    title: str
    concept_type: ConceptType
    p_mastery: float
    attack_power: int
    is_sealed: bool
    ovr: int
    rarity: CardRarity
    stats: CardStatsDTO
    card_league: CardLeague = "unranked"
    arena_eligible: bool = False
    arena_wins: int = 0
    arena_losses: int = 0
    base_stats: CardFourStatsDTO | None = None
    effective_stats: CardFourStatsDTO | None = None
    next_league: CardLeague | None = None
    next_league_requirements: str = ""


class BossCatalogDTO(BaseModel):
    slug: str
    name: str
    tier: int
    boss_elo: int
    max_hp: int
    attack_power: int
    specialty: ConceptType
    description: str


class BattleMatchHistoryDTO(BaseModel):
    id: UUID
    boss_slug: str
    boss_name: str
    boss_elo: int
    outcome: Literal["WIN", "LOSS"]
    turns_taken: int
    elo_before: int
    elo_after: int
    elo_delta: int
    created_at: datetime


class BattleLobbyResponse(BaseModel):
    user_id: UUID
    username: str
    elo_rating: int
    deck: list[BattleCardDTO]
    bosses: list[BossCatalogDTO]
    recent_matches: list[BattleMatchHistoryDTO]


class BattleStartRequest(BaseModel):
    user_id: UUID | None = None
    boss_slug: str = Field(..., min_length=1, max_length=64)
    loadout_slugs: list[str] = Field(default_factory=list, max_length=3)


class BattleBossStateDTO(BaseModel):
    slug: str
    name: str
    boss_elo: int
    max_hp: int
    hp: int
    attack_power: int
    specialty: ConceptType = "memory_and_pointers"


class BattleStateResponse(BaseModel):
    battle_id: str
    user_id: UUID
    boss: BattleBossStateDTO
    player_max_hp: int
    player_hp: int
    turn: int
    deck: list[BattleCardDTO]
    active_synergies: list[SynergyBonusDTO] = Field(default_factory=list)
    status: Literal["ACTIVE", "WIN", "LOSS"]
    has_pending_challenge: bool


class BattleDrawRequest(BaseModel):
    concept_slug: str = Field(..., min_length=1, max_length=100)
    untimed: bool = False


class BattleDrawResponse(BaseModel):
    challenge_id: str
    concept_slug: str
    title: str
    prompt: str
    language: Language
    buggy_code: str
    sample_input: str
    expected_output: str
    time_limit_seconds: int
    card_attack_power: int
    untimed: bool = False


ArenaChallengePayload = BattleDrawResponse


class BattleResolveRequest(BaseModel):
    challenge_id: str = Field(..., min_length=1, max_length=64)
    submitted_code: str = Field(..., min_length=1, max_length=16000)


BattleAnswerRequest = BattleResolveRequest


class BattleTurnResponse(BaseModel):
    passed: bool
    is_correct: bool
    timed_out: bool
    is_crit: bool = False
    explanation: str
    feedback: str | None = None
    classified_error_tag: str | None = None
    modifiers_triggered: list[str] = Field(default_factory=list)
    damage_to_boss: int
    damage_to_player: int
    speed_bonus: int
    elo_before: int | None = None
    elo_after: int | None = None
    elo_delta: int | None = None
    remediation_workspace_url: str | None = None
    battle: BattleStateResponse


BattleAnswerResponse = BattleTurnResponse


# ---------------------------------------------------------------------------
# 1v1 Friend PvP Room Duel Schemas
# ---------------------------------------------------------------------------


class PvpCreateRequest(BaseModel):
    user_id: UUID | None = None
    ranked: bool = False
    loadout_slugs: list[str] = Field(default_factory=list, max_length=3)


class PvpJoinRequest(BaseModel):
    room_code: str = Field(..., min_length=4, max_length=12)
    guest_name: str = Field(..., min_length=1, max_length=50)
    guest_user_id: UUID | None = None
    loadout_slugs: list[str] = Field(default_factory=list, max_length=3)


class PvpStatusUpdateRequest(BaseModel):
    seat: Literal["host", "guest"]
    seat_token: str = Field(..., min_length=1, max_length=128)
    status: Literal["editing", "compiling", "fault"]


class PvpPlayRequest(BaseModel):
    seat: Literal["host", "guest"]
    seat_token: str = Field(..., min_length=1, max_length=128)
    concept_slug: str = Field(..., min_length=1, max_length=100)


class PvpAnswerRequest(BaseModel):
    seat: Literal["host", "guest"]
    seat_token: str = Field(..., min_length=1, max_length=128)
    challenge_id: str = Field(..., min_length=1, max_length=64)
    submitted_code: str = Field(..., min_length=1, max_length=16000)


class PvpSeatDTO(BaseModel):
    name: str
    elo: int
    hp: int
    max_hp: int
    picked_slug: str | None = None
    has_answered: bool = False
    deck: list[BattleCardDTO]


class PvpChallengeDTO(BaseModel):
    challenge_id: str
    concept_slug: str
    title: str
    prompt: str
    language: Language
    buggy_code: str
    sample_input: str
    expected_output: str
    time_limit_seconds: int


class PvpRoundResultDTO(BaseModel):
    explanation: str
    host_correct: bool
    guest_correct: bool
    host_damage_dealt: int
    guest_damage_dealt: int
    modifiers_triggered: list[str] = Field(default_factory=list)
    host_modifiers: list[str] = Field(default_factory=list)
    guest_modifiers: list[str] = Field(default_factory=list)
    feedback: str | None = None
    host_feedback: str | None = None
    guest_feedback: str | None = None
    classified_error_tag: str | None = None
    host_error_tag: str | None = None
    guest_error_tag: str | None = None


PvpRoundResult = PvpRoundResultDTO


class PvpRoomResponse(BaseModel):
    room_code: str
    status: Literal["WAITING", "ACTIVE", "WIN", "LOSS"]
    ranked: bool = False
    round_number: int
    round_phase: Literal["PICK", "CHALLENGE", "DONE"]
    seat_token: str | None = None
    host: PvpSeatDTO
    guest: PvpSeatDTO | None = None
    active_synergies: list[SynergyBonusDTO] = Field(default_factory=list)
    active_challenge: PvpChallengeDTO | None = None
    last_round_result: PvpRoundResultDTO | None = None
    remediation_workspace_url: str | None = None
    elo_before: int | None = None
    elo_after: int | None = None
    elo_delta: int | None = None


PvpRoomSnapshot = PvpRoomResponse


class LeaderboardEntryDTO(BaseModel):
    rank: int
    username: str
    elo_rating: int
    mastered_concepts: int
    total_wins: int
    total_matches: int
