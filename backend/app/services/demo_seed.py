"""Idempotent 6-demo-user seeder, safe schema migration, and Huzaifa full-unlock helper."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import (
    LearnerBktState,
    LearnerDoubt,
    UserSkillState,
)
from app.models.concept import ConceptNode
from app.models.user import User
from app.services.bkt_engine import default_error_counts
from app.services.memory_service import ensure_initial_user_memory


@dataclass(frozen=True, slots=True)
class DemoUserSpec:
    username: str
    display_name: str
    email: str
    tagline: str
    unlock_all: bool
    default_language: str
    elo_rating: int
    xp: int
    streak_days: int
    mentor_persona: str


DEMO_ACCOUNTS: tuple[DemoUserSpec, ...] = (
    DemoUserSpec(
        username="huzaifa",
        display_name="Huzaifa",
        email="huzaifa@codemon.dev",
        tagline="All-access tester with every curriculum concept unlocked in C++17.",
        unlock_all=True,
        default_language="cpp",
        elo_rating=1420,
        xp=3250,
        streak_days=14,
        mentor_persona="study_buddy",
    ),
    DemoUserSpec(
        username="aarav",
        display_name="Aarav Mehta",
        email="aarav@codemon.dev",
        tagline="Beginner C++ learner building confidence on loops & functions.",
        unlock_all=False,
        default_language="cpp",
        elo_rating=980,
        xp=420,
        streak_days=3,
        mentor_persona="study_buddy",
    ),
    DemoUserSpec(
        username="meera",
        display_name="Meera Kulkarni",
        email="meera@codemon.dev",
        tagline="Intermediate DSA learner strong on arrays, hashing & two pointers.",
        unlock_all=False,
        default_language="cpp",
        elo_rating=1240,
        xp=1680,
        streak_days=7,
        mentor_persona="oversmart_rival",
    ),
    DemoUserSpec(
        username="rohan",
        display_name="Rohan Deshmukh",
        email="rohan@codemon.dev",
        tagline="Systems & pointers learner hardening memory safety checks.",
        unlock_all=False,
        default_language="cpp",
        elo_rating=1160,
        xp=1340,
        streak_days=5,
        mentor_persona="systems_architect",
    ),
    DemoUserSpec(
        username="ananya",
        display_name="Ananya Joshi",
        email="ananya@codemon.dev",
        tagline="Competitive programmer tackling Graphs, DP & Priority Queues.",
        unlock_all=False,
        default_language="cpp",
        elo_rating=1680,
        xp=4820,
        streak_days=21,
        mentor_persona="oversmart_rival",
    ),
    DemoUserSpec(
        username="kabir",
        display_name="Kabir Nair",
        email="kabir@codemon.dev",
        tagline="Returning learner catching up on overdue FSRS review concepts.",
        unlock_all=False,
        default_language="cpp",
        elo_rating=1120,
        xp=1190,
        streak_days=2,
        mentor_persona="storyteller_prof",
    ),
)

DEMO_USERNAMES: frozenset[str] = frozenset(spec.username for spec in DEMO_ACCOUNTS)

_USER_DDL_PG: tuple[str, ...] = (
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255)",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS display_name VARCHAR(80) NOT NULL DEFAULT ''",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS tagline VARCHAR(240) NOT NULL DEFAULT ''",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS unlock_all BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS default_language VARCHAR(16) NOT NULL DEFAULT 'cpp'",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS xp INTEGER NOT NULL DEFAULT 0",
    """
    CREATE TABLE IF NOT EXISTS user_memory_items (
        id UUID PRIMARY KEY,
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        category VARCHAR(32) NOT NULL,
        content TEXT NOT NULL,
        source VARCHAR(64) NOT NULL DEFAULT 'telemetry_summary',
        updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_user_memory_items_user_id ON user_memory_items(user_id)",
)


async def ensure_auth_and_memory_schema(db: AsyncSession) -> None:
    """Safely ensure Postgres user/memory columns and table exist before queries."""
    bind = db.get_bind()
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect_name == "postgresql":
        for stmt in _USER_DDL_PG:
            await db.execute(text(stmt))
        await db.commit()


