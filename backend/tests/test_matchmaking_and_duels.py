import asyncio
from collections.abc import AsyncGenerator
import random
import time
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
import redis.asyncio as aioredis
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from tests.conftest import auth_headers
from app.models.cognitive import LearnerBktState
from app.models.concept import ConceptNode
from app.models.user import User
from app.services.league_engine import (
    BOT_EARNED_STAT_CAP,
    apply_arena_duel_outcome,
    compute_base_four_stats,
    compute_ranked_elo_update,
)
from app.services.matchmaking_service import (
    BOT_WINS_PREFIX,
    QUEUE_KEY,
    TICKET_PREFIX,
    draft_three_concepts,
)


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


@pytest_asyncio.fixture
async def matchmaking_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession], aioredis.Redis, dict[str, uuid.UUID]], None]:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    await _ensure_test_database()

    engine: AsyncEngine = create_async_engine(_test_db_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )

    redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    # Clean arena:* keys in Redis before test
    async for k in redis_client.scan_iter("arena:*"):
        await redis_client.delete(k)

    slugs = [
        "variables-control-flow",
        "functions-call-stack",
        "arrays-memory-layout",
        "pointers-references",
        "recursion-base-cases",
        "singly-linked-lists",
    ]
    concept_ids: dict[str, uuid.UUID] = {}
    async with session_factory() as session:
        async with session.begin():
            for idx, slug in enumerate(slugs):
                cid = uuid.uuid4()
                concept_ids[slug] = cid
                session.add(
                    ConceptNode(
                        id=cid,
                        slug=slug,
                        title=slug,
                        description=slug,
                        difficulty_tier=(idx % 3) + 1,
                        concept_type="foundational_logic",
                    )
                )

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    async def _override_get_redis() -> AsyncGenerator[aioredis.Redis, None]:
        yield redis_client

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_redis] = _override_get_redis

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            yield client, session_factory, redis_client, concept_ids
    finally:
        app.dependency_overrides.clear()
        async for k in redis_client.scan_iter("arena:*"):
            await redis_client.delete(k)
        await redis_client.aclose()
        await engine.dispose()


async def _create_player(
    session_factory: async_sessionmaker[AsyncSession],
    concept_ids: dict[str, uuid.UUID],
    username: str,
    elo: int,
    bronze_slugs: list[str],
    league: str = "bronze",
    p_mastery: float = 0.70,
) -> uuid.UUID:
    uid = uuid.uuid4()
    async with session_factory() as session:
        async with session.begin():
            session.add(
                User(
                    id=uid,
                    username=username,
                    email=f"{username}@codemon.dev",
                    elo_rating=elo,
                )
            )
            await session.flush()
            for slug in bronze_slugs:
                session.add(
                    LearnerBktState(
                        user_id=uid,
                        concept_node_id=concept_ids[slug],
                        p_mastery=p_mastery,
                        valid_attempts_count=2,
                        card_league=league,
                    )
                )
    return uid


def test_weighted_three_concept_draft_distinct_and_favors_underplayed() -> None:
    shared = ["a", "b", "c", "d", "e"]
    counts = {"a": 100, "b": 100, "c": 0, "d": 0, "e": 0}
    rng = random.Random(42)
    underplayed_hits = 0
    for _ in range(200):
        picked = draft_three_concepts(shared, counts, rng=rng)
        assert len(picked) == 3
        assert len(set(picked)) == 3
        assert set(picked).issubset(set(shared))
        underplayed_hits += sum(1 for s in picked if s in ("c", "d", "e"))
    assert underplayed_hits > 500


def test_bot_anti_farming_caps_and_elo_ceiling() -> None:
    base = compute_base_four_stats("foundational_logic", difficulty_tier=1)

    # Bot wins cap earned stat at +4 and league at Silver (never Gold/Diamond)
    league = "bronze"
    p_m = 0.70
    wins = 0
    b_logic = 0
    for _ in range(10):
        delta = apply_arena_duel_outcome(
            current_league=league,
            p_mastery=p_m,
            solved_practice_count=4,
            arena_wins=wins,
            arena_losses=0,
            arena_high_elo_wins=0,
            bonus_logic=b_logic,
            bonus_efficiency=0,
            bonus_memory=0,
            bonus_debugging=0,
            base_stats=base,
            won=True,
            tested_stat="logic",
            opponent_elo=1400,
            is_bot_match=True,
            bot_win_counted=True,
        )
        league = delta.new_league
        p_m = delta.p_mastery_after
        wins = delta.arena_wins
        b_logic = delta.bonus_logic

    assert league == "silver"
    assert b_logic == BOT_EARNED_STAT_CAP

    # Human PvP win unlocks Gold and grows stat past +4 -> +5
    human_delta = apply_arena_duel_outcome(
        current_league=league,
        p_mastery=p_m,
        solved_practice_count=4,
        arena_wins=wins,
        arena_losses=0,
        arena_high_elo_wins=0,
        bonus_logic=b_logic,
        bonus_efficiency=0,
        bonus_memory=0,
        bonus_debugging=0,
        base_stats=base,
        won=True,
        tested_stat="logic",
        opponent_elo=1400,
        is_bot_match=False,
    )
    assert human_delta.new_league == "gold"
    assert human_delta.bonus_logic == 5
    assert human_delta.arena_high_elo_wins == 1

    # Bot Elo gain is +0 at or above 1350; human PvP still gains Elo above 1350
    bot_elo, bot_delta = compute_ranked_elo_update(1350, 1350, 1.0, is_bot_match=True)
    assert bot_elo == 1350 and bot_delta == 0
    pvp_elo, pvp_delta = compute_ranked_elo_update(1350, 1350, 1.0, is_bot_match=False)
    assert pvp_elo > 1350 and pvp_delta == 12


