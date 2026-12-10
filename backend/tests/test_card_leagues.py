from collections.abc import AsyncGenerator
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

from app.api.v1 import workspace as workspace_api
from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.models.user import User
from app.services.league_engine import (
    EARNED_STAT_CAP,
    LEAGUE_FLAT_BONUS,
    apply_arena_duel_outcome,
    compute_base_four_stats,
    compute_effective_stats,
    evaluate_card_league,
    is_arena_eligible,
)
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
        if not exists:
            await conn.execute(text("CREATE DATABASE codemon_test"))
    await admin_engine.dispose()


def test_league_promotion_rules_and_monotonicity() -> None:
    """Verify Unranked -> Bronze -> Silver -> Gold -> Diamond rules, stat caps, and no downgrades."""
    base = compute_base_four_stats("memory_and_pointers", difficulty_tier=2)

    # Unranked: mastery < 0.65 and solved < 2 -> arena_eligible False, +0 flat bonus
    lg0 = evaluate_card_league(p_mastery=0.25, solved_practice_count=1)
    assert lg0 == "unranked"
    assert is_arena_eligible(lg0) is False
    eff0 = compute_effective_stats(base, lg0)
    assert eff0 == base

    # Bronze via 2 solved questions even if mastery < 0.65 -> +4 all stats
    lg1 = evaluate_card_league(p_mastery=0.50, solved_practice_count=2)
    assert lg1 == "bronze"
    assert is_arena_eligible(lg1) is True
    eff1 = compute_effective_stats(base, lg1)
    assert eff1.logic == base.logic + LEAGUE_FLAT_BONUS["bronze"]
    assert eff1.memory == base.memory + 4

    # Bronze -> Silver via Arena wins + BKT boost
    league = "bronze"
    p_m = 0.68
    wins = 0
    losses = 0
    high_wins = 0
    b_logic = b_eff = b_mem = b_dbg = 0

    for _ in range(3):
        delta = apply_arena_duel_outcome(
            current_league=league,
            p_mastery=p_m,
            solved_practice_count=2,
            arena_wins=wins,
            arena_losses=losses,
            arena_high_elo_wins=high_wins,
            bonus_logic=b_logic,
            bonus_efficiency=b_eff,
            bonus_memory=b_mem,
            bonus_debugging=b_dbg,
            base_stats=base,
            won=True,
            tested_stat="memory",
            opponent_elo=1150,
        )
        league = delta.new_league
        p_m = delta.p_mastery_after
        wins = delta.arena_wins
        losses = delta.arena_losses
        high_wins = delta.arena_high_elo_wins
        b_mem = delta.bonus_memory

    assert league == "silver"
    assert wins == 3
    assert b_mem == 3
    assert p_m >= 0.80

    # Win 5 more (8 total, 100% WR) -> Gold (+13 flat bonus)
    for _ in range(5):
        delta = apply_arena_duel_outcome(
            current_league=league,
            p_mastery=p_m,
            solved_practice_count=2,
            arena_wins=wins,
            arena_losses=losses,
            arena_high_elo_wins=high_wins,
            bonus_logic=b_logic,
            bonus_efficiency=b_eff,
            bonus_memory=b_mem,
            bonus_debugging=b_dbg,
            base_stats=base,
            won=True,
            tested_stat="memory",
            opponent_elo=1200,
        )
        league = delta.new_league
        p_m = delta.p_mastery_after
        wins = delta.arena_wins
        b_mem = delta.bonus_memory

    assert league == "gold"
    assert wins == 8
    assert b_mem == 8
    assert delta.new_effective_stats.memory == base.memory + 13 + 8

    # Win 12 more (20 total, including 3 vs 1300+ Elo) -> Diamond (+18 flat, cap earned at +15)
    for idx in range(12):
        opp_elo = 1350 if idx < 3 else 1200
        delta = apply_arena_duel_outcome(
            current_league=league,
            p_mastery=p_m,
            solved_practice_count=2,
            arena_wins=wins,
            arena_losses=losses,
            arena_high_elo_wins=high_wins,
            bonus_logic=b_logic,
            bonus_efficiency=b_eff,
            bonus_memory=b_mem,
            bonus_debugging=b_dbg,
            base_stats=base,
            won=True,
            tested_stat="memory",
            opponent_elo=opp_elo,
        )
        league = delta.new_league
        p_m = delta.p_mastery_after
        wins = delta.arena_wins
        high_wins = delta.arena_high_elo_wins
        b_mem = delta.bonus_memory

    assert league == "diamond"
    assert wins == 20
    assert high_wins == 3
    assert b_mem == EARNED_STAT_CAP
    assert delta.new_effective_stats.memory == base.memory + 18 + EARNED_STAT_CAP
    assert p_m <= 0.98

    # Subsequent loss applies -0.02 BKT slip (floor 0.10) but NEVER downgrades Diamond
    loss_delta = apply_arena_duel_outcome(
        current_league=league,
        p_mastery=p_m,
        solved_practice_count=2,
        arena_wins=wins,
        arena_losses=losses,
        arena_high_elo_wins=high_wins,
        bonus_logic=b_logic,
        bonus_efficiency=b_eff,
        bonus_memory=b_mem,
        bonus_debugging=b_dbg,
        base_stats=base,
        won=False,
        tested_stat="memory",
        opponent_elo=1350,
    )
    assert loss_delta.new_league == "diamond"
    assert loss_delta.promoted is False
    assert loss_delta.arena_losses == 1
    assert loss_delta.p_mastery_after == pytest.approx(p_m - 0.02, abs=1e-4)
    assert loss_delta.stat_increased is None