async def ensure_huzaifa_full_unlock(
    db: AsyncSession,
    huzaifa: User,
) -> None:
    """Guarantee Huzaifa has unlock_all=True and populated BKT rows for every curriculum concept."""
    if not huzaifa.unlock_all:
        huzaifa.unlock_all = True
    if not huzaifa.display_name:
        huzaifa.display_name = "Huzaifa"
    if not huzaifa.tagline:
        huzaifa.tagline = "All-access tester with every curriculum concept unlocked in C++17."
    if not huzaifa.default_language:
        huzaifa.default_language = "cpp"

    concepts = list(
        (
            await db.execute(
                select(ConceptNode).order_by(
                    ConceptNode.difficulty_tier.asc(), ConceptNode.slug.asc()
                )
            )
        )
        .scalars()
        .all()
    )
    existing_ids = set(
        (
            await db.execute(
                select(LearnerBktState.concept_node_id).where(
                    LearnerBktState.user_id == huzaifa.id
                )
            )
        )
        .scalars()
        .all()
    )

    now = datetime.now(timezone.utc)
    varied_mastery = (0.93, 0.88, 0.84, 0.79, 0.73, 0.66, 0.58, 0.52, 0.46)
    for idx, concept in enumerate(concepts):
        if concept.id in existing_ids:
            continue
        p = varied_mastery[idx % len(varied_mastery)]
        league = "gold" if p >= 0.88 else ("silver" if p >= 0.75 else "bronze")
        db.add(
            LearnerBktState(
                user_id=huzaifa.id,
                concept_node_id=concept.id,
                p_mastery=p,
                error_taxonomy_counts=default_error_counts(),
                consecutive_failures=0,
                valid_attempts_count=3 if p >= 0.85 else (2 if p >= 0.65 else 1),
                preferred_pedagogy="step_trace",
                card_league=league,
                last_practiced_at=now - timedelta(days=idx % 5),
            )
        )
    await db.flush()


async def _seed_persona_bkt_and_telemetry(
    db: AsyncSession,
    spec: DemoUserSpec,
    user: User,
    concepts_by_slug: dict[str, ConceptNode],
) -> None:
    existing_count = int(
        (
            await db.execute(
                select(func.count(LearnerBktState.id)).where(
                    LearnerBktState.user_id == user.id
                )
            )
        ).scalar_one()
        or 0
    )
    if existing_count > 0:
        return

    now = datetime.now(timezone.utc)

    def _add(
        slug: str,
        p: float,
        *,
        valid: int = 1,
        fails: int = 0,
        err_counts: dict[str, int] | None = None,
        last_tag: str | None = None,
        pedagogy: str = "step_trace",
        days_ago: int = 1,
        league: str = "bronze",
    ) -> None:
        c = concepts_by_slug.get(slug)
        if c is None:
            return
        counts = default_error_counts()
        if err_counts:
            counts.update(err_counts)
        db.add(
            LearnerBktState(
                user_id=user.id,
                concept_node_id=c.id,
                p_mastery=p,
                error_taxonomy_counts=counts,
                consecutive_failures=fails,
                valid_attempts_count=valid,
                preferred_pedagogy=pedagogy,
                last_error_tag=last_tag,
                card_league=league,
                last_practiced_at=now - timedelta(days=days_ago),
            )
        )

    if spec.username == "aarav":
        _add(
            "variables-control-flow",
            0.74,
            valid=3,
            err_counts={"recursion_or_loop": 2},
            last_tag="recursion_or_loop",
            days_ago=1,
            league="bronze",
        )
        _add(
            "functions-call-stack",
            0.41,
            valid=1,
            fails=1,
            err_counts={"type_or_symbol": 1},
            last_tag="type_or_symbol",
            days_ago=0,
        )
    elif spec.username == "meera":
        for slug, p, lg in (
            ("variables-control-flow", 0.94, "silver"),
            ("functions-call-stack", 0.90, "silver"),
            ("arrays-memory-layout", 0.89, "silver"),
            ("hash-maps-and-sets", 0.87, "gold"),
            ("two-pointers-sliding-window", 0.82, "silver"),
            ("binary-search", 0.78, "bronze"),
            ("recursion-base-cases", 0.62, "bronze"),
        ):
            _add(slug, p, valid=4, pedagogy="socratic_hint", days_ago=1, league=lg)
    elif spec.username == "rohan":
        for slug, p in (
            ("variables-control-flow", 0.91),
            ("functions-call-stack", 0.86),
            ("arrays-memory-layout", 0.85),
        ):
            _add(slug, p, valid=3, days_ago=2, league="silver")
        _add(
            "pointers-references",
            0.54,
            valid=1,
            fails=2,
            err_counts={"null_deref": 3, "out_of_bounds": 2},
            last_tag="null_deref",
            days_ago=0,
        )
        _add(
            "singly-linked-lists",
            0.48,
            valid=1,
            fails=1,
            err_counts={"null_deref": 2},
            last_tag="null_deref",
            days_ago=0,
        )
        c_ptr = concepts_by_slug.get("pointers-references")
        if c_ptr is not None:
            db.add(
                LearnerDoubt(
                    user_id=user.id,
                    concept_node_id=c_ptr.id,
                    doubt_tag="null_ptr_guard",
                    summary="How to check node != nullptr safely before reading node->next in C++17.",
                    linked_error_tag="null_deref",
                    status="open",
                )
            )
    elif spec.username == "ananya":
        advanced = (
            ("variables-control-flow", 0.97, "gold"),
            ("functions-call-stack", 0.96, "gold"),
            ("arrays-memory-layout", 0.95, "gold"),
            ("pointers-references", 0.92, "gold"),
            ("recursion-base-cases", 0.93, "gold"),
            ("binary-search", 0.94, "gold"),
            ("two-pointers-sliding-window", 0.91, "gold"),
            ("hash-maps-and-sets", 0.94, "gold"),
            ("sorting-algorithms", 0.92, "gold"),
            ("stacks", 0.89, "silver"),
            ("queues-and-deques", 0.88, "silver"),
            ("binary-trees", 0.87, "silver"),
            ("graphs-bfs-dfs", 0.86, "silver"),
            ("heaps-and-priority-queues", 0.84, "silver"),
            ("dynamic-programming", 0.79, "silver"),
        )
        for slug, p, lg in advanced:
            _add(slug, p, valid=6, pedagogy="analogy_first", days_ago=1, league=lg)
    elif spec.username == "kabir":
        stale = (
            ("variables-control-flow", 0.88, 16, "silver"),
            ("arrays-memory-layout", 0.86, 18, "silver"),
            ("pointers-references", 0.81, 21, "bronze"),
            ("recursion-base-cases", 0.78, 15, "bronze"),
            ("binary-trees", 0.72, 19, "bronze"),
        )
        for slug, p, days_old, lg in stale:
            _add(slug, p, valid=3, days_ago=days_old, league=lg)
            c = concepts_by_slug.get(slug)
            if c is not None:
                db.add(
                    UserSkillState(
                        user_id=user.id,
                        concept_slug=c.slug,
                        skill_tag=f"{c.slug}:invariant",
                        attempts=3,
                        clean_passes=2,
                        classification="rusty",
                        fsrs_stability=1.2,
                        fsrs_difficulty=5.0,
                        fsrs_lapses=1,
                        last_practiced_at=now - timedelta(days=days_old),
                        next_review_at=now - timedelta(days=days_old - 3),
                    )
                )


