import shutil
import uuid

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.v1 import workspace as workspace_api
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from app.models.cognitive import LearnerBktState, WorkspaceProcessEvent
from app.models.concept import ConceptNode
from app.models.user import User
from app.services.sandbox_runner import trace_code
from app.services.trace_checkpoint import _MEMORY_CKPT_STORE, _MEMORY_CONSUMED_IDS
from tests.conftest import auth_headers

needs_gcc = pytest.mark.skipif(shutil.which("gcc") is None, reason="gcc not on PATH")


class _OfflineRedis:
    def pipeline(self, transaction: bool = True):
        raise ConnectionError("offline")

    async def getdel(self, key: str):
        raise ConnectionError("offline")


def _var(step, name):
    for fr in step.frames:
        for v in fr.variables:
            if v.name == name:
                return v
    return None


@pytest.fixture(autouse=True)
def _local_trace_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SANDBOX_MODE", "mock")


@needs_gcc
@pytest.mark.asyncio
async def test_ast_c17_struct_heap_graph_and_for_scope() -> None:
    """tree-sitter-c traces struct fields, for-scoped vars, and stack->heap->heap pointer links."""
    code = """#include <stdio.h>
#include <stdlib.h>

struct Node {
    int val;
    struct Node *next;
};

int main(void) {
    struct Node *a = malloc(sizeof(struct Node));
    struct Node *b = malloc(sizeof(struct Node));
    a->val = 10;
    b->val = 20;
    a->next = b;
    b->next = NULL;
    int sum = 0;
    for (int i = 0; i < 2; i++) {
        sum += i;
    }
    free(b);
    free(a);
    return 0;
}
"""
    res = await trace_code("c", code, max_steps=30)
    assert res.status == "ok", res.error_message
    assert res.leaked_bytes == 0
    assert res.heap_error is None

    # Find step after `a->next = b;` (line 14)
    step_linked = next(s for s in res.steps if s.line == 14)
    a_var = _var(step_linked, "a")
    b_var = _var(step_linked, "b")
    assert a_var is not None and b_var is not None
    assert a_var.points_to is not None and a_var.points_to.startswith("0x")
    assert b_var.points_to is not None and b_var.points_to.startswith("0x")

    # Stack->heap and heap->heap pointer links + struct fields
    block_by_addr = {blk.address: blk for blk in step_linked.heap_blocks}
    assert a_var.points_to in block_by_addr
    assert b_var.points_to in block_by_addr
    blk_a = block_by_addr[a_var.points_to]
    assert blk_a.type_label == "struct Node"
    fields_a = {f.name: f for f in blk_a.fields}
    assert fields_a["val"].value == "10"
    assert fields_a["next"].points_to == b_var.points_to

    # For-loop scoped variable `i` appears inside loop and is popped after loop
    step_in_loop = next(s for s in res.steps if s.line == 18)
    assert _var(step_in_loop, "i") is not None
    step_after_loop = next(s for s in res.steps if s.line == 20)
    assert _var(step_after_loop, "i") is None


@needs_gcc
@pytest.mark.asyncio
async def test_c17_heap_leak_and_double_free_detection() -> None:
    """Unfreed malloc reports leaked_bytes > 0; double free reports heap_error='double_free'."""
    leak_code = """#include <stdlib.h>
int main(void) {
    int *arr = malloc(4 * sizeof(int));
    arr[0] = 7;
    return 0;
}
"""
    leak_res = await trace_code("c", leak_code, max_steps=20)
    assert leak_res.status == "ok", leak_res.error_message
    assert leak_res.leaked_bytes >= 16
    assert leak_res.heap_error is None
    assert leak_res.steps[-1].heap_blocks
    assert leak_res.steps[-1].heap_blocks[0].leaked is True

    df_code = """#include <stdlib.h>
int main(void) {
    int *p = malloc(sizeof(int));
    *p = 5;
    free(p);
    free(p);
    return 0;
}
"""
    df_res = await trace_code("c", df_code, max_steps=20)
    assert df_res.status == "ok", df_res.error_message
    assert df_res.heap_error == "double_free"


