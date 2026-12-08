"""Phase D3A tests: Daily 3-Question Decay Review Queue and Cohort Misconception Analytics."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace
import uuid

from httpx import ASGITransport, AsyncClient
import pytest

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.redis import get_redis
from app.main import app
from app.services.daily_review import DAILY_REVIEW_PREFIX, _utc_date_str


class _FakeAsyncRedis:
    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self._store[key] = value
        return True

    async def get(self, key: str) -> str | None:
        return self._store.get(key)


class _FakeScalars:
    def __init__(self, items: list) -> None:
        self._items = items

    def all(self) -> list:
        return list(self._items)


class _FakeResult:
    def __init__(self, items: list) -> None:
        self._items = items

    def scalars(self) -> _FakeScalars:
        return _FakeScalars(self._items)

    def scalar_one_or_none(self):
        return self._items[0] if self._items else None

    def scalar_one(self):
        return self._items[0]


class _FakeReviewDb:
    def __init__(self, concepts, bkt_rows, questions, attempt_qids=None) -> None:
        self.concepts = concepts
        self.bkt_rows = bkt_rows
        self.questions = questions
        self.attempt_qids = attempt_qids or []
        self.commits = 0

    async def execute(self, stmt):
        sql = str(stmt)
        if "INSERT INTO learner_bkt_states" in sql:
            return _FakeResult([])
        if "FROM concept_nodes" in sql:
            if "WHERE concept_nodes.slug" in sql:
                # Extract slug parameter if possible, else return first decayed concept
                params = stmt.compile().params
                slug_val = next(iter(params.values()), None)
                matched = [c for c in self.concepts if c.slug == slug_val]
                return _FakeResult(matched)
            return _FakeResult(self.concepts)
        if "FROM learner_bkt_states" in sql:
            params = stmt.compile().params
            cids = [v for k, v in params.items() if "concept_node_id" in k]
            if cids:
                return _FakeResult([b for b in self.bkt_rows if b.concept_node_id == cids[0]])
            return _FakeResult(self.bkt_rows)
        if "FROM questions" in sql:
            return _FakeResult(self.questions)
        if "FROM attempt_logs" in sql:
            return _FakeResult(self.attempt_qids)
        return _FakeResult([])

    async def commit(self) -> None:
        self.commits += 1


class _FakeCohortDb:
    def __init__(self, concepts, non_guest_user_ids, attempts) -> None:
        self.concepts = concepts
        self.non_guest_user_ids = non_guest_user_ids
        self.attempts = attempts

    async def execute(self, stmt):
        sql = str(stmt)
        if "FROM concept_nodes" in sql:
            return _FakeResult(self.concepts)
        if "FROM users" in sql:
            return _FakeResult(self.non_guest_user_ids)
        if "FROM attempt_logs" in sql:
            allowed = set(self.non_guest_user_ids)
            return _FakeResult([a for a in self.attempts if a.user_id in allowed])
        return _FakeResult([])


@pytest.mark.asyncio
async def test_daily_review_prioritizes_decayed_concepts_caches_and_recalibrates_on_submit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")
    now = datetime.now(timezone.utc)
    uid = uuid.uuid4()
    user_obj = SimpleNamespace(id=uid, username="reviewer", is_guest=False)

    c_fresh = SimpleNamespace(
        id=uuid.uuid4(),
        slug="variables-control-flow",
        title="Variables & Control Flow",
        difficulty_tier=1,
        mastery_threshold=0.80,
        bkt_p_l0=0.25,
    )
    c_decayed = SimpleNamespace(
        id=uuid.uuid4(),
        slug="recursion-base-cases",
        title="Recursion & Base Cases",
        difficulty_tier=2,
        mastery_threshold=0.80,
        bkt_p_l0=0.25,
    )
    c_mid = SimpleNamespace(
        id=uuid.uuid4(),
        slug="functions-call-stack",
        title="Functions & Call Stack",
        difficulty_tier=1,
        mastery_threshold=0.80,
        bkt_p_l0=0.25,
    )

    # c_decayed practiced 20 days ago -> needs_calibration=True -> MUST be slot 0!
    bkt_decayed = SimpleNamespace(
        user_id=uid,
        concept_node_id=c_decayed.id,
        p_mastery=0.84,
        valid_attempts_count=4,
        last_practiced_at=now - timedelta(days=20),
        card_league="bronze",
        arena_wins=0,
        arena_losses=0,
        arena_high_elo_wins=0,
    )
    bkt_fresh = SimpleNamespace(
        user_id=uid,
        concept_node_id=c_fresh.id,
        p_mastery=0.90,
        valid_attempts_count=4,
        last_practiced_at=now,
        card_league="bronze",
        arena_wins=0,
        arena_losses=0,
        arena_high_elo_wins=0,
    )
    bkt_mid = SimpleNamespace(
        user_id=uid,
        concept_node_id=c_mid.id,
        p_mastery=0.55,
        valid_attempts_count=2,
        last_practiced_at=now,
        card_league="unranked",
        arena_wins=0,
        arena_losses=0,
        arena_high_elo_wins=0,
    )

    q_decayed = SimpleNamespace(
        id="recursion-base-cases-q1",
        concept_node_id=c_decayed.id,
        title="Recursive Factorial",
        question_type="code",
        reference_solution_json={
            "python": "import sys\nn = int(sys.stdin.read().strip())\nr = 1\nfor i in range(2, n + 1): r *= i\nprint(r)\n"
        },
        test_cases_json=[{"stdin": "5\n", "expected_stdout": "120", "is_hidden": False}],
        time_limit_ms=1000,
        memory_limit_mb=128,
    )
    q_mid = SimpleNamespace(
        id="functions-call-stack-q1",
        concept_node_id=c_mid.id,
        title="Clamp Value Helper",
        question_type="code",
        reference_solution_json={
            "python": "import sys\nx, lo, hi = map(int, sys.stdin.read().split())\nprint(max(lo, min(hi, x)))\n"
        },
        test_cases_json=[{"stdin": "15 0 10\n", "expected_stdout": "10", "is_hidden": False}],
        time_limit_ms=1000,
        memory_limit_mb=128,
    )
    q_fresh = SimpleNamespace(
        id="variables-control-flow-q2",
        concept_node_id=c_fresh.id,
        title="Collatz Step Counter",
        question_type="code",
        reference_solution_json={
            "python": "import sys\nn = int(sys.stdin.read().strip())\ns = 0\nwhile n > 1:\n    n = n // 2 if n % 2 == 0 else 3 * n + 1\n    s += 1\nprint(s)\n"
        },
        test_cases_json=[{"stdin": "6\n", "expected_stdout": "8", "is_hidden": False}],
        time_limit_ms=1000,
        memory_limit_mb=128,
    )

    fake_db = _FakeReviewDb(
        concepts=[c_fresh, c_mid, c_decayed],
        bkt_rows=[bkt_fresh, bkt_mid, bkt_decayed],
        questions=[q_fresh, q_mid, q_decayed],
    )
    redis_fake = _FakeAsyncRedis()

    async def _override_db() -> AsyncGenerator[_FakeReviewDb, None]:
        yield fake_db

    async def _override_redis() -> AsyncGenerator[_FakeAsyncRedis, None]:
        yield redis_fake

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis] = _override_redis
    app.dependency_overrides[get_current_user] = lambda: user_obj

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            r1 = await client.get("/api/v1/review/daily")
            assert r1.status_code == 200, r1.text
            d1 = r1.json()
            assert d1["total_count"] == 3
            assert d1["completed_count"] == 0
            # Decayed concept MUST be prioritized first!
            assert d1["items"][0]["concept_slug"] == "recursion-base-cases"
            # Public payload MUST NOT leak expected_stdout
            assert "expected_stdout" not in d1["items"][0]

            # Reloading returns the exact same cached review IDs
            r2 = await client.get("/api/v1/review/daily")
            assert r2.status_code == 200
            assert [it["review_id"] for it in r2.json()["items"]] == [
                it["review_id"] for it in d1["items"]
            ]

            # Read ground-truth expected_stdout from Redis to test exact pass & wrong prediction
            cache_key = f"{DAILY_REVIEW_PREFIX}{uid}:{_utc_date_str()}"
            stored = json.loads(redis_fake._store[cache_key])
            slot0_expected = stored[0]["expected_stdout"]
            slot0_id = d1["items"][0]["review_id"]

            # Submit exact answer for decayed slot 0 -> passes, refreshes last_practiced_at, boosts mastery +0.04
            sub_ok = await client.post(
                "/api/v1/review/submit",
                json={"review_id": slot0_id, "predicted_output": slot0_expected},
            )
            assert sub_ok.status_code == 200, sub_ok.text
            ok_data = sub_ok.json()
            assert ok_data["passed"] is True
            assert ok_data["expected_stdout"] == slot0_expected
            assert ok_data["completed_count"] == 1
            assert ok_data["updated_effective_mastery"] == pytest.approx(0.88)
            assert (now - bkt_decayed.last_practiced_at).total_seconds() < 10

            # Submit wrong answer for slot 1 -> passed=False, still increments completed_count
            slot1_id = d1["items"][1]["review_id"]
            sub_bad = await client.post(
                "/api/v1/review/submit",
                json={"review_id": slot1_id, "predicted_output": "__definitely_wrong__"},
            )
            assert sub_bad.status_code == 200
            bad_data = sub_bad.json()
            assert bad_data["passed"] is False
            assert bad_data["completed_count"] == 2
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_cohort_misconceptions_aggregates_pitfalls_resolution_and_defense_rates() -> None:
    now = datetime.now(timezone.utc)
    u1, u2, u_guest = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    auth_user = SimpleNamespace(id=u1, username="instructor", is_guest=False)

    c_rec = SimpleNamespace(
        id=uuid.uuid4(),
        slug="recursion-base-cases",
        title="Recursion & Base Cases",
        difficulty_tier=2,
    )
    c_ptr = SimpleNamespace(
        id=uuid.uuid4(),
        slug="pointers-references",
        title="Pointers & References",
        difficulty_tier=2,
    )

    attempts = [
        # u1 hits factorial-base-case-returns-n twice, then passes with defense_passed=True
        SimpleNamespace(
            user_id=u1,
            concept_node_id=c_rec.id,
            question_id="recursion-base-cases-q1",
            passed=False,
            classified_error_tag="logic_mismatch",
            matched_pitfall_id="factorial-base-case-returns-n",
            defense_passed=None,
            created_at=now - timedelta(minutes=30),
        ),
        SimpleNamespace(
            user_id=u1,
            concept_node_id=c_rec.id,
            question_id="recursion-base-cases-q1",
            passed=False,
            classified_error_tag="logic_mismatch",
            matched_pitfall_id="factorial-base-case-returns-n",
            defense_passed=None,
            created_at=now - timedelta(minutes=20),
        ),
        SimpleNamespace(
            user_id=u1,
            concept_node_id=c_rec.id,
            question_id="recursion-base-cases-q1",
            passed=True,
            classified_error_tag=None,
            matched_pitfall_id=None,
            defense_passed=True,
            created_at=now - timedelta(minutes=10),
        ),
        # u2 hits factorial-base-case-returns-n once and never passes; passes pointer q2 with defense_passed=False
        SimpleNamespace(
            user_id=u2,
            concept_node_id=c_rec.id,
            question_id="recursion-base-cases-q1",
            passed=False,
            classified_error_tag="logic_mismatch",
            matched_pitfall_id="factorial-base-case-returns-n",
            defense_passed=None,
            created_at=now - timedelta(minutes=15),
        ),
        SimpleNamespace(
            user_id=u2,
            concept_node_id=c_ptr.id,
            question_id="pointers-references-q2",
            passed=True,
            classified_error_tag=None,
            matched_pitfall_id=None,
            defense_passed=False,
            created_at=now - timedelta(minutes=5),
        ),
        # Guest attempt MUST be excluded from cohort aggregation
        SimpleNamespace(
            user_id=u_guest,
            concept_node_id=c_rec.id,
            question_id="recursion-base-cases-q1",
            passed=False,
            classified_error_tag="logic_mismatch",
            matched_pitfall_id="factorial-base-case-returns-n",
            defense_passed=False,
            created_at=now - timedelta(minutes=2),
        ),
    ]

    fake_db = _FakeCohortDb(
        concepts=[c_rec, c_ptr],
        non_guest_user_ids=[u1, u2],
        attempts=attempts,
    )

    async def _override_db() -> AsyncGenerator[_FakeCohortDb, None]:
        yield fake_db

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = lambda: auth_user

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            resp = await client.get("/api/v1/analytics/misconceptions")
            assert resp.status_code == 200, resp.text
            data = resp.json()

            assert data["active_learners_count"] == 2
            assert data["total_diagnosed_attempts"] == 3
            assert data["overall_defense_pass_rate"] == pytest.approx(0.5)

            assert len(data["top_misconceptions"]) == 1
            top = data["top_misconceptions"][0]
            assert top["pitfall_id"] == "factorial-base-case-returns-n"
            assert top["hit_count"] == 3
            assert top["affected_learners"] == 2
            # 1 of 2 affected learners (u1) subsequently passed -> 0.5
            assert top["subsequent_mastery_rate"] == pytest.approx(0.5)

            rec_friction = next(
                f for f in data["concept_friction"] if f["concept_slug"] == "recursion-base-cases"
            )
            assert rec_friction["avg_attempts_before_pass"] == pytest.approx(3.0)
            assert rec_friction["dominant_error_tag"] == "logic_mismatch"
            assert rec_friction["defense_pass_rate"] == pytest.approx(1.0)
    finally:
        app.dependency_overrides.clear()
