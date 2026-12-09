"""Reusable authentication and server-side Skill Tree DAG enforcement dependencies."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import cast
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import SESSION_COOKIE_NAME, decode_access_token
from app.models.cognitive import AttemptLog, LearnerBktState
from app.models.concept import ConceptNode, PrerequisiteEdge
from app.models.user import User
from app.services.bkt_engine import compute_effective_mastery
from app.services.domain_types import (
    ComputedSkillNode,
    ConceptType,
    PedagogyStrategy,
    SkillEdgeInput,
    SkillNodeInput,
    normalize_pedagogy_strategy,
)
from app.services.skill_tree_engine import compute_skill_tree


def extract_bearer_or_cookie_token(request: Request) -> str | None:
    auth_header = request.headers.get("authorization") or ""
    if auth_header.lower().startswith("bearer "):
        tok = auth_header[7:].strip()
        if tok:
            return tok
    cookie_tok = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_tok:
        return cookie_tok.strip()
    return None


async def _resolve_user_from_token(db: AsyncSession, token: str) -> User:
    claims = decode_access_token(token)
    if claims is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        )
    try:
        user_id = UUID(str(claims["sub"]))
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication subject",
        ) from exc
    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists",
        )
    return user


async def require_authenticated_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    """Strict dependency requiring a valid Bearer token or session cookie."""
    token = extract_bearer_or_cookie_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return await _resolve_user_from_token(db, token)


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Resolve active user from X-CodeMon-User header, Bearer/cookie token, or local default."""
    header_username = request.headers.get("x-codemon-user")
    if header_username and header_username.strip():
        target = header_username.strip().lower()
        user = (
            await db.execute(
                select(User).where(func.lower(User.username) == target)
            )
        ).scalar_one_or_none()
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Unknown learner '{header_username.strip()}'",
            )
        return user

    token = extract_bearer_or_cookie_token(request)
    if token:
        return await _resolve_user_from_token(db, token)

    if settings.ENV == "production":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required in production",
        )

    huzaifa = (
        await db.execute(select(User).where(User.username == "huzaifa"))
    ).scalar_one_or_none()
    if huzaifa is not None:
        return huzaifa

    return (
        await db.execute(select(User).where(User.username == "huzefa"))
    ).scalar_one_or_none()