@pytest.mark.asyncio
async def test_predict_before_step_checkpoints_verify_and_block_replay() -> None:
    """Trace emits checkpoints without expected_answer; /trace/predict verifies once and updates BKT."""
    base, _, _ = settings.DATABASE_URL.rpartition("/")
    engine = create_async_engine(f"{base}/codemon_test", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    user_id = uuid.uuid4()
    concept_id = uuid.uuid4()
    async with session_factory() as db:
        db.add(User(id=user_id, username="predict_tester", email="pred@test.dev"))
        db.add(
            ConceptNode(
                id=concept_id,
                slug="pointers-references",
                title="Pointers & References",
                description="Test concept",
                difficulty_tier=2,
                concept_type="memory_and_pointers",
            )
        )
        await db.commit()

    async def override_get_db():
        async with session_factory() as session:
            yield session

    async def override_get_redis():
        yield _OfflineRedis()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis
    workspace_api._memory_rate_buckets.clear()
    _MEMORY_CKPT_STORE.clear()
    _MEMORY_CONSUMED_IDS.clear()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=auth_headers(user_id),
        ) as client:
            trace_resp = await client.post(
                "/api/v1/workspace/trace",
                json={
                    "concept_slug": "pointers-references",
                    "language": "python",
                    "code": "x = 10\nx = 42\nx = 99\n",
                    "user_id": str(user_id),
                },
            )
            assert trace_resp.status_code == 200
            tdata = trace_resp.json()
            ckpts = tdata["checkpoints"]
            assert len(ckpts) >= 2
            for ck in ckpts:
                assert "expected_answer" not in ck
                assert len(ck["options"]) == 4

            # Answer checkpoint 0 correctly (x becomes 42 at line 2)
            ck0 = ckpts[0]
            assert "42" in ck0["options"]
            p1 = await client.post(
                "/api/v1/workspace/trace/predict",
                json={
                    "checkpoint_id": ck0["checkpoint_id"],
                    "selected_answer": "42",
                    "user_id": str(user_id),
                    "concept_slug": "pointers-references",
                },
            )
            assert p1.status_code == 200
            d1 = p1.json()
            assert d1["correct"] is True
            assert d1["expected_answer"] == "42"
            assert d1["trace_predictions_passed"] == 1
            assert d1["trace_predictions_total"] == 1
            assert d1["effective_mastery"] > 0.15

            # Replaying same checkpoint_id is rejected with 409 Conflict
            replay = await client.post(
                "/api/v1/workspace/trace/predict",
                json={
                    "checkpoint_id": ck0["checkpoint_id"],
                    "selected_answer": "42",
                    "user_id": str(user_id),
                    "concept_slug": "pointers-references",
                },
            )
            assert replay.status_code == 409

            # Answer checkpoint 1 wrongly (pick a distractor != "99")
            ck1 = ckpts[1]
            wrong_choice = next(opt for opt in ck1["options"] if opt != "99")
            p2 = await client.post(
                "/api/v1/workspace/trace/predict",
                json={
                    "checkpoint_id": ck1["checkpoint_id"],
                    "selected_answer": wrong_choice,
                    "user_id": str(user_id),
                    "concept_slug": "pointers-references",
                },
            )
            assert p2.status_code == 200
            d2 = p2.json()
            assert d2["correct"] is False
            assert d2["expected_answer"] == "99"
            assert d2["trace_predictions_passed"] == 1
            assert d2["trace_predictions_total"] == 2

        async with session_factory() as db:
            bkt = (
                await db.execute(
                    select(LearnerBktState).where(LearnerBktState.user_id == user_id)
                )
            ).scalar_one()
            assert bkt.trace_predictions_passed == 1
            assert bkt.trace_predictions_total == 2

            events = (
                await db.execute(
                    select(WorkspaceProcessEvent).where(
                        WorkspaceProcessEvent.user_id == user_id,
                        WorkspaceProcessEvent.event_type == "predict",
                    )
                )
            ).scalars().all()
            assert len(events) == 2
    finally:
        app.dependency_overrides.clear()
        workspace_api._memory_rate_buckets.clear()
        await engine.dispose()
