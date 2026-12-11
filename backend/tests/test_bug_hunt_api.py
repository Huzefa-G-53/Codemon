"""API, security, Zero-Lock 503, BKT, M-Elo/FSRS, and analytics tests for Bug Hunt."""

from __future__ import annotations

from collections.abc import AsyncGenerator
import json
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.rate_limit import _memory_rate_buckets
from app.core.redis import get_redis
from app.main import app
from app.models.bug_hunt import BugHuntAttempt, BugHuntProbe
from app.models.cognitive import (
    LearnerBktState,
    LearnerDiagnosticEvent,
    UserSkillState,
)
from app.models.concept import ConceptNode
from app.models.user import User
from app.services.bkt_engine import compute_bkt_step, get_difficulty_params
from app.services.domain_types import SandboxInfraError
from app.services.pack_loader import get_bug_hunt_challenge
from tests.conftest import auth_headers


def _test_db_url() -> str:
    base, _, _ = settings.DATABASE_URL.rpartition("/")
    return f"{base}/codemon_test"


class _OfflineRedis:
    def pipeline(self, transaction: bool = True):
        raise ConnectionError("offline")


@pytest_asyncio.fixture
async def bh_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[
    tuple[AsyncClient, async_sessionmaker[AsyncSession], User, User, ConceptNode],
    None,
]:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "docker")
    engine: AsyncEngine = create_async_engine(_test_db_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )

    async with session_factory() as seed_session:
        async with seed_session.begin():
            user = User(
                username=f"bh_user_{uuid.uuid4().hex[:8]}",
                email=f"bh_{uuid.uuid4().hex[:8]}@codemon.dev",
            )
            other_user = User(
                username=f"bh_other_{uuid.uuid4().hex[:8]}",
                email=f"bh_other_{uuid.uuid4().hex[:8]}@codemon.dev",
            )
            concept = ConceptNode(
                slug="arrays-memory-layout",
                title="Arrays & Contiguous Memory Layout",
                description="Arrays and memory layout",
                difficulty_tier=2,
                mastery_threshold=0.80,
                bkt_p_l0=0.25,
                bkt_p_t=0.08,
                bkt_p_g=0.15,
                bkt_p_s=0.10,
            )
            seed_session.add_all([user, other_user, concept])

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    async def override_get_redis() -> AsyncGenerator[_OfflineRedis, None]:
        yield _OfflineRedis()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    _memory_rate_buckets.clear()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        yield client, session_factory, user, other_user, concept

    app.dependency_overrides.clear()
    await engine.dispose()


def _assert_no_answer_leaks(payload_obj: object, challenge_id: str) -> None:
    entry = get_bug_hunt_challenge(challenge_id)
    assert entry is not None
    _, _, ch = entry
    raw = json.dumps(payload_obj)
    for forbidden_key in (
        "reference_solution",
        "bug_lines",
        "bug_class",
        "subconcept",
        "known_breaking_inputs",
        "explanation_markdown",
    ):
        assert forbidden_key not in raw, f"Leaked field {forbidden_key} in response"
    assert ch.reference_solution.strip() not in raw


