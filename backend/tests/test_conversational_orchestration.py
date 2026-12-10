"""Tests for Speech-First Single-Pass Orchestration, Pre-Speech Guardrail, and Adaptive Turn Planning."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import get_db
from app.core.redis import get_redis
from app.main import app
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.services.domain_types import ConceptSnapshot, LearnerStateSnapshot
from app.services.learner_profile import CrossConceptProfile
from app.services.mentor_service import SpeechFirstStreamParser
from app.services.prompt_compiler import compile_whiteboard_prompt
from app.services.speech_director import (
    SpeechDirector,
    direct_speech_turn,
    validate_referenced_lines,
)
from tests.conftest import auth_headers


def test_speech_first_stream_parser_variants():
    # 1. Explicit <MENTOR_TURN_JSON> + streaming visual Markdown
    p1 = SpeechFirstStreamParser()
    stream1 = (
        '<MENTOR_TURN_JSON>\n{"turn_type":"coach_nudge","spoken_text":"Look at line eleven where p is uninitialized.",'
        '"emotion":"curious","pace":"natural","visual_needed":true,"await_student_response":true,'
        '"referenced_lines":[11],"suggested_replies":["Show me line 11","Trace p"]}\n</MENTOR_TURN_JSON>\n'
        "### Line 11 Check\nInitialize `p` before dereferencing."
    )
    env_found = None
    vis_parts: list[str] = []
    for i in range(0, len(stream1), 17):
        env, vis = p1.feed(stream1[i : i + 17])
        if env is not None:
            env_found = env
        vis_parts.extend(vis)
    env2, vis2 = p1.flush()
    if env2 is not None:
        env_found = env2
    vis_parts.extend(vis2)

    assert env_found is not None
    assert env_found.turn_type == "coach_nudge"
    assert env_found.referenced_lines == [11]
    assert "### Line 11 Check" in "".join(vis_parts)
    assert "MENTOR_TURN_JSON" not in "".join(vis_parts)

    # 2. Bare leading {...} JSON object without wrapper tag
    p2 = SpeechFirstStreamParser()
    stream2 = (
        '{"turn_type":"micro_ack","spoken_text":"Got it, nice work!",'
        '"emotion":"neutral","pace":"natural","visual_needed":false}'
    )
    e2, v2 = p2.feed(stream2)
    assert e2 is not None
    assert e2.turn_type == "micro_ack"
    assert e2.visual_needed is False
    assert v2 == []

    # 3. Plain Markdown fallback (no leading JSON)
    p3 = SpeechFirstStreamParser()
    e3, v3 = p3.feed("### Pointers\nA pointer holds a memory address.")
    assert e3 is None
    assert p3.mode == "fallback_markdown"
    assert "### Pointers" in "".join(v3)


def test_line_number_grounding_and_zero_hardcoded_line_4():
    director_src = (
        Path(__file__).resolve().parents[1] / "app" / "services" / "speech_director.py"
    ).read_text(encoding="utf-8")
    assert "line 4" not in director_src.lower()
    assert "line four" not in director_src.lower()

    assert validate_referenced_lines([14, 99, 0, -2, 14, 3], total_code_lines=16) == [14, 3]
    assert validate_referenced_lines([1, 2], total_code_lines=0) == []


def test_context_dependent_turn_planning_and_present_first_prompt():
    ack = direct_speech_turn(user_message="Got it, thanks!", mode="teach")
    assert ack.turn_type == "micro_ack"
    assert ack.visual_needed is False
    assert ack.await_student_response is False
    assert ack.target_min_words == 8 and ack.target_max_words == 18

    deep = direct_speech_turn(user_message="Give me a detailed explanation of pointers", mode="teach")
    assert deep.turn_type == "deep_dive_beat"
    assert deep.visual_needed is True
    assert deep.target_min_words == 65 and deep.target_max_words == 110

    nudge = SpeechDirector.plan(mode="coach", has_active_error=True, user_message="Why does this crash?")
    assert nudge.turn_type == "correction"
    assert nudge.target_min_words == 18 and nudge.target_max_words == 45

    concept_beat = SpeechDirector.plan(mode="teach", user_message="How does *p work?")
    assert concept_beat.turn_type == "concept_beat"
    assert concept_beat.target_min_words == 40 and concept_beat.target_max_words == 75

    concept = ConceptSnapshot(
        slug="pointers-references",
        title="Pointers & References",
        description="Memory addresses",
        mastery_threshold=0.85,
        bkt_p_t=0.25,
        bkt_p_g=0.2,
        bkt_p_s=0.1,
    )
    state = LearnerStateSnapshot(
        p_mastery=0.35,
        error_taxonomy_counts={},
        consecutive_failures=0,
        valid_attempts_count=0,
        preferred_pedagogy="analogy_first",
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag=None,
    )
    cross = CrossConceptProfile(
        is_cold_start=False,
        mastered_topics=[],
        weak_topics=[],
        prior_concept_status=[],
        top_error_patterns=[],
        best_pedagogy="analogy_first",
        pedagogy_confidence="medium",
        open_doubts=[],
    )
    code_15 = "\n".join(f"int v{i} = {i};" for i in range(1, 16))
    prompt = compile_whiteboard_prompt(
        concept=concept,
        state=state,
        language="c",
        code_snapshot=code_15,
        stderr_snapshot="main.c:14:5: error: use of undeclared identifier",
        active_error_tag="syntax_error",
        video_context=None,
        mode="teach",
        cross_profile=cross,
        include_spoken_script=True,
        speech_direction=concept_beat,
        user_message="Why is line 14 failing?",
        history=[("assistant", "Let us look at your code."), ("user", "Why is line 14 failing?")],
    )
    idx_imm = prompt.index("<immediate_turn_context")
    idx_bg = prompt.index("<background_learner_profile")
    assert idx_imm < idx_bg
    assert "<stderr_failing_lines>14</stderr_failing_lines>" in prompt
    assert "between 1 and 15" in prompt


@pytest.mark.asyncio
async def test_early_speech_turn_order_and_pre_speech_coach_guardrail(
    monkeypatch: pytest.MonkeyPatch,
):
    """speech_turn emits BEFORE visual Markdown completes and BEFORE DB persistence, and Coach guardrail sanitizes spoken_text."""
    engine = create_async_engine(settings.DATABASE_URL)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    user_id = uuid4()
    concept_id = uuid4()
    slug = f"pointers-early-{uuid4().hex[:8]}"
    q_id = f"q-early-{uuid4().hex[:8]}"
    ref_solution = "void swap(int *a, int *b) {\n    int tmp = *a;\n    *a = *b;\n    *b = tmp;\n}"

    async with session_factory() as session:
        async with session.begin():
            session.add(
                User(
                    id=user_id,
                    email=f"{slug}@example.com",
                    username=slug,
                )
            )
            session.add(
                ConceptNode(
                    id=concept_id,
                    slug=slug,
                    title="Pointers & References",
                    description="Memory indirection",
                    difficulty_tier=1,
                    bkt_p_l0=0.3,
                    bkt_p_t=0.2,
                    bkt_p_g=0.2,
                    bkt_p_s=0.1,
                    mastery_threshold=0.85,
                )
            )
            session.add(
                Question(
                    id=q_id,
                    concept_node_id=concept_id,
                    title="Swap Two Ints",
                    difficulty=1,
                    prompt_markdown="Swap two integers using pointers.",
                    starter_code_json={"c": "void swap(int a, int b) {}"},
                    reference_solution_json={"c": ref_solution},
                    test_cases_json=[],
                )
            )

    persist_called_after_events: list[str] = []
    emitted_events: list[dict[str, object]] = []

    class _FakeRedis:
        def pipeline(self, transaction=True):
            return self
        def zremrangebyscore(self, *a, **kw):
            return self
        def zcard(self, *a, **kw):
            return self
        def zadd(self, *a, **kw):
            return self
        def expire(self, *a, **kw):
            return self
        async def execute(self):
            return [0, 0, 1, True]
        async def get(self, *a, **kw):
            return None

    async def override_get_db():
        async with session_factory() as s:
            yield s

    async def override_get_redis():
        yield _FakeRedis()

    from app.api.v1 import mentor as mentor_mod

    orig_persist = mentor_mod._persist_interaction

    async def _spy_persist(*args, **kwargs):
        persist_called_after_events.append("persisted")
        return await orig_persist(*args, **kwargs)

    orig_sf = getattr(app.state, "session_factory", None)
    orig_client = getattr(app.state, "mentor_client", None)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    app.state.session_factory = session_factory

    class _FakeClient:
        def _resolve_models(self, mode):
            return ("Basic", None)
        async def stream_chat(self, *args, **kwargs):
            yield '<MENTOR_TURN_JSON>{"turn_type":"coach_nudge","spoken_text":"Use this exact code:\\nvoid swap(int *a, int *b) {\\n    int tmp = *a;\\n    *a = *b;\\n    *b = tmp;\\n}", "emotion":"curious","pace":"natural","visual_needed":true,"await_student_response":false,"referenced_lines":[1],"suggested_replies":[]}</MENTOR_TURN_JSON>\n'
            yield "### Hint\nThink about passing addresses."

    app.state.mentor_client = _FakeClient()
    monkeypatch.setattr(mentor_mod, "_persist_interaction", _spy_persist)
    monkeypatch.setattr(mentor_mod, "extract_and_store_doubt", AsyncMock())

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=auth_headers(user_id),
        ) as client:
            resp = await client.post(
                "/api/v1/mentor/chat",
                json={
                    "user_id": str(user_id),
                    "concept_slug": slug,
                    "question_id": q_id,
                    "language": "c",
                    "mode": "coach",
                    "message": "How do I swap?",
                    "code_snapshot": "void swap(int a, int b) {\n  int t = a;\n}",
                    "include_spoken_script": True,
                    "stream": True,
                },
            )
            assert resp.status_code == 200
            for line in resp.text.splitlines():
                if line.startswith("data: ") and line != "data: [DONE]":
                    emitted_events.append(json.loads(line[6:]))
    finally:
        app.dependency_overrides.clear()
        app.state.session_factory = orig_sf
        app.state.mentor_client = orig_client
        async with session_factory() as cleanup_session:
            await cleanup_session.execute(delete(ConceptNode).where(ConceptNode.id == concept_id))
            await cleanup_session.execute(delete(User).where(User.id == user_id))
            await cleanup_session.commit()
        await engine.dispose()

    types = [e.get("type") for e in emitted_events]
    assert "speech_turn" in types
    assert "token" in types
    assert types.index("speech_turn") < types.index("token")
    speech_ev = next(e for e in emitted_events if e.get("type") == "speech_turn")
    assert speech_ev["speech_source"] == "structured_header"
    # Coach guardrail must have sanitized the leaked solution BEFORE emitting speech_turn
    assert "b = tmp" not in str(speech_ev["script"])
    assert len(persist_called_after_events) == 1
