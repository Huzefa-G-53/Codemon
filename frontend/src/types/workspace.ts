export type Language = "c" | "cpp" | "java" | "python";
export const ALL_LANGUAGES: Language[] = ["c", "cpp", "java", "python"];
export const LANGUAGE_LABELS: Record<Language, string> = {
  c: "C17",
  cpp: "C++20",
  java: "Java",
  python: "Python",
};
export type Phase = "compile" | "run";
export type ConceptType =
  | "foundational_logic"
  | "memory_and_pointers"
  | "recursive_abstraction"
  | "pointer_data_structures";
export type MentorMode = "teach" | "coach";
export type MentorPersonaId =
  | "study_buddy"
  | "oversmart_rival"
  | "storyteller_prof"
  | "systems_architect";

export interface PersonaMeta {
  id: MentorPersonaId;
  label: string;
  tagline: string;
  rate: number;
  pitch: number;
}

export const PERSONA_META: Record<MentorPersonaId, PersonaMeta> = {
  study_buddy: {
    id: "study_buddy",
    label: "Study Buddy",
    tagline: "Relatable peer who breaks down tricky steps",
    rate: 1.03,
    pitch: 1.04,
  },
  oversmart_rival: {
    id: "oversmart_rival",
    label: "Over-Smart Rival",
    tagline: "Witty coder friend who roasts your bugs",
    rate: 1.1,
    pitch: 1.08,
  },
  storyteller_prof: {
    id: "storyteller_prof",
    label: "Storyteller Prof",
    tagline: "Warm, narrative big-picture guide",
    rate: 0.96,
    pitch: 0.95,
  },
  systems_architect: {
    id: "systems_architect",
    label: "Systems Architect",
    tagline: "Crisp, zero-fluff execution & memory invariants",
    rate: 1.02,
    pitch: 0.98,
  },
};

export type WorkspaceStage = "learn" | "practice";
export type PedagogyStrategy = "analogy_first" | "step_trace" | "socratic_hint";
export type ErrorTag =
  | "syntax_error"
  | "null_deref"
  | "out_of_bounds"
  | "memory_corruption"
  | "integer_overflow"
  | "zero_division"
  | "recursion_or_loop"
  | "type_or_symbol"
  | "logic_mismatch";

export interface DemoUser {
  id: string;
  username: string;
  elo_rating: number;
  streak_days: number;
  email?: string;
  is_guest?: boolean;
  mentor_persona?: MentorPersonaId;
}

export interface AuthUser {
  id: string;
  username: string;
  email: string;
  is_guest: boolean;
  elo_rating: number;
  streak_days: number;
  mentor_persona?: MentorPersonaId;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  user: AuthUser;
}

export interface ConceptLockedDetail {
  code: "CONCEPT_LOCKED";
  concept_slug: string;
  message: string;
  missing_prerequisites: Array<{
    slug: string;
    title: string;
    effective_mastery: number;
  }>;
}

export interface SampleTestCase {
  index: number;
  stdin: string;
  expected_stdout: string;
}

export type QuestionType = "code" | "mcq" | "predict";

export interface QuestionSummary {
  id: string;
  title: string;
  difficulty: number;
  question_type?: QuestionType;
  options?: string[] | null;
  supported_languages: Language[];
  prompt_markdown: string;
  starter_code_json: Record<string, string>;
  time_limit_ms: number;
  memory_limit_mb: number;
  sample_test_cases: SampleTestCase[];
}

export interface ConceptWorkspaceData {
  id: string;
  slug: string;
  title: string;
  description: string;
  difficulty_tier: number;
  concept_type: ConceptType;
  overview_md: string | null;
  youtube_playlist_id: string | null;
  youtube_video_id: string | null;
  video_title: string | null;
  local_video_url: string | null;
  questions: QuestionSummary[];
  remediation_targets?: import("@/types/skillTree").RemediationTarget[];
}

export interface ConceptVideoResponse {
  slug: string;
  youtube_video_id: string | null;
  local_video_url: string | null;
  video_title: string | null;
}

export interface PublicTestCaseResult {
  index: number;
  passed: boolean;
  is_hidden: boolean;
  actual_stdout: string | null;
  expected_stdout: string | null;
  stderr: string | null;
  runtime_ms: number;
}

export interface MinimalCounterexample {
  stdin: string;
  expected_output: string;
  actual_output: string;
  input_size_label: string;
}

export interface SuspectedPitfall {
  pitfall_id: string;
  label: string;
  diagnostic_hint?: string | null;
  confidence: number;
}

export interface DefenseChallenge {
  defense_token: string;
  question_id: string;
  stdin: string;
  prompt: string;
}

export interface WorkspaceDefendResponse {
  defended: boolean;
  expected_output: string;
  mastery_delta: number;
}

export interface PublicExecutionResponse {
  phase: Phase;
  exit_code: number;
  stdout: string;
  stderr: string;
  timed_out: boolean;
  runtime_ms: number;
  passed: boolean;
  test_results: PublicTestCaseResult[];
  sanitizer_triggered?: boolean;
  sanitizer_summary?: string | null;
  output_truncated?: boolean;
  minimal_counterexample?: MinimalCounterexample | null;
  suspected_pitfall?: SuspectedPitfall | null;
  defense_challenge?: DefenseChallenge | null;
}

export type WorkspaceRunResponse = PublicExecutionResponse;

