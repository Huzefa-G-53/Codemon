# Vendored from codemon-bug-classifier / Codemon bugclf
# Source commits: codemon-bug-classifier ee44e44, Codemon-experiments 80c905e, Codemon 12c137d

"""Pure Bug Hunt challenge pool selection policy (ready to copy into Codemon)."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
import random
from typing import Any


def select_next(
    pool: Sequence[Mapping[str, Any]],
    seen_ids: Collection[str],
    recent_subconcepts: Sequence[str],
    *,
    last_problem_id: str | None = None,
    seed: int | None = None,
) -> Mapping[str, Any]:
    """Select the next Bug Hunt challenge from `pool` with sub-concept and problem diversity.

    Policy:
      1. Exclude challenges whose `challenge_id` is in `seen_ids`.
         If every challenge in `pool` has been seen, reset `seen_ids` (consider full `pool`)
         while keeping the `recent_subconcepts` rule.
      2. Prefer challenges whose `subconcept` is not in the last 3 entries of `recent_subconcepts`.
      3. Prefer challenges whose `problem_id` differs from the most recent problem
         (`last_problem_id`, or inferred from `seen_ids[-1]` when `seen_ids` is ordered).
      4. Pick uniformly at random among the remaining candidates using `seed`.
    """
    if not pool:
        raise ValueError("Challenge pool is empty.")

    seen_set = set(seen_ids)
    candidates = [ch for ch in pool if ch.get("challenge_id") not in seen_set]
    if not candidates:
        # Everything has been seen: reset seen, keep sub-concept rule
        candidates = list(pool)

    # Prefer a sub-concept not in the last 3
    blocked_subconcepts = set(list(recent_subconcepts)[-3:])
    if blocked_subconcepts:
        sub_filtered = [
            ch for ch in candidates if ch.get("subconcept") not in blocked_subconcepts
        ]
        if sub_filtered:
            candidates = sub_filtered

    # Infer last problem_id if not explicitly provided and seen_ids is ordered
    effective_last_problem = last_problem_id
    if effective_last_problem is None and isinstance(seen_ids, Sequence) and not isinstance(seen_ids, (str, bytes)) and len(seen_ids) > 0:
        last_id = seen_ids[-1]
        for ch in pool:
            if ch.get("challenge_id") == last_id:
                effective_last_problem = ch.get("problem_id")
                break

    # Prefer a problem different from the last one
    if effective_last_problem is not None:
        prob_filtered = [
            ch for ch in candidates if ch.get("problem_id") != effective_last_problem
        ]
        if prob_filtered:
            candidates = prob_filtered

    rng = random.Random(seed) if seed is not None else random.Random()
    return rng.choice(candidates)
