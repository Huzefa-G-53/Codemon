# Vendored from codemon-bug-classifier / Codemon bugclf
# Source commits: codemon-bug-classifier ee44e44, Codemon-experiments 80c905e, Codemon 12c137d
"""Pure Bug Hunt mutation operators, pool selector, and topic problem loaders."""

from app.services.bug_mutation.mutators import (
    ALL_SUBCONCEPTS,
    SUBCONCEPT_METADATA,
    TOPIC_SUBCONCEPTS,
    MutationCandidate,
    compute_bug_lines,
    generate_mutations,
)
from app.services.bug_mutation.pool_selector import select_next
from app.services.bug_mutation.problems import (
    STYLE_GUIDANCE,
    STYLES,
    ProblemInputSpec,
    ProblemTestCase,
    TopicProblem,
    has_topic_problems,
    load_topic_problems,
    strip_code_fences,
)

__all__ = [
    "ALL_SUBCONCEPTS",
    "MutationCandidate",
    "ProblemInputSpec",
    "ProblemTestCase",
    "SUBCONCEPT_METADATA",
    "STYLES",
    "STYLE_GUIDANCE",
    "TOPIC_SUBCONCEPTS",
    "TopicProblem",
    "compute_bug_lines",
    "generate_mutations",
    "has_topic_problems",
    "load_topic_problems",
    "select_next",
    "strip_code_fences",
]