@pytest.mark.asyncio
async def test_deck_gate_elo_window_shared_concepts_and_concurrent_matching(
    matchmaking_env,
) -> None:
    client, sf, redis_client, cids = matchmaking_env
    all_slugs = list(cids.keys())

    # 1. Player with < 3 Bronze+ cards rejected with HTTP 400
    rookie = await _create_player(sf, cids, "rookie", 1000, all_slugs[:2])
    r_err = await client.post(
        "/api/v1/arena/matchmaking/enqueue",
        json={"user_id": str(rookie)},
        headers=auth_headers(rookie),
    )
    assert r_err.status_code == 400
    assert "1 more" in r_err.json()["detail"]

    # 2. Player A (1000 Elo, slugs 0..2) enqueues -> queued
    p_a = await _create_player(sf, cids, "player_a", 1000, all_slugs[0:3])
    res_a = await client.post(
        "/api/v1/arena/matchmaking/enqueue",
        json={"user_id": str(p_a)},
        headers=auth_headers(p_a),
    )
    assert res_a.status_code == 200
    assert res_a.json()["status"] == "queued"

    # 3. Player Far (1200 Elo, >100 Elo away) does NOT pair with A
    p_far = await _create_player(sf, cids, "player_far", 1200, all_slugs[0:3])
    res_far = await client.post(
        "/api/v1/arena/matchmaking/enqueue",
        json={"user_id": str(p_far)},
        headers=auth_headers(p_far),
    )
    assert res_far.status_code == 200
    assert res_far.json()["status"] == "queued"

    # 4. Player Disjoint (1020 Elo, slugs 3..5 -> 0 shared with A) does NOT pair with A
    p_disj = await _create_player(sf, cids, "player_disj", 1020, all_slugs[3:6])
    res_disj = await client.post(
        "/api/v1/arena/matchmaking/enqueue",
        json={"user_id": str(p_disj)},
        headers=auth_headers(p_disj),
    )
    assert res_disj.status_code == 200
    assert res_disj.json()["status"] == "queued"

    # 5. Concurrent enqueue of B1 and B2 (both 1040 Elo, slugs 0..2) -> exactly ONE matches A, never double-match!
    p_b1 = await _create_player(sf, cids, "player_b1", 1040, all_slugs[0:3])
    p_b2 = await _create_player(sf, cids, "player_b2", 1040, all_slugs[0:3])
    r_b1, r_b2 = await asyncio.gather(
        client.post(
            "/api/v1/arena/matchmaking/enqueue",
            json={"user_id": str(p_b1)},
            headers=auth_headers(p_b1),
        ),
        client.post(
            "/api/v1/arena/matchmaking/enqueue",
            json={"user_id": str(p_b2)},
            headers=auth_headers(p_b2),
        ),
    )
    assert r_b1.status_code == 200 and r_b2.status_code == 200
    statuses = sorted([r_b1.json()["status"], r_b2.json()["status"]])
    assert statuses == ["matched", "queued"]

    matched_payload = r_b1.json() if r_b1.json()["status"] == "matched" else r_b2.json()
    assert matched_payload["is_bot_match"] is False
    assert len(set(matched_payload["drafted_concepts"])) == 3
    assert set(matched_payload["drafted_concepts"]) == set(all_slugs[0:3])

    # A polls status and sees the same matched room
    poll_a = await client.get(
        f"/api/v1/arena/matchmaking/status?user_id={p_a}",
        headers=auth_headers(p_a),
    )
    assert poll_a.status_code == 200
    assert poll_a.json()["status"] == "matched"
    assert poll_a.json()["match_id"] == matched_payload["match_id"]


