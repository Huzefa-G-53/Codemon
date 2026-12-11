from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

MASTERY_THRESHOLD: float = 0.80

Language = Literal["c", "cpp", "java", "python"]
Phase = Literal["compile", "run"]
MentorMode = Literal["teach", "coach"]
PersonaId = Literal[
    "study_buddy",
    "oversmart_rival",
    "storyteller_prof",
    "systems_architect",
]
ConceptType = Literal[
    "foundational_logic",
    "memory_and_pointers",
    "recursive_abstraction",
    "pointer_data_structures",
]
DoubtTag = Literal[
    "terminology",
    "mental_model",
    "why_needed",
    "edge_case",
    "trace_execution",
    "other",
]
NodeStatus = Literal["LOCKED", "UNLOCKED", "MASTERED"]
ConceptStatus = Literal["UNSEEN", "IN_PROGRESS", "MASTERED"]
ErrorTag = Literal[
    "syntax_error",
    "null_deref",
    "out_of_bounds",
    "memory_corruption",
    "integer_overflow",
    "zero_division",
    "infinite_loop",
    "recursion_overflow",
    "recursion_or_loop",
    "type_or_symbol",
    "logic_mismatch",
]
BugClass = Literal[
    "off_by_one",
    "empty_container_guard",
    "boundary_condition",
    "use_after_free",
    "out_of_bounds",
    "integer_overflow",
    "uninitialized_read",
    "aliasing_mutation",
    "wrong_operator",
    "missing_base_case",
    "duplicate_handling",
]
PedagogyStrategy = Literal["analogy_first", "step_trace", "socratic_hint"]


def normalize_pedagogy_strategy(value: str | None) -> PedagogyStrategy:
    """Normalize legacy or bandit strategy strings into valid PedagogyStrategy literals."""
    norm = (value or "").strip().lower()
    if norm in ("step_trace", "step_by_step_trace", "visual_trace"):
        return "step_trace"
    if norm in ("socratic_hint", "socratic_questioning", "socratic_guided", "socratic_question"):
        return "socratic_hint"
    return "analogy_first"


@dataclass
class ConceptSnapshot:
    slug: str
    title: str
    description: str
    mastery_threshold: float
    bkt_p_t: float
    bkt_p_g: float
    bkt_p_s: float
    concept_type: str = "foundational_logic"
    prerequisites: list[str] = field(default_factory=list)
    subtopics: list[str] = field(default_factory=list)
    lecture_excerpt: str = ""
    core_invariants: list[str] = field(default_factory=list)
    common_pitfalls: list[str] = field(default_factory=list)
    verified_facts: list[str] = field(default_factory=list)


@dataclass
class LearnerStateSnapshot:
    p_mastery: float
    error_taxonomy_counts: dict[str, int]
    consecutive_failures: int
    valid_attempts_count: int
    preferred_pedagogy: PedagogyStrategy
    last_strategy_used: PedagogyStrategy | None
    last_strategy_helped: bool | None
    last_error_tag: ErrorTag | None
    transfer_passes_count: int = 0
    last_practiced_at: datetime | None = None


@dataclass
class BktUpdateResult:
    p_mastery_before: float
    p_mastery_after: float
    newly_mastered: bool
    is_mastered: bool
    consecutive_failures: int
    valid_attempts_count: int
    error_taxonomy_counts: dict[str, int]
    preferred_pedagogy: PedagogyStrategy
    transfer_passes_count: int = 0
    is_suspicious_paste: bool = False
    evidence_weight: float = 1.0
    concept_status: ConceptStatus = "IN_PROGRESS"


@dataclass
class TestCaseSpec:
    stdin: str
    expected_stdout: str
    is_hidden: bool = False


@dataclass
class TestCaseResult:
    index: int
    passed: bool
    is_hidden: bool
    actual_stdout: str
    expected_stdout: str
    stderr: str
    runtime_ms: int


@dataclass
class ExecutionResult:
    phase: Phase
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool
    runtime_ms: int
    passed: bool
    test_results: list[TestCaseResult]
    sanitizer_triggered: bool = False
    sanitizer_summary: str | None = None
    output_truncated: bool = False
    execution_mode: Literal["free_run", "evaluate"] = "evaluate"


class SandboxInfraError(Exception):
    """Raised when the Docker sandbox infrastructure fails or is unavailable."""

    pass


@dataclass
class CrossConceptProfile:
    is_cold_start: bool
    mastered_topics: list[str]
    weak_topics: list[str]
    prior_concept_status: list[tuple[str, float]]
    top_error_patterns: list[tuple[str, int]]
    best_pedagogy: PedagogyStrategy
    pedagogy_confidence: Literal["low", "medium"]
    open_doubts: list[tuple[str, str]]
    recommended_strategy: str = "socratic_question"
    strategy_win_rates: dict[str, float] = field(default_factory=dict)
    suspected_pitfall: dict[str, object] | None = None


@dataclass
class SkillNodeInput:
    id: str
    slug: str
    title: str
    description: str
    concept_type: ConceptType
    difficulty_tier: int
    mastery_threshold: float
    p_mastery: float
    valid_attempts_count: int
    preferred_pedagogy: PedagogyStrategy
    raw_mastery: float | None = None
    effective_mastery: float | None = None
    transfer_passes_count: int = 0
    needs_calibration: bool = False
    days_since_last_practice: int | None = None
    card_league: str = "unranked"
    arena_wins: int = 0
    arena_losses: int = 0
    arena_high_elo_wins: int = 0
    bonus_logic: int = 0
    bonus_efficiency: int = 0
    bonus_memory: int = 0
    bonus_debugging: int = 0


@dataclass
class SkillEdgeInput:
    parent_node_id: str
    child_node_id: str


@dataclass
class ComputedSkillNode:
    id: str
    slug: str
    title: str
    description: str
    concept_type: ConceptType
    difficulty_tier: int
    mastery_threshold: float
    p_mastery: float
    valid_attempts_count: int
    preferred_pedagogy: PedagogyStrategy
    status: NodeStatus
    prerequisite_ids: list[str]
    missing_prerequisite_titles: list[str]
    unlock_progress: float
    raw_mastery: float = 0.0
    effective_mastery: float = 0.0
    transfer_passes_count: int = 0
    needs_calibration: bool = False
    days_since_last_practice: int | None = None
    card_league: str = "unranked"
    arena_wins: int = 0
    arena_losses: int = 0
    arena_high_elo_wins: int = 0
    bonus_logic: int = 0
    bonus_efficiency: int = 0
    bonus_memory: int = 0
    bonus_debugging: int = 0
