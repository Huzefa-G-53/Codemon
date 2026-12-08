import type { ConceptType, Language } from "@/types/workspace";

export type BattleStatus = "ACTIVE" | "WIN" | "LOSS";
export type CardRarity = "BRONZE" | "SILVER" | "GOLD" | "FOIL";
export type CardLeague = "unranked" | "bronze" | "silver" | "gold" | "diamond";
export type StatName = "logic" | "efficiency" | "memory" | "debugging";
export type PvpSeatStatus = "editing" | "compiling" | "fault";

export interface CardFourStats {
  logic: number;
  efficiency: number;
  memory: number;
  debugging: number;
}

export interface SynergyBonus {
  id: string;
  name: string;
  description: string;
  bonus_type: "shield" | "crit" | "flat_damage";
  value: number;
}

export interface BattleStartRequest {
  user_id: string;
  boss_slug: string;
  loadout_slugs?: string[];
}

export interface PvpCreateRequest {
  user_id: string;
  loadout_slugs?: string[];
}

export interface PvpJoinRequest {
  room_code: string;
  guest_name: string;
  guest_user_id?: string | null;
  loadout_slugs?: string[];
}

export interface PvpStreamEvent {
  type: "connected" | "opponent_status" | "room_updated";
  room_code: string;
  seat?: "host" | "guest";
  status?: PvpSeatStatus;
  phase?: string;
  ts?: string;
}

export interface CardStats {
  ovr: number;
  rarity: CardRarity;
  logic: number;
  memory: number;
  syntax: number;
  debug: number;
  tracing: number;
  power: number;
}

export interface BattleCard {
  concept_id: string;
  slug: string;
  title: string;
  concept_type: ConceptType;
  p_mastery: number;
  attack_power: number;
  is_sealed: boolean;
  ovr: number;
  rarity: CardRarity;
  stats: CardStats;
  card_league?: CardLeague;
  arena_eligible?: boolean;
  arena_wins?: number;
  arena_losses?: number;
  base_stats?: CardFourStats | null;
  effective_stats?: CardFourStats | null;
  next_league?: CardLeague | null;
  next_league_requirements?: string;
}

export interface BossInfo {
  slug: string;
  name: string;
  tier: number;
  boss_elo: number;
  max_hp: number;
  attack_power: number;
  specialty: ConceptType;
  description: string;
}

export interface BattleMatchRecord {
  id: string;
  boss_slug: string;
  boss_name: string;
  boss_elo: number;
  outcome: "WIN" | "LOSS";
  turns_taken: number;
  elo_before: number;
  elo_after: number;
  elo_delta: number;
  created_at: string;
}

export interface BattleLobbyResponse {
  user_id: string;
  username: string;
  elo_rating: number;
  deck: BattleCard[];
  bosses: BossInfo[];
  recent_matches: BattleMatchRecord[];
}

export interface BattleBossState {
  slug: string;
  name: string;
  boss_elo: number;
  max_hp: number;
  hp: number;
  attack_power: number;
  specialty?: ConceptType;
}

export interface BattleState {
  battle_id: string;
  user_id: string;
  boss: BattleBossState;
  player_max_hp: number;
  player_hp: number;
  turn: number;
  deck: BattleCard[];
  active_synergies?: SynergyBonus[];
  status: BattleStatus;
  has_pending_challenge: boolean;
}

export interface ActiveChallenge {
  challenge_id: string;
  concept_slug: string;
  title: string;
  prompt: string;
  language: Language;
  buggy_code: string;
  sample_input: string;
  expected_output: string;
  time_limit_seconds: number;
  card_attack_power: number;
  untimed?: boolean;
}

export type MicroChallengeDTO = ActiveChallenge;

export interface BattleTurnResponse {
  passed: boolean;
  is_correct: boolean;
  timed_out: boolean;
  is_crit?: boolean;
  explanation: string;
  feedback?: string | null;
  classified_error_tag?: string | null;
  remediation_workspace_url?: string | null;
  modifiers_triggered: string[];
  damage_to_boss: number;
  damage_to_player: number;
  speed_bonus: number;
  elo_before: number | null;
  elo_after: number | null;
  elo_delta: number | null;
  battle: BattleState;
}

export type BattleResolveResponse = BattleTurnResponse;

export interface PvpSeat {
  name: string;
  elo: number;
  hp: number;
  max_hp: number;
  picked_slug: string | null;
  has_answered: boolean;
  deck: BattleCard[];
}

export interface PvpChallenge {
  challenge_id: string;
  concept_slug: string;
  title: string;
  prompt: string;
  language: Language;
  buggy_code: string;
  sample_input: string;
  expected_output: string;
  time_limit_seconds: number;
}

