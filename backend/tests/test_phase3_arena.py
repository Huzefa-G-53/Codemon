from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone
import json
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
    CardStats,
    compute_crit_window_seconds,
    resolve_turn_combat,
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
async def arena_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[
    tuple[AsyncClient, async_sessionmaker[AsyncSession], _FakeRedis, uuid.UUID],
    None,
]:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    monkeypatch.setattr(settings, "CODEMON_UNLOCK_ALL_NODES", True)
    await _ensure_test_database()

    engine: AsyncEngine = create_async_engine(_test_db_url(), poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    user_id = uuid.uuid4()

    async with session_factory() as session:
        session.add(
            User(
                id=user_id,
                username="phase3_fighter",
                email="phase3@codemon.dev",
                elo_rating=1050,
            )
        )
        for c_data in SEED_CONCEPTS:
            node = ConceptNode(**c_data)
            session.add(node)
            await session.flush()
            session.add(
                LearnerBktState(
                    user_id=user_id,
                    concept_node_id=node.id,
                    p_mastery=0.92,
                    valid_attempts_count=5,
                    preferred_pedagogy="step_trace",
                )
            )
        await session.commit()

    fake_redis = _FakeRedis()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as s:
            yield s

    async def _override_redis() -> AsyncGenerator[_FakeRedis, None]:
        yield fake_redis

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis] = _override_redis

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
            headers=auth_headers(user_id),
        ) as client:
            yield client, session_factory, fake_redis, user_id
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def test_code_patch_catalog_coverage() -> None:
    assert len(CODE_PATCH_CHALLENGES) == 110
    by_slug: dict[str, int] = {}
    for ch in CODE_PATCH_CHALLENGES:
        by_slug[ch.concept_slug] = by_slug.get(ch.concept_slug, 0) + 1
        assert len(ch.test_cases) >= 3
        assert ch.time_limit_seconds == 45
        assert ch.buggy_code.strip()
    assert len(by_slug) == 22
    assert all(count >= 5 for count in by_slug.values())


def test_fifa_substats_crit_window_and_memory_shield() -> None:
    elite = CardStats(
        ovr=94, rarity="FOIL", logic=90, memory=90, syntax=90, debug=92, tracing=90, power=94
    )
    assert compute_crit_window_seconds(elite) == 21

    # Passing within dynamic crit window (20s <= 21s) + Specialty Counter + Clean Compile
    hit = resolve_turn_combat(
        attack_power=40,
        is_correct=True,
        elapsed_seconds=20.0,
        time_limit_seconds=45.0,
        boss_attack=20,
        card_stats=elite,
        card_concept_slug="pointers-references",
        boss_specialty="memory_and_pointers",
    )
    assert hit.is_correct is True
    assert hit.is_crit is True
    assert "Clean Compile +4" in hit.modifiers_triggered
    assert "Specialty Counter 1.3x" in hit.modifiers_triggered
    assert "Speed Crit" in hit.modifiers_triggered
    assert hit.damage_to_boss > 60

    # Failed patch with MEM >= 80 -> Memory Shield reduces boss attack by 35% (20 -> 13)
    miss = resolve_turn_combat(
        attack_power=40,
        is_correct=False,
        elapsed_seconds=10.0,
        time_limit_seconds=45.0,
        boss_attack=20,
        card_stats=elite,
    )
    assert miss.is_correct is False
    assert miss.damage_to_player == 13
    assert "Memory Shield -35%" in miss.modifiers_triggered


