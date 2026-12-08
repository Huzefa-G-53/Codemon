from dataclasses import replace
from datetime import datetime, timezone

from app.services.domain_types import (
    MASTERY_THRESHOLD,
    BktUpdateResult,
    ConceptSnapshot,
    ConceptStatus,
    ErrorTag,
    LearnerStateSnapshot,
    PedagogyStrategy,
)

BASE_P_INIT: float = 0.15
BASE_P_TRANSIT: float = 0.08

DIFFICULTY_GUESS: dict[int, float] = {1: 0.28, 2: 0.22, 3: 0.15, 4: 0.10}
DIFFICULTY_SLIP: dict[int, float] = {1: 0.08, 2: 0.10, 3: 0.12, 4: 0.14}

_ALL_ERROR_TAGS: tuple[ErrorTag, ...] = (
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
)

_NON_SYNTAX_PRIORITY: tuple[ErrorTag, ...] = (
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
)

_STRATEGY_ROTATION: dict[PedagogyStrategy, PedagogyStrategy] = {
    "analogy_first": "step_trace",
    "step_trace": "socratic_hint",
    "socratic_hint": "analogy_first",
}


def default_error_counts() -> dict[str, int]:
    """Return a fresh error taxonomy counter dictionary initialized to zero."""
    return {tag: 0 for tag in _ALL_ERROR_TAGS}


def get_difficulty_params(difficulty: int) -> tuple[float, float]:
    """Return calibrated (p_guess, p_slip) for question difficulty clamped to 1..4."""
    clamped = max(1, min(4, int(difficulty)))
    return DIFFICULTY_GUESS[clamped], DIFFICULTY_SLIP[clamped]


def compute_effective_mastery(
    p_mastery: float,
    last_practiced_at: datetime | None,
    now: datetime | None = None,
    half_life_days: float = 10.0,
    baseline: float = 0.25,
) -> float:
    """Apply exponential retention decay after a 1-day grace window."""
    if last_practiced_at is None or p_mastery <= baseline:
        return round(p_mastery, 4)

    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    practiced_utc = (
        last_practiced_at
        if last_practiced_at.tzinfo is not None
        else last_practiced_at.replace(tzinfo=timezone.utc)
    )

    elapsed_days = max(0.0, (ref_now - practiced_utc).total_seconds() / 86400.0)
    if elapsed_days <= 1.0:
        return round(p_mastery, 4)

    decayed = baseline + (p_mastery - baseline) * (
        0.5 ** ((elapsed_days - 1.0) / half_life_days)
    )
    return round(max(baseline, min(1.0, decayed)), 4)


def compute_bkt_step(
    p_l: float,
    is_correct: bool,
    p_t: float = BASE_P_TRANSIT,
    p_g: float = 0.15,
    p_s: float = 0.10,
    error_tag: ErrorTag | None = None,
    weight: float = 1.0,
) -> float:
    """Compute one Bayesian Knowledge Tracing update step with dampening and clamping."""
    if is_correct:
        if weight <= 0.0:
            return max(0.01, min(0.99, p_l))
        denom = p_l * (1.0 - p_s) + (1.0 - p_l) * p_g
        p_obs = (p_l * (1.0 - p_s)) / denom if denom > 0.0 else p_l
        p_transit_eff = min(0.65, p_t * weight)
        final_p = p_obs + (1.0 - p_obs) * p_transit_eff
        return max(0.01, min(0.99, final_p))

    denom = p_l * p_s + (1.0 - p_l) * (1.0 - p_g)
    p_obs = (p_l * p_s) / denom if denom > 0.0 else p_l
    raw_p_ln = p_obs + (1.0 - p_obs) * p_t

    effective_weight = 0.15 if error_tag == "syntax_error" else weight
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
    difficulty: int = 1,
    compile_iterations: int = 0,
    trace_runs_before_pass: int = 0,
    paste_burst_ratio: float = 0.0,
    keystroke_count: int = 0,
    question_type: str = "code",
    code_length: int = 0,
) -> BktUpdateResult:
    """Evaluate a verified submission with difficulty-modulated BKT and anti-paste gating."""
    is_option_question = question_type in ("mcq", "predict")
    is_suspicious_paste = False
    if passed and is_repeat_question:
        evidence_weight = 0.0
    elif passed:
        min_genuine_keystrokes = max(20, code_length // 4) if code_length > 0 else 20
        has_genuine_editing = (
            keystroke_count >= min_genuine_keystrokes
            or compile_iterations >= 2
        )
        is_suspicious_paste = (
            not is_option_question
            and paste_burst_ratio >= 0.70
            and not has_genuine_editing
        )
        evidence_weight = 1.0
        if hint_assisted:
            evidence_weight *= 0.25
        elif is_suspicious_paste:
            evidence_weight *= 0.20
        elif (
            not is_option_question
            and difficulty >= 3
            and (
                compile_iterations >= 1
                or trace_runs_before_pass >= 1
                or keystroke_count >= 25
            )
        ):
            evidence_weight *= 1.15
    else:
        evidence_weight = 1.0

    p_g, p_s = get_difficulty_params(difficulty)
    threshold = concept.mastery_threshold or MASTERY_THRESHOLD
    was_mastered = (
        state.p_mastery >= threshold
        and state.valid_attempts_count >= 4
        and state.transfer_passes_count >= 1
    )

    concept_p_t = (
        float(concept.bkt_p_t)
        if getattr(concept, "bkt_p_t", None) is not None and float(concept.bkt_p_t) > 0.0
        else BASE_P_TRANSIT
    )
    p_after = compute_bkt_step(
        p_l=state.p_mastery,
        is_correct=passed,
        p_t=concept_p_t,
        p_g=p_g,
        p_s=p_s,
        error_tag=error_tag,
        weight=evidence_weight,
    )

    new_valid_attempts = state.valid_attempts_count + (
        1 if (passed and not is_repeat_question) else 0
    )
    qualifies_transfer = (
        passed
        and not is_option_question
        and not is_repeat_question
        and difficulty >= 3
        and not hint_assisted
        and not is_suspicious_paste
    )
    new_transfer_passes = state.transfer_passes_count + (
        1 if qualifies_transfer else 0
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
        p_after >= threshold
        and new_valid_attempts >= 4
        and new_transfer_passes >= 1
    )
    newly_mastered = (not was_mastered) and is_mastered

    if is_mastered:
        concept_status: ConceptStatus = "MASTERED"
    elif (
        new_valid_attempts > 0
        or p_after > BASE_P_INIT
        or any(v > 0 for v in new_counts.values())
    ):
        concept_status = "IN_PROGRESS"
    else:
        concept_status = "UNSEEN"

    updated_state = replace(
        state,
        p_mastery=p_after,
        error_taxonomy_counts=new_counts,
        consecutive_failures=new_consecutive_failures,
        valid_attempts_count=new_valid_attempts,
        transfer_passes_count=new_transfer_passes,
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
        transfer_passes_count=new_transfer_passes,
        is_suspicious_paste=is_suspicious_paste,
        evidence_weight=evidence_weight,
        concept_status=concept_status,
    )
