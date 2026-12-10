from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone
from pathlib import Path
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
import yaml

from app.api.deps import get_current_user
from app.cli.validate_pack import validate_pack_structure
from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.models.cognitive import AttemptLog, LearnerBktState
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.seed import SEED_CONCEPTS, SEED_QUESTIONS
from app.services.analytics_engine import compute_analytics_overview
from app.services.pack_loader import load_all_tracks, load_track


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
        if not exists:
            await conn.execute(text("CREATE DATABASE codemon_test"))
    await admin_engine.dispose()


def test_pack_loader_loads_full_core_systems_pack() -> None:
    """pack_loader loads all 22 concepts, 100 questions, and 110 Arena challenges cleanly."""
    packs = load_all_tracks()
    assert len(packs) >= 1
    core = next(p for p in packs if p.track.track_id == "core-systems")

    assert len(core.concepts) == 22
    total_questions = sum(len(c.questions) for c in core.concepts)
    total_arena = sum(len(c.arena_challenges) for c in core.concepts)
    assert total_questions == 100
    assert total_arena == 110
    assert validate_pack_structure(core) == []


def test_pack_loader_rejects_cyclic_prerequisites(tmp_path: Path) -> None:
    """Cyclic prerequisite definitions in YAML packs are rejected with ValueError."""
    track_dir = tmp_path / "cyclic-track"
    concepts_dir = track_dir / "concepts"
    concepts_dir.mkdir(parents=True)

    (track_dir / "track.yaml").write_text(
        yaml.safe_dump(
            {
                "track_id": "cyclic-track",
                "version": "1.0.0",
                "title": "Cyclic Test Track",
                "concepts": ["alpha", "beta"],
            }
        ),
        encoding="utf-8",
    )

    def _concept_doc(slug: str, prereq: str) -> dict:
        return {
            "slug": slug,
            "title": slug.title(),
            "description": f"{slug} desc",
            "tier": 1,
            "concept_type": "foundational_logic",
            "prerequisites": [prereq],
            "lecture_markdown": "Overview",
            "questions": [
                {
                    "id": f"{slug}-q1",
                    "title": "Q1",
                    "difficulty": 1,
                    "supported_languages": ["python"],
                    "prompt_markdown": "## Problem\nPrint 1\n## Input Format\nNone\n## Output Format\n1",
                    "starter_code_json": {"python": "print(0)\n"},
                    "reference_solution_json": {"python": "print(1)\n"},
                    "test_cases": [
                        {"stdin": "", "expected_stdout": "1\n", "is_hidden": True}
                    ],
                }
            ],
            "arena_challenges": [],
        }

    (concepts_dir / "alpha.yaml").write_text(
        yaml.safe_dump(_concept_doc("alpha", "beta")), encoding="utf-8"
    )
    (concepts_dir / "beta.yaml").write_text(
        yaml.safe_dump(_concept_doc("beta", "alpha")), encoding="utf-8"
    )

    with pytest.raises(ValueError, match="Cycle detected"):
        load_track(track_dir)


