from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.api.v1 import workspace as workspace_api
from app.core.config import Settings, settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from app.models.cognitive import AttemptLog, LearnerBktState
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.models.user import User
from app.seed import SEED_CONCEPTS, SEED_PREREQUISITE_EDGES, SEED_QUESTIONS
from app.services.bkt_engine import (
    compute_effective_mastery,
    evaluate_learner_transition,
)
from app.services.domain_types import ConceptSnapshot, LearnerStateSnapshot
from app.services.mentor_service import MentorLLMClient
from app.services.state_mapper import default_error_counts
from tests.conftest import auth_headers


def _test_db_url() -> str:
    base, _, _ = settings.DATABASE_URL.rpartition("/")
    return f"{base}/codemon_test"


def _admin_db_url() -> str:
    base, _, _ = settings.DATABASE_URL.rpartition("/")
    return f"{base}/postgres"


async def _ensure_test_database() -> None:
    admin_engine = create_async_engine(
        _admin_db_url(), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    async with admin_engine.connect() as conn:
        exists = (
            await conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = 'codemon_test'")
            )
        ).scalar_one_or_none()
        if exists is None:
            await conn.execute(text("CREATE DATABASE codemon_test"))
    await admin_engine.dispose()


class _OfflineRedis:
    def pipeline(self, transaction: bool = True):
        raise ConnectionError("offline")


@pytest_asyncio.fixture
async def overhaul_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[
    tuple[AsyncClient, async_sessionmaker[AsyncSession], User, User],
    None,
]:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    monkeypatch.setattr(settings, "CODEMON_UNLOCK_ALL_NODES", False)
    await _ensure_test_database()

    engine: AsyncEngine = create_async_engine(_test_db_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as session:
        async with session.begin():
            student_a = User(
                username=f"authentic_{uuid.uuid4().hex[:6]}",
                email=f"a_{uuid.uuid4().hex[:6]}@codemon.dev",
            )
            student_b = User(
                username=f"paster_{uuid.uuid4().hex[:6]}",
                email=f"b_{uuid.uuid4().hex[:6]}@codemon.dev",
            )
            session.add_all([student_a, student_b])

            concept_by_slug: dict[str, ConceptNode] = {}
            for c_data in SEED_CONCEPTS:
                node = ConceptNode(**c_data)
                session.add(node)
                concept_by_slug[node.slug] = node
            await session.flush()

            for parent_slug, child_slug in SEED_PREREQUISITE_EDGES:
                session.add(
                    PrerequisiteEdge(
                        parent_node_id=concept_by_slug[parent_slug].id,
                        child_node_id=concept_by_slug[child_slug].id,
                    )
                )

            for q_data in SEED_QUESTIONS:
                node = concept_by_slug[str(q_data["concept_slug"])]
                session.add(
                    Question(
                        id=str(q_data["id"]),
                        concept_node_id=node.id,
                        title=str(q_data["title"]),
                        difficulty=int(q_data["difficulty"]),  # type: ignore[arg-type]
                        supported_languages=list(q_data["supported_languages"]),  # type: ignore[arg-type]
                        prompt_markdown=str(q_data["prompt_markdown"]),
                        starter_code_json=dict(q_data["starter_code_json"]),  # type: ignore[arg-type]
                        reference_solution_json=dict(q_data["reference_solution_json"]),  # type: ignore[arg-type]
                        test_cases_json=list(q_data["test_cases_json"]),  # type: ignore[arg-type]
                    )
                )

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    async def override_get_redis() -> AsyncGenerator[_OfflineRedis, None]:
        yield _OfflineRedis()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    workspace_api._memory_rate_buckets.clear()
    app.state.session_factory = session_factory
    app.state.mentor_client = MentorLLMClient(Settings(MENTOR_MODE="mock"))

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
            headers=auth_headers(student_a.id),
        ) as client:
            yield client, session_factory, student_a, student_b
    finally:
        await app.state.mentor_client.close()
        app.dependency_overrides.clear()
        workspace_api._memory_rate_buckets.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_client_trusted_evaluate_returns_410_and_never_mutates_bkt(
    overhaul_env,
) -> None:
    client, session_factory, student_a, _ = overhaul_env

    r1 = await client.post(
        "/api/v1/cognitive/evaluate",
        json={"user_id": str(student_a.id), "passed": True},
    )
    assert r1.status_code == 410

    r2 = await client.post(
        "/api/v1/cognitive/evaluate-attempt",
        json={"user_id": str(student_a.id), "passed": True},
    )
    assert r2.status_code == 410

    async with session_factory() as session:
        rows = (
            await session.execute(
                select(LearnerBktState).where(LearnerBktState.user_id == student_a.id)
            )
        ).scalars().all()
        assert rows == []


