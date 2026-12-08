import type { ConceptType, Language, PedagogyStrategy } from "@/types/workspace";

export type NodeStatus = "LOCKED" | "UNLOCKED" | "MASTERED";

export interface RemediationTarget {
  concept_slug: string;
  concept_title: string;
  reason: string;
  recommended_stage: "practice";
}

export interface SkillTreeNode {
  id: string;
  slug: string;
  title: string;
  description: string;
  concept_type: ConceptType;
  difficulty_tier: number;
  mastery_threshold: number;
  p_mastery: number;
  raw_mastery?: number;
  effective_mastery?: number;
  valid_attempts_count: number;
  transfer_passes_count?: number;
  needs_calibration?: boolean;
  days_since_last_practice?: number | null;
  preferred_pedagogy: PedagogyStrategy;
  status: NodeStatus;
  prerequisite_ids: string[];
  missing_prerequisite_titles: string[];
  unlock_progress: number;
  remediation_targets?: RemediationTarget[];
  card_league?: import("@/types/battle").CardLeague;
  arena_eligible?: boolean;
  arena_wins?: number;
  arena_losses?: number;
  base_stats?: import("@/types/battle").CardFourStats | null;
  effective_stats?: import("@/types/battle").CardFourStats | null;
  next_league?: import("@/types/battle").CardLeague | null;
  next_league_requirements?: string;
}

export interface TestOutStartResponse {
  test_out_token: string;
  concept_slug: string;
  title: string;
  prompt: string;
  starter_code: string;
  language: Language;
  sample_input: string;
  expected_output: string;
  time_limit_seconds: number;
}

export interface TestOutSubmitResponse {
  passed: boolean;
  unlocked_children: string[];
  error_tag?: string | null;
  feedback?: string | null;
}

export interface SkillTreeEdge {
  id: string;
  source: string;
  target: string;
  is_satisfied: boolean;
}

export interface SkillTreeSummary {
  total_nodes: number;
  mastered_count: number;
  unlocked_count: number;
  locked_count: number;
}

export interface SkillTreeResponse {
  user_id: string;
  nodes: SkillTreeNode[];
  edges: SkillTreeEdge[];
  summary: SkillTreeSummary;
}