@pytest.mark.asyncio
async def test_solo_code_patch_modifiers_and_failed_patch_feedback(arena_env) -> None:
    client, _, _, user_id = arena_env

    start = await client.post(
        "/api/v1/battle/start",
        json={"user_id": str(user_id), "boss_slug": "null-pointer-sentinel"},
    )
    assert start.status_code == 200
    battle_id = start.json()["battle_id"]

    # Turn 1: Passing patch with pointers-references against memory_and_pointers boss
    draw1 = await client.post(
        f"/api/v1/battle/{battle_id}/draw",
        json={"concept_slug": "pointers-references"},
    )
    assert draw1.status_code == 200
    d1 = draw1.json()
    assert "test_cases" not in d1
    assert d1["time_limit_seconds"] == 45

    res1 = await client.post(
        f"/api/v1/battle/{battle_id}/resolve",
        json={
            "challenge_id": d1["challenge_id"],
            "submitted_code": "// __MOCK_PASS__\nint main(void){return 0;}\n",
        },
    )
    assert res1.status_code == 200
    t1 = res1.json()
    assert t1["passed"] is True
    assert t1["damage_to_boss"] > 0
    assert "Specialty Counter 1.3x" in t1["modifiers_triggered"]
    assert "Clean Compile +4" in t1["modifiers_triggered"]
    assert "Speed Crit" in t1["modifiers_triggered"]

    # Turn 2: Segfaulting patch -> classified_error_tag == null_deref & Memory Shield -35%
    draw2 = await client.post(
        f"/api/v1/battle/{battle_id}/draw",
        json={"concept_slug": "pointers-references"},
    )
    assert draw2.status_code == 200
    res2 = await client.post(
        f"/api/v1/battle/{battle_id}/resolve",
        json={
            "challenge_id": draw2.json()["challenge_id"],
            "submitted_code": "// __MOCK_SEGFAULT__\nint main(void){return 0;}\n",
        },
    )
    assert res2.status_code == 200
    t2 = res2.json()
    assert t2["passed"] is False
    assert t2["classified_error_tag"] == "null_deref"
    assert t2["feedback"] and "Segmentation fault" in t2["feedback"]
    assert "Memory Shield -35%" in t2["modifiers_triggered"]
    # Tier 1 boss attack is 18 -> 35% reduction -> 12
    assert t2["damage_to_player"] == 12