@pytest_asyncio.fixture
async def analytics_env() -> AsyncGenerator[
    tuple[AsyncClient, async_sessionmaker[AsyncSession], User], None
]:
    await _ensure_test_database()
    engine: AsyncEngine = create_async_engine(_test_db_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    learner_id = uuid.uuid4()
    peer_id = uuid.uuid4()
    guest_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        learner = User(
            id=learner_id,
            username="analytics_learner",
            email="learner@codemon.dev",
            is_guest=False,
        )
        peer = User(
            id=peer_id,
            username="analytics_peer",
            email="peer@codemon.dev",
            is_guest=False,
        )
        guest = User(
            id=guest_id,
            username="guest_excluded",
            email="guest@codemon.dev",
            is_guest=True,
        )
        session.add_all([learner, peer, guest])

        concept_by_slug: dict[str, ConceptNode] = {}
        for c_data in SEED_CONCEPTS:
            node = ConceptNode(**c_data)
            session.add(node)
            await session.flush()
            concept_by_slug[node.slug] = node

        for q_data in SEED_QUESTIONS:
            c = concept_by_slug[str(q_data["concept_slug"])]
            session.add(
                Question(
                    id=q_data["id"],
                    concept_node_id=c.id,
                    title=q_data["title"],
                    difficulty=q_data["difficulty"],
                    supported_languages=q_data["supported_languages"],
                    prompt_markdown=q_data["prompt_markdown"],
                    starter_code_json=q_data["starter_code_json"],
                    reference_solution_json=q_data["reference_solution_json"],
                    test_cases_json=q_data["test_cases_json"],
                    time_limit_ms=2000,
                    memory_limit_mb=128,
                )
            )
        await session.flush()

        c0 = concept_by_slug["variables-control-flow"]
        c1 = concept_by_slug["functions-call-stack"]
        q1_id = next(
            q["id"]
            for q in SEED_QUESTIONS
            if q["concept_slug"] == "variables-control-flow" and q["difficulty"] == 1
        )
        q4_id = next(
            q["id"]
            for q in SEED_QUESTIONS
            if q["concept_slug"] == "variables-control-flow" and q["difficulty"] >= 3
        )

        # Learner BKT states (c0 active mastered, c1 decayed)
        session.add_all(
            [
                LearnerBktState(
                    user_id=learner_id,
                    concept_node_id=c0.id,
                    p_mastery=0.90,
                    valid_attempts_count=5,
                    transfer_passes_count=2,
                    trace_predictions_passed=3,
                    trace_predictions_total=4,
                    arena_patches_passed=3,
                    arena_patches_total=4,
                    last_practiced_at=now,
                    error_taxonomy_counts={"syntax_error": 2, "null_deref": 0},
                ),
                LearnerBktState(
                    user_id=learner_id,
                    concept_node_id=c1.id,
                    p_mastery=0.86,
                    valid_attempts_count=4,
                    last_practiced_at=now - timedelta(days=45),
                ),
                LearnerBktState(
                    user_id=peer_id,
                    concept_node_id=c0.id,
                    p_mastery=0.70,
                    valid_attempts_count=3,
                    last_practiced_at=now,
                ),
                # Guest should be excluded from cohort benchmark
                LearnerBktState(
                    user_id=guest_id,
                    concept_node_id=c0.id,
                    p_mastery=0.05,
                    valid_attempts_count=0,
                    last_practiced_at=now,
                ),
            ]
        )

        # Chronological attempts for learner:
        # 1. Fail on q1 at t-300s -> Pass (hint_assisted=True) at t-240s (60s recovery)
        # 2. Pass (hint_assisted=True) on q1 at t-180s
        # 3. Fail on q4 (difficulty >= 3) at t-120s -> Pass (hint_assisted=False) at t-90s (30s recovery)
        # 4. Pass (hint_assisted=False) on q4 at t-30s
        def _att(
            uid: uuid.UUID,
            qid: str,
            passed: bool,
            hint: bool,
            offset_sec: int,
        ) -> AttemptLog:
            return AttemptLog(
                user_id=uid,
                concept_node_id=c0.id,
                question_id=qid,
                language="python",
                phase="passed" if passed else "wrong_answer",
                source_code="print(1)",
                exit_code=0,
                stderr="",
                timed_out=False,
                passed=passed,
                hint_assisted=hint,
                is_repeat_question=False,
                classified_error_tag=None if passed else "logic_mismatch",
                strategy_at_attempt="socratic_question",
                predicted_p_correct=0.7,
                p_mastery_before=0.5,
                p_mastery_after=0.7 if passed else 0.45,
                created_at=now - timedelta(seconds=offset_sec),
            )

        session.add_all(
            [
                _att(learner_id, q1_id, False, False, 300),
                _att(learner_id, q1_id, True, True, 240),
                _att(learner_id, q1_id, True, True, 180),
                _att(learner_id, q4_id, False, False, 120),
                _att(learner_id, q4_id, True, False, 90),
                _att(learner_id, q4_id, True, False, 30),
                # Peer fault recovery: 120s
                _att(peer_id, q4_id, False, False, 200),
                _att(peer_id, q4_id, True, False, 80),
            ]
        )
        await session.commit()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as s:
            yield s

    async def _override_user() -> User:
        async with session_factory() as s:
            return await s.get(User, learner_id)  # type: ignore[return-value]

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        yield client, session_factory, learner

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_analytics_engine_and_overview_endpoint(
    analytics_env: tuple[AsyncClient, async_sessionmaker[AsyncSession], User],
) -> None:
    """analytics_engine & GET /api/v1/analytics/overview compute declining hint decay, debug velocity, transfer, and cohort."""
    client, session_factory, learner = analytics_env

    async with session_factory() as session:
        dto = await compute_analytics_overview(session, learner.id)

    # First 2 passes were hint_assisted=True (1.0), last 2 were False (0.0) -> delta = -1.0
    assert dto.hint_dependency_decay.early_hint_rate == 1.0
    assert dto.hint_dependency_decay.recent_hint_rate == 0.0
    assert dto.hint_dependency_decay.delta == -1.0
    assert dto.hint_dependency_decay.total_assisted_passes == 2
    assert dto.hint_dependency_decay.total_unassisted_passes == 2

    # Recoveries: 60s and 30s -> median 45.0s, fastest 30.0s, 2 resolved chains
    assert dto.debug_velocity.resolved_fault_chains == 2
    assert dto.debug_velocity.median_recovery_seconds == 45.0
    assert dto.debug_velocity.fastest_recovery_seconds == 30.0

    # Transfer readiness: 3 hard attempts (1 fail, 2 unassisted passes), 3/4 trace predictions
    assert dto.transfer_readiness.transfer_attempts == 3
    assert dto.transfer_readiness.transfer_passes == 2
    assert dto.transfer_readiness.unassisted_transfer_rate == pytest.approx(2 / 3, abs=1e-3)
    assert dto.transfer_readiness.trace_prediction_accuracy == 0.75

    # Retention health: c0 active mastered, c1 decayed
    assert dto.retention_health.active_mastered_count == 1
    assert dto.retention_health.decayed_count >= 1
    assert len(dto.concept_breakdown) == 22
    c0_item = next(c for c in dto.concept_breakdown if c.slug == "variables-control-flow")
    assert c0_item.arena_win_rate == 0.75
    assert c0_item.dominant_error_tag == "syntax_error"

    # Cohort benchmark includes learner + peer (non-guest), excludes guest
    assert dto.cohort_benchmark.cohort_avg_mastery > 0.5
    assert dto.cohort_benchmark.cohort_median_debug_sec == 60.0

    # Endpoint returns 200 OK with matching payload
    resp = await client.get("/api/v1/analytics/overview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["hint_dependency_decay"]["delta"] == -1.0
    assert body["debug_velocity"]["median_recovery_seconds"] == 45.0
    assert len(body["concept_breakdown"]) == 22