async def ensure_demo_users_seeded(db: AsyncSession) -> list[User]:
    """Ensure the 6 demo users, Huzaifa full-unlock state, and AI memory items exist."""
    await ensure_auth_and_memory_schema(db)

    # Normalize any legacy pedagogy strings stored in older BKT rows
    for old_val, new_val in (
        ("step_by_step_trace", "step_trace"),
        ("visual_trace", "step_trace"),
        ("socratic_questioning", "socratic_hint"),
        ("socratic_guided", "socratic_hint"),
        ("direct_fix_nudge", "analogy_first"),
    ):
        await db.execute(
            text(
                "UPDATE learner_bkt_states SET preferred_pedagogy = :new_val "
                "WHERE preferred_pedagogy = :old_val"
            ),
            {"new_val": new_val, "old_val": old_val},
        )

    concepts = list((await db.execute(select(ConceptNode))).scalars().all())
    concepts_by_slug = {c.slug: c for c in concepts}

    users_out: list[User] = []
    for spec in DEMO_ACCOUNTS:
        user = (
            await db.execute(
                select(User).where(func.lower(User.username) == spec.username.lower())
            )
        ).scalar_one_or_none()
        if user is None:
            user = User(
                username=spec.username,
                display_name=spec.display_name,
                email=spec.email,
                tagline=spec.tagline,
                password_hash=None,
                is_guest=False,
                unlock_all=spec.unlock_all,
                default_language=spec.default_language,
                elo_rating=spec.elo_rating,
                xp=spec.xp,
                streak_days=spec.streak_days,
                mentor_persona=spec.mentor_persona,
            )
            db.add(user)
            await db.flush()
        else:
            if not user.display_name:
                user.display_name = spec.display_name
            if not user.tagline:
                user.tagline = spec.tagline
            if spec.unlock_all and not user.unlock_all:
                user.unlock_all = True
            if not user.default_language:
                user.default_language = spec.default_language
            if int(user.xp or 0) == 0 and spec.xp > 0:
                user.xp = spec.xp

        if spec.unlock_all:
            await ensure_huzaifa_full_unlock(db, user)
        else:
            await _seed_persona_bkt_and_telemetry(db, spec, user, concepts_by_slug)

        await ensure_initial_user_memory(db, user)
        users_out.append(user)

    await db.commit()
    return users_out