@pytest.mark.asyncio
async def test_bot_10s_fallback_three_round_settlement_and_daily_bot_cap(
    matchmaking_env,
) -> None:
    client, sf, redis_client, cids = matchmaking_env
    all_slugs = list(cids.keys())

    p_solo = await _create_player(sf, cids, "solo_climber", 1100, all_slugs[0:3])
    enq = await client.post(
        "/api/v1/arena/matchmaking/enqueue",
        json={"user_id": str(p_solo)},
        headers=auth_headers(p_solo),
    )
    assert enq.json()["status"] == "queued"

    # Backdate ticket enqueued_at by 12s to trigger 10s calibrated bot fallback
    await redis_client.hset(
        f"{TICKET_PREFIX}{p_solo}", "enqueued_at", str(time.time() - 12.0)
    )
    poll = await client.get(
        f"/api/v1/arena/matchmaking/status?user_id={p_solo}",
        headers=auth_headers(p_solo),
    )
    assert poll.status_code == 200
    data = poll.json()
    assert data["status"] == "matched"
    assert data["is_bot_match"] is True
    assert 800 <= data["opponent_elo"] <= 2200
    match_id = data["match_id"]

    # Fetch match state -> 3 distinct drafted concepts and snapshot cards
    m_state = (
        await client.get(
            f"/api/v1/arena/matches/{match_id}",
            headers=auth_headers(p_solo),
        )
    ).json()
    assert m_state["status"] == "active"
    assert len(m_state["rounds"]) == 3
    assert len(m_state["player1_cards"]) == 3
    assert len(m_state["player2_cards"]) == 3

    # Pre-seed daily bot cap to 3 on round 1's concept to verify cap enforcement
    from datetime import datetime, timezone

    day_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    capped_slug = m_state["rounds"][0]["concept_slug"]
    await redis_client.set(
        f"{BOT_WINS_PREFIX}{p_solo}:{capped_slug}:{day_utc}", "3", ex=3600
    )

    # Submit all 3 rounds with fast mock pass -> settles match after Round 3
    final_resp = None
    for r_num in (1, 2, 3):
        sub = await client.post(
            f"/api/v1/arena/matches/{match_id}/rounds/{r_num}/submit",
            json={
                "user_id": str(p_solo),
                "source_code": "# __MOCK_PASS__",
                "elapsed_ms": 500,
            },
            headers=auth_headers(p_solo),
        )
        assert sub.status_code == 200, sub.text
        final_resp = sub.json()

    assert final_resp is not None
    assert final_resp["match_status"] == "completed"
    settlement = final_resp["settlement"]
    assert settlement is not None
    assert len(settlement["round_deltas"]) == 3
    r1_delta = next(
        d for d in settlement["round_deltas"] if d["concept_slug"] == capped_slug
    )
    assert r1_delta["bot_cap_reached"] is True
    assert r1_delta["stat_increased"] is None
    assert r1_delta["p_mastery_after"] == r1_delta["p_mastery_before"]

    # Verify non-capped rounds grew stats & boosted BKT
    uncapped = [
        d for d in settlement["round_deltas"] if d["concept_slug"] != capped_slug
    ]
    assert all(d["bot_cap_reached"] is False for d in uncapped)
    assert any(d["stat_increased"] is not None for d in uncapped)