@pytest.mark.asyncio
async def test_authentic_student_vs_external_ai_paster_and_spam_run_guard(
    overhaul_env,
) -> None:
    client, session_factory, student_a, student_b = overhaul_env
    slug = "variables-control-flow"

    # --- Student A: authentic runs + traces + unassisted Q1..Q4 -> MASTERED ---
    for q_idx in range(1, 5):
        qid = f"{slug}-q{q_idx}"
        # 5 identical /run spam calls on Q1 (1 on Q2..Q4) -> must count as 1 distinct code_hash
        run_count = 5 if q_idx == 1 else 1
        for _ in range(run_count):
            run_resp = await client.post(
                "/api/v1/workspace/run",
                json={
                    "user_id": str(student_a.id),
                    "concept_slug": slug,
                    "question_id": qid,
                    "language": "python",
                    "source_code": "# __MOCK_PASS__\nprint(1)   \n",
                    "custom_stdin": "",
                },
            )
            assert run_resp.status_code == 200

        # 1 /trace call
        trace_resp = await client.post(
            "/api/v1/workspace/trace",
            json={
                "user_id": str(student_a.id),
                "concept_slug": slug,
                "question_id": qid,
                "language": "python",
                "code": "x = 1\nprint(x)\n",
            },
        )
        assert trace_resp.status_code == 200

        sub_a = await client.post(
            "/api/v1/workspace/submit",
            json={
                "user_id": str(student_a.id),
                "concept_slug": slug,
                "question_id": qid,
                "language": "python",
                "source_code": "# __MOCK_PASS__\nprint(1)",
                "paste_burst_ratio": 0.05,
                "keystroke_count": 40,
                "elapsed_seconds": 35,
            },
        )
        assert sub_a.status_code == 200

    cog_a = sub_a.json()["cognitive"]
    assert cog_a["is_suspicious_paste"] is False
    assert cog_a["transfer_passes_count"] >= 1
    assert cog_a["is_mastered"] is True
    assert cog_a["p_mastery_after"] >= 0.80

    # Verify spam-run guard persisted compile_iterations == 1 (not 5) on Student A's AttemptLogs
    async with session_factory() as session:
        logs_a = (
            await session.execute(
                select(AttemptLog).where(AttemptLog.user_id == student_a.id)
            )
        ).scalars().all()
        assert len(logs_a) == 4
        assert all(log.compile_iterations == 1 for log in logs_a)
        assert all(log.trace_runs_before_pass >= 1 for log in logs_a)

    workspace_api._memory_rate_buckets.clear()

    # --- Student B: zero-process external AI paste on Q1..Q4 -> blocked from MASTERED ---
    for q_idx in range(1, 5):
        sub_b = await client.post(
            "/api/v1/workspace/submit",
            headers=auth_headers(student_b.id),
            json={
                "user_id": str(student_b.id),
                "concept_slug": slug,
                "question_id": f"{slug}-q{q_idx}",
                "language": "python",
                "source_code": "# __MOCK_PASS__\nprint(1)",
                "paste_burst_ratio": 0.95,
                "keystroke_count": 2,
                "elapsed_seconds": 3,
            },
        )
        assert sub_b.status_code == 200
        cog_b = sub_b.json()["cognitive"]
        assert cog_b["is_suspicious_paste"] is True
        assert cog_b["evidence_weight"] == pytest.approx(0.20)
        assert cog_b["transfer_passes_count"] == 0
        assert cog_b["is_mastered"] is False

    tree_b = await client.get(
        f"/api/v1/skill-tree/{student_b.id}",
        headers=auth_headers(student_b.id),
    )
    assert tree_b.status_code == 200
    vcf_node_b = next(n for n in tree_b.json()["nodes"] if n["slug"] == slug)
    assert vcf_node_b["status"] == "UNLOCKED"
    assert vcf_node_b["transfer_passes_count"] == 0


def test_difficulty_calibration_q4_exceeds_q1_lift() -> None:
    concept = ConceptSnapshot(
        slug="pointers-references",
        title="Pointers",
        description="Pointers",
        mastery_threshold=0.80,
        bkt_p_t=0.22,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
    )
    prior_state = LearnerStateSnapshot(
        p_mastery=0.30,
        error_taxonomy_counts=default_error_counts(),
        consecutive_failures=0,
        valid_attempts_count=0,
        preferred_pedagogy="analogy_first",
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag=None,
        transfer_passes_count=0,
    )

    q1 = evaluate_learner_transition(
        concept, prior_state, passed=True, error_tag=None, difficulty=1, keystroke_count=30
    )
    q4 = evaluate_learner_transition(
        concept, prior_state, passed=True, error_tag=None, difficulty=4, keystroke_count=30
    )
    assert q4.p_mastery_after > q1.p_mastery_after


@pytest.mark.asyncio
async def test_retention_decay_triggers_recalibration_and_locks_dependents(
    overhaul_env,
) -> None:
    client, session_factory, student_a, _ = overhaul_env
    now = datetime.now(timezone.utc)

    # Pure unit check at 15 days
    decayed = compute_effective_mastery(0.95, now - timedelta(days=15), now=now)
    assert decayed < 0.75

    async with session_factory() as session:
        async with session.begin():
            vcf = (
                await session.execute(
                    select(ConceptNode).where(
                        ConceptNode.slug == "variables-control-flow"
                    )
                )
            ).scalar_one()
            session.add(
                LearnerBktState(
                    user_id=student_a.id,
                    concept_node_id=vcf.id,
                    p_mastery=0.95,
                    valid_attempts_count=4,
                    transfer_passes_count=1,
                    last_practiced_at=now - timedelta(days=15),
                    error_taxonomy_counts=default_error_counts(),
                )
            )

    tree_resp = await client.get(f"/api/v1/skill-tree/{student_a.id}")
    assert tree_resp.status_code == 200
    nodes_by_slug = {n["slug"]: n for n in tree_resp.json()["nodes"]}

    vcf_node = nodes_by_slug["variables-control-flow"]
    assert vcf_node["raw_mastery"] == pytest.approx(0.95)
    assert vcf_node["effective_mastery"] < 0.75
    assert vcf_node["needs_calibration"] is True
    assert vcf_node["days_since_last_practice"] == 15

    # Dependent child node must remain LOCKED until parent is recalibrated
    fcs_node = nodes_by_slug["functions-call-stack"]
    assert fcs_node["status"] == "LOCKED"
