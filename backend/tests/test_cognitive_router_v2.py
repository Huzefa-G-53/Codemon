"""Cognitive Engine Upgrade Step 3 tests: Action Router, Bandit Steering, Debriefs, Bot Calibration, Profile APIs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import random
from types import SimpleNamespace
import uuid

from httpx import ASGITransport, AsyncClient
import pytest

from app.api.deps import get_current_user
from app.api.v1.mentor import _build_bandit_directives
from app.core.database import get_db
from app.main import app
from app.models.arena import ArenaMatchRound, ArenaRankedMatch
from app.models.cognitive import (
    LearnerBktState,
    LearnerDiagnosticEvent,
    LearnerDoubt,
    MatchDebrief,
    UserBanditArmState,
    UserSkillState,
)
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.services.debrief_service import generate_or_fetch_match_debrief
from app.services.domain_types import (
    ConceptSnapshot,
    CrossConceptProfile,
    LearnerStateSnapshot,
)
from app.services.learner_action_router import evaluate_action_policy
from app.services.matchmaking_service import (
    draft_bot_three_concepts,
    draft_three_concepts,
)
from app.services.mistake_classifier import build_diagnostic_event
from app.services.prompt_compiler import (
    compile_spoken_teacher_prompt,
    compile_whiteboard_prompt,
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


class _FakeStep3Db:
    def __init__(
        self,
        *,
        concepts: list[ConceptNode] | None = None,
        questions: list[Question] | None = None,
        prereqs: list[PrerequisiteEdge] | None = None,
        bkt_states: list[LearnerBktState] | None = None,
        skills: list[UserSkillState] | None = None,
        events: list[LearnerDiagnosticEvent] | None = None,
        doubts: list[LearnerDoubt] | None = None,
        arms: list[UserBanditArmState] | None = None,
        matches: list[ArenaRankedMatch] | None = None,
        rounds: list[ArenaMatchRound] | None = None,
        debriefs: list[MatchDebrief] | None = None,
    ) -> None:
        self.concepts = list(concepts or [])
        self.questions = list(questions or [])
        self.prereqs = list(prereqs or [])
        self.bkt_states = list(bkt_states or [])
        self.skills = list(skills or [])
        self.events = list(events or [])
        self.doubts = list(doubts or [])
        self.arms = list(arms or [])
        self.matches = list(matches or [])
        self.rounds = list(rounds or [])
        self.debriefs = list(debriefs or [])
        self.commits = 0

    def add(self, obj: object) -> None:
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()  # type: ignore[attr-defined]
        if isinstance(obj, MatchDebrief):
            self.debriefs.append(obj)
        elif isinstance(obj, UserBanditArmState):
            self.arms.append(obj)
        elif isinstance(obj, UserSkillState):
            self.skills.append(obj)

    async def commit(self) -> None:
        self.commits += 1

    async def execute(self, stmt):
        sql = str(stmt)
        params = {}
        try:
            params = stmt.compile().params
        except Exception:
            params = {}

        if "FROM match_debriefs" in sql:
            rows = list(self.debriefs)
            for k, v in params.items():
                if "match_id" in k:
                    rows = [r for r in rows if r.match_id == v]
                elif "user_id" in k:
                    rows = [r for r in rows if r.user_id == v]
                elif "persona_id" in k:
                    rows = [r for r in rows if r.persona_id == v]
            return _FakeResult(rows)

        if "FROM arena_ranked_matches" in sql:
            mid = next((v for k, v in params.items() if "id" in k), None)
            return _FakeResult([m for m in self.matches if mid is None or m.id == mid])

        if "FROM arena_match_rounds" in sql:
            mid = next((v for k, v in params.items() if "match_id" in k), None)
            return _FakeResult([r for r in self.rounds if mid is None or r.match_id == mid])

        if "FROM learner_diagnostic_events" in sql:
            rows = list(self.events)
            for k, v in params.items():
                if "user_id" in k:
                    rows = [r for r in rows if r.user_id == v]
                elif "concept_slug" in k:
                    rows = [r for r in rows if r.concept_slug == v]
                elif "source_ref_id" in k and isinstance(v, str) and v.endswith("%"):
                    prefix = v[:-1]
                    rows = [r for r in rows if (r.source_ref_id or "").startswith(prefix)]
            if "DESC" in sql:
                rows.sort(
                    key=lambda r: r.created_at or datetime.min.replace(tzinfo=timezone.utc),
                    reverse=True,
                )
            else:
                rows.sort(
                    key=lambda r: r.created_at or datetime.min.replace(tzinfo=timezone.utc)
                )
            return _FakeResult(rows)

        if "FROM user_skill_states" in sql:
            rows = list(self.skills)
            for k, v in params.items():
                if "user_id" in k:
                    rows = [r for r in rows if r.user_id == v]
                elif "skill_tag" in k:
                    tags = set(v) if isinstance(v, (list, tuple, set)) else {v}
                    rows = [r for r in rows if r.skill_tag in tags]
                elif "concept_slug" in k:
                    slugs = set(v) if isinstance(v, (list, tuple, set)) else {v}
                    rows = [r for r in rows if r.concept_slug in slugs]
            return _FakeResult(rows)

        if "FROM learner_doubts" in sql:
            rows = list(self.doubts)
            for k, v in params.items():
                if "user_id" in k:
                    rows = [r for r in rows if r.user_id == v]
                elif k.startswith("id_"):
                    rows = [r for r in rows if r.id == v]
            if "lower(learner_doubts.status)" in sql:
                rows = [r for r in rows if r.status.lower() == "open"]
            return _FakeResult(rows)

        if "FROM user_bandit_arm_states" in sql:
            rows = list(self.arms)
            for k, v in params.items():
                if "user_id" in k:
                    rows = [r for r in rows if r.user_id == v]
                elif "context_key" in k:
                    rows = [r for r in rows if r.context_key == v]
            return _FakeResult(rows)

        if "FROM concept_nodes" in sql:
            if "WHERE concept_nodes.slug" in sql:
                slug = next((v for k, v in params.items() if "slug" in k), None)
                return _FakeResult([c for c in self.concepts if c.slug == slug])
            return _FakeResult(self.concepts)

        if "FROM questions" in sql:
            cid = next((v for k, v in params.items() if "concept_node_id" in k), None)
            return _FakeResult(
                [q for q in self.questions if cid is None or q.concept_node_id == cid]
            )

        if "FROM prerequisite_edges" in sql:
            return _FakeResult(self.prereqs)

        if "FROM learner_bkt_states" in sql:
            return _FakeResult(self.bkt_states)

        return _FakeResult([])


def _skill(
    uid: uuid.UUID,
    slug: str,
    tag: str,
    *,
    theta: float = 0.0,
    attempts: int = 3,
    clean_passes: int = 2,
    arena_failures: int = 0,
    classification: str = "developing",
    fsrs_stability: float = 5.0,
    last_practiced_at: datetime | None = None,
) -> UserSkillState:
    return UserSkillState(
        id=uuid.uuid4(),
        user_id=uid,
        concept_slug=slug,
        skill_tag=tag,
        theta=theta,
        attempts=attempts,
        clean_passes=clean_passes,
        hint_passes=0,
        arena_passes=0,
        arena_failures=arena_failures,
        learning_velocity=0.1,
        classification=classification,
        fsrs_stability=fsrs_stability,
        fsrs_difficulty=5.0,
        fsrs_lapses=0,
        last_practiced_at=last_practiced_at,
    )


def test_action_router_six_priority_branches_in_exact_order() -> None:
    """All 6 priority levels fire in strict top-down order with non-empty rationale_evidence."""
    uid = uuid.uuid4()
    now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)

    ev_miss = build_diagnostic_event(
        user_id=uid,
        concept_slug="singly-linked-lists",
        source_mode="mentor_teach",
        outcome="comprehension_miss",
        skill_tags=["pointer-rewiring"],
        strategy_used="analogy_first",
        created_at=now - timedelta(minutes=10),
    )
    ev_fail_1 = build_diagnostic_event(
        user_id=uid,
        concept_slug="singly-linked-lists",
        source_mode="practice",
        outcome="fail",
        skill_tags=["head-mutation"],
        error_category="logic_state_mutation",
        created_at=now - timedelta(minutes=25),
    )
    ev_fail_2 = build_diagnostic_event(
        user_id=uid,
        concept_slug="singly-linked-lists",
        source_mode="arena_bot",
        outcome="fail",
        skill_tags=["head-mutation"],
        error_category="logic_state_mutation",
        created_at=now - timedelta(minutes=20),
    )
    ev_hint = build_diagnostic_event(
        user_id=uid,
        concept_slug="pointers-references",
        source_mode="practice",
        outcome="hint_assisted_pass",
        skill_tags=["address-aliasing"],
        hints_used=3,
        created_at=now - timedelta(hours=1),
    )
    fragile_skill = _skill(
        uid,
        "pointers-references",
        "dangling-pointer-guard",
        clean_passes=2,
        arena_failures=2,
        classification="pressure_fragile",
        last_practiced_at=now - timedelta(hours=2),
    )
    fading_skill = _skill(
        uid,
        "arrays-memory-layout",
        "arrays-memory-layout:core",
        classification="proficient",
        fsrs_stability=2.0,
        last_practiced_at=now - timedelta(days=10),
    )
    strong_skill = _skill(
        uid,
        "variables-control-flow",
        "variables-control-flow:core",
        theta=1.4,
        classification="strong_suit",
        fsrs_stability=30.0,
        last_practiced_at=now - timedelta(hours=3),
    )
    bronze = {"arrays-memory-layout", "pointers-references", "singly-linked-lists"}

    # Priority 1: Acute comprehension_miss beats everything else
    p1 = evaluate_action_policy(
        events=[ev_fail_1, ev_fail_2, ev_hint, ev_miss],
        skill_states=[fragile_skill, fading_skill, strong_skill],
        bronze_concept_slugs=bronze,
        now=now,
    )
    assert p1.priority == 1
    assert p1.action_type == "guided_trace_remediation"
    assert p1.metadata["exclude_strategy"] == "analogy_first"
    assert p1.rationale_evidence

    # Priority 2: Remove comprehension_miss -> Repeated skill failure wins
    p2 = evaluate_action_policy(
        events=[ev_fail_1, ev_fail_2, ev_hint],
        skill_states=[fragile_skill, fading_skill, strong_skill],
        bronze_concept_slugs=bronze,
        now=now,
    )
    assert p2.priority == 2
    assert p2.action_type == "targeted_trace_checkpoint"
    assert p2.target_skill_tag == "head-mutation"
    assert p2.rationale_evidence

    # Priority 3: Remove repeated fail -> Hint dependency wins
    p3 = evaluate_action_policy(
        events=[ev_hint],
        skill_states=[fragile_skill, fading_skill, strong_skill],
        bronze_concept_slugs=bronze,
        now=now,
    )
    assert p3.priority == 3
    assert p3.action_type == "unassisted_isomorphic_drill"
    assert p3.metadata["unassisted_challenge"] is True

    # Priority 4: Remove hint dependency -> Pressure fragility wins
    p4 = evaluate_action_policy(
        events=[],
        skill_states=[fragile_skill, fading_skill, strong_skill],
        bronze_concept_slugs=bronze,
        now=now,
    )
    assert p4.priority == 4
    assert p4.action_type == "timed_bot_drill"
    assert p4.target_skill_tag == "dangling-pointer-guard"

    # Priority 5: Remove fragile skill -> FSRS decay wins
    p5 = evaluate_action_policy(
        events=[],
        skill_states=[fading_skill, strong_skill],
        bronze_concept_slugs=bronze,
        now=now,
    )
    assert p5.priority == 5
    assert p5.action_type == "spaced_retention_warmup"
    assert p5.metadata["retrievability"] < 0.82

    # Priority 6: All healthy -> Curriculum advancement with strong_suit anchor
    p6 = evaluate_action_policy(
        events=[],
        skill_states=[strong_skill],
        bronze_concept_slugs=bronze,
        now=now,
    )
    assert p6.priority == 6
    assert p6.action_type == "advance_curriculum"
    assert p6.metadata["strong_suit_anchor"] == "variables-control-flow:core"
    assert "variables-control-flow:core" in p6.rationale_evidence


@pytest.mark.asyncio
async def test_bandit_steering_excludes_missed_modality_and_bridges_strong_suits() -> None:
    """After comprehension_miss, bandit excludes failed strategy and injects strong_suit_anchors into both prompts."""
    uid = uuid.uuid4()
    now = datetime.now(timezone.utc)
    strong = _skill(
        uid,
        "arrays-memory-layout",
        "arrays-memory-layout:core",
        theta=1.5,
        classification="strong_suit",
        last_practiced_at=now,
    )
    miss_ev = build_diagnostic_event(
        user_id=uid,
        concept_slug="singly-linked-lists",
        source_mode="mentor_teach",
        outcome="comprehension_miss",
        skill_tags=["pointer-rewiring"],
        error_category="conceptual_gap",
        misconception_label="lost_next_reference",
        strategy_used="analogy_first",
        created_at=now - timedelta(minutes=2),
    )
    db = _FakeStep3Db(skills=[strong], events=[miss_ev])
    cross = CrossConceptProfile(
        is_cold_start=False,
        mastered_topics=["Arrays"],
        weak_topics=[],
        prior_concept_status=[],
        top_error_patterns=[],
        best_pedagogy="analogy_first",
        pedagogy_confidence="medium",
        open_doubts=[("prerequisite_doubt", "[pointers-references] What is *p?")],
    )

    chosen, ctx_key, directives = await _build_bandit_directives(
        db, uid, "singly-linked-lists", cross  # type: ignore[arg-type]
    )
    assert ctx_key == "memory_pointers:conceptual_miss"
    assert chosen != "analogy_first"
    assert directives["exclude_strategy"] == "analogy_first"
    assert "arrays-memory-layout:core" in directives["strong_suit_anchors"]  # type: ignore[operator]

    concept = ConceptSnapshot("singly-linked-lists", "Singly Linked Lists", "Desc", 0.8, 0.08, 0.15, 0.1)
    state = LearnerStateSnapshot(0.3, {}, 1, 1, "analogy_first", None, None, None)

    wb_prompt = compile_whiteboard_prompt(
        concept=concept,
        state=state,
        language="c",
        code_snapshot=None,
        stderr_snapshot=None,
        active_error_tag=None,
        video_context=None,
        mode="teach",
        cross_profile=cross,
        pedagogical_directives=directives,
    )
    sp_prompt = compile_spoken_teacher_prompt(
        concept=concept,
        state=state,
        language="c",
        code_snapshot=None,
        stderr_snapshot=None,
        active_error_tag=None,
        video_context=None,
        mode="teach",
        cross_profile=cross,
        pedagogical_directives=directives,
    )
    for prompt in (wb_prompt, sp_prompt):
        assert "<pedagogical_directives>" in prompt
        assert f'strategy="{chosen}"' in prompt
        assert "arrays-memory-layout:core" in prompt
        assert "<pivot_notice>" in prompt
        assert "prerequisite_doubt" in prompt


@pytest.mark.asyncio
async def test_post_exam_debrief_diagnosis_caching_and_llm_timeout_fallback() -> None:
    """Debrief detects pressure_fragile vs conceptual_gap, caches idempotently, and survives LLM timeout."""
    uid = uuid.uuid4()
    match_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    match = ArenaRankedMatch(
        id=match_id,
        player1_id=uid,
        player2_id=None,
        is_bot_match=True,
        bot_name="ByteBot",
        bot_elo=1050,
        status="completed",
        player1_elo_before=1000,
        player2_elo_before=1050,
        draft_snapshot_json={"drafted_concepts": ["pointers-references", "singly-linked-lists", "stacks"]},
    )
    rounds = [
        ArenaMatchRound(
            id=uuid.uuid4(),
            match_id=match_id,
            round_number=1,
            concept_slug="pointers-references",
            challenge_id="ptr-1",
            player1_passed=True,
            player1_time_ms=18000,
            player2_passed=True,
            player2_time_ms=25000,
        ),
        ArenaMatchRound(
            id=uuid.uuid4(),
            match_id=match_id,
            round_number=2,
            concept_slug="singly-linked-lists",
            challenge_id="sll-1",
            player1_passed=False,
            player1_time_ms=90000,
            player2_passed=True,
            player2_time_ms=22000,
        ),
        ArenaMatchRound(
            id=uuid.uuid4(),
            match_id=match_id,
            round_number=3,
            concept_slug="stacks",
            challenge_id="vcf-1",
            player1_passed=True,
            player1_time_ms=19000,
            player2_passed=False,
            player2_time_ms=30000,
        ),
    ]
    timeout_ev = build_diagnostic_event(
        user_id=uid,
        concept_slug="singly-linked-lists",
        source_mode="arena_bot",
        outcome="timeout",
        skill_tags=["pointer-rewiring"],
        error_category="timeout_pressure",
        misconception_evidence="Arena round timer expired.",
        source_ref_id=f"match:{match_id}:r2:{uid}:timeout",
        created_at=now,
    )
    fragile = _skill(
        uid,
        "singly-linked-lists",
        "pointer-rewiring",
        clean_passes=3,
        arena_failures=2,
        classification="pressure_fragile",
        last_practiced_at=now,
    )
    db = _FakeStep3Db(matches=[match], rounds=rounds, events=[timeout_ev], skills=[fragile])

    class _TimeoutLLM:
        async def complete_json(self, *args, **kwargs):
            raise TimeoutError("simulated 10s timeout")

    # First call: LLM times out -> clean deterministic fallback + persists cache
    res1 = await generate_or_fetch_match_debrief(
        db,  # type: ignore[arg-type]
        match_id=match_id,
        user_id=uid,
        persona_id="systems_architect",
        llm_client=_TimeoutLLM(),  # type: ignore[arg-type]
    )
    assert res1["cached"] is False
    assert res1["diagnosis_type"] == "pressure_fragile"
    assert len(res1["whiteboard_debrief"]["round_breakdowns"]) == 3
    assert "```" not in res1["spoken_debrief_script"]
    assert "#" not in res1["spoken_debrief_script"]

    # Second call: hits cache idempotently
    res2 = await generate_or_fetch_match_debrief(
        db,  # type: ignore[arg-type]
        match_id=match_id,
        user_id=uid,
        persona_id="systems_architect",
    )
    assert res2["cached"] is True
    assert res2["spoken_debrief_script"] == res1["spoken_debrief_script"]

    # Conceptual gap diagnosis when no timeout/fragility and logic_state_mutation fails
    match_id2 = uuid.uuid4()
    match2 = ArenaRankedMatch(
        id=match_id2,
        player1_id=uid,
        player2_id=None,
        is_bot_match=True,
        status="completed",
        player1_elo_before=1000,
        player2_elo_before=1000,
    )
    r_fail = ArenaMatchRound(
        id=uuid.uuid4(),
        match_id=match_id2,
        round_number=1,
        concept_slug="singly-linked-lists",
        challenge_id="sll-5",
        player1_passed=False,
        player1_time_ms=20000,
    )
    gap_ev = build_diagnostic_event(
        user_id=uid,
        concept_slug="singly-linked-lists",
        source_mode="arena_bot",
        outcome="fail",
        skill_tags=["pointer-rewiring"],
        error_category="logic_state_mutation",
        source_ref_id=f"match:{match_id2}:r1:{uid}",
        created_at=now,
    )
    db2 = _FakeStep3Db(matches=[match2], rounds=[r_fail], events=[gap_ev], skills=[])
    res_gap = await generate_or_fetch_match_debrief(
        db2, match_id=match_id2, user_id=uid, persona_id="study_buddy"  # type: ignore[arg-type]
    )
    assert res_gap["diagnosis_type"] == "conceptual_gap"


def test_bot_calibration_vs_pvp_fairness() -> None:
    """Bot drafting guarantees focused Round 1 and 3x-weights weak/fading skills; PvP stays unbiased."""
    uid = uuid.uuid4()
    eligible = [
        "arrays-memory-layout",
        "pointers-references",
        "singly-linked-lists",
        "stacks",
        "queues-and-deques",
        "binary-trees",
    ]
    duels = {s: 0 for s in eligible}
    weak_sll = _skill(uid, "singly-linked-lists", "pointer-rewiring", classification="weak_area")
    fading = [{"concept_slug": "stacks", "skill_tag": "stacks:core", "retrievability": 0.65}]

    # Focus skill guarantees Round 1 and emits calibration_reason
    drafted, reasons = draft_bot_three_concepts(
        eligible,
        duels,
        skill_states=[weak_sll],
        fading_skills=fading,
        focus_skill_tag="pointer-rewiring",
        rng=random.Random(7),
    )
    assert drafted[0] == "singly-linked-lists"
    assert len(set(drafted)) == 3
    assert "pointer-rewiring" in reasons["singly-linked-lists"]

    # Over 200 draws without focus, weak_area + fading concepts are picked significantly more often than neutral
    rng = random.Random(42)
    counts = {s: 0 for s in eligible}
    for _ in range(200):
        d, _ = draft_bot_three_concepts(
            eligible, duels, skill_states=[weak_sll], fading_skills=fading, rng=rng
        )
        for s in d:
            counts[s] += 1
    assert counts["singly-linked-lists"] > counts["binary-trees"]
    assert counts["stacks"] > counts["queues-and-deques"]

    # Human PvP drafting uses unbiased draft_three_concepts (no focus parameter)
    pvp_draft = draft_three_concepts(eligible, duels, rng=random.Random(42))
    assert len(set(pvp_draft)) == 3


@pytest.mark.asyncio
async def test_open_learner_model_profile_apis() -> None:
    """Profile cognitive-overview, skill override (mark_understood/dispute), and doubt dismissal work end-to-end."""
    uid = uuid.uuid4()
    other_uid = uuid.uuid4()
    now = datetime.now(timezone.utc)
    c_ll = ConceptNode(
        id=uuid.uuid4(),
        slug="singly-linked-lists",
        title="Singly Linked Lists",
        description="Desc",
        difficulty_tier=3,
        concept_type="pointer_data_structures",
    )
    q_ll = Question(
        id="singly-linked-lists-q2",
        concept_node_id=c_ll.id,
        title="Reverse List",
        difficulty=2,
        supported_languages=["c"],
        prompt_markdown="Reverse",
        starter_code_json={},
        reference_solution_json={},
        test_cases_json=[],
    )
    weak_skill = _skill(
        uid,
        "singly-linked-lists",
        "pointer-rewiring",
        theta=-0.6,
        classification="weak_area",
        fsrs_stability=3.0,
        last_practiced_at=now - timedelta(days=5),
    )
    own_doubt = LearnerDoubt(
        id=uuid.uuid4(),
        user_id=uid,
        concept_node_id=c_ll.id,
        doubt_tag="mental_model",
        summary="Why save cur->next?",
        category="pointer_mental_model",
        skill_tags=["pointer-rewiring"],
        status="open",
        created_at=now,
    )
    other_doubt = LearnerDoubt(
        id=uuid.uuid4(),
        user_id=other_uid,
        concept_node_id=c_ll.id,
        doubt_tag="mental_model",
        summary="Other user doubt",
        category="conceptual_gap",
        skill_tags=[],
        status="open",
        created_at=now,
    )
    ev = build_diagnostic_event(
        user_id=uid,
        concept_slug="singly-linked-lists",
        source_mode="practice",
        outcome="fail",
        skill_tags=["pointer-rewiring"],
        error_category="logic_state_mutation",
        misconception_evidence="Lost next pointer.",
        created_at=now - timedelta(hours=1),
    )
    arm = UserBanditArmState(
        id=uuid.uuid4(),
        user_id=uid,
        context_key="memory_pointers:practicing",
        strategy="step_by_step_trace",
        alpha=6.5,
        beta=1.5,
        pulls=5,
    )
    fake_db = _FakeStep3Db(
        concepts=[c_ll],
        questions=[q_ll],
        skills=[weak_skill],
        events=[ev],
        doubts=[own_doubt, other_doubt],
        arms=[arm],
    )
    fake_user = SimpleNamespace(id=uid, username="learner1", mentor_persona="study_buddy")

    async def _override_db():
        yield fake_db

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = lambda: fake_user
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Cognitive overview
            ov = await client.get("/api/v1/profile/cognitive-overview")
            assert ov.status_code == 200
            data = ov.json()
            assert data["recommended_action"]["action_type"]
            assert len(data["skills"]) == 1
            assert data["skills"][0]["recent_evidence"][0]["error_category"] == "logic_state_mutation"
            assert data["mistake_breakdown"]["practice"]["logic_state_mutation"] == 1
            assert data["learning_style_profile"][0]["strategy"] == "step_by_step_trace"

            # 2. Override mark_understood resets weak_area -> developing
            ov_mark = await client.post(
                "/api/v1/profile/skills/pointer-rewiring/override",
                json={"action": "mark_understood"},
            )
            assert ov_mark.status_code == 200
            assert ov_mark.json()["classification"] == "developing"
            assert ov_mark.json()["user_override_status"] == "marked_understood"
            assert ov_mark.json()["recheck_recommended"] is True

            # 3. Override dispute returns verification_target
            ov_disp = await client.post(
                "/api/v1/profile/skills/pointer-rewiring/override",
                json={"action": "dispute", "note": "Let me prove it"},
            )
            assert ov_disp.status_code == 200
            assert ov_disp.json()["user_override_status"] == "disputed"
            assert ov_disp.json()["verification_target"]["question_id"] == "singly-linked-lists-q2"

            # 4. Dismiss own doubt -> dismissed_by_user; other user's doubt -> 404
            d_ok = await client.post(f"/api/v1/profile/doubts/{own_doubt.id}/resolve")
            assert d_ok.status_code == 200
            assert d_ok.json()["status"] == "dismissed_by_user"
            assert own_doubt.status == "dismissed_by_user"

            d_404 = await client.post(f"/api/v1/profile/doubts/{other_doubt.id}/resolve")
            assert d_404.status_code == 404
    finally:
        app.dependency_overrides.clear()