export type PvpChallengeDTO = PvpChallenge;

export interface PvpRoundResult {
  explanation: string;
  host_correct: boolean;
  guest_correct: boolean;
  host_damage_dealt: number;
  guest_damage_dealt: number;
  modifiers_triggered: string[];
  host_modifiers?: string[];
  guest_modifiers?: string[];
  feedback?: string | null;
  host_feedback?: string | null;
  guest_feedback?: string | null;
  classified_error_tag?: string | null;
  host_error_tag?: string | null;
  guest_error_tag?: string | null;
}

export interface PvpRoomResponse {
  room_code: string;
  status: "WAITING" | "ACTIVE" | "WIN" | "LOSS";
  ranked?: boolean;
  round_number: number;
  round_phase: "PICK" | "CHALLENGE" | "DONE";
  seat_token?: string | null;
  host: PvpSeat;
  guest: PvpSeat | null;
  active_synergies?: SynergyBonus[];
  active_challenge: PvpChallenge | null;
  last_round_result: PvpRoundResult | null;
  remediation_workspace_url?: string | null;
  elo_before: number | null;
  elo_after: number | null;
  elo_delta: number | null;
}

export type PvpRoomSnapshot = PvpRoomResponse;

export interface LeaderboardEntry {
  rank: number;
  user_id: string;
  username: string;
  elo_rating: number;
  mastered_concepts: number;
  total_wins: number;
  total_matches: number;
}

// Competitive Progression Stage 2 & 3 — Ranked Matchmaking & 3-Round Duels
export interface MatchmakingStatusResponse {
  status: "idle" | "queued" | "matched";
  ticket_id?: string | null;
  queue_wait_seconds: number;
  match_id?: string | null;
  is_bot_match?: boolean | null;
  opponent_name?: string | null;
  opponent_elo?: number | null;
  drafted_concepts: string[];
}

export interface DraftedCardSnapshot {
  concept_slug: string;
  card_league: CardLeague;
  logic: number;
  efficiency: number;
  memory: number;
  debugging: number;
}

export interface RankedRoundChallenge {
  round_number: number;
  concept_slug: string;
  challenge_id: string;
  title: string;
  prompt: string;
  language: Language;
  buggy_code: string;
  sample_input: string;
  expected_output: string;
  time_limit_seconds: number;
  player1_passed?: boolean | null;
  player1_time_ms?: number | null;
  player2_passed?: boolean | null;
  player2_time_ms?: number | null;
  round_winner_id?: string | null;
  calibration_reason?: string | null;
}

export interface RoundProgressionDelta {
  round_number: number;
  concept_slug: string;
  previous_league: CardLeague;
  new_league: CardLeague;
  promoted: boolean;
  stat_increased?: StatName | null;
  new_effective_stats: Record<string, number>;
  p_mastery_before: number;
  p_mastery_after: number;
  bot_cap_reached: boolean;
}

export interface MatchSettlement {
  winner_id?: string | null;
  player1_score: number;
  player2_score: number;
  player1_elo_before: number;
  player1_elo_after: number;
  elo_delta: number;
  player2_elo_after?: number | null;
  player2_elo_delta?: number | null;
  round_deltas: RoundProgressionDelta[];
}

export interface RankedMatchStateResponse {
  match_id: string;
  status: "active" | "completed" | "forfeited";
  state_version: number;
  server_time: string;
  round_started_at?: string | null;
  round_deadline_at?: string | null;
  settled_at?: string | null;
  is_bot_match: boolean;
  player1_id: string;
  player2_id?: string | null;
  bot_name?: string | null;
  bot_elo?: number | null;
  player1_elo_before: number;
  player2_elo_before: number;
  player1_elo_after?: number | null;
  player2_elo_after?: number | null;
  winner_id?: string | null;
  current_round: number;
  player1_score: number;
  player2_score: number;
  opponent_status: string;
  drafted_concepts: string[];
  player1_cards: DraftedCardSnapshot[];
  player2_cards: DraftedCardSnapshot[];
  rounds: RankedRoundChallenge[];
  settlement?: MatchSettlement | null;
  created_at: string;
  completed_at?: string | null;
}

export interface RoundSubmitResponse {
  match_id: string;
  round_number: number;
  state_version: number;
  server_time: string;
  passed: boolean;
  runtime_ms: number;
  solve_time_ms: number;
  stderr: string;
  round_resolved: boolean;
  round_winner_id?: string | null;
  match_status: "active" | "completed" | "forfeited";
  next_round?: number | null;
  settlement?: MatchSettlement | null;
}
