import type { Language } from "@/types/workspace";

export type BugClass =
  | "off_by_one"
  | "empty_container_guard"
  | "boundary_condition"
  | "use_after_free"
  | "out_of_bounds"
  | "integer_overflow"
  | "uninitialized_read"
  | "aliasing_mutation"
  | "wrong_operator"
  | "missing_base_case"
  | "duplicate_handling";

export const BUG_CLASS_OPTIONS: Array<{
  value: BugClass;
  label: string;
  hint: string;
}> = [
  { value: "off_by_one", label: "Off-by-One", hint: "Loop or index shifted by 1" },
  {
    value: "empty_container_guard",
    label: "Empty Container Guard",
    hint: "Missing empty/null check before pop/peek",
  },
  {
    value: "boundary_condition",
    label: "Boundary Condition",
    hint: "Edge interval or termination check flaw",
  },
  {
    value: "use_after_free",
    label: "Use-After-Free",
    hint: "Reading/dereferencing freed or out-of-scope memory",
  },
  {
    value: "out_of_bounds",
    label: "Out of Bounds",
    hint: "Read/write past allocated buffer limits",
  },
  {
    value: "integer_overflow",
    label: "Integer Overflow",
    hint: "32-bit signed arithmetic overflow",
  },
  {
    value: "uninitialized_read",
    label: "Uninitialized Read",
    hint: "Reading variable before initialization",
  },
  {
    value: "aliasing_mutation",
    label: "Aliasing Mutation",
    hint: "Two pointers/refs aliasing the same address",
  },
  {
    value: "wrong_operator",
    label: "Wrong Operator",
    hint: "Incorrect comparison, bitwise, or arithmetic op",
  },
  {
    value: "missing_base_case",
    label: "Missing Base Case",
    hint: "Recursion omits base termination case",
  },
  {
    value: "duplicate_handling",
    label: "Duplicate Handling",
    hint: "Repeated values skipped or mishandled",
  },
];

export type BugHuntInputKind =
  | "int_list"
  | "int_pair"
  | "single_int"
  | "string"
  | "matrix_2d";

export type BugHuntVerdictType =
  | "BROKEN_OUTPUT"
  | "BROKEN_CRASH"
  | "BROKEN_TIMEOUT"
  | "SURVIVED"
  | "INVALID_INPUT";

export interface BugHuntConstraints {
  min_value?: number | null;
  max_value?: number | null;
  min_length?: number | null;
  max_length?: number | null;
  min_rows?: number | null;
  max_rows?: number | null;
  min_cols?: number | null;
  max_cols?: number | null;
  allowed_charset?: string | null;
  sorted?: boolean;
  distinct?: boolean;
  extra_header_ints?: number;
  extra_min_value?: number | null;
  extra_max_value?: number | null;
}

export interface BugHuntInputSpec {
  input_kind: BugHuntInputKind;
  max_stdin_chars: number;
  constraints: BugHuntConstraints;
}

export interface BugHuntSampleTest {
  stdin: string;
  expected_stdout: string;
}

export interface BugHuntChallengeSummary {
  challenge_id: string;
  concept_slug: string;
  concept_title: string;
  title: string;
  language: Language;
  difficulty_beta: number;
  skill_tags: string[];
  input_kind: BugHuntInputKind;
  user_best_score: number | null;
  user_solved: boolean;
  generated?: boolean;
  has_pool?: boolean;
}

export type BugHuntSourcePref = "live" | "pool" | "auto";

export type BugHuntSource = "live" | "pool" | "pool_fallback";

export interface BugHuntBootstrap {
  challenges: BugHuntChallengeSummary[];
  bug_hunt_source_pref: BugHuntSourcePref;
  live_enabled: boolean;
}

export type BugHuntLiveStage =
  | "queued"
  | "writing_code"
  | "planting_bug"
  | "verifying"
  | "ready"
  | "fallback";

export interface BugHuntLiveStageEntry {
  stage: BugHuntLiveStage;
  elapsed_ms: number;
}

export interface BugHuntAttempt {
  attempt_id: string;
  challenge_id: string;
  concept_slug: string;
  concept_title: string;
  title: string;
  language: Language;
  status: "in_progress" | "broken" | "abandoned";
  task_markdown: string;
  ai_code: string;
  input_spec: BugHuntInputSpec;
  comparison_mode: "exact" | "float_tol" | "unordered_lines";
  sample_tests: BugHuntSampleTest[];
  probe_budget: number;
  probes_used: number;
  probes_remaining: number;
  hints_used: number;
  total_hints: number;
  hints_revealed: string[];
  can_accuse: boolean;
  started_at: string;
  generated?: boolean;
  has_pool?: boolean;
  generated_live?: boolean;
  llm_model?: string | null;
  generation_ms?: number | null;
  source?: BugHuntSource;
  prefetched?: boolean;
  fallback_notice?: string | null;
}

export interface BugHuntProbeVerdict {
  verdict: BugHuntVerdictType;
  expected_stdout: string;
  actual_stdout: string;
  stderr_excerpt: string;
  error_tag: string | null;
  sanitizer_summary: string | null;
  reason: string | null;
  runtime_ms: number;
  probe_consumed: boolean;
  probes_used: number;
  probes_remaining: number;
  status: "in_progress" | "broken" | "abandoned";
  can_accuse: boolean;
}

export interface BugHuntHintResponse {
  hint_index: number;
  hint: string;
  hints_used: number;
  hints_remaining: number;
  hints_revealed: string[];
}

export interface BugHuntScoreBreakdown {
  break_points: number;
  locate_points: number;
  class_points: number;
  minimal_bonus: number;
  raw_total: number;
  hint_multiplier: number;
  final_score: number;
  located_correct: boolean;
  class_correct: boolean;
}

export interface BugHuntAccuseResponse {
  attempt_id: string;
  status: "broken";
  score_breakdown: BugHuntScoreBreakdown;
  bug_lines: number[];
  bug_class: BugClass;
  subconcept?: string | null;
  solution_style?: string | null;
  code_diff?: string | null;
  breaking_stdin: string;
  explanation_markdown: string;
  bkt_mastery_after: number | null;
  skill_deltas: Record<string, number>;
}

export interface BugHuntAbandonResponse {
  attempt_id: string;
  status: "abandoned";
  revealed_breaking_input: string;
  bug_lines: number[];
  bug_class: BugClass;
  subconcept?: string | null;
  solution_style?: string | null;
  code_diff?: string | null;
  explanation_markdown: string;
  bkt_penalty_applied: boolean;
}
