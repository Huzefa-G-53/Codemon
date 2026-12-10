from collections.abc import AsyncGenerator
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

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from app.models.cognitive import BattleMatch, LearnerBktState
from app.models.concept import ConceptNode
from app.models.user import User
from app.seed import SEED_CONCEPTS
from app.services.battle_engine import (
    CODE_PATCH_CHALLENGES,
    compute_card_power,
    compute_elo_update,
    compute_fifa_card_stats,
    resolve_turn_combat,
)
from tests.conftest import auth_headers

CHALLENGE_BY_ID = {c.challenge_id: c for c in CODE_PATCH_CHALLENGES}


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


class _FakeRedis:
    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self._store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        _ = ex
        self._store[key] = value
        return True


@pytest_asyncio.fixture
async def battle_db_engine() -> AsyncGenerator[AsyncEngine, None]:
    await _ensure_test_database()
    engine = create_async_engine(_test_db_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def battle_session_factory(
    battle_db_engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(battle_db_engine, expire_on_commit=False)


# ---------------------------------------------------------------------------
# Pure Unit Tests
# ---------------------------------------------------------------------------


def test_compute_card_power_scaling_and_mastery_seal() -> None:
    power_low, sealed_low = compute_card_power(0.25, 0)
    assert power_low == 25
    assert sealed_low is False

    power_high, sealed_high = compute_card_power(0.85, 4)
    assert power_high == 56
    assert sealed_high is True


def test_resolve_turn_combat_damage_speed_bonus_and_timeout() -> None:
    # Fast correct patch (<= 15s) -> 1.35x Speed Crit, 0 damage taken
    fast = resolve_turn_combat(
        attack_power=30,
        is_correct=True,
        elapsed_seconds=5.0,
        time_limit_seconds=45.0,
        boss_attack=18,
    )
    assert fast.is_correct is True
    assert fast.timed_out is False
    assert fast.is_crit is True
    assert fast.speed_bonus > 0
    assert fast.damage_to_boss == 41
    assert fast.damage_to_player == 0
    assert "Speed Crit" in fast.modifiers_triggered

    # Wrong patch -> 0 damage to boss, takes boss_attack
    wrong = resolve_turn_combat(
        attack_power=30,
        is_correct=False,
        elapsed_seconds=4.0,
        time_limit_seconds=45.0,
        boss_attack=18,
    )
    assert wrong.is_correct is False
    assert wrong.timed_out is False
    assert wrong.damage_to_boss == 0
    assert wrong.damage_to_player == 18

    # Elapsed > 47.0s -> timed out even if is_correct=True
    late = resolve_turn_combat(
        attack_power=30,
        is_correct=True,
        elapsed_seconds=47.5,
        time_limit_seconds=45.0,
        boss_attack=18,
    )
    assert late.is_correct is False
    assert late.timed_out is True
    assert late.damage_to_boss == 0
    assert late.damage_to_player == 18


def test_compute_elo_update_win_and_loss() -> None:
    win_elo, win_delta = compute_elo_update(1000, 1150, won=True)
    assert win_delta > 0
    assert win_elo == 1000 + win_delta

    loss_elo, loss_delta = compute_elo_update(1000, 1150, won=False)
    assert loss_delta < 0
    assert loss_elo == 1000 + loss_delta

    floor_elo, _ = compute_elo_update(100, 1400, won=False)
    assert floor_elo == 100


# ---------------------------------------------------------------------------
# Full API Duel Flow Integration Test
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_full_battle_api_flow_lobby_start_draw_resolve_win(
    battle_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    user_id = uuid.uuid4()
    concept_id = uuid.uuid4()

    async with battle_session_factory() as session:
        user = User(
            id=user_id,
            username="duelist",
            email="duelist@codemon.dev",
            elo_rating=1000,
        )
        session.add(user)

        concept_data = SEED_CONCEPTS[0]
        concept = ConceptNode(
            id=concept_id,
            slug=concept_data["slug"],
            title=concept_data["title"],
            description=concept_data["description"],
            difficulty_tier=concept_data["difficulty_tier"],
            concept_type=concept_data["concept_type"],
            overview_md=concept_data["overview_md"],
            mastery_threshold=0.80,
        )
        session.add(concept)
        await session.flush()

        # High mastery + Arena/Trace proof so card earns FOIL rarity
        session.add(
            LearnerBktState(
                user_id=user_id,
                concept_node_id=concept_id,
                p_mastery=0.90,
                valid_attempts_count=5,
                transfer_passes_count=1,
                arena_patches_passed=4,
                arena_patches_total=4,
                arena_best_repair_ms=8000,
                trace_predictions_passed=4,
                trace_predictions_total=4,
                preferred_pedagogy="analogy_first",
            )
        )
        await session.commit()

    fake_redis = _FakeRedis()

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with battle_session_factory() as s:
            yield s

    async def _override_get_redis() -> AsyncGenerator[_FakeRedis, None]:
        yield fake_redis

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_redis] = _override_get_redis

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
            headers=auth_headers(user_id),
        ) as client:
            # 1. Lobby
            lobby_resp = await client.get(f"/api/v1/battle/lobby/{user_id}")
            assert lobby_resp.status_code == 200
            lobby = lobby_resp.json()
            assert lobby["elo_rating"] == 1000
            assert len(lobby["deck"]) == 1
            assert lobby["deck"][0]["is_sealed"] is True
            assert lobby["deck"][0]["ovr"] >= 90
            assert lobby["deck"][0]["rarity"] == "FOIL"
            assert set(lobby["deck"][0]["stats"].keys()) == {
                "ovr",
                "rarity",
                "logic",
                "memory",
                "syntax",
                "debug",
                "tracing",
                "power",
            }
            assert len(lobby["bosses"]) == 3

            # 2. Start battle against Tier 1 boss (100 HP)
            start_resp = await client.post(
                "/api/v1/battle/start",
                json={
                    "user_id": str(user_id),
                    "boss_slug": "null-pointer-sentinel",
                },
            )
            assert start_resp.status_code == 200
            battle = start_resp.json()
            battle_id = battle["battle_id"]
            assert battle["status"] == "ACTIVE"
            assert battle["boss"]["hp"] == 100

            # 3. Draw & Resolve turns until WIN
            last_turn = None
            for _ in range(5):
                draw_resp = await client.post(
                    f"/api/v1/battle/{battle_id}/draw",
                    json={"concept_slug": concept_data["slug"]},
                )
                assert draw_resp.status_code == 200
                draw_json = draw_resp.json()
                assert "test_cases" not in draw_json
                assert draw_json["buggy_code"]
                challenge_id = draw_json["challenge_id"]
                assert challenge_id in CHALLENGE_BY_ID

                resolve_resp = await client.post(
                    f"/api/v1/battle/{battle_id}/resolve",
                    json={
                        "challenge_id": challenge_id,
                        "submitted_code": "# __MOCK_PASS__\nprint(15)\n",
                    },
                )
                assert resolve_resp.status_code == 200
                last_turn = resolve_resp.json()
                assert last_turn["passed"] is True
                assert last_turn["is_correct"] is True
                assert last_turn["damage_to_boss"] > 0
                if last_turn["battle"]["status"] == "WIN":
                    break

            assert last_turn is not None
            assert last_turn["battle"]["status"] == "WIN"
            assert last_turn["battle"]["boss"]["hp"] == 0
            assert last_turn["elo_before"] == 1000
            assert last_turn["elo_delta"] is not None and last_turn["elo_delta"] > 0
            assert last_turn["elo_after"] == 1000 + last_turn["elo_delta"]

        # Verify PostgreSQL persistence (ranked User.elo_rating stays untouched; boss BattleMatch & XP updated)
        async with battle_session_factory() as verify_session:
            db_user = (
                await verify_session.execute(select(User).where(User.id == user_id))
            ).scalar_one()
            assert db_user.elo_rating == 1000
            assert db_user.xp > 0

            matches = (
                await verify_session.execute(
                    select(BattleMatch).where(BattleMatch.user_id == user_id)
                )
            ).scalars().all()
            assert len(matches) == 1
            assert matches[0].outcome == "WIN"
            assert matches[0].boss_slug == "null-pointer-sentinel"
            assert matches[0].elo_after == last_turn["elo_after"]
            assert matches[0].elo_delta == last_turn["elo_delta"]
    finally:
        app.dependency_overrides.clear()


def test_compute_fifa_card_stats_ovr_rarity_and_error_penalties() -> None:
    foil = compute_fifa_card_stats(
        0.90,
        6,
        None,
        transfer_passes_count=2,
        total_runs=6,
        arena_patches_passed=5,
        arena_patches_total=5,
        arena_best_repair_ms=8000,
        trace_predictions_passed=5,
        trace_predictions_total=5,
    )
    assert foil.ovr >= 90
    assert foil.rarity == "FOIL"

    gold = compute_fifa_card_stats(
        0.75,
        3,
        None,
        total_runs=3,
        arena_patches_passed=3,
        arena_patches_total=4,
        trace_predictions_passed=3,
        trace_predictions_total=4,
    )
    assert 80 <= gold.ovr < 90
    assert gold.rarity == "GOLD"

    silver = compute_fifa_card_stats(0.50, 2, None, total_runs=2)
    assert 65 <= silver.ovr < 80
    assert silver.rarity == "SILVER"

    bronze = compute_fifa_card_stats(0.25, 0, None, total_runs=0)
    assert bronze.ovr < 65
    assert bronze.rarity == "BRONZE"

    penalized = compute_fifa_card_stats(
        0.60,
        0,
        {
            "null_deref": 5,
            "syntax_error": 5,
            "recursion_or_loop": 5,
        },
        arena_patches_passed=0,
        arena_patches_total=4,
        trace_predictions_passed=0,
        trace_predictions_total=4,
    )
    clean = compute_fifa_card_stats(
        0.60,
        4,
        None,
        arena_patches_passed=4,
        arena_patches_total=4,
        trace_predictions_passed=4,
        trace_predictions_total=4,
    )
    assert penalized.memory < clean.memory
    assert penalized.syntax < clean.syntax
    assert penalized.tracing < clean.tracing
    assert clean.debug > penalized.debug


@pytest.mark.asyncio
async def test_pvp_room_full_duel_flow(
    battle_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    host_id = uuid.uuid4()
    guest_id = uuid.uuid4()
    concept_id = uuid.uuid4()
    concept_data = SEED_CONCEPTS[0]

    async with battle_session_factory() as session:
        session.add_all(
            [
                User(
                    id=host_id,
                    username="host_duelist",
                    email="host@codemon.dev",
                    elo_rating=1000,
                ),
                User(
                    id=guest_id,
                    username="rival_dev",
                    email="rival@codemon.dev",
                    elo_rating=1200,
                ),
            ]
        )
        session.add(
            ConceptNode(
                id=concept_id,
                slug=concept_data["slug"],
                title=concept_data["title"],
                description=concept_data["description"],
                difficulty_tier=concept_data["difficulty_tier"],
                concept_type=concept_data["concept_type"],
                overview_md=concept_data["overview_md"],
                mastery_threshold=0.80,
            )
        )
        await session.flush()
        session.add(
            LearnerBktState(
                user_id=host_id,
                concept_node_id=concept_id,
                p_mastery=0.90,
                valid_attempts_count=5,
                transfer_passes_count=1,
                arena_patches_passed=4,
                arena_patches_total=4,
                arena_best_repair_ms=8000,
                trace_predictions_passed=4,
                trace_predictions_total=4,
                preferred_pedagogy="analogy_first",
            )
        )
        await session.commit()

    fake_redis = _FakeRedis()

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with battle_session_factory() as s:
            yield s

    async def _override_get_redis() -> AsyncGenerator[_FakeRedis, None]:
        yield fake_redis

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_redis] = _override_get_redis

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            # 1. Host creates ranked room & receives secret seat_token
            create_resp = await client.post(
                "/api/v1/battle/pvp/create",
                headers=auth_headers(host_id),
                json={"user_id": str(host_id), "ranked": True},
            )
            assert create_resp.status_code == 200
            room = create_resp.json()
            room_code = room["room_code"]
            host_token = room["seat_token"]
            assert host_token
            assert len(room_code) == 6
            assert room["status"] == "WAITING"
            assert room["host"]["deck"][0]["rarity"] == "FOIL"

            # 2. Distinct authenticated guest joins room -> ranked=True + guest_token
            join_resp = await client.post(
                "/api/v1/battle/pvp/join",
                headers=auth_headers(guest_id),
                json={
                    "room_code": room_code,
                    "guest_name": "rival_dev",
                    "guest_user_id": str(guest_id),
                },
            )
            assert join_resp.status_code == 200
            joined = join_resp.json()
            guest_token = joined["seat_token"]
            assert guest_token and guest_token != host_token
            assert joined["status"] == "ACTIVE"
            assert joined["ranked"] is True
            assert joined["guest"]["name"] == "rival_dev"

            # 3. Play rounds until Host wins
            final_room = None
            for _ in range(4):
                p1 = await client.post(
                    f"/api/v1/battle/pvp/{room_code}/play",
                    headers=auth_headers(host_id),
                    json={
                        "seat": "host",
                        "seat_token": host_token,
                        "concept_slug": concept_data["slug"],
                    },
                )
                assert p1.status_code == 200
                assert p1.json()["round_phase"] == "PICK"

                p2 = await client.post(
                    f"/api/v1/battle/pvp/{room_code}/play",
                    headers=auth_headers(guest_id),
                    json={
                        "seat": "guest",
                        "seat_token": guest_token,
                        "concept_slug": concept_data["slug"],
                    },
                )
                assert p2.status_code == 200
                chal_room = p2.json()
                assert chal_room["round_phase"] == "CHALLENGE"
                assert "test_cases" not in chal_room["active_challenge"]

                # Poll GET /pvp/{room_code} must never leak seat_token
                poll_resp = await client.get(
                    f"/api/v1/battle/pvp/{room_code}",
                    headers=auth_headers(host_id),
                )
                assert poll_resp.status_code == 200
                assert poll_resp.json()["seat_token"] is None

                cid = chal_room["active_challenge"]["challenge_id"]

                a1 = await client.post(
                    f"/api/v1/battle/pvp/{room_code}/answer",
                    headers=auth_headers(host_id),
                    json={
                        "seat": "host",
                        "seat_token": host_token,
                        "challenge_id": cid,
                        "submitted_code": "# __MOCK_PASS__\nprint(15)\n",
                    },
                )
                assert a1.status_code == 200
                assert a1.json()["host"]["has_answered"] is True

                a2 = await client.post(
                    f"/api/v1/battle/pvp/{room_code}/answer",
                    headers=auth_headers(guest_id),
                    json={
                        "seat": "guest",
                        "seat_token": guest_token,
                        "challenge_id": cid,
                        "submitted_code": "print('wrong')\n",
                    },
                )
                assert a2.status_code == 200
                final_room = a2.json()
                if final_room["status"] in ("WIN", "LOSS"):
                    break

            assert final_room is not None
            assert final_room["status"] == "WIN"
            assert final_room["guest"]["hp"] == 0
            assert final_room["elo_before"] == 1000
            assert final_room["elo_delta"] > 0
            assert final_room["elo_after"] == 1000 + final_room["elo_delta"]

        # Verify Host Elo and BattleMatch in PostgreSQL
        async with battle_session_factory() as verify_session:
            db_host = (
                await verify_session.execute(select(User).where(User.id == host_id))
            ).scalar_one()
            assert db_host.elo_rating == final_room["elo_after"]

            matches = (
                await verify_session.execute(
                    select(BattleMatch).where(BattleMatch.user_id == host_id)
                )
            ).scalars().all()
            assert len(matches) == 1
            assert matches[0].outcome == "WIN"
            assert matches[0].boss_slug == f"pvp-{room_code}"
    finally:
        app.dependency_overrides.clear()