@pytest_asyncio.fixture
async def league_api_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[tuple[AsyncClient, uuid.UUID], None]:
    monkeypatch.setattr(settings, "CODEMON_UNLOCK_ALL_NODES", False)
    await _ensure_test_database()

    engine: AsyncEngine = create_async_engine(_test_db_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )

    user_id = uuid.uuid4()
    c1_id = uuid.uuid4()
    c2_id = uuid.uuid4()
    async with session_factory() as session:
        async with session.begin():
            session.add(
                User(
                    id=user_id,
                    username="league_tester",
                    email="league@codemon.dev",
                    elo_rating=1000,
                )
            )
            session.add_all(
                [
                    ConceptNode(
                        id=c1_id,
                        slug="variables-control-flow",
                        title="Variables & Control Flow",
                        description="Root concept",
                        difficulty_tier=1,
                        concept_type="foundational_logic",
                    ),
                    ConceptNode(
                        id=c2_id,
                        slug="functions-call-stack",
                        title="Functions & Call Stack",
                        description="Child concept",
                        difficulty_tier=2,
                        concept_type="foundational_logic",
                    ),
                ]
            )
            await session.flush()
            session.add(PrerequisiteEdge(parent_node_id=c1_id, child_node_id=c2_id))
            session.add_all(
                [
                    Question(
                        id="vcf-mcq-a",
                        concept_node_id=c1_id,
                        title="MCQ A",
                        difficulty=1,
                        question_type="mcq",
                        supported_languages=["python"],
                        prompt_markdown="## Problem\nPick B.",
                        options_json=["A", "B", "C", "D"],
                        correct_option_index=1,
                        explanation="B is correct.",
                    ),
                    Question(
                        id="vcf-mcq-b",
                        concept_node_id=c1_id,
                        title="MCQ B",
                        difficulty=1,
                        question_type="mcq",
                        supported_languages=["python"],
                        prompt_markdown="## Problem\nPick C.",
                        options_json=["A", "B", "C", "D"],
                        correct_option_index=2,
                        explanation="C is correct.",
                    ),
                ]
            )

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    workspace_api._memory_rate_buckets.clear()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
            headers=auth_headers(user_id),
        ) as client:
            yield client, user_id
    finally:
        app.dependency_overrides.clear()
        workspace_api._memory_rate_buckets.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_api_unranked_to_bronze_promotion_and_downstream_unlock(
    league_api_env,
) -> None:
    client, user_id = league_api_env

    # 1. Fresh user: root concept is unranked, arena_eligible=False, child is LOCKED
    tree0 = (await client.get(f"/api/v1/skill-tree/{user_id}")).json()
    by_slug0 = {n["slug"]: n for n in tree0["nodes"]}
    root0 = by_slug0["variables-control-flow"]
    assert root0["card_league"] == "unranked"
    assert root0["arena_eligible"] is False
    assert root0["effective_stats"] == root0["base_stats"]
    assert root0["next_league"] == "bronze"
    assert "Bronze" in root0["next_league_requirements"]
    assert by_slug0["functions-call-stack"]["status"] == "LOCKED"

    # 2. Solve 2 practice questions -> promotes unranked -> bronze (+4 stats) & unlocks child
    for qid, ans in (("vcf-mcq-a", 1), ("vcf-mcq-b", 2)):
        sub = await client.post(
            "/api/v1/workspace/submit",
            json={
                "user_id": str(user_id),
                "concept_slug": "variables-control-flow",
                "question_id": qid,
                "selected_option_index": ans,
            },
        )
        assert sub.status_code == 200, sub.text
        assert sub.json()["execution"]["passed"] is True

    tree1 = (await client.get(f"/api/v1/skill-tree/{user_id}")).json()
    by_slug1 = {n["slug"]: n for n in tree1["nodes"]}
    root1 = by_slug1["variables-control-flow"]
    assert root1["card_league"] == "bronze"
    assert root1["arena_eligible"] is True
    assert root1["effective_stats"]["logic"] == root1["base_stats"]["logic"] + 4
    assert root1["next_league"] == "silver"
    assert by_slug1["functions-call-stack"]["status"] == "UNLOCKED"

    # 3. Battle lobby deck exposes live card_league, arena_eligible, and effective_stats
    lobby = (await client.get(f"/api/v1/battle/lobby/{user_id}")).json()
    deck_by_slug = {c["slug"]: c for c in lobby["deck"]}
    assert deck_by_slug["variables-control-flow"]["card_league"] == "bronze"
    assert deck_by_slug["variables-control-flow"]["arena_eligible"] is True
    assert (
        deck_by_slug["variables-control-flow"]["effective_stats"]["logic"]
        == deck_by_slug["variables-control-flow"]["base_stats"]["logic"] + 4
    )
