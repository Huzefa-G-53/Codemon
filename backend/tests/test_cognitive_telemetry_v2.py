"""Cognitive Engine Upgrade Step 1 verification tests."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import uuid

import pytest

from app.api.v1.battle import _record_arena_cognitive_outcome
from app.models.arena import ArenaMatchRound, ArenaRankedMatch
from app.models.cognitive import (
    AttemptLog,
    LearnerBktState,
    LearnerDiagnosticEvent,
    LearnerDoubt,
    MentorInteractionLog,
)
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.services.attempt_evaluator import record_evaluated_attempt
from app.services.battle_engine import FALLBACK_CHALLENGE
from app.services.domain_types import ExecutionResult, TestCaseResult
from app.services.learner_profile import fetch_cross_concept_profile
from app.services.matchmaking_service import submit_match_round
from app.services.mistake_classifier import (
    build_diagnostic_event,
    classify_mistake_deterministic,
    detect_confusion_signal,
    enrich_misconception_async,
    resolve_pending_comprehension,
    resolve_scoped_doubts,
    resolve_skill_tags,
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

    def scalar_one(self):
        return self._items[0]


class _InMemoryAsyncSession:
    """Lightweight async session double supporting our cognitive telemetry unit tests."""

    def __init__(
        self,
        *,
        concepts: list[ConceptNode] | None = None,
        prereq_edges: list[PrerequisiteEdge] | None = None,
        bkt_states: list[LearnerBktState] | None = None,
        doubts: list[LearnerDoubt] | None = None,
        mentor_logs: list[MentorInteractionLog] | None = None,
        attempts: list[AttemptLog] | None = None,
        matches: list[ArenaRankedMatch] | None = None,
        rounds: list[ArenaMatchRound] | None = None,
    ) -> None:
        self.concepts = list(concepts or [])
        self.prereq_edges = list(prereq_edges or [])
        self.bkt_states = list(bkt_states or [])
        self.doubts = list(doubts or [])
        self.mentor_logs = list(mentor_logs or [])
        self.attempts = list(attempts or [])
        self.matches = list(matches or [])
        self.rounds = list(rounds or [])
        self.events: list[LearnerDiagnosticEvent] = []
        self.commits = 0

    def add(self, obj: object) -> None:
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()  # type: ignore[attr-defined]
        if isinstance(obj, LearnerDiagnosticEvent):
            self.events.append(obj)
        elif isinstance(obj, LearnerBktState):
            self.bkt_states.append(obj)
        elif isinstance(obj, AttemptLog):
            self.attempts.append(obj)
        elif isinstance(obj, LearnerDoubt):
            self.doubts.append(obj)
        elif isinstance(obj, MentorInteractionLog):
            self.mentor_logs.append(obj)

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        self.commits += 1

    async def execute(self, stmt):
        sql = str(stmt)
        params = {}
        try:
            params = stmt.compile().params
        except Exception:
            params = {}

        if sql.startswith("INSERT INTO learner_bkt_states"):
            return _FakeResult([])

        if sql.startswith("UPDATE learner_diagnostic_events"):
            ev_id = params.get("id_1")
            for ev in self.events:
                if ev_id is None or ev.id == ev_id:
                    if "misconception_label" in params:
                        ev.misconception_label = params["misconception_label"]
                    if "misconception_evidence" in params:
                        ev.misconception_evidence = params["misconception_evidence"]
            return _FakeResult([])

        if sql.startswith("UPDATE learner_doubts"):
            return _FakeResult([])

        if "FROM concept_nodes" in sql:
            if "WHERE concept_nodes.slug" in sql:
                slug = next((v for k, v in params.items() if "slug" in k), None)
                matched = [c for c in self.concepts if c.slug == slug]
                if sql.strip().startswith("SELECT concept_nodes.id\n") or ", concept_nodes.slug" not in sql:
                    return _FakeResult([c.id for c in matched])
                return _FakeResult(matched)
            return _FakeResult(self.concepts)

        if "FROM prerequisite_edges" in sql:
            child_id = next((v for k, v in params.items() if "child_node_id" in k), None)
            parents = [
                e.parent_node_id
                for e in self.prereq_edges
                if child_id is None or e.child_node_id == child_id
            ]
            return _FakeResult(parents)

        if "FROM learner_bkt_states" in sql:
            cid = next((v for k, v in params.items() if "concept_node_id" in k), None)
            if cid is not None:
                return _FakeResult([b for b in self.bkt_states if b.concept_node_id == cid])
            return _FakeResult(self.bkt_states)

        if "FROM learner_doubts" in sql:
            cids = None
            for k, v in params.items():
                if "concept_node_id" in k:
                    cids = set(v) if isinstance(v, (list, tuple, set)) else {v}
            out = [
                d
                for d in self.doubts
                if d.status.lower() == "open"
                and (cids is None or d.concept_node_id in cids)
            ]
            return _FakeResult(out)

        if "FROM mentor_interaction_logs" in sql:
            logs = list(self.mentor_logs)
            if "mode" in sql:
                mode_val = next((v for k, v in params.items() if "mode" in k), None)
                if mode_val is not None:
                    logs = [m for m in logs if m.mode == mode_val]
            if "comprehension_pending IS true" in sql:
                logs = [m for m in logs if m.comprehension_pending is True]
            if "attributed IS false" in sql:
                logs = [m for m in logs if m.attributed is False]
            if "led_to_unassisted_pass IS NULL" in sql:
                logs = [m for m in logs if m.led_to_unassisted_pass is None]
            if "created_at >=" in sql:
                cutoff = next((v for k, v in params.items() if "created_at" in k), None)
                if cutoff is not None:
                    logs = [m for m in logs if m.created_at >= cutoff]
            if "question_id" in sql:
                qid = next((v for k, v in params.items() if "question_id" in k), None)
                if qid is not None:
                    logs = [m for m in logs if m.question_id in (qid, None)]
            if "DESC" in sql:
                logs.sort(key=lambda m: m.created_at, reverse=True)
            else:
                logs.sort(key=lambda m: m.created_at)
            if "count(" in sql.lower():
                return _FakeResult([len(logs)])
            if ", mentor_interaction_logs.user_id" not in sql:
                return _FakeResult([m.id for m in logs])
            return _FakeResult(logs)

        if "FROM attempt_logs" in sql:
            if "max(" in sql.lower():
                return _FakeResult([None])
            if "count(" in sql.lower():
                return _FakeResult([0])
            if "min(" in sql.lower():
                return _FakeResult([None])
            if "SELECT attempt_logs.created_at" in sql:
                return _FakeResult([])
            return _FakeResult(self.attempts)

        if "FROM workspace_process_events" in sql:
            if "count(" in sql.lower():
                return _FakeResult([0])
            return _FakeResult([None])

        if "FROM arena_ranked_matches" in sql:
            return _FakeResult(self.matches)

        if "FROM arena_match_rounds" in sql:
            rnum = next((v for k, v in params.items() if "round_number" in k), None)
            if rnum is not None:
                return _FakeResult([r for r in self.rounds if r.round_number == rnum])
            return _FakeResult(self.rounds)

        return _FakeResult([])


class _FakeRedis:
    def __init__(self) -> None:
        self.kv: dict[str, str] = {}

    async def set(
        self,
        key: str,
        value: str,
        ex: int | None = None,
        px: int | None = None,
        nx: bool = False,
    ):
        if nx and key in self.kv:
            return False
        self.kv[key] = str(value)
        return True

    async def get(self, key: str):
        return self.kv.get(key)

    async def delete(self, *keys: str):
        for k in keys:
            self.kv.pop(k, None)
        return 1

    async def publish(self, channel: str, payload: str):
        return 1


def _make_concept(slug: str, title: str, tier: int = 2) -> ConceptNode:
    return ConceptNode(
        id=uuid.uuid4(),
        slug=slug,
        title=title,
        description=f"Desc for {title}",
        difficulty_tier=tier,
        mastery_threshold=0.80,
        bkt_p_l0=0.25,
        bkt_p_t=0.08,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
        concept_type="pointer_data_structures",
    )


def _make_question(concept_id: uuid.UUID, qid: str, difficulty: int = 1) -> Question:
    return Question(
        id=qid,
        concept_node_id=concept_id,
        title=f"Q {qid}",
        difficulty=difficulty,
        supported_languages=["python", "c"],
        prompt_markdown="Solve the task.",
        starter_code_json={"python": "pass"},
        reference_solution_json={"python": "print(1)"},
        test_cases_json=[],
        time_limit_ms=2000,
        memory_limit_mb=128,
        question_type="code",
    )


def test_deterministic_mistake_classifier_separates_all_categories() -> None:
    """Deterministic classifier accurately separates compile, memory, boundary, mutation, and timeout."""
    c_syntax = classify_mistake_deterministic(
        language="c",
        phase="compile",
        exit_code=1,
        stderr="main.c:4:12: error: expected ';' before 'return'",
        passed=False,
    )
    assert c_syntax.error_category == "syntax_compile"
    assert c_syntax.misconception_label == "syntax_or_compile_error"

    c_mem = classify_mistake_deterministic(
        language="c",
        phase="run",
        exit_code=139,
        stderr="==12==ERROR: AddressSanitizer: heap-use-after-free on address 0x6020",
        passed=False,
    )
    assert c_mem.error_category == "memory_safety"
    assert c_mem.misconception_label == "use_after_free"

    c_boundary = classify_mistake_deterministic(
        language="python",
        phase="run",
        exit_code=0,
        stderr="",
        passed=False,
        source_code="for i in range(1, len(arr)):\n    if i <= len(arr): pass",
        test_results=[
            TestCaseResult(0, True, False, "3", "3", "", 5),
            TestCaseResult(1, False, True, "0", "1", "", 5),
        ],
    )
    assert c_boundary.error_category == "logic_boundary"
    assert c_boundary.misconception_label == "off_by_one_loop_bound"

    c_mutation = classify_mistake_deterministic(
        language="c",
        phase="run",
        exit_code=0,
        stderr="",
        passed=False,
        source_code="head = head->next;\nreturn head;",
        test_results=[
            TestCaseResult(0, False, False, "2", "1", "", 5),
            TestCaseResult(1, False, True, "3", "2", "", 5),
        ],
    )
    assert c_mutation.error_category == "logic_state_mutation"
    assert c_mutation.misconception_label == "lost_head_pointer"

    c_timeout_arena = classify_mistake_deterministic(
        language="python",
        phase="run",
        exit_code=124,
        stderr="",
        passed=False,
        timed_out=True,
        under_time_pressure=True,
    )
    assert c_timeout_arena.error_category == "timeout_pressure"

    c_timeout_practice = classify_mistake_deterministic(
        language="python",
        phase="run",
        exit_code=124,
        stderr="",
        passed=False,
        timed_out=True,
        under_time_pressure=False,
    )
    assert c_timeout_practice.error_category == "algorithmic_complexity"


def test_resolve_skill_tags_never_empty_and_adds_error_tags() -> None:
    """Fallback skill tags always emit concept:core plus error-implied safety/edge tags."""
    assert resolve_skill_tags("linked-lists") == ["linked-lists:core"]
    mem_tags = resolve_skill_tags("pointers-and-memory", error_category="memory_safety")
    assert "pointers-and-memory:core" in mem_tags
    assert "pointers-and-memory:memory-safety" in mem_tags
    edge_tags = resolve_skill_tags("arrays-and-strings", error_category="logic_boundary")
    assert "arrays-and-strings:edge-cases" in edge_tags


@pytest.mark.asyncio
async def test_async_llm_enrichment_updates_label_and_swallows_errors() -> None:
    """Background LLM enricher updates only label/evidence on valid JSON and never raises on failure."""
    uid = uuid.uuid4()
    ev = build_diagnostic_event(
        user_id=uid,
        concept_slug="linked-lists",
        source_mode="practice",
        outcome="fail",
        error_category="logic_state_mutation",
        misconception_label="incorrect_state_mutation",
        misconception_evidence="Initial deterministic evidence.",
    )
    ev.id = uuid.uuid4()
    db = _InMemoryAsyncSession()
    db.events.append(ev)

    class _SessionFactory:
        @asynccontextmanager
        async def __call__(self):
            yield _SessionCtx(db)

    class _SessionCtx:
        def __init__(self, inner: _InMemoryAsyncSession) -> None:
            self._inner = inner

        def begin(self):
            return _NoopTx()

        async def execute(self, stmt):
            return await self._inner.execute(stmt)

    class _NoopTx:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class _FailingClient:
        async def complete_json(self, *args, **kwargs):
            raise TimeoutError("upstream timeout")

    # Failure must be silently swallowed
    await enrich_misconception_async(
        _SessionFactory(),  # type: ignore[arg-type]
        ev.id,
        problem_statement="Reverse linked list",
        source_code="head = head.next",
        failing_test_summary="0/2 passed",
        llm_client=_FailingClient(),  # type: ignore[arg-type]
    )
    assert ev.misconception_label == "incorrect_state_mutation"
    assert ev.error_category == "logic_state_mutation"

    class _GoodClient:
        async def complete_json(self, *args, **kwargs):
            return '{"misconception_label": "overwrote_next_before_saving", "misconception_evidence": "Lost tail reference before advancing curr."}'

    await enrich_misconception_async(
        _SessionFactory(),  # type: ignore[arg-type]
        ev.id,
        problem_statement="Reverse linked list",
        source_code="curr.next = prev; curr = curr.next",
        failing_test_summary="0/2 passed",
        llm_client=_GoodClient(),  # type: ignore[arg-type]
    )
    assert ev.misconception_label == "overwrote_next_before_saving"
    assert ev.misconception_evidence == "Lost tail reference before advancing curr."
    assert ev.error_category == "logic_state_mutation"


@pytest.mark.asyncio
async def test_skill_scoped_doubt_resolution_and_practice_telemetry() -> None:
    """Passing an unrelated Q1 warmup does NOT close a pointer-rewiring doubt; matching tag DOES."""
    uid = uuid.uuid4()
    concept = _make_concept("linked-lists", "Linked Lists", tier=3)
    q1 = _make_question(concept.id, "ll-q1-warmup", difficulty=1)
    q3 = _make_question(concept.id, "ll-q3-reverse", difficulty=3)
    bkt = LearnerBktState(
        user_id=uid,
        concept_node_id=concept.id,
        p_mastery=0.35,
        error_taxonomy_counts={},
        consecutive_failures=0,
        valid_attempts_count=0,
        preferred_pedagogy="analogy_first",
        transfer_passes_count=0,
    )
    rewiring_doubt = LearnerDoubt(
        id=uuid.uuid4(),
        user_id=uid,
        concept_node_id=concept.id,
        doubt_tag="mental_model",
        summary="Why save next before reversing curr->next?",
        category="pointer_mental_model",
        skill_tags=["linked-lists:pointer-rewiring"],
        status="open",
        created_at=datetime.now(timezone.utc),
    )
    db = _InMemoryAsyncSession(
        concepts=[concept], bkt_states=[bkt], doubts=[rewiring_doubt]
    )

    # 1. Passing unrelated Q1 warmup (linked-lists:core) must leave pointer-rewiring doubt OPEN
    await record_evaluated_attempt(
        db=db,  # type: ignore[arg-type]
        user_id=uid,
        concept=concept,
        question=q1,
        language="python",
        phase="run",
        source_code="print(1)",
        exit_code=0,
        stderr="",
        timed_out=False,
        passed=True,
        explicit_skill_tags=["linked-lists:core"],
    )
    assert rewiring_doubt.status == "open"
    assert len(db.events) == 1
    assert db.events[0].source_mode == "practice"
    assert db.events[0].outcome == "pass"
    assert db.events[0].skill_tags == ["linked-lists:core"]

    # 2. Passing a pointer-rewiring question closes the doubt as resolved_by_proof
    await record_evaluated_attempt(
        db=db,  # type: ignore[arg-type]
        user_id=uid,
        concept=concept,
        question=q3,
        language="python",
        phase="run",
        source_code="nxt = curr.next; curr.next = prev",
        exit_code=0,
        stderr="",
        timed_out=False,
        passed=True,
        explicit_skill_tags=["linked-lists:pointer-rewiring"],
    )
    assert rewiring_doubt.status == "resolved_by_proof"
    assert rewiring_doubt.resolved_at is not None


@pytest.mark.asyncio
async def test_prerequisite_doubt_inheritance_one_hop() -> None:
    """Open doubt on pointers-and-memory appears in learner_profile when studying linked-lists."""
    uid = uuid.uuid4()
    ptr_node = _make_concept("pointers-and-memory", "Pointers & Memory", tier=2)
    ll_node = _make_concept("linked-lists", "Linked Lists", tier=3)
    edge = PrerequisiteEdge(
        id=uuid.uuid4(),
        parent_node_id=ptr_node.id,
        child_node_id=ll_node.id,
    )
    upstream_doubt = LearnerDoubt(
        id=uuid.uuid4(),
        user_id=uid,
        concept_node_id=ptr_node.id,
        doubt_tag="mental_model",
        summary="Difference between *p and &x?",
        category="pointer_mental_model",
        skill_tags=["pointers-and-memory:core"],
        status="open",
        created_at=datetime.now(timezone.utc),
    )
    db = _InMemoryAsyncSession(
        concepts=[ptr_node, ll_node],
        prereq_edges=[edge],
        doubts=[upstream_doubt],
    )

    profile = await fetch_cross_concept_profile(db, uid, ll_node)  # type: ignore[arg-type]
    assert len(profile.open_doubts) == 1
    tag, summary = profile.open_doubts[0]
    assert tag == "prerequisite_doubt"
    assert "pointers-and-memory" in summary
    assert "Difference between *p and &x?" in summary


@pytest.mark.asyncio
async def test_teach_confusion_logs_comprehension_miss_and_single_turn_attribution() -> None:
    """Confusion after Teach logs comprehension_miss; coach attribution credits only the latest turn once."""
    uid = uuid.uuid4()
    concept = _make_concept("linked-lists", "Linked Lists", tier=3)
    q2 = _make_question(concept.id, "ll-q2", difficulty=2)
    now = datetime.now(timezone.utc)

    teach_log = MentorInteractionLog(
        id=uuid.uuid4(),
        user_id=uid,
        concept_node_id=concept.id,
        language="python",
        mode="teach",
        strategy_used="analogy",
        comprehension_pending=True,
        user_message="Explain linked lists",
        compiled_system_prompt="sys",
        assistant_response="Think of train cars...",
        p_mastery_snapshot=0.25,
        created_at=now - timedelta(minutes=2),
    )
    older_coach = MentorInteractionLog(
        id=uuid.uuid4(),
        user_id=uid,
        concept_node_id=concept.id,
        question_id=q2.id,
        language="python",
        mode="coach",
        strategy_used="socratic_question",
        attributed=False,
        led_to_unassisted_pass=None,
        user_message="Hint 1",
        compiled_system_prompt="sys",
        assistant_response="Check loop",
        p_mastery_snapshot=0.25,
        created_at=now - timedelta(minutes=5),
    )
    latest_coach = MentorInteractionLog(
        id=uuid.uuid4(),
        user_id=uid,
        concept_node_id=concept.id,
        question_id=q2.id,
        language="python",
        mode="coach",
        strategy_used="visual_trace",
        attributed=False,
        led_to_unassisted_pass=None,
        user_message="Hint 2",
        compiled_system_prompt="sys",
        assistant_response="Trace curr->next",
        p_mastery_snapshot=0.25,
        created_at=now - timedelta(minutes=1),
    )
    bkt = LearnerBktState(
        user_id=uid,
        concept_node_id=concept.id,
        p_mastery=0.35,
        error_taxonomy_counts={},
        consecutive_failures=0,
        valid_attempts_count=0,
        preferred_pedagogy="analogy_first",
        transfer_passes_count=0,
    )
    db = _InMemoryAsyncSession(
        concepts=[concept],
        bkt_states=[bkt],
        mentor_logs=[teach_log, older_coach, latest_coach],
    )

    # 1. Confusion signal after Teach logs comprehension_miss and clears pending flag
    assert detect_confusion_signal("I'm still confused, you lost me on pointers") is True
    comp_ev = await resolve_pending_comprehension(
        db,  # type: ignore[arg-type]
        user_id=uid,
        concept_node_id=concept.id,
        concept_slug=concept.slug,
        passed=False,
        evidence="I'm still confused, you lost me on pointers",
    )
    assert comp_ev is not None
    assert comp_ev.source_mode == "mentor_teach"
    assert comp_ev.outcome == "comprehension_miss"
    assert comp_ev.error_category == "conceptual_gap"
    assert comp_ev.strategy_used == "analogy"
    assert comp_ev.skill_tags
    assert teach_log.comprehension_pending is False

    # 2. Passing submission credits ONLY latest_coach once (attributed=True); older_coach untouched
    await record_evaluated_attempt(
        db=db,  # type: ignore[arg-type]
        user_id=uid,
        concept=concept,
        question=q2,
        language="python",
        phase="run",
        source_code="print(42)",
        exit_code=0,
        stderr="",
        timed_out=False,
        passed=True,
    )
    assert latest_coach.attributed is True
    assert latest_coach.led_to_unassisted_pass is True
    assert older_coach.attributed is False
    assert older_coach.led_to_unassisted_pass is None

    # 3. A subsequent failing attempt cannot re-score latest_coach (already attributed=True)
    await record_evaluated_attempt(
        db=db,  # type: ignore[arg-type]
        user_id=uid,
        concept=concept,
        question=q2,
        language="python",
        phase="run",
        source_code="print(0)",
        exit_code=0,
        stderr="",
        timed_out=False,
        passed=False,
    )
    assert latest_coach.led_to_unassisted_pass is True


@pytest.mark.asyncio
async def test_all_four_sources_emit_normalized_diagnostic_events(monkeypatch) -> None:
    """Trace checkpoint, Arena PvP, Arena Bot, and Arena Boss all emit clean LearnerDiagnosticEvent rows."""
    uid = uuid.uuid4()
    opp_id = uuid.uuid4()
    concept = _make_concept("arrays-and-strings", "Arrays & Strings", tier=1)
    bkt = LearnerBktState(
        user_id=uid,
        concept_node_id=concept.id,
        p_mastery=0.5,
        error_taxonomy_counts={},
        consecutive_failures=0,
        valid_attempts_count=2,
        preferred_pedagogy="analogy_first",
        transfer_passes_count=0,
    )

    # A. Trace checkpoint event + scoped doubt resolution
    ckpt_doubt = LearnerDoubt(
        id=uuid.uuid4(),
        user_id=uid,
        concept_node_id=concept.id,
        doubt_tag="trace_execution",
        summary="How does index update?",
        category="control_flow_logic",
        skill_tags=["arrays-and-strings:core"],
        status="open",
        created_at=datetime.now(timezone.utc),
    )
    db_trace = _InMemoryAsyncSession(concepts=[concept], doubts=[ckpt_doubt])
    trace_ev = build_diagnostic_event(
        user_id=uid,
        concept_slug=concept.slug,
        source_mode="trace_checkpoint",
        outcome="pass",
        source_ref_id="trace:ckpt-1",
    )
    db_trace.add(trace_ev)
    resolved = await resolve_scoped_doubts(
        db_trace,  # type: ignore[arg-type]
        user_id=uid,
        concept_node_id=concept.id,
        passed_skill_tags=trace_ev.skill_tags,
    )
    assert trace_ev.source_mode == "trace_checkpoint"
    assert trace_ev.skill_tags == ["arrays-and-strings:core"]
    assert resolved == 1
    assert ckpt_doubt.status == "resolved_by_proof"

    # B. Arena Boss outcome
    db_boss = _InMemoryAsyncSession(concepts=[concept], bkt_states=[bkt])
    await _record_arena_cognitive_outcome(
        db_boss,  # type: ignore[arg-type]
        user_id=uid,
        concept_slug=concept.slug,
        passed=False,
        timed_out=False,
        elapsed_ms=14500,
        classified_error_tag="null_deref",
        source_mode="arena_boss",
        challenge=FALLBACK_CHALLENGE,
        source_code="int *p = NULL; *p = 1;",
        under_time_pressure=True,
        source_ref_id="boss:b1:t1",
        stderr_text="AddressSanitizer: SEGV",
    )
    assert len(db_boss.events) == 1
    boss_ev = db_boss.events[0]
    assert boss_ev.source_mode == "arena_boss"
    assert boss_ev.outcome == "fail"
    assert boss_ev.error_category == "memory_safety"
    assert boss_ev.under_time_pressure is True
    assert "arrays-and-strings:memory-safety" in boss_ev.skill_tags

    # C. Arena PvP and Arena Bot round submissions via submit_match_round
    async def _fake_execute_code(**kwargs):
        return ExecutionResult(
            phase="run",
            exit_code=0,
            stdout="ok",
            stderr="",
            timed_out=False,
            runtime_ms=12,
            passed=True,
            test_results=[TestCaseResult(0, True, False, "ok", "ok", "", 12)],
        )

    monkeypatch.setattr("app.services.matchmaking_service.execute_code", _fake_execute_code)

    for is_bot, expected_mode in ((False, "arena_pvp"), (True, "arena_bot")):
        match_id = uuid.uuid4()
        match = ArenaRankedMatch(
            id=match_id,
            player1_id=uid,
            player2_id=None if is_bot else opp_id,
            is_bot_match=is_bot,
            bot_name="ByteBot" if is_bot else None,
            bot_elo=1020 if is_bot else None,
            status="active",
            player1_elo_before=1000,
            player2_elo_before=1020,
            draft_snapshot_json={"drafted_concepts": [concept.slug]},
            state_version=1,
            round_started_at=datetime.now(timezone.utc) - timedelta(seconds=5),
            round_deadline_at=datetime.now(timezone.utc) + timedelta(seconds=85),
            created_at=datetime.now(timezone.utc) - timedelta(seconds=5),
        )
        r1 = ArenaMatchRound(
            id=uuid.uuid4(),
            match_id=match_id,
            round_number=1,
            concept_slug=concept.slug,
            challenge_id=FALLBACK_CHALLENGE.challenge_id,
        )
        r2 = ArenaMatchRound(
            id=uuid.uuid4(),
            match_id=match_id,
            round_number=2,
            concept_slug=concept.slug,
            challenge_id=FALLBACK_CHALLENGE.challenge_id,
        )
        db_arena = _InMemoryAsyncSession(
            concepts=[concept], matches=[match], rounds=[r1, r2]
        )
        fake_redis = _FakeRedis()
        await submit_match_round(
            db_arena,  # type: ignore[arg-type]
            fake_redis,  # type: ignore[arg-type]
            match_id=match_id,
            round_number=1,
            user_id=uid,
            source_code="print('ok')",
        )
        assert len(db_arena.events) == 1
        ev = db_arena.events[0]
        assert ev.source_mode == expected_mode
        assert ev.outcome == "pass"
        assert ev.under_time_pressure is True
        assert ev.skill_tags
        assert ev.source_ref_id == f"match:{match_id}:r1:{uid}"
