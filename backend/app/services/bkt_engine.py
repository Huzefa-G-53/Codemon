from dataclasses import replace

from app.services.domain_types import (
    MASTERY_THRESHOLD,
    BktUpdateResult,
    ConceptSnapshot,
    ErrorTag,
    LearnerStateSnapshot,
    PedagogyStrategy,
)

_ALL_ERROR_TAGS: tuple[ErrorTag, ...] = (
    "syntax_error",
    "null_deref",
    "out_of_bounds",
    "recursion_or_loop",
    "type_or_symbol",
    "logic_mismatch",
)

_NON_SYNTAX_PRIORITY: tuple[ErrorTag, ...] = (
    "null_deref",
    "out_of_bounds",
    "recursion_or_loop",
    "type_or_symbol",
    "logic_mismatch",
)

_STRATEGY_ROTATION: dict[PedagogyStrategy, PedagogyStrategy] = {
    "analogy_first": "step_trace",
    "step_trace": "socratic_hint",
    "socratic_hint": "analogy_first",
}


def default_error_counts() -> dict[str, int]:
    """Return a fresh error taxonomy counter dictionary initialized to zero."""
    return {tag: 0 for tag in _ALL_ERROR_TAGS}


def compute_bkt_step(
    p_l: float,
    is_correct: bool,
    p_t: float = 0.08,
    p_g: float = 0.15,
    p_s: float = 0.10,
    error_tag: ErrorTag | None = None,
    weight: float = 1.0,
) -> float:
    """Compute one Bayesian Knowledge Tracing update step with dampening and clamping."""
    if is_correct:
        denom = p_l * (1.0 - p_s) + (1.0 - p_l) * p_g
        p_obs = (p_l * (1.0 - p_s)) / denom if denom > 0.0 else p_l
    else:
        denom = p_l * p_s + (1.0 - p_l) * (1.0 - p_g)
        p_obs = (p_l * p_s) / denom if denom > 0.0 else p_l

    raw_p_ln = p_obs + (1.0 - p_obs) * p_t

    effective_weight = (
        0.15 if (not is_correct and error_tag == "syntax_error") else weight
    )
    final_p = p_l + effective_weight * (raw_p_ln - p_l)
    return max(0.01, min(0.99, final_p))


def select_pedagogical_strategy(state: LearnerStateSnapshot) -> PedagogyStrategy:
    """Select the next adaptive pedagogical strategy from learner state."""
    if state.last_strategy_used is not None and state.last_strategy_helped is False:
        return _STRATEGY_ROTATION[state.last_strategy_used]

    has_repeated_non_syntax_error = any(
        state.error_taxonomy_counts.get(tag, 0) >= 2
        for tag in _NON_SYNTAX_PRIORITY
    )
    if state.consecutive_failures >= 2 or has_repeated_non_syntax_error:
        return "step_trace"

    if state.p_mastery < 0.45:
        return "analogy_first"

    return "socratic_hint"


def evaluate_learner_transition(
    concept: ConceptSnapshot,
    state: LearnerStateSnapshot,
    passed: bool,
    error_tag: ErrorTag | None,
    is_repeat_question: bool = False,
    hint_assisted: bool = False,
) -> BktUpdateResult:
    """Evaluate a learner submission and return the updated BKT and pedagogy state."""
    if passed and is_repeat_question:
        weight = 0.0
    elif passed and hint_assisted:
        weight = 0.25
    else:
        weight = 1.0

    threshold = concept.mastery_threshold or MASTERY_THRESHOLD
    was_mastered = (
        state.p_mastery >= threshold
        and state.valid_attempts_count >= 4
    )

    p_after = compute_bkt_step(
        p_l=state.p_mastery,
        is_correct=passed,
        p_t=concept.bkt_p_t,
        p_g=concept.bkt_p_g,
        p_s=concept.bkt_p_s,
        error_tag=error_tag,
        weight=weight,
    )

    new_valid_attempts = state.valid_attempts_count + (
        1 if (passed and not is_repeat_question) else 0
    )

    new_counts = default_error_counts()
    for tag, count in state.error_taxonomy_counts.items():
        new_counts[tag] = count

    if passed:
        new_consecutive_failures = 0
        new_counts = {tag: count // 2 for tag, count in new_counts.items()}
    else:
        new_consecutive_failures = state.consecutive_failures + 1
        if error_tag is not None:
            new_counts[error_tag] = new_counts.get(error_tag, 0) + 1

    is_mastered = (
        p_after >= threshold and new_valid_attempts >= 4
    )
    newly_mastered = (not was_mastered) and is_mastered

    updated_state = replace(
        state,
        p_mastery=p_after,
        error_taxonomy_counts=new_counts,
        consecutive_failures=new_consecutive_failures,
        valid_attempts_count=new_valid_attempts,
        last_error_tag=None if passed else error_tag,
    )
    preferred_pedagogy = select_pedagogical_strategy(updated_state)

    return BktUpdateResult(
        p_mastery_before=state.p_mastery,
        p_mastery_after=p_after,
        newly_mastered=newly_mastered,
        is_mastered=is_mastered,
        consecutive_failures=new_consecutive_failures,
        valid_attempts_count=new_valid_attempts,
        error_taxonomy_counts=new_counts,
        preferred_pedagogy=preferred_pedagogy,
    )
