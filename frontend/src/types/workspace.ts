export type Language = "python" | "c";
export type Phase = "compile" | "run";
export type ConceptType =
  | "foundational_logic"
  | "memory_and_pointers"
  | "recursive_abstraction"
  | "pointer_data_structures";
export type MentorMode = "teach" | "coach";
export type WorkspaceStage = "learn" | "practice";
export type PedagogyStrategy = "analogy_first" | "step_trace" | "socratic_hint";
export type ErrorTag =
  | "syntax_error"
  | "null_deref"
  | "out_of_bounds"
  | "recursion_or_loop"
  | "type_or_symbol"
  | "logic_mismatch";

export interface DemoUser {
  id: string;
  username: string;
  elo_rating: number;
  streak_days: number;
}

export interface SampleTestCase {
  index: number;
  stdin: string;
  expected_stdout: string;
}

export interface QuestionSummary {
  id: string;
  title: string;
  difficulty: number;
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

export interface PublicExecutionResponse {
  phase: Phase;
  exit_code: number;
  stdout: string;
  stderr: string;
  timed_out: boolean;
  runtime_ms: number;
  passed: boolean;
  test_results: PublicTestCaseResult[];
}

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
}

export interface WorkspaceSubmitResponse {
  execution: PublicExecutionResponse;
  cognitive: EvaluateAttemptResponse;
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
  strategyUsed?: PedagogyStrategy;
  errorTag?: ErrorTag | null;
  isNotice?: boolean;
  timestamp: string;
}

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
  status: string;
}

export interface DoubtResolveResponse {
  doubt_id: string;
  concept_slug: string;
  concept_title: string;
  doubt_tag: string;
  summary: string;
  doubt_summary: string;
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

export interface TraceVariable {
  name: string;
  type_name: string;
  value: string;
  address: string | null;
  points_to: string | null;
  changed: boolean;
}

export interface TraceStackFrame {
  function: string;
  variables: TraceVariable[];
}

export interface TraceStep {
  step_index: number;
  line: number;
  function: string;
  frames: TraceStackFrame[];
  stdout: string;
}

export interface WorkspaceTraceRequest {
  concept_slug: string;
  language: Language;
  code: string;
  stdin?: string;
  max_steps?: number;
}

export interface WorkspaceTraceResponse {
  status: "ok" | "compile_error" | "runtime_error" | "timeout";
  error_message: string | null;
  classified_error_tag: ErrorTag | null;
  truncated: boolean;
  steps: TraceStep[];
}
