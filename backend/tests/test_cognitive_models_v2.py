"""Cognitive Engine Upgrade Step 2 tests: M-Elo, Velocity, FSRS-6, Thompson Sampling, Q-matrix."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import random
import uuid

import pytest

from app.models.cognitive import (
    LearnerDiagnosticEvent,
    UserBanditArmState,
    UserSkillState,
)
from app.services.cognitive_pipeline import (
    get_user_cognitive_snapshot,
    process_diagnostic_event,
)
from app.services.fsrs_engine import (
    compute_retrievability,
    get_fading_skills,
    map_outcome_to_fsrs_grade,
    update_fsrs_state,
)
from app.services.mistake_classifier import build_diagnostic_event
from app.services.pack_loader import (
    get_item_difficulty_beta,
    get_item_skill_tags,
    load_all_tracks,
)
from app.services.skill_elo_engine import (
    classify_skill,
    compute_effective_score,
    compute_expected_p,
    update_skills_elo,
)
from app.services.teaching_bandit import (
    SLIDING_WINDOW_CAP,
    build_context_key,
    record_strategy_reward,
    select_teaching_strategy,
)


class _FakeScalars:
    def __init__(self, items: list) -> None:
        self._items = items

    def all(self) -> list:
        return list(self._items)


class _FakeResult:
    def __init__(self, items: list) -> None:
        self._items = items

    def scalars(self) -> _FakeScalars:
        return _FakeScalars(self._items)

    def scalar_one_or_none(self):
        return self._items[0] if self._items else None


class _FakeCognitiveDb:
    def __init__(self) -> None:
        self.skills: list[UserSkillState] = []
        self.arms: list[UserBanditArmState] = []

    def add(self, obj: object) -> None:
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()  # type: ignore[attr-defined]
        if isinstance(obj, UserSkillState):
            self.skills.append(obj)
        elif isinstance(obj, UserBanditArmState):
            self.arms.append(obj)

    async def execute(self, stmt):
        sql = str(stmt)
        params = {}
        try:
            params = stmt.compile().params
        except Exception:
            params = {}

        if "FROM user_skill_states" in sql:
            rows = list(self.skills)
            for k, v in params.items():
                if "user_id" in k:
                    rows = [r for r in rows if r.user_id == v]
                elif "concept_slug" in k:
                    rows = [r for r in rows if r.concept_slug == v]
                elif "skill_tag" in k:
                    tags = set(v) if isinstance(v, (list, tuple, set)) else {v}
                    rows = [r for r in rows if r.skill_tag in tags]
                elif "attempts" in k:
                    rows = [r for r in rows if int(r.attempts or 0) >= int(v)]
            return _FakeResult(rows)

        if "FROM user_bandit_arm_states" in sql:
            rows = list(self.arms)
            for k, v in params.items():
                if "user_id" in k:
                    rows = [r for r in rows if r.user_id == v]
                elif "context_key" in k:
                    rows = [r for r in rows if r.context_key == v]
            return _FakeResult(rows)

        return _FakeResult([])


def _make_skill(uid: uuid.UUID, slug: str, tag: str) -> UserSkillState:
    return UserSkillState(
        id=uuid.uuid4(),
        user_id=uid,
        concept_slug=slug,
        skill_tag=tag,
        theta=0.0,
        attempts=0,
        clean_passes=0,
        hint_passes=0,
        arena_passes=0,
        arena_failures=0,
        learning_velocity=0.0,
        classification="unassessed",
        fsrs_stability=0.0,
        fsrs_difficulty=5.0,
        fsrs_lapses=0,
    )


def test_multivariate_elo_velocity_and_pressure_fragile_classification() -> None:
    """Fast high-beta unassisted passes -> strong_suit; hints give smaller gains; Arena losses -> pressure_fragile."""
    uid = uuid.uuid4()
    s_fast = _make_skill(uid, "singly-linked-lists", "pointer-rewiring")
    s_hint = _make_skill(uid, "singly-linked-lists", "head-mutation")

    # Compare clean unassisted pass vs hint-assisted pass on same difficulty
    d_clean = update_skills_elo(
        [s_fast],
        outcome="pass",
        difficulty_beta=1.3,
        hints_used=0,
        time_spent_ms=25_000,
    )
    d_hint = update_skills_elo(
        [s_hint],
        outcome="hint_assisted_pass",
        difficulty_beta=1.3,
        hints_used=2,
        time_spent_ms=40_000,
    )
    assert d_clean["pointer-rewiring"] > d_hint["head-mutation"]
    assert compute_effective_score("hint_assisted_pass", hints_used=2) == pytest.approx(0.35)
    assert compute_expected_p([0.0, 0.0], 0.0) == pytest.approx(0.5)

    # Repeated clean solves on hard items push theta & velocity into strong_suit
    for _ in range(3):
        update_skills_elo(
            [s_fast],
            outcome="pass",
            difficulty_beta=1.3,
            hints_used=0,
            time_spent_ms=20_000,
        )
    assert s_fast.theta >= 0.85
    assert s_fast.learning_velocity > 0.0
    assert classify_skill(s_fast) == "strong_suit"

    # Untimed clean passes followed by repeated Arena losses -> pressure_fragile
    s_fragile = _make_skill(uid, "pointers-references", "dangling-pointer-guard")
    for _ in range(2):
        update_skills_elo(
            [s_fragile], outcome="pass", difficulty_beta=0.2, is_arena=False
        )
    for _ in range(2):
        update_skills_elo(
            [s_fragile],
            outcome="fail",
            difficulty_beta=0.4,
            under_time_pressure=True,
            is_arena=True,
        )
    assert s_fragile.clean_passes == 2
    assert s_fragile.arena_failures == 2
    assert s_fragile.classification == "pressure_fragile"


@pytest.mark.asyncio
async def test_fsrs6_retrievability_stability_growth_lapses_and_fading_query() -> None:
    """R(S, S) == 0.90; stability grows on Good/Easy, drops on Again; fading skills detected below 0.82."""
    # Exact R(S, S) == 0.90 invariant across arbitrary stabilities
    for stability in (0.5, 2.3065, 10.0, 42.5):
        r = compute_retrievability(stability, stability)
        assert abs(r - 0.90) < 1e-4

    assert map_outcome_to_fsrs_grade("fail") == 1
    assert map_outcome_to_fsrs_grade("hint_assisted_pass") == 2
    assert map_outcome_to_fsrs_grade("pass", time_spent_ms=90_000) == 3
    assert map_outcome_to_fsrs_grade("pass", under_time_pressure=True) == 4

    uid = uuid.uuid4()
    db = _FakeCognitiveDb()
    skill = _make_skill(uid, "singly-linked-lists", "node-traversal")
    skill.attempts = 3
    db.add(skill)

    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    s0, d0, next_rev = update_fsrs_state(skill, grade=3, now=t0)
    assert s0 > 1.0
    assert 1.0 <= d0 <= 10.0
    assert next_rev > t0

    # Review 3 days later with Good (3) -> stability grows significantly
    t1 = t0 + timedelta(days=3)
    s1, _, _ = update_fsrs_state(skill, grade=3, now=t1)
    assert s1 > s0

    # Review 5 days later with Easy (4) -> stability grows further
    t2 = t1 + timedelta(days=5)
    s2, _, _ = update_fsrs_state(skill, grade=4, now=t2)
    assert s2 > s1

    # Simulate long gap -> R drops below 0.82 -> flagged by get_fading_skills
    t_future = t2 + timedelta(days=s2 * 3.0)
    fading = await get_fading_skills(db, uid, now=t_future, threshold=0.82)  # type: ignore[arg-type]
    assert len(fading) == 1
    assert fading[0]["skill_tag"] == "node-traversal"
    assert float(fading[0]["retrievability"]) < 0.82

    # Lapse (grade=1) after gap -> stability drops and lapses increment
    s3, _, _ = update_fsrs_state(skill, grade=1, now=t_future)
    assert s3 < s2
    assert skill.fsrs_lapses == 1


@pytest.mark.asyncio
async def test_contextual_thompson_sampling_convergence_exclusion_and_window_cap() -> None:
    """Deterministic Thompson Sampling converges, excludes missed modality, and caps alpha+beta <= 30."""
    uid = uuid.uuid4()
    db = _FakeCognitiveDb()
    ctx = "memory_pointers:practicing"

    # Reward step_by_step_trace heavily and penalize analogy_first
    for _ in range(18):
        await record_strategy_reward(db, uid, ctx, "step_by_step_trace", "comprehension_hit")  # type: ignore[arg-type]
        await record_strategy_reward(db, uid, ctx, "analogy_first", "comprehension_miss")  # type: ignore[arg-type]

    # Verify non-stationary sliding-window cap alpha + beta <= 30.0
    for arm in db.arms:
        assert arm.alpha + arm.beta <= SLIDING_WINDOW_CAP + 1e-3

    # Deterministic convergence with fixed RNG
    rng = random.Random(42)
    picks = []
    for _ in range(25):
        chosen, _, _ = await select_teaching_strategy(db, uid, ctx, rng=rng)  # type: ignore[arg-type]
        picks.append(chosen)
    assert picks.count("step_by_step_trace") >= 20

    # Immediate modality switch on comprehension_miss via exclude_strategy
    rng_exc = random.Random(42)
    for _ in range(10):
        chosen_exc, _, _ = await select_teaching_strategy(
            db,  # type: ignore[arg-type]
            uid,
            ctx,
            exclude_strategy="step_by_step_trace",
            rng=rng_exc,
        )
        assert chosen_exc != "step_by_step_trace"

    # Context key builder detects conceptual_miss from latest mentor_teach event
    miss_ev = build_diagnostic_event(
        user_id=uid,
        concept_slug="singly-linked-lists",
        source_mode="mentor_teach",
        outcome="comprehension_miss",
        strategy_used="analogy_first",
    )
    assert build_context_key("singly-linked-lists", [miss_ev], []) == "memory_pointers:conceptual_miss"


def test_q_matrix_pilot_yaml_tags_and_beta() -> None:
    """Pilot concepts pointers-references and singly-linked-lists have Q-matrix tags and betas."""
    packs = load_all_tracks()
    all_concepts = {c.slug: c for p in packs for c in p.concepts}
    assert len(all_concepts) == 22

    for slug in ("pointers-references", "singly-linked-lists"):
        concept = all_concepts[slug]
        for q in concept.questions:
            assert 2 <= len(q.skill_tags) <= 3, f"{q.id} missing 2-3 skill_tags"
            assert q.difficulty_beta is not None
            assert -2.0 <= q.difficulty_beta <= 2.0
            assert get_item_skill_tags(q.id) == q.skill_tags
            assert get_item_difficulty_beta(q.id) == q.difficulty_beta
        for ch in concept.arena_challenges:
            assert 2 <= len(ch.skill_tags) <= 3, f"{ch.challenge_id} missing 2-3 skill_tags"
            assert ch.difficulty_beta is not None
            assert get_item_skill_tags(ch.challenge_id) == ch.skill_tags


@pytest.mark.asyncio
async def test_end_to_end_cognitive_pipeline_and_snapshot() -> None:
    """Practice, Trace, Arena, and Mentor events update UserSkillState, UserBanditArmState, and snapshot."""
    uid = uuid.uuid4()
    db = _FakeCognitiveDb()
    t0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)

    # 1. Practice pass on high-beta pointer-rewiring item
    practice_ev = build_diagnostic_event(
        user_id=uid,
        concept_slug="singly-linked-lists",
        source_mode="practice",
        outcome="pass",
        skill_tags=["pointer-rewiring", "head-mutation"],
        time_spent_ms=30_000,
        created_at=t0,
    )
    await process_diagnostic_event(
        db,  # type: ignore[arg-type]
        practice_ev,
        difficulty_beta=1.3,
        attributed_strategy="step_by_step_trace",
        now=t0,
    )
    assert len(db.skills) == 2
    assert len(db.arms) == 4
    trace_arm = next(a for a in db.arms if a.strategy == "step_by_step_trace")
    assert trace_arm.alpha > 1.5

    # 2. Trace checkpoint pass on node-traversal
    trace_ev = build_diagnostic_event(
        user_id=uid,
        concept_slug="singly-linked-lists",
        source_mode="trace_checkpoint",
        outcome="pass",
        skill_tags=["node-traversal"],
        created_at=t0 + timedelta(hours=1),
    )
    await process_diagnostic_event(db, trace_ev, difficulty_beta=-0.2, now=t0 + timedelta(hours=1))  # type: ignore[arg-type]

    # 3. Arena failure under pressure on null-guard
    arena_ev = build_diagnostic_event(
        user_id=uid,
        concept_slug="singly-linked-lists",
        source_mode="arena_pvp",
        outcome="fail",
        skill_tags=["null-guard"],
        under_time_pressure=True,
        created_at=t0 + timedelta(hours=2),
    )
    await process_diagnostic_event(db, arena_ev, difficulty_beta=0.4, now=t0 + timedelta(hours=2))  # type: ignore[arg-type]

    # 4. Mentor comprehension_miss updates bandit beta
    mentor_ev = build_diagnostic_event(
        user_id=uid,
        concept_slug="singly-linked-lists",
        source_mode="mentor_teach",
        outcome="comprehension_miss",
        strategy_used="analogy_first",
        created_at=t0 + timedelta(hours=3),
    )
    await process_diagnostic_event(db, mentor_ev, now=t0 + timedelta(hours=3))  # type: ignore[arg-type]

    # 5. Snapshot reflects preferred_strategies and fading skills after 15 days
    snap = await get_user_cognitive_snapshot(
        db,  # type: ignore[arg-type]
        uid,
        "singly-linked-lists",
        now=t0 + timedelta(days=15),
    )
    assert snap["concept_slug"] == "singly-linked-lists"
    assert snap["preferred_strategies"][0]["strategy"] == "step_by_step_trace"  # type: ignore[index]
    assert len(snap["fading_skills"]) >= 1  # type: ignore[arg-type]
