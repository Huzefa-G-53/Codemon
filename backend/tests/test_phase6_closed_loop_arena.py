import asyncio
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

from app.api.v1.battle import _PVP_EVENT_QUEUES
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from app.models.cognitive import BattleMatch, LearnerBktState
from app.models.concept import ConceptNode
from app.models.user import User
from app.seed import SEED_CONCEPTS
from app.services.battle_engine import (
    CardStats,
    compute_fifa_card_stats,
    evaluate_loadout_synergies,
    resolve_turn_combat,
)
from app.services.bkt_engine import compute_effective_mastery
from app.services.domain_types import ExecutionResult, TestCaseResult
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
        self.published: list[tuple[str, str]] = []

    async def get(self, key: str) -> str | None:
        return self._store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        _ = ex
        self._store[key] = value
        return True

    async def publish(self, channel: str, message: str) -> int:
        self.published.append((channel, message))
        return 1


@pytest_asyncio.fixture
async def phase6_env(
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
    stale_time = datetime.now(timezone.utc) - timedelta(days=30)

    async with session_factory() as session:
        session.add(
            User(
                id=user_id,
                username="phase6_arena_user",
                email="phase6@codemon.dev",
                elo_rating=1100,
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
                    p_mastery=0.75,
                    valid_attempts_count=4,
                    preferred_pedagogy="step_trace",
                    last_practiced_at=stale_time,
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

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers=auth_headers(user_id),
    ) as client:
        yield client, session_factory, fake_redis, user_id

    app.dependency_overrides.clear()
    await engine.dispose()


def test_independent_six_stat_psychometrics_orthogonal() -> None:
    """TRN moves with trace predictions without changing DBG; DBG moves with Arena patches without changing TRN."""
    neutral = compute_fifa_card_stats(0.5, 0, None)
    # Neutral priors for zero-sample stats should sit in [45, 55]
    assert 45 <= neutral.debug <= 55
    assert 45 <= neutral.tracing <= 55
    assert 45 <= neutral.syntax <= 55
    assert 45 <= neutral.memory <= 55

    trace_high = compute_fifa_card_stats(
        0.5,
        2,
        None,
        trace_predictions_passed=5,
        trace_predictions_total=5,
        arena_patches_passed=0,
        arena_patches_total=0,
    )
    arena_high = compute_fifa_card_stats(
        0.5,
        2,
        None,
        trace_predictions_passed=0,
        trace_predictions_total=0,
        arena_patches_passed=5,
        arena_patches_total=5,
        arena_best_repair_ms=6000,
    )

    # Raising trace_predictions moves TRN up without moving DBG
    assert trace_high.tracing > neutral.tracing
    assert trace_high.debug == neutral.debug

    # Raising arena_patches moves DBG up without moving TRN
    assert arena_high.debug > neutral.debug
    assert arena_high.tracing == neutral.tracing


@pytest.mark.asyncio
async def test_closed_loop_arena_pass_and_fail_feedback(
    phase6_env: tuple[
        AsyncClient, async_sessionmaker[AsyncSession], _FakeRedis, uuid.UUID
    ],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Passing refreshes last_practiced_at & raises DBG; failing logs error_tag & returns remediation URL."""
    client, session_factory, _fake_redis, user_id = phase6_env

    # Inspect lobby before Arena pass
    lobby_before = (await client.get(f"/api/v1/battle/lobby/{user_id}")).json()
    ptr_before = next(
        c for c in lobby_before["deck"] if c["slug"] == "pointers-references"
    )
    dbg_before = ptr_before["stats"]["debug"]
    trn_before = ptr_before["stats"]["tracing"]
    syn_before = ptr_before["stats"]["syntax"]
    eff_before = ptr_before["p_mastery"]

    # Start battle and draw a pointers-references challenge
    start_resp = await client.post(
        "/api/v1/battle/start",
        json={"user_id": str(user_id), "boss_slug": "null-pointer-sentinel"},
    )
    assert start_resp.status_code == 200
    battle_id = start_resp.json()["battle_id"]

    draw_resp = await client.post(
        f"/api/v1/battle/{battle_id}/draw",
        json={"concept_slug": "pointers-references"},
    )
    assert draw_resp.status_code == 200
    challenge_id = draw_resp.json()["challenge_id"]

    # 1. Mock passing sandbox run
    async def _mock_pass(*args, **kwargs) -> ExecutionResult:
        return ExecutionResult(
            passed=True,
            phase="passed",
            exit_code=0,
            stdout="ok\n",
            stderr="",
            timed_out=False,
            runtime_ms=12,
            test_results=[
                TestCaseResult(
                    index=0,
                    passed=True,
                    is_hidden=False,
                    actual_stdout="ok\n",
                    expected_stdout="ok\n",
                    stderr="",
                    runtime_ms=12,
                )
            ],
        )

    monkeypatch.setattr("app.api.v1.battle.execute_code", _mock_pass)

    pass_resp = await client.post(
        f"/api/v1/battle/{battle_id}/resolve",
        json={"challenge_id": challenge_id, "submitted_code": "int main(){return 0;}"},
    )
    assert pass_resp.status_code == 200
    pass_body = pass_resp.json()
    assert pass_body["passed"] is True
    assert pass_body["remediation_workspace_url"] is None

    # Verify DB state updated: last_practiced_at refreshed, effective_mastery recalibrated, arena_patches_passed == 1
    async with session_factory() as session:
        concept = (
            await session.execute(
                select(ConceptNode).where(
                    ConceptNode.slug == "pointers-references"
                )
            )
        ).scalar_one()
        bkt = (
            await session.execute(
                select(LearnerBktState).where(
                    LearnerBktState.user_id == user_id,
                    LearnerBktState.concept_node_id == concept.id,
                )
            )
        ).scalar_one()
        assert bkt.arena_patches_passed == 1
        assert bkt.arena_patches_total == 1
        assert bkt.arena_best_repair_ms is not None
        assert bkt.p_mastery > 0.75
        new_eff = compute_effective_mastery(bkt.p_mastery, bkt.last_practiced_at)
        assert new_eff > eff_before

    # Lobby DBG should rise independently of TRN and SYN
    lobby_after = (await client.get(f"/api/v1/battle/lobby/{user_id}")).json()
    ptr_after = next(
        c for c in lobby_after["deck"] if c["slug"] == "pointers-references"
    )
    assert ptr_after["stats"]["debug"] > dbg_before
    assert ptr_after["stats"]["tracing"] == trn_before
    assert ptr_after["stats"]["syntax"] == syn_before

    # 2. Draw again and mock failing sandbox run (segfault / memory error)
    draw2 = await client.post(
        f"/api/v1/battle/{battle_id}/draw",
        json={"concept_slug": "pointers-references"},
    )
    assert draw2.status_code == 200
    chal2_id = draw2.json()["challenge_id"]

    async def _mock_fail(*args, **kwargs) -> ExecutionResult:
        return ExecutionResult(
            passed=False,
            phase="runtime_error",
            exit_code=139,
            stdout="",
            stderr="Segmentation fault (core dumped)",
            timed_out=False,
            runtime_ms=10,
            test_results=[],
        )

    monkeypatch.setattr("app.api.v1.battle.execute_code", _mock_fail)

    fail_resp = await client.post(
        f"/api/v1/battle/{battle_id}/resolve",
        json={"challenge_id": chal2_id, "submitted_code": "int main(){int *p=0; return *p;}"},
    )
    assert fail_resp.status_code == 200
    fail_body = fail_resp.json()
    assert fail_body["passed"] is False
    assert fail_body["classified_error_tag"] is not None
    expected_tag = fail_body["classified_error_tag"]
    assert (
        fail_body["remediation_workspace_url"]
        == f"/workspace/pointers-references?stage=practice&focus_error={expected_tag}"
    )

    async with session_factory() as session:
        concept = (
            await session.execute(
                select(ConceptNode).where(
                    ConceptNode.slug == "pointers-references"
                )
            )
        ).scalar_one()
        bkt = (
            await session.execute(
                select(LearnerBktState).where(
                    LearnerBktState.user_id == user_id,
                    LearnerBktState.concept_node_id == concept.id,
                )
            )
        ).scalar_one()
        assert bkt.arena_patches_total == 2
        assert bkt.arena_patches_passed == 1
        assert int(bkt.error_taxonomy_counts.get(expected_tag, 0)) >= 1


@pytest.mark.asyncio
async def test_memory_triad_synergy_activates_and_halves_counterattack(
    phase6_env: tuple[
        AsyncClient, async_sessionmaker[AsyncSession], _FakeRedis, uuid.UUID
    ],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Selecting pointers-and-memory + arrays-and-strings + linked-lists activates Memory Triad and halves boss counterattack."""
    client, _session_factory, _fake_redis, user_id = phase6_env

    # Unit check for all 3 synergy definitions
    assert "memory_triad" in [
        s.id
        for s in evaluate_loadout_synergies(
            ["pointers-and-memory", "arrays-and-strings", "linked-lists"]
        )
    ]
    call_stack_ids = [
        s.id
        for s in evaluate_loadout_synergies(
            ["control-flow", "functions-and-scope", "recursion"]
        )
    ]
    assert "call_stack_architect" in call_stack_ids
    assert "pointer_chain" in call_stack_ids

    # Start battle WITH Memory Triad loadout
    start_syn = await client.post(
        "/api/v1/battle/start",
        json={
            "user_id": str(user_id),
            "boss_slug": "null-pointer-sentinel",
            "loadout_slugs": [
                "pointers-and-memory",
                "arrays-and-strings",
                "linked-lists",
            ],
        },
    )
    assert start_syn.status_code == 200
    syn_state = start_syn.json()
    syn_ids = [s["id"] for s in syn_state["active_synergies"]]
    assert "memory_triad" in syn_ids

    # Start battle WITHOUT Memory Triad loadout
    start_base = await client.post(
        "/api/v1/battle/start",
        json={
            "user_id": str(user_id),
            "boss_slug": "null-pointer-sentinel",
            "loadout_slugs": ["variables-control-flow"],
        },
    )
    assert start_base.status_code == 200
    assert start_base.json()["active_synergies"] == []

    # Fail a patch in both battles and confirm Memory Triad halves boss counterattack damage
    async def _mock_fail(*args, **kwargs) -> ExecutionResult:
        return ExecutionResult(
            passed=False,
            phase="wrong_answer",
            exit_code=0,
            stdout="wrong\n",
            stderr="",
            timed_out=False,
            runtime_ms=8,
            test_results=[],
        )

    monkeypatch.setattr("app.api.v1.battle.execute_code", _mock_fail)

    d_syn = (
        await client.post(
            f"/api/v1/battle/{syn_state['battle_id']}/draw",
            json={"concept_slug": "pointers-references"},
        )
    ).json()
    r_syn = (
        await client.post(
            f"/api/v1/battle/{syn_state['battle_id']}/resolve",
            json={"challenge_id": d_syn["challenge_id"], "submitted_code": "bad"},
        )
    ).json()

    d_base = (
        await client.post(
            f"/api/v1/battle/{start_base.json()['battle_id']}/draw",
            json={"concept_slug": "pointers-references"},
        )
    ).json()
    r_base = (
        await client.post(
            f"/api/v1/battle/{start_base.json()['battle_id']}/resolve",
            json={"challenge_id": d_base["challenge_id"], "submitted_code": "bad"},
        )
    ).json()

    assert r_syn["damage_to_player"] < r_base["damage_to_player"]
    assert r_syn["damage_to_player"] == int(r_base["damage_to_player"] * 0.5 + 0.5)
    assert any("Memory Triad" in m for m in r_syn["modifiers_triggered"])


@pytest.mark.asyncio
async def test_concurrent_pvp_play_and_answer_preserve_both_players_and_status_publishes(
    phase6_env: tuple[
        AsyncClient, async_sessionmaker[AsyncSession], _FakeRedis, uuid.UUID
    ],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent Host & Guest /play and /answer calls never lose updates; /status publishes telemetry."""
    client, _session_factory, fake_redis, user_id = phase6_env

    # Create & join PvP room
    create_resp = await client.post(
        "/api/v1/battle/pvp/create",
        json={"user_id": str(user_id)},
    )
    assert create_resp.status_code == 200
    room_code = create_resp.json()["room_code"]
    host_token = create_resp.json()["seat_token"]

    join_resp = await client.post(
        "/api/v1/battle/pvp/join",
        json={"room_code": room_code, "guest_name": "GuestRival"},
    )
    assert join_resp.status_code == 200
    guest_token = join_resp.json()["seat_token"]

    # Concurrent /play from Host and Guest
    host_play_req = client.post(
        f"/api/v1/battle/pvp/{room_code}/play",
        json={
            "seat": "host",
            "seat_token": host_token,
            "concept_slug": "pointers-references",
        },
    )
    guest_play_req = client.post(
        f"/api/v1/battle/pvp/{room_code}/play",
        json={
            "seat": "guest",
            "seat_token": guest_token,
            "concept_slug": "arrays-memory-layout",
        },
    )
    r_host_play, r_guest_play = await asyncio.gather(
        host_play_req, guest_play_req
    )
    assert r_host_play.status_code == 200
    assert r_guest_play.status_code == 200

    # Room must now be in CHALLENGE phase with both picks preserved
    room_after_play = (await client.get(f"/api/v1/battle/pvp/{room_code}")).json()
    assert room_after_play["round_phase"] == "CHALLENGE"
    assert room_after_play["host"]["picked_slug"] == "pointers-references"
    assert room_after_play["guest"]["picked_slug"] == "arrays-memory-layout"
    assert room_after_play["active_challenge"] is not None
    challenge_id = room_after_play["active_challenge"]["challenge_id"]

    # Verify /status publishes live opponent telemetry to queue and Redis Pub/Sub
    sub_queue: asyncio.Queue[str] = asyncio.Queue(maxsize=8)
    _PVP_EVENT_QUEUES.setdefault(room_code, set()).add(sub_queue)
    try:
        status_resp = await client.post(
            f"/api/v1/battle/pvp/{room_code}/status",
            json={
                "seat": "guest",
                "seat_token": guest_token,
                "status": "compiling",
            },
        )
        assert status_resp.status_code == 200
        assert status_resp.json()["status"] == "compiling"
        queued_msg = json.loads(await asyncio.wait_for(sub_queue.get(), timeout=1.0))
        assert queued_msg["type"] == "opponent_status"
        assert queued_msg["seat"] == "guest"
        assert queued_msg["status"] == "compiling"
        assert any("compiling" in msg for _, msg in fake_redis.published)
    finally:
        _PVP_EVENT_QUEUES.get(room_code, set()).discard(sub_queue)

    # Concurrent /answer from Host and Guest
    async def _mock_pass(*args, **kwargs) -> ExecutionResult:
        await asyncio.sleep(0.01)
        return ExecutionResult(
            passed=True,
            phase="passed",
            exit_code=0,
            stdout="ok\n",
            stderr="",
            timed_out=False,
            runtime_ms=10,
            test_results=[],
        )

    monkeypatch.setattr("app.api.v1.battle.execute_code", _mock_pass)

    r_host_ans, r_guest_ans = await asyncio.gather(
        client.post(
            f"/api/v1/battle/pvp/{room_code}/answer",
            json={
                "seat": "host",
                "seat_token": host_token,
                "challenge_id": challenge_id,
                "submitted_code": "int main(){return 0;}",
            },
        ),
        client.post(
            f"/api/v1/battle/pvp/{room_code}/answer",
            json={
                "seat": "guest",
                "seat_token": guest_token,
                "challenge_id": challenge_id,
                "submitted_code": "int main(){return 0;}",
            },
        ),
    )
    assert r_host_ans.status_code == 200
    assert r_guest_ans.status_code == 200

    # Both answers must have resolved the round cleanly
    room_after_ans = (await client.get(f"/api/v1/battle/pvp/{room_code}")).json()
    assert room_after_ans["last_round_result"] is not None
    assert room_after_ans["last_round_result"]["host_correct"] is True
    assert room_after_ans["last_round_result"]["guest_correct"] is True
    assert room_after_ans["host"]["hp"] < 100
    assert room_after_ans["guest"]["hp"] < 100
    assert room_after_ans["round_phase"] in ("PICK", "DONE")
