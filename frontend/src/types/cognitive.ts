export interface HintDependencyDecay {
  early_hint_rate: number;
  recent_hint_rate: number;
  delta: number;
  total_assisted_passes: number;
  total_unassisted_passes: number;
}

export interface DebugVelocity {
  median_recovery_seconds: number | null;
  resolved_fault_chains: number;
  fastest_recovery_seconds: number | null;
}

export interface TransferReadiness {
  unassisted_transfer_rate: number;
  transfer_passes: number;
  transfer_attempts: number;
  trace_prediction_accuracy: number;
}

export interface RetentionHealth {
  active_mastered_count: number;
  decayed_count: number;
  average_effective_mastery: number;
  average_raw_mastery: number;
}

export interface ConceptAnalytics {
  slug: string;
  title: string;
  tier: number;
  raw_mastery: number;
  effective_mastery: number;
  needs_calibration: boolean;
  passes_count: number;
  transfer_passes_count: number;
  arena_win_rate: number | null;
  dominant_error_tag: string | null;
}

export interface CohortBenchmark {
  cohort_avg_mastery: number;
  cohort_avg_transfer_rate: number;
  cohort_median_debug_sec: number | null;
}

export interface AnalyticsOverview {
  hint_dependency_decay: HintDependencyDecay;
  debug_velocity: DebugVelocity;
  transfer_readiness: TransferReadiness;
  retention_health: RetentionHealth;
  concept_breakdown: ConceptAnalytics[];
  cohort_benchmark: CohortBenchmark;
}
