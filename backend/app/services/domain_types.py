from dataclasses import dataclass
from typing import Literal

MASTERY_THRESHOLD: float = 0.80

Language = Literal["c", "python"]
Phase = Literal["compile", "run"]
MentorMode = Literal["teach", "coach"]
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
ErrorTag = Literal[
    "syntax_error",
    "null_deref",
    "out_of_bounds",
    "recursion_or_loop",
    "type_or_symbol",
    "logic_mismatch",
]
PedagogyStrategy = Literal["analogy_first", "step_trace", "socratic_hint"]


@dataclass
class ConceptSnapshot:
    slug: str
    title: str
    description: str
    mastery_threshold: float
    bkt_p_t: float
    bkt_p_g: float
    bkt_p_s: float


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