@pytest.mark.asyncio
async def test_stage3_monotonic_version_duplicate_409_and_idempotent_settlement(
    matchmaking_env,
) -> None:
    from app.models.arena import ArenaMatchRound, ArenaRankedMatch
    from app.services.matchmaking_service import _settle_completed_match

    client, sf, redis_client, cids = matchmaking_env
    all_slugs = list(cids.keys())

    p1 = await _create_player(sf, cids, "duel_p1", 1050, all_slugs[0:3])
    p2 = await _create_player(sf, cids, "duel_p2", 1060, all_slugs[0:3])

    await client.post(
        "/api/v1/arena/matchmaking/enqueue",
        json={"user_id": str(p1)},
        headers=auth_headers(p1),
    )
    enq2 = await client.post(
        "/api/v1/arena/matchmaking/enqueue",
        json={"user_id": str(p2)},
        headers=auth_headers(p2),
    )
    assert enq2.status_code == 200
    assert enq2.json()["status"] == "matched"
    match_id = enq2.json()["match_id"]

    init_state = (
        await client.get(
            f"/api/v1/arena/matches/{match_id}?user_id={p1}",
            headers=auth_headers(p1),
        )
    ).json()
    assert init_state["state_version"] == 1
    assert init_state["server_time"] is not None
    assert init_state["round_deadline_at"] is not None
    last_v = init_state["state_version"]

    # Round 1: p1 submits -> version bumps
    sub1 = await client.post(
        f"/api/v1/arena/matches/{match_id}/rounds/1/submit",
        json={"user_id": str(p1), "source_code": "# __MOCK_PASS__"},
        headers=auth_headers(p1),
    )
    assert sub1.status_code == 200
    assert sub1.json()["state_version"] > last_v
    assert sub1.json()["solve_time_ms"] >= 0
    last_v = sub1.json()["state_version"]

    # Duplicate Round 1 submit by p1 -> HTTP 409
    dup = await client.post(
        f"/api/v1/arena/matches/{match_id}/rounds/1/submit",
        json={"user_id": str(p1), "source_code": "# __MOCK_PASS__"},
        headers=auth_headers(p1),
    )
    assert dup.status_code == 409

    # p2 submits Round 1 -> round resolves, version bumps again
    sub1_p2 = await client.post(
        f"/api/v1/arena/matches/{match_id}/rounds/1/submit",
        json={"user_id": str(p2), "source_code": "# __MOCK_FAIL__"},
        headers=auth_headers(p2),
    )
    assert sub1_p2.status_code == 200
    assert sub1_p2.json()["state_version"] > last_v
    last_v = sub1_p2.json()["state_version"]

    # Complete Rounds 2 and 3
    final_data = None
    for r_num in (2, 3):
        r_p1 = await client.post(
            f"/api/v1/arena/matches/{match_id}/rounds/{r_num}/submit",
            json={"user_id": str(p1), "source_code": "# __MOCK_PASS__"},
            headers=auth_headers(p1),
        )
        assert r_p1.status_code == 200
        assert r_p1.json()["state_version"] > last_v
        last_v = r_p1.json()["state_version"]

        r_p2 = await client.post(
            f"/api/v1/arena/matches/{match_id}/rounds/{r_num}/submit",
            json={"user_id": str(p2), "source_code": "# __MOCK_FAIL__"},
            headers=auth_headers(p2),
        )
        assert r_p2.status_code == 200
        assert r_p2.json()["state_version"] > last_v
        last_v = r_p2.json()["state_version"]
        final_data = r_p2.json()

    assert final_data is not None
    assert final_data["match_status"] == "completed"
    assert final_data["settlement"] is not None

    # Idempotent settlement guard: calling _settle_completed_match again must not double-award Elo
    async with sf() as session:
        async with session.begin():
            u1_before = (
                await session.execute(select(User).where(User.id == p1))
            ).scalar_one()
            elo_after_first = u1_before.elo_rating
            match_row = (
                await session.execute(
                    select(ArenaRankedMatch).where(
                        ArenaRankedMatch.id == uuid.UUID(match_id)
                    )
                )
            ).scalar_one()
            assert match_row.settled_at is not None
            settled_ts = match_row.settled_at
            rounds = list(
                (
                    await session.execute(
                        select(ArenaMatchRound).where(
                            ArenaMatchRound.match_id == match_row.id
                        )
                    )
                ).scalars().all()
            )
            await _settle_completed_match(session, redis_client, match_row, rounds, p1)

    async with sf() as session:
        u1_after = (
            await session.execute(select(User).where(User.id == p1))
        ).scalar_one()
        match_after = (
            await session.execute(
                select(ArenaRankedMatch).where(
                    ArenaRankedMatch.id == uuid.UUID(match_id)
                )
            )
        ).scalar_one()
        assert u1_after.elo_rating == elo_after_first
        assert match_after.settled_at == settled_ts


@pytest.mark.asyncio
async def test_stage3_disconnect_forfeit_after_15s_heartbeat_expiry(
    matchmaking_env,
) -> None:
    from app.services.matchmaking_service import HEARTBEAT_PREFIX

    client, sf, redis_client, cids = matchmaking_env
    all_slugs = list(cids.keys())

    p1 = await _create_player(sf, cids, "stay_p1", 1100, all_slugs[0:3])
    p2 = await _create_player(sf, cids, "dc_p2", 1100, all_slugs[0:3])

    await client.post(
        "/api/v1/arena/matchmaking/enqueue",
        json={"user_id": str(p1)},
        headers=auth_headers(p1),
    )
    enq2 = await client.post(
        "/api/v1/arena/matchmaking/enqueue",
        json={"user_id": str(p2)},
        headers=auth_headers(p2),
    )
    match_id = enq2.json()["match_id"]

    # Simulate 15s heartbeat expiration for p2
    await redis_client.delete(f"{HEARTBEAT_PREFIX}{match_id}:{p2}")

    # p1 polls match state -> triggers automatic forfeit win
    res = await client.get(
        f"/api/v1/arena/matches/{match_id}?user_id={p1}",
        headers=auth_headers(p1),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "forfeited"
    assert data["winner_id"] == str(p1)
    assert data["settled_at"] is not None
    assert data["opponent_status"] == "Opponent forfeited"
    assert data["settlement"] is not None