export interface EvaluateAttemptResponse {
  attempt_id: string;
  concept_slug: string;
  question_id: string;
  p_mastery_before: number;
  p_mastery_after: number;
  predicted_p_correct: number;
  newly_mastered: boolean;
  is_mastered: boolean;
  classified_error_tag: ErrorTag | null;
  preferred_pedagogy: PedagogyStrategy;
  consecutive_failures: number;
  valid_attempts_count: number;
  error_taxonomy_counts: Record<string, number>;
  hint_assisted: boolean;
  is_repeat_question: boolean;
  is_suspicious_paste?: boolean;
  evidence_weight?: number;
  raw_mastery?: number;
  effective_mastery?: number;
  transfer_passes_count?: number;
  needs_calibration?: boolean;
  days_since_last_practice?: number | null;
}

export interface WorkspaceRunRequest {
  language: Language;
  source_code: string;
  custom_stdin: string;
  user_id?: string | null;
  concept_slug?: string | null;
  question_id?: string | null;
}

export interface WorkspaceSubmitRequest {
  user_id: string;
  concept_slug: string;
  question_id: string;
  language?: Language | null;
  source_code?: string | null;
  selected_option_index?: number | null;
  paste_burst_ratio?: number;
  keystroke_count?: number;
  elapsed_seconds?: number | null;
}

export interface WorkspaceSubmitResponse {
  execution: PublicExecutionResponse;
  cognitive: EvaluateAttemptResponse;
  sanitizer_triggered?: boolean;
  sanitizer_summary?: string | null;
  output_truncated?: boolean;
  correct_option_index?: number | null;
  explanation?: string | null;
  minimal_counterexample?: MinimalCounterexample | null;
  suspected_pitfall?: SuspectedPitfall | null;
  defense_challenge?: DefenseChallenge | null;
}

export interface CognitiveStateResponse {
  user_id: string;
  concept_slug: string;
  p_mastery: number;
  mastery_threshold: number;
  is_mastered: boolean;
  preferred_pedagogy: PedagogyStrategy;
  consecutive_failures: number;
  valid_attempts_count: number;
  error_taxonomy_counts: Record<string, number>;
  last_error_tag: ErrorTag | null;
  last_strategy_used: PedagogyStrategy | null;
  last_strategy_helped: boolean | null;
  raw_mastery?: number;
  effective_mastery?: number;
  transfer_passes_count?: number;
  needs_calibration?: boolean;
  days_since_last_practice?: number | null;
  is_suspicious_last_attempt?: boolean;
}

export interface ChatHistoryTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  mode: MentorMode;
  content: string;
  strategyUsed?: PedagogyStrategy | string;
  strategy_used?: string;
  persona_used?: MentorPersonaId;
  leak_guard_triggered?: boolean;
  errorTag?: ErrorTag | null;
  isNotice?: boolean;
  timestamp: string;
}

export type MentorMessage = ChatMessage;

export interface ErrorPatternItem {
  tag: string;
  count: number;
}

export interface OpenDoubtItem {
  doubt_id: string;
  concept_slug: string;
  concept_title: string;
  doubt_tag: string;
  summary: string;
  doubt_summary: string;
  category?: string;
  linked_error_tag?: string | null;
  confidence?: number;
  status: string;
}

export type LearnerDoubt = OpenDoubtItem;

export interface DoubtResolveResponse {
  doubt_id: string;
  concept_slug: string;
  concept_title: string;
  doubt_tag: string;
  summary: string;
  doubt_summary: string;
  category?: string;
  linked_error_tag?: string | null;
  confidence?: number;
  status: string;
  resolved_at: string | null;
}

export interface CognitiveOverviewResponse {
  user_id: string;
  username: string;
  elo_rating: number;
  streak_days: number;
  average_mastery: number;
  mastered_count: number;
  total_concepts: number;
  top_error_patterns: ErrorPatternItem[];
  open_doubts_count: number;
  recent_doubts: OpenDoubtItem[];
  recommended_concept_slug: string;
  recommended_concept_title: string;
}

export interface TraceStructField {
  name: string;
  type_name: string;
  value: string;
  points_to: string | null;
}

export interface TraceVariable {
  name: string;
  type_name: string;
  value: string;
  address: string | null;
  points_to: string | null;
  changed: boolean;
  unsupported?: boolean;
  fields?: TraceStructField[];
}

export interface TraceStackFrame {
  function: string;
  variables: TraceVariable[];
}

export interface TraceHeapBlock {
  address: string;
  size_bytes: number;
  type_label: string | null;
  alloc_line: number;
  freed: boolean;
  freed_line: number | null;
  leaked: boolean;
  preview: string | null;
  fields: TraceStructField[];
}

export interface TraceStep {
  step_index: number;
  line: number;
  function: string;
  frames: TraceStackFrame[];
  stdout: string;
  heap_blocks?: TraceHeapBlock[];
}

export interface TraceCheckpointPublic {
  checkpoint_id: string;
  step_index: number;
  next_line: number;
  target_variable: string;
  prompt: string;
  options: string[];
}

export interface WorkspaceTraceRequest {
  concept_slug: string;
  language: Language;
  code: string;
  stdin?: string;
  max_steps?: number;
  user_id?: string | null;
  question_id?: string | null;
}

export interface WorkspaceTraceResponse {
  status: "ok" | "compile_error" | "runtime_error" | "timeout";
  error_message: string | null;
  error_line?: number | null;
  classified_error_tag: ErrorTag | null;
  truncated: boolean;
  steps: TraceStep[];
  leaked_bytes?: number;
  heap_error?: string | null;
  checkpoints?: TraceCheckpointPublic[];
}

export interface TracePredictRequest {
  checkpoint_id: string;
  selected_answer: string;
  user_id?: string | null;
  concept_slug: string;
}

export interface TracePredictResponse {
  correct: boolean;
  expected_answer: string;
  explanation: string;
  trace_predictions_passed: number;
  trace_predictions_total: number;
  effective_mastery: number;
}
