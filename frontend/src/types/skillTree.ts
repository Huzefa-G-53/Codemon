import type { ConceptType, PedagogyStrategy } from "@/types/workspace";

export type NodeStatus = "LOCKED" | "UNLOCKED" | "MASTERED";

export interface SkillTreeNode {
  id: string;
  slug: string;
  title: string;
  description: string;
  concept_type: ConceptType;
  difficulty_tier: number;
  mastery_threshold: number;
  p_mastery: number;
  valid_attempts_count: number;
  preferred_pedagogy: PedagogyStrategy;
  status: NodeStatus;
  prerequisite_ids: string[];
  missing_prerequisite_titles: string[];
  unlock_progress: number;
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