async def compute_user_skill_tree_snapshot(
    db: AsyncSession,
    user_id: UUID | None,
) -> tuple[list[ComputedSkillNode], list[PrerequisiteEdge], dict[str, int]]:
    """Compute live SkillTree nodes, edges, and per-concept failed attempt counts for a learner."""
    concepts = (
        await db.execute(
            select(ConceptNode).order_by(
                ConceptNode.difficulty_tier.asc(), ConceptNode.slug.asc()
            )
        )
    ).scalars().all()
    edges = list((await db.execute(select(PrerequisiteEdge))).scalars().all())

    bkt_by_concept: dict[UUID, LearnerBktState] = {}
    failed_counts_by_id: dict[str, int] = {}
    user_unlock_all = False
    if user_id is not None:
        user_unlock_all = bool(
            (
                await db.execute(select(User.unlock_all).where(User.id == user_id))
            ).scalar_one_or_none()
        )
        bkt_states = (
            await db.execute(
                select(LearnerBktState).where(LearnerBktState.user_id == user_id)
            )
        ).scalars().all()
        bkt_by_concept = {s.concept_node_id: s for s in bkt_states}

        fail_rows = (
            await db.execute(
                select(AttemptLog.concept_node_id, func.count(AttemptLog.id))
                .where(
                    AttemptLog.user_id == user_id,
                    AttemptLog.passed.is_(False),
                )
                .group_by(AttemptLog.concept_node_id)
            )
        ).all()
        failed_counts_by_id = {str(cid): int(cnt) for cid, cnt in fail_rows}

    now = datetime.now(timezone.utc)
    node_inputs: list[SkillNodeInput] = []
    for concept in concepts:
        state = bkt_by_concept.get(concept.id)
        raw_mastery = (
            float(state.p_mastery)
            if state is not None
            else float(concept.bkt_p_l0)
        )
        last_practiced = state.last_practiced_at if state is not None else None
        effective_mastery = compute_effective_mastery(
            raw_mastery, last_practiced, now=now
        )
        days_since: int | None = None
        if last_practiced is not None:
            practiced_utc = (
                last_practiced
                if last_practiced.tzinfo is not None
                else last_practiced.replace(tzinfo=timezone.utc)
            )
            days_since = max(0, int((now - practiced_utc).total_seconds() // 86400))

        node_inputs.append(
            SkillNodeInput(
                id=str(concept.id),
                slug=concept.slug,
                title=concept.title,
                description=concept.description,
                concept_type=cast(ConceptType, concept.concept_type),
                difficulty_tier=concept.difficulty_tier,
                mastery_threshold=float(concept.mastery_threshold),
                p_mastery=effective_mastery,
                raw_mastery=raw_mastery,
                effective_mastery=effective_mastery,
                valid_attempts_count=(
                    int(state.valid_attempts_count) if state is not None else 0
                ),
                transfer_passes_count=(
                    int(state.transfer_passes_count) if state is not None else 0
                ),
                days_since_last_practice=days_since,
                card_league=(
                    str(getattr(state, "card_league", "unranked") or "unranked")
                    if state is not None
                    else "unranked"
                ),
                arena_wins=(
                    int(getattr(state, "arena_wins", 0) or 0)
                    if state is not None
                    else 0
                ),
                arena_losses=(
                    int(getattr(state, "arena_losses", 0) or 0)
                    if state is not None
                    else 0
                ),
                arena_high_elo_wins=(
                    int(getattr(state, "arena_high_elo_wins", 0) or 0)
                    if state is not None
                    else 0
                ),
                bonus_logic=(
                    int(getattr(state, "bonus_logic", 0) or 0)
                    if state is not None
                    else 0
                ),
                bonus_efficiency=(
                    int(getattr(state, "bonus_efficiency", 0) or 0)
                    if state is not None
                    else 0
                ),
                bonus_memory=(
                    int(getattr(state, "bonus_memory", 0) or 0)
                    if state is not None
                    else 0
                ),
                bonus_debugging=(
                    int(getattr(state, "bonus_debugging", 0) or 0)
                    if state is not None
                    else 0
                ),
                preferred_pedagogy=(
                    normalize_pedagogy_strategy(state.preferred_pedagogy)
                    if state is not None
                    else "analogy_first"
                ),
            )
        )

    edge_inputs = [
        SkillEdgeInput(
            parent_node_id=str(e.parent_node_id),
            child_node_id=str(e.child_node_id),
        )
        for e in edges
    ]
    computed = compute_skill_tree(
        node_inputs,
        edge_inputs,
        unlock_all=bool(settings.CODEMON_UNLOCK_ALL_NODES or user_unlock_all),
    )
    return computed, edges, failed_counts_by_id


async def verify_concept_unlocked(
    db: AsyncSession,
    *,
    user_id: UUID | None,
    concept_slug: str,
) -> list[ComputedSkillNode]:
    """Enforce server-side Skill Tree prerequisite DAG; raise 403 CONCEPT_LOCKED if locked."""
    if settings.CODEMON_UNLOCK_ALL_NODES:
        return []
    if user_id is not None:
        user_unlock_all = bool(
            (
                await db.execute(select(User.unlock_all).where(User.id == user_id))
            ).scalar_one_or_none()
        )
        if user_unlock_all:
            return []

    computed, _, _ = await compute_user_skill_tree_snapshot(db, user_id)
    by_slug = {n.slug: n for n in computed}
    by_id = {n.id: n for n in computed}
    target = by_slug.get(concept_slug)
    if target is None or target.status != "LOCKED":
        return computed

    missing_prereqs = [
        {
            "slug": by_id[pid].slug,
            "title": by_id[pid].title,
            "effective_mastery": round(by_id[pid].effective_mastery, 4),
        }
        for pid in target.prerequisite_ids
        if pid in by_id and by_id[pid].status != "MASTERED"
    ]
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "code": "CONCEPT_LOCKED",
            "concept_slug": concept_slug,
            "message": "Complete prerequisite concepts or pass Diagnostic Test-Out first.",
            "missing_prerequisites": missing_prereqs,
        },
    )
