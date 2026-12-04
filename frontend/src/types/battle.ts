import type { ConceptType, Language } from "@/types/workspace";

export type BattleStatus = "ACTIVE" | "WIN" | "LOSS";
export type CardRarity = "BRONZE" | "SILVER" | "GOLD" | "FOIL";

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
  active_challenge: PvpChallenge | null;
  last_round_result: PvpRoundResult | null;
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