@pytest.mark.asyncio
async def test_untimed_mode_succeeds_after_time_limit_without_crit(arena_env) -> None:
    client, _, fake_redis, user_id = arena_env

    start = await client.post(
        "/api/v1/battle/start",
        json={"user_id": str(user_id), "boss_slug": "null-pointer-sentinel"},
    )
    battle_id = start.json()["battle_id"]

    draw = await client.post(
        f"/api/v1/battle/{battle_id}/draw",
        json={"concept_slug": "variables-control-flow", "untimed": True},
    )
    assert draw.status_code == 200
    assert draw.json()["untimed"] is True

    # Simulate 120 seconds elapsed (>45s limit) on Redis state
    redis_key = f"codemon:battle:{battle_id}"
    raw = json.loads(fake_redis._store[redis_key])
    raw["pending_challenge"]["issued_at"] = (
        datetime.now(timezone.utc) - timedelta(seconds=120)
    ).isoformat()
    fake_redis._store[redis_key] = json.dumps(raw)

    res = await client.post(
        f"/api/v1/battle/{battle_id}/resolve",
        json={
            "challenge_id": draw.json()["challenge_id"],
            "submitted_code": "# __MOCK_PASS__\nprint(15)\n",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["passed"] is True
    assert body["timed_out"] is False
    assert body["is_crit"] is False
    assert body["speed_bonus"] == 0
    assert body["damage_to_boss"] > 0
    assert "Speed Crit" not in body["modifiers_triggered"]


@pytest.mark.asyncio
async def test_pvp_hardening_tokens_topic_alternation_and_unranked_guard(arena_env) -> None:
    client, session_factory, _, host_id = arena_env

    # Create room -> host_token issued
    create = await client.post(
        "/api/v1/battle/pvp/create", json={"user_id": str(host_id)}
    )
    assert create.status_code == 200
    room_code = create.json()["room_code"]
    host_token = create.json()["seat_token"]
    assert host_token

    # Anonymous guest (no guest_user_id) -> ranked=False
    join = await client.post(
        "/api/v1/battle/pvp/join",
        json={"room_code": room_code, "guest_name": "anon_friend"},
    )
    assert join.status_code == 200
    guest_token = join.json()["seat_token"]
    assert guest_token and guest_token != host_token
    assert join.json()["ranked"] is False

    # Forged token on /play -> 403 Forbidden
    forged_play = await client.post(
        f"/api/v1/battle/pvp/{room_code}/play",
        json={
            "seat": "host",
            "seat_token": "forged-token",
            "concept_slug": "pointers-references",
        },
    )
    assert forged_play.status_code == 403

    # Round 1 (odd): host picks pointers-references, guest picks recursion-base-cases -> host_slug wins
    r1_h = await client.post(
        f"/api/v1/battle/pvp/{room_code}/play",
        json={
            "seat": "host",
            "seat_token": host_token,
            "concept_slug": "pointers-references",
        },
    )
    assert r1_h.status_code == 200
    r1_g = await client.post(
        f"/api/v1/battle/pvp/{room_code}/play",
        json={
            "seat": "guest",
            "seat_token": guest_token,
            "concept_slug": "recursion-base-cases",
        },
    )
    assert r1_g.status_code == 200
    r1_chal = r1_g.json()["active_challenge"]
    assert r1_chal["concept_slug"] == "pointers-references"

    # Forged token on /answer -> 403 Forbidden
    forged_ans = await client.post(
        f"/api/v1/battle/pvp/{room_code}/answer",
        json={
            "seat": "guest",
            "seat_token": host_token,  # wrong seat's token
            "challenge_id": r1_chal["challenge_id"],
            "submitted_code": "// __MOCK_PASS__",
        },
    )
    assert forged_ans.status_code == 403

    # Resolve Round 1 (both pass weakly or host passes, guest passes so match continues to Round 2)
    await client.post(
        f"/api/v1/battle/pvp/{room_code}/answer",
        json={
            "seat": "host",
            "seat_token": host_token,
            "challenge_id": r1_chal["challenge_id"],
            "submitted_code": "// __MOCK_PASS__",
        },
    )
    r1_done = await client.post(
        f"/api/v1/battle/pvp/{room_code}/answer",
        json={
            "seat": "guest",
            "seat_token": guest_token,
            "challenge_id": r1_chal["challenge_id"],
            "submitted_code": "wrong",
        },
    )
    assert r1_done.status_code == 200
    assert r1_done.json()["round_number"] == 2
    assert r1_done.json()["round_phase"] == "PICK"

    # Round 2 (even): host picks pointers-references, guest picks recursion-base-cases -> guest_slug wins!
    await client.post(
        f"/api/v1/battle/pvp/{room_code}/play",
        json={
            "seat": "host",
            "seat_token": host_token,
            "concept_slug": "pointers-references",
        },
    )
    r2_g = await client.post(
        f"/api/v1/battle/pvp/{room_code}/play",
        json={
            "seat": "guest",
            "seat_token": guest_token,
            "concept_slug": "recursion-base-cases",
        },
    )
    assert r2_g.status_code == 200
    r2_chal = r2_g.json()["active_challenge"]
    assert r2_chal["concept_slug"] == "recursion-base-cases"

    # Finish match -> unranked guard: elo_delta == 0, User.elo_rating unchanged, 0 BattleMatch rows
    final = None
    for _ in range(3):
        if r2_chal is None:
            await client.post(
                f"/api/v1/battle/pvp/{room_code}/play",
                json={
                    "seat": "host",
                    "seat_token": host_token,
                    "concept_slug": "pointers-references",
                },
            )
            p = await client.post(
                f"/api/v1/battle/pvp/{room_code}/play",
                json={
                    "seat": "guest",
                    "seat_token": guest_token,
                    "concept_slug": "recursion-base-cases",
                },
            )
            r2_chal = p.json()["active_challenge"]
        await client.post(
            f"/api/v1/battle/pvp/{room_code}/answer",
            json={
                "seat": "host",
                "seat_token": host_token,
                "challenge_id": r2_chal["challenge_id"],
                "submitted_code": "# __MOCK_PASS__",
            },
        )
        ans = await client.post(
            f"/api/v1/battle/pvp/{room_code}/answer",
            json={
                "seat": "guest",
                "seat_token": guest_token,
                "challenge_id": r2_chal["challenge_id"],
                "submitted_code": "wrong",
            },
        )
        final = ans.json()
        r2_chal = None
        if final["status"] in ("WIN", "LOSS"):
            break

    assert final is not None
    assert final["status"] == "WIN"
    assert final["ranked"] is False
    assert final["elo_delta"] == 0

    async with session_factory() as verify:
        db_host = (
            await verify.execute(select(User).where(User.id == host_id))
        ).scalar_one()
        assert db_host.elo_rating == 1050
        matches = (
            await verify.execute(
                select(BattleMatch).where(BattleMatch.user_id == host_id)
            )
        ).scalars().all()
        assert matches == []

    # Same-user self-farming check: guest_user_id == host_id -> ranked=False
    c2 = await client.post(
        "/api/v1/battle/pvp/create", json={"user_id": str(host_id)}
    )
    j2 = await client.post(
        "/api/v1/battle/pvp/join",
        json={
            "room_code": c2.json()["room_code"],
            "guest_name": "self_clone",
            "guest_user_id": str(host_id),
        },
    )
    assert j2.status_code == 200
    assert j2.json()["ranked"] is False
