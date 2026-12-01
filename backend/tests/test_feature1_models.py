from collections.abc import AsyncGenerator
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import settings
from app.models.cognitive import LearnerBktState
from app.models.concept import ConceptNode
from app.models.user import User
from app.services.bkt_engine import default_error_counts
from app.services.state_mapper import get_or_create_bkt_state


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provide an isolated AsyncSession wrapped in a rolled-back transaction."""
    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()
    await engine.dispose()


@pytest.mark.asyncio
async def test_lazy_create_bkt_state_for_new_user(db_session: AsyncSession) -> None:
    """get_or_create_bkt_state initializes p_mastery from ConceptNode.bkt_p_l0."""
    suffix = uuid.uuid4().hex[:8]
    user = User(
        username=f"test_user_{suffix}",
        email=f"test_{suffix}@codemon.dev",
    )
    concept = ConceptNode(
        slug=f"test-concept-{suffix}",
        title="Test Concept",
        description="Temporary test concept",
        difficulty_tier=1,
        bkt_p_l0=0.33,
    )
    db_session.add_all([user, concept])
    await db_session.flush()

    state = await get_or_create_bkt_state(db_session, user.id, concept)
    assert state.user_id == user.id
    assert state.concept_node_id == concept.id
    assert state.p_mastery == pytest.approx(0.33)
    assert state.error_taxonomy_counts == default_error_counts()


@pytest.mark.asyncio
async def test_mutable_dict_jsonb_persists_in_place_mutation(
    db_session: AsyncSession,
) -> None:
    """In-place mutation of error_taxonomy_counts persists across commit and reload."""
    suffix = uuid.uuid4().hex[:8]
    user = User(
        username=f"mut_user_{suffix}",
        email=f"mut_{suffix}@codemon.dev",
    )
    concept = ConceptNode(
        slug=f"mut-concept-{suffix}",
        title="Mutable Concept",
        description="Tests MutableDict JSONB tracking",
        difficulty_tier=2,
    )
    db_session.add_all([user, concept])
    await db_session.flush()

    state = await get_or_create_bkt_state(db_session, user.id, concept)
    state_id = state.id
    state.error_taxonomy_counts["null_deref"] += 1
    await db_session.commit()

    db_session.expire_all()
    reloaded = (
        await db_session.execute(
            select(LearnerBktState).where(LearnerBktState.id == state_id)
        )
    ).scalar_one()

    assert reloaded.error_taxonomy_counts["null_deref"] == 1