@pytest.mark.asyncio
async def test_bug_hunt_full_flow_no_leaks_and_bkt_clean_vs_hint(bh_env) -> None:
    client, session_factory, user, other_user, concept = bh_env
    headers = auth_headers(user.id)
    other_headers = auth_headers(other_user.id)

    # 1. Catalog never leaks ai_code or answers
    list_res = await client.get(
        "/api/v1/bug-hunt/challenges?concept_slug=arrays-memory-layout",
        headers=headers,
    )
    assert list_res.status_code == 200
    catalog = list_res.json()
    assert len(catalog) >= 2
    for item in catalog:
        assert "ai_code" not in item
        _assert_no_answer_leaks(item, item["challenge_id"])

    # 2. Start attempt on arrays-memory-layout-bh1 (C ASan heap-buffer-overflow)
    start_res = await client.post(
        "/api/v1/bug-hunt/attempts",
        json={"challenge_id": "arrays-memory-layout-bh1"},
        headers=headers,
    )
    assert start_res.status_code == 201
    attempt_data = start_res.json()
    attempt_id = attempt_data["attempt_id"]
    assert attempt_data["probe_budget"] == 6
    assert attempt_data["probes_remaining"] == 6
    _assert_no_answer_leaks(attempt_data, "arrays-memory-layout-bh1")

    # Ownership check: other_user gets 403
    forbid_res = await client.post(
        f"/api/v1/bug-hunt/attempts/{attempt_id}/hint",
        headers=other_headers,
    )
    assert forbid_res.status_code == 403

    # Cannot accuse before a BROKEN verdict -> 409
    pre_accuse = await client.post(
        f"/api/v1/bug-hunt/attempts/{attempt_id}/accuse",
        json={"line": 14, "bug_class": "off_by_one"},
        headers=headers,
    )
    assert pre_accuse.status_code == 409

    # 3. Invalid probe does NOT consume budget
    bad_probe = await client.post(
        f"/api/v1/bug-hunt/attempts/{attempt_id}/probe",
        json={"stdin": "not valid input"},
        headers=headers,
    )
    assert bad_probe.status_code == 200
    bp_json = bad_probe.json()
    assert bp_json["verdict"] == "INVALID_INPUT"
    assert bp_json["probe_consumed"] is False
    assert bp_json["probes_remaining"] == 6
    _assert_no_answer_leaks(bp_json, "arrays-memory-layout-bh1")

    # 4. Sample probe -> SURVIVED, consumes 1 probe
    surv_probe = await client.post(
        f"/api/v1/bug-hunt/attempts/{attempt_id}/probe",
        json={"stdin": "6\n1 0 0 2 0 1\n"},
        headers=headers,
    )
    assert surv_probe.status_code == 200
    sp_json = surv_probe.json()
    assert sp_json["verdict"] == "SURVIVED"
    assert sp_json["probe_consumed"] is True
    assert sp_json["probes_remaining"] == 5
    assert sp_json["can_accuse"] is False
    _assert_no_answer_leaks(sp_json, "arrays-memory-layout-bh1")

    # 5. Breaking probe -> BROKEN_CRASH (ASan heap-buffer-overflow)
    brk_probe = await client.post(
        f"/api/v1/bug-hunt/attempts/{attempt_id}/probe",
        json={"stdin": "1\n0\n"},
        headers=headers,
    )
    assert brk_probe.status_code == 200
    brk_json = brk_probe.json()
    assert brk_json["verdict"] == "BROKEN_CRASH"
    assert brk_json["probe_consumed"] is True
    assert brk_json["probes_remaining"] == 4
    assert brk_json["can_accuse"] is True
    assert brk_json["error_tag"] == "out_of_bounds"
    assert brk_json["sanitizer_summary"] is not None
    _assert_no_answer_leaks(brk_json, "arrays-memory-layout-bh1")

    # 6. Accuse cleanly (0 hints, located line 14, off_by_one)
    accuse_res = await client.post(
        f"/api/v1/bug-hunt/attempts/{attempt_id}/accuse",
        json={"line": 14, "bug_class": "off_by_one"},
        headers=headers,
    )
    assert accuse_res.status_code == 200
    acc_json = accuse_res.json()
    assert acc_json["score_breakdown"]["final_score"] == 110
    assert acc_json["bug_lines"] == [14]
    assert acc_json["bug_class"] == "off_by_one"
    assert "reference_solution" not in json.dumps(acc_json)

    # Second accuse -> 409
    dup_accuse = await client.post(
        f"/api/v1/bug-hunt/attempts/{attempt_id}/accuse",
        json={"line": 14, "bug_class": "off_by_one"},
        headers=headers,
    )
    assert dup_accuse.status_code == 409

    # Verify BKT normal update + Diagnostic Event + code-review UserSkillState + Analytics
    p_g, p_s = get_difficulty_params(2)
    expected_clean_bkt = compute_bkt_step(
        0.25, True, p_t=float(concept.bkt_p_t), p_g=p_g, p_s=p_s, weight=1.0
    )
    async with session_factory() as db:
        bkt = (
            await db.execute(
                select(LearnerBktState).where(
                    LearnerBktState.user_id == user.id,
                    LearnerBktState.concept_node_id == concept.id,
                )
            )
        ).scalar_one()
        assert bkt.p_mastery == pytest.approx(expected_clean_bkt)
        assert bkt.valid_attempts_count == 1

        diag = (
            await db.execute(
                select(LearnerDiagnosticEvent).where(
                    LearnerDiagnosticEvent.user_id == user.id,
                    LearnerDiagnosticEvent.source_mode == "arena_bughunt",
                )
            )
        ).scalar_one()
        assert diag.outcome == "pass"
        assert "code-review" in diag.skill_tags

        cr_skill = (
            await db.execute(
                select(UserSkillState).where(
                    UserSkillState.user_id == user.id,
                    UserSkillState.skill_tag == "code-review",
                )
            )
        ).scalar_one()
        assert cr_skill.attempts == 1
        assert cr_skill.clean_passes == 1
        assert cr_skill.theta > 0.0

    # Analytics reflects Code Review stats
    an_res = await client.get("/api/v1/analytics/overview", headers=headers)
    assert an_res.status_code == 200
    an_json = an_res.json()
    assert an_json["code_review"]["attempts_completed"] == 1
    assert an_json["code_review"]["clean_solves"] == 1
    assert an_json["code_review"]["average_score"] == 110.0

    # 7. Second user does a hint-assisted hunt -> 0.25x BKT delta
    start2 = await client.post(
        "/api/v1/bug-hunt/attempts",
        json={"challenge_id": "arrays-memory-layout-bh1"},
        headers=other_headers,
    )
    att2_id = start2.json()["attempt_id"]
    hint_res = await client.post(
        f"/api/v1/bug-hunt/attempts/{att2_id}/hint", headers=other_headers
    )
    assert hint_res.status_code == 200
    assert hint_res.json()["hints_used"] == 1
    _assert_no_answer_leaks(hint_res.json(), "arrays-memory-layout-bh1")

    brk2 = await client.post(
        f"/api/v1/bug-hunt/attempts/{att2_id}/probe",
        json={"stdin": "1\n0\n"},
        headers=other_headers,
    )
    assert brk2.status_code == 200
    acc2 = await client.post(
        f"/api/v1/bug-hunt/attempts/{att2_id}/accuse",
        json={"line": 14, "bug_class": "off_by_one"},
        headers=other_headers,
    )
    assert acc2.status_code == 200
    expected_hint_bkt = compute_bkt_step(
        0.25, True, p_t=float(concept.bkt_p_t), p_g=p_g, p_s=p_s, weight=0.25
    )
    async with session_factory() as db:
        bkt2 = (
            await db.execute(
                select(LearnerBktState).where(
                    LearnerBktState.user_id == other_user.id,
                    LearnerBktState.concept_node_id == concept.id,
                )
            )
        ).scalar_one()
        assert bkt2.p_mastery == pytest.approx(expected_hint_bkt)
        assert bkt2.p_mastery < expected_clean_bkt


