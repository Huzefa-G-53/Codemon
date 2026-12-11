"""Security, authorization, anti-cheat, and resilience regression suite (Audit §8)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from pathlib import Path
import json
import uuid

from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, settings
from app.core.database import get_db
from app.core.rate_limit import _memory_rate_buckets
from app.core.redis import get_redis
from app.core.security import hash_password
from app.main import app, lifespan
from app.models.cognitive import LearnerBktState
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.services import dsa_bank
from app.services.daily_review import DAILY_REVIEW_PREFIX
from app.services.mentor_service import MentorLLMClient
from tests.conftest import auth_headers


class _InMemoryRedis:
    """Minimal async Redis test double supporting strings, hashes, sets, and ZSET rate limits."""

    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.zsets: dict[str, list[tuple[float, str]]] = {}

    async def get(self, key: str) -> str | None:
        return self.kv.get(key)

    async def set(self, key: str, value: str, ex: int | None = None, nx: bool = False) -> bool:
        if nx and key in self.kv:
            return False
        self.kv[key] = value
        return True

    async def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            if key in self.kv:
                del self.kv[key]
                removed += 1
            if key in self.zsets:
                del self.zsets[key]
                removed += 1
        return removed

    async def ping(self) -> bool:
        return True

    async def eval(self, *args, **kwargs):
        raise ConnectionError("use memory fallback")


def _walk_api_routes(items: list[object]) -> list[APIRoute]:
    collected: list[APIRoute] = []
    for item in items:
        if isinstance(item, APIRoute):
            collected.append(item)
        elif hasattr(item, "original_router"):
            collected.extend(_walk_api_routes(getattr(item.original_router, "routes", [])))
        elif hasattr(item, "routes"):
            collected.extend(_walk_api_routes(getattr(item, "routes", [])))
    return collected


def _dependency_names(route: APIRoute) -> set[str]:
    names: set[str] = set()
    queue = list(route.dependant.dependencies)
    while queue:
        dep = queue.pop(0)
        if dep.call is not None:
            names.add(getattr(dep.call, "__name__", str(dep.call)))
        queue.extend(dep.dependencies)
    return names


def test_every_non_public_route_requires_authenticated_user() -> None:
    """Every API route outside the explicit public allowlist must declare auth dependencies."""
    public_allowlist = {
        ("GET", "/health"),
        ("POST", "/auth/register"),
        ("GET", "/auth/demo-users"),
        ("POST", "/auth/login"),
        ("POST", "/auth/guest"),
        ("POST", "/auth/logout"),
        ("GET", "/mentor/status"),
        ("GET", "/mentor/tts/health"),
        ("GET", "/arena/dsa/status"),
        ("GET", "/battle/leaderboard"),
        ("GET", "/profile/memory/export-prompt"),
        ("POST", "/cognitive/evaluate"),
        ("POST", "/cognitive/evaluate-attempt"),
    }
    routes = _walk_api_routes(list(app.routes))
    assert routes, "Expected registered API routes"

    unprotected: list[tuple[str, str]] = []
    for route in routes:
        deps = _dependency_names(route)
        has_auth = bool(deps & {"require_authenticated_user", "get_current_user"})
        for method in sorted(route.methods or set()):
            if (method, route.path) not in public_allowlist and not has_auth:
                unprotected.append((method, route.path))

    assert unprotected == [], f"Routes missing auth dependency: {unprotected}"


def test_content_packs_have_no_placeholder_videos() -> None:
    """Verify no curriculum YAML retains placeholder YouTube IDs or playlists."""
    tracks_dir = Path(__file__).resolve().parents[1] / "content" / "tracks"
    yaml_files = sorted(tracks_dir.rglob("*.yaml"))
    assert yaml_files, f"No YAML files found under {tracks_dir}"

    offenders: list[str] = []
    for path in yaml_files:
        text = path.read_text(encoding="utf-8")
        if "dQw4w9WgXcQ" in text or "PL_CODEMON_" in text:
            offenders.append(str(path))
    assert offenders == [], f"Placeholder video references remain in: {offenders}"


@pytest.mark.asyncio
async def test_production_lifespan_rejects_default_secret_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """App lifespan must refuse startup in production with default/weak SECRET_KEY."""
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "SANDBOX_MODE", "docker")
    monkeypatch.setattr(settings, "SECRET_KEY", "codemon-dev-secret-key-change-in-production")

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        async with lifespan(app):
            pass


@pytest.mark.asyncio
async def test_live_mentor_boots_without_key_and_returns_503_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MENTOR_MODE=live with empty OMNIROUTE_API_KEY boots via lifespan safely and returns 503 JSON on chat."""
    monkeypatch.setattr(settings, "ENV", "test")
    monkeypatch.setattr(settings, "MENTOR_MODE", "live")
    monkeypatch.setattr(settings, "OMNIROUTE_API_KEY", "")

    live_no_key = MentorLLMClient(Settings(ENV="test", MENTOR_MODE="live", OMNIROUTE_API_KEY=""))
    assert live_no_key.is_configured() is False
    await live_no_key.close()

    uid = uuid.uuid4()
    concept_id = uuid.uuid4()
    concept_slug = f"mentor-unavail-{uid.hex[:8]}"
    orig_client = getattr(app.state, "mentor_client", None)
    orig_sf = getattr(app.state, "session_factory", None)

    engine = create_async_engine(settings.DATABASE_URL)
    sf = async_sessionmaker(engine, expire_on_commit=False)

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with sf() as s:
            yield s

    fake_redis = _InMemoryRedis()

    async def _override_redis() -> AsyncGenerator[_InMemoryRedis, None]:
        yield fake_redis

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis] = _override_redis
    _memory_rate_buckets.clear()

    try:
        async with lifespan(app):
            app.state.session_factory = sf
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://testserver",
                headers=auth_headers(uid),
            ) as client:
                async with sf() as db:
                    db.add(User(id=uid, username=f"mtest_{uid.hex[:8]}", email=f"m_{uid.hex[:8]}@example.com"))
                    db.add(
                        ConceptNode(
                            id=concept_id,
                            slug=concept_slug,
                            title="Mentor Unavail Concept",
                            description="Test concept",
                            difficulty_tier=1,
                            concept_type="foundational_logic",
                        )
                    )
                    await db.commit()

                status_resp = await client.get("/api/v1/mentor/status")
                assert status_resp.status_code == 200
                assert status_resp.json()["configured"] is False

                chat_resp = await client.post(
                    "/api/v1/mentor/chat",
                    json={
                        "concept_slug": concept_slug,
                        "language": "python",
                        "message": "Explain loops",
                        "mode": "teach",
                        "stream": False,
                    },
                )
                assert chat_resp.status_code == 503
                body = chat_resp.json()
                assert body["code"] == "MENTOR_UNAVAILABLE"
    finally:
        if orig_client is not None:
            app.state.mentor_client = orig_client
        if orig_sf is not None:
            app.state.session_factory = orig_sf
        app.dependency_overrides.clear()
        async with sf() as db:
            await db.execute(delete(ConceptNode).where(ConceptNode.id == concept_id))
            await db.execute(delete(User).where(User.id == uid))
            await db.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_missing_dsa_bank_returns_structured_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing optional DSA SQLite bank must return structured 503 JSON, not 500."""
    uid = uuid.uuid4()
    engine = create_async_engine(settings.DATABASE_URL)
    sf = async_sessionmaker(engine, expire_on_commit=False)

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with sf() as s:
            yield s

    missing_path = Path("/tmp/nonexistent_codemon_dsa_bank.sqlite")
    monkeypatch.setattr(dsa_bank, "DSA_BANK_DB_PATH", missing_path)
    monkeypatch.setattr("app.api.v1.arena.DSA_BANK_DB_PATH", missing_path)

    def _raise_missing(*args, **kwargs):
        raise FileNotFoundError(f"DSA problem bank not found at {missing_path}")

    monkeypatch.setattr(dsa_bank, "_connect", _raise_missing)
    app.dependency_overrides[get_db] = _override_db

    try:
        async with sf() as db:
            db.add(User(id=uid, username=f"dsa503_{uid.hex[:8]}", email=f"d_{uid.hex[:8]}@example.com"))
            await db.commit()

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
            headers=auth_headers(uid),
        ) as client:
            st = await client.get("/api/v1/arena/dsa/status")
            assert st.status_code == 200
            assert st.json()["available"] is False

            res = await client.get("/api/v1/arena/dsa/problems")
            assert res.status_code == 503
            assert res.json()["detail"]["code"] == "DSA_BANK_NOT_INSTALLED"
    finally:
        app.dependency_overrides.clear()
        async with sf() as db:
            await db.execute(delete(User).where(User.id == uid))
            await db.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_auth_impersonation_idor_demo_prod_block_and_login_throttle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify X-CodeMon-User rejection, cross-user 403 IDOR blocks, prod demo block, and 429 login throttle."""
    user_a = uuid.uuid4()
    user_b = uuid.uuid4()
    uname_a = f"sec_a_{user_a.hex[:8]}"
    uname_b = f"sec_b_{user_b.hex[:8]}"

    engine = create_async_engine(settings.DATABASE_URL)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    fake_redis = _InMemoryRedis()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with sf() as s:
            yield s

    async def _override_redis() -> AsyncGenerator[_InMemoryRedis, None]:
        yield fake_redis

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis] = _override_redis
    _memory_rate_buckets.clear()

    try:
        async with sf() as db:
            db.add(
                User(
                    id=user_a,
                    username=uname_a,
                    email=f"{uname_a}@example.com",
                    password_hash=hash_password("correct-horse-battery"),
                    is_guest=False,
                )
            )
            db.add(
                User(
                    id=user_b,
                    username=uname_b,
                    email=f"{uname_b}@example.com",
                    password_hash=hash_password("another-valid-pass"),
                    is_guest=False,
                )
            )
            existing_huzaifa = (
                await db.execute(select(User).where(User.username == "huzaifa"))
            ).scalar_one_or_none()
            if existing_huzaifa is None:
                db.add(
                    User(
                        id=uuid.uuid4(),
                        username="huzaifa",
                        email="huzaifa_demo_check@example.com",
                        password_hash=None,
                        is_guest=False,
                    )
                )
            await db.commit()
    except Exception:
        await engine.dispose()
        raise

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            # 1. X-CodeMon-User without token -> 401
            me_resp = await client.get("/api/v1/auth/me", headers={"X-CodeMon-User": "huzaifa"})
            assert me_resp.status_code == 401

            # 2. Cross-user skill-tree read -> 403
            tree_resp = await client.get(
                f"/api/v1/skill-tree/{user_b}",
                headers=auth_headers(user_a),
            )
            assert tree_resp.status_code == 403

            # 3. Cross-user workspace submit spoofing user_id -> 403
            sub_resp = await client.post(
                "/api/v1/workspace/submit",
                headers=auth_headers(user_a),
                json={
                    "user_id": str(user_b),
                    "concept_slug": "variables-control-flow",
                    "question_id": "any-q",
                    "language": "python",
                    "source_code": "print(1)",
                },
            )
            assert sub_resp.status_code == 403

            # 4. Passwordless demo login rejected in ENV=production -> 401
            monkeypatch.setattr(settings, "ENV", "production")
            demo_prod = await client.post("/api/v1/auth/login", json={"username": "huzaifa"})
            assert demo_prod.status_code == 401
            monkeypatch.setattr(settings, "ENV", "test")

            # 5. 10 failed logins -> 401, 11th -> 429
            for _ in range(10):
                fail_resp = await client.post(
                    "/api/v1/auth/login",
                    json={"username": uname_a, "password": "wrong-password-123"},
                )
                assert fail_resp.status_code == 401
            throttled = await client.post(
                "/api/v1/auth/login",
                json={"username": uname_a, "password": "wrong-password-123"},
            )
            assert throttled.status_code == 429
    finally:
        _memory_rate_buckets.clear()
        app.dependency_overrides.clear()
        async with sf() as db:
            await db.execute(delete(User).where(User.id.in_([user_a, user_b])))
            await db.execute(delete(User).where(User.email == "huzaifa_demo_check@example.com"))
            await db.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_daily_review_single_attempt_and_battle_draw_409() -> None:
    """Repeat daily review submit leaves mastery unchanged; double battle draw returns 409."""
    uid = uuid.uuid4()
    uname = f"rev_bat_{uid.hex[:8]}"
    concept_id = uuid.uuid4()
    concept_slug = f"sec-rev-{uid.hex[:8]}"
    review_id = f"rev-{uid.hex[:8]}"

    engine = create_async_engine(settings.DATABASE_URL)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    fake_redis = _InMemoryRedis()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        async with sf() as s:
            yield s

    async def _override_redis() -> AsyncGenerator[_InMemoryRedis, None]:
        yield fake_redis

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis] = _override_redis

    try:
        async with sf() as db:
            db.add(User(id=uid, username=uname, email=f"{uname}@example.com", unlock_all=True))
            db.add(
                ConceptNode(
                    id=concept_id,
                    slug=concept_slug,
                    title="Security Review Concept",
                    description="Test concept",
                    difficulty_tier=1,
                    concept_type="foundational_logic",
                )
            )
            await db.flush()
            db.add(
                LearnerBktState(
                    user_id=uid,
                    concept_node_id=concept_id,
                    p_mastery=0.6,
                    error_taxonomy_counts={},
                    last_practiced_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
                )
            )
            await db.commit()

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        await fake_redis.set(
            f"{DAILY_REVIEW_PREFIX}{uid}:{today}",
            json.dumps(
                [
                    {
                        "review_id": review_id,
                        "slot_index": 0,
                        "concept_slug": concept_slug,
                        "concept_title": "Security Review Concept",
                        "variant_kind": "fresh_input_predict",
                        "language": "python",
                        "code": "print(42)",
                        "stdin": "",
                        "prompt": "Predict stdout",
                        "expected_stdout": "42",
                        "explanation": "Prints 42",
                        "completed": False,
                    }
                ]
            ),
        )

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
            headers=auth_headers(uid),
        ) as client:
            first = await client.post(
                "/api/v1/review/submit",
                json={"review_id": review_id, "predicted_output": "42"},
            )
            assert first.status_code == 200
            assert first.json()["passed"] is True

            async with sf() as check_db:
                bkt_after_first = (
                    await check_db.execute(
                        select(LearnerBktState).where(
                            LearnerBktState.user_id == uid,
                            LearnerBktState.concept_node_id == concept_id,
                        )
                    )
                ).scalar_one()
                mastery_1 = float(bkt_after_first.p_mastery)
                ts_1 = bkt_after_first.last_practiced_at

            second = await client.post(
                "/api/v1/review/submit",
                json={"review_id": review_id, "predicted_output": "42"},
            )
            assert second.status_code == 200
            assert second.json()["completed_count"] == 1

            async with sf() as check_db:
                bkt_after_second = (
                    await check_db.execute(
                        select(LearnerBktState).where(
                            LearnerBktState.user_id == uid,
                            LearnerBktState.concept_node_id == concept_id,
                        )
                    )
                ).scalar_one()
                assert float(bkt_after_second.p_mastery) == mastery_1
                assert bkt_after_second.last_practiced_at == ts_1

            # Battle draw while challenge pending -> 409
            start_resp = await client.post(
                "/api/v1/battle/start",
                json={"user_id": str(uid), "boss_slug": "null-pointer-sentinel"},
            )
            assert start_resp.status_code == 200, start_resp.text
            battle_data = start_resp.json()
            battle_id = battle_data["battle_id"]
            card_slug = battle_data["deck"][0]["slug"]

            draw1 = await client.post(
                f"/api/v1/battle/{battle_id}/draw",
                json={"concept_slug": card_slug, "untimed": True},
            )
            assert draw1.status_code == 200

            draw2 = await client.post(
                f"/api/v1/battle/{battle_id}/draw",
                json={"concept_slug": card_slug, "untimed": True},
            )
            assert draw2.status_code == 409
    finally:
        app.dependency_overrides.clear()
        async with sf() as db:
            await db.execute(delete(ConceptNode).where(ConceptNode.id == concept_id))
            await db.execute(delete(User).where(User.id == uid))
            await db.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_cleanup_stale_guests_deletes_only_expired_guests() -> None:
    """Verify cleanup_stale_guests removes old anonymous guests while keeping fresh guests and registered accounts."""
    from datetime import timedelta
    from app.services.guest_cleanup import cleanup_stale_guests

    now = datetime.now(timezone.utc)
    stale_guest_id = uuid.uuid4()
    fresh_guest_id = uuid.uuid4()
    registered_id = uuid.uuid4()

    engine = create_async_engine(settings.DATABASE_URL)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sf() as db:
            db.add(
                User(
                    id=stale_guest_id,
                    username=f"stale_g_{stale_guest_id.hex[:8]}",
                    email=f"sg_{stale_guest_id.hex[:8]}@example.com",
                    is_guest=True,
                    created_at=now - timedelta(days=10),
                )
            )
            db.add(
                User(
                    id=fresh_guest_id,
                    username=f"fresh_g_{fresh_guest_id.hex[:8]}",
                    email=f"fg_{fresh_guest_id.hex[:8]}@example.com",
                    is_guest=True,
                    created_at=now - timedelta(hours=2),
                )
            )
            db.add(
                User(
                    id=registered_id,
                    username=f"reg_old_{registered_id.hex[:8]}",
                    email=f"ro_{registered_id.hex[:8]}@example.com",
                    is_guest=False,
                    created_at=now - timedelta(days=30),
                )
            )
            await db.commit()

        async with sf() as db:
            removed = await cleanup_stale_guests(db, max_age_hours=168, now=now)
            assert removed >= 1

        async with sf() as check_db:
            remaining = set(
                (
                    await check_db.execute(
                        select(User.id).where(User.id.in_([stale_guest_id, fresh_guest_id, registered_id]))
                    )
                )
                .scalars()
                .all()
            )
            assert stale_guest_id not in remaining
            assert fresh_guest_id in remaining
            assert registered_id in remaining
    finally:
        async with sf() as db:
            await db.execute(delete(User).where(User.id.in_([stale_guest_id, fresh_guest_id, registered_id])))
            await db.commit()
        await engine.dispose()