@pytest.mark.asyncio
async def test_bug_hunt_probe_budget_abandon_and_503_zero_persistence(
    bh_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, session_factory, user, _, concept = bh_env
    headers = auth_headers(user.id)

    # Start attempt on arrays-memory-layout-bh2
    start_res = await client.post(
        "/api/v1/bug-hunt/attempts",
        json={"challenge_id": "arrays-memory-layout-bh2"},
        headers=headers,
    )
    assert start_res.status_code == 201
    att_id = start_res.json()["attempt_id"]

    # Run 3 SURVIVED probes
    for i in range(3):
        res = await client.post(
            f"/api/v1/bug-hunt/attempts/{att_id}/probe",
            json={"stdin": f"2\n{i + 1} 2\n"},
            headers=headers,
        )
        assert res.status_code == 200
        assert res.json()["verdict"] == "SURVIVED"

    # Simulate SandboxInfraError on next probe -> HTTP 503 with ZERO DB writes
    async def _fail_infra(*args, **kwargs):
        raise SandboxInfraError("Docker daemon down")

    monkeypatch.setattr("app.api.v1.bug_hunt.judge_probe", _fail_infra)
    err_res = await client.post(
        f"/api/v1/bug-hunt/attempts/{att_id}/probe",
        json={"stdin": "2\n5 6\n"},
        headers=headers,
    )
    assert err_res.status_code == 503

    async with session_factory() as db:
        probe_cnt = (
            await db.execute(
                select(func.count(BugHuntProbe.id)).where(
                    BugHuntProbe.attempt_id == uuid.UUID(att_id)
                )
            )
        ).scalar_one()
        att_row = (
            await db.execute(
                select(BugHuntAttempt).where(BugHuntAttempt.id == uuid.UUID(att_id))
            )
        ).scalar_one()
        assert probe_cnt == 3
        assert att_row.probes_used == 3

    # Abandon after 3 SURVIVED probes -> records BKT failure with logic_mismatch
    ab_res = await client.post(
        f"/api/v1/bug-hunt/attempts/{att_id}/abandon", headers=headers
    )
    assert ab_res.status_code == 200
    ab_json = ab_res.json()
    assert ab_json["status"] == "abandoned"
    assert ab_json["bkt_penalty_applied"] is True
    assert ab_json["revealed_breaking_input"].strip()
    assert ab_json["explanation_markdown"]

    async with session_factory() as db:
        bkt = (
            await db.execute(
                select(LearnerBktState).where(
                    LearnerBktState.user_id == user.id,
                    LearnerBktState.concept_node_id == concept.id,
                )
            )
        ).scalar_one()
        assert bkt.last_error_tag == "logic_mismatch"
        assert bkt.consecutive_failures == 1
        assert bkt.error_taxonomy_counts.get("logic_mismatch", 0) >= 1

    # Probe budget enforcement (6 probes max) with mock judge
    monkeypatch.undo()
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    att2_res = await client.post(
        "/api/v1/bug-hunt/attempts",
        json={"challenge_id": "recursion-base-cases-bh1"},
        headers=headers,
    )
    att2_id = att2_res.json()["attempt_id"]

    async def _always_survive(*args, **kwargs):
        from app.services.bug_hunt_judge import ProbeVerdict

        return ProbeVerdict(
            verdict="SURVIVED",
            expected_stdout="8\n",
            actual_stdout="8\n",
            stderr_excerpt="",
            error_tag=None,
            normalized_stdin="2 3\n",
        )

    monkeypatch.setattr("app.api.v1.bug_hunt.judge_probe", _always_survive)
    for idx in range(6):
        r = await client.post(
            f"/api/v1/bug-hunt/attempts/{att2_id}/probe",
            json={"stdin": "2 3\n"},
            headers=headers,
        )
        assert r.status_code == 200
        assert r.json()["probes_remaining"] == 5 - idx

    seventh = await client.post(
        f"/api/v1/bug-hunt/attempts/{att2_id}/probe",
        json={"stdin": "2 3\n"},
        headers=headers,
    )
    assert seventh.status_code == 409


@pytest.mark.asyncio
async def test_bug_hunt_regenerate_pool_diversity_and_no_spoilers(
    bh_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regenerate uses pool_selector, respects last-3 subconcepts, and hides subconcept until completion."""
    client, session_factory, user, _other_user, _concept = bh_env
    headers = auth_headers(user.id)

    # Seed recursion-base-cases ConceptNode so BKT/accuse works cleanly
    async with session_factory() as seed_db:
        async with seed_db.begin():
            seed_db.add(
                ConceptNode(
                    slug="recursion-base-cases",
                    title="Recursion & Base Case Termination",
                    description="Recursion and base cases",
                    difficulty_tier=3,
                    mastery_threshold=0.80,
                    bkt_p_l0=0.25,
                    bkt_p_t=0.08,
                    bkt_p_g=0.15,
                    bkt_p_s=0.10,
                )
            )

    # Curated catalog stays unchanged (no generated items flooded into list), exposes has_pool flag
    cat_res = await client.get("/api/v1/bug-hunt/challenges", headers=headers)
    assert cat_res.status_code == 200
    catalog = cat_res.json()
    assert all(not item["generated"] for item in catalog)
    assert len(catalog) >= 12
    assert all(item["has_pool"] is True for item in catalog)

    # Concept without pool -> 404
    no_pool_res = await client.post(
        "/api/v1/bug-hunt/attempts/regenerate",
        json={"concept_slug": "dynamic-programming"},
        headers=headers,
    )
    assert no_pool_res.status_code == 404

    # Regenerate also works on the other 5 Bug Hunt concepts
    for other_slug in (
        "binary-search",
        "arrays-memory-layout",
        "stacks",
        "singly-linked-lists",
        "pointers-references",
    ):
        other_res = await client.post(
            "/api/v1/bug-hunt/attempts/regenerate",
            json={"concept_slug": other_slug},
            headers=headers,
        )
        assert other_res.status_code == 201
        other_data = other_res.json()
        assert other_data["concept_slug"] == other_slug
        assert other_data["generated"] is True
        assert other_data["has_pool"] is True
        _assert_no_answer_leaks(other_data, other_data["challenge_id"])

    # Regenerate 6 times: unseen ids, never repeating last 3 subconcepts, zero spoilers before completion
    seen_cids: list[str] = []
    seen_subconcepts: list[str] = []
    attempt_ids: list[str] = []

    for _ in range(6):
        regen_res = await client.post(
            "/api/v1/bug-hunt/attempts/regenerate",
            json={"concept_slug": "recursion-base-cases"},
            headers=headers,
        )
        assert regen_res.status_code == 201
        data = regen_res.json()
        cid = data["challenge_id"]
        assert cid not in seen_cids
        assert data["generated"] is True
        assert data["has_pool"] is True
        _assert_no_answer_leaks(data, cid)

        entry = get_bug_hunt_challenge(cid)
        assert entry is not None
        _, _, spec = entry
        assert spec.subconcept is not None
        assert spec.subconcept not in seen_subconcepts[-3:]
        # Public title must not reveal the subconcept label
        assert "(" not in data["title"]

        seen_cids.append(cid)
        seen_subconcepts.append(spec.subconcept)
        attempt_ids.append(data["attempt_id"])

    # Probe + accuse on the last regenerated attempt: subconcept revealed ONLY after accusation
    last_cid = seen_cids[-1]
    last_att_id = attempt_ids[-1]
    _, _, last_spec = get_bug_hunt_challenge(last_cid)  # type: ignore[misc]

    brk_res = await client.post(
        f"/api/v1/bug-hunt/attempts/{last_att_id}/probe",
        json={"stdin": last_spec.known_breaking_inputs[0]},
        headers=headers,
    )
    assert brk_res.status_code == 200
    brk_json = brk_res.json()
    assert brk_json["verdict"] in ("BROKEN_OUTPUT", "BROKEN_CRASH", "BROKEN_TIMEOUT")
    _assert_no_answer_leaks(brk_json, last_cid)

    acc_res = await client.post(
        f"/api/v1/bug-hunt/attempts/{last_att_id}/accuse",
        json={"line": last_spec.bug_lines[0], "bug_class": last_spec.bug_class},
        headers=headers,
    )
    assert acc_res.status_code == 200
    acc_json = acc_res.json()
    assert acc_json["subconcept"] == last_spec.subconcept
    assert acc_json["bug_lines"] == list(last_spec.bug_lines)
    assert "reference_solution" not in json.dumps(acc_json)

    # Abandon on another regenerated attempt also reveals subconcept
    ab_res = await client.post(
        f"/api/v1/bug-hunt/attempts/{attempt_ids[0]}/abandon",
        headers=headers,
    )
    assert ab_res.status_code == 200
    ab_json = ab_res.json()
    first_spec = get_bug_hunt_challenge(seen_cids[0])[2]  # type: ignore[index]
    assert ab_json["subconcept"] == first_spec.subconcept
