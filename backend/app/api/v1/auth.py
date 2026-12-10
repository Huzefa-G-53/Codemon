"""Multi-user authentication & 1-click isolated guest sandbox endpoints."""

from __future__ import annotations

import re
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, field_validator
import redis.asyncio as aioredis
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import compute_user_skill_tree_snapshot, get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import (
    check_login_throttle,
    clear_sliding_window,
    login_throttle_key,
    rate_limit_guest_creation,
    record_sliding_window_hit,
)
from app.core.redis import get_redis
from app.core.security import (
    SESSION_COOKIE_NAME,
    create_access_token,
    hash_password,
    verify_password,
)
from app.models.cognitive import LearnerBktState
from app.models.concept import ConceptNode
from app.models.user import User
from app.services.bkt_engine import default_error_counts
from app.services.demo_seed import (
    DEMO_ACCOUNTS,
    DEMO_USERNAMES,
    ensure_demo_users_seeded,
    ensure_huzaifa_full_unlock,
)
from app.services.domain_types import PersonaId

auth_router = APIRouter(prefix="/auth", tags=["auth"])


class AuthUserDTO(BaseModel):
    id: UUID
    username: str
    display_name: str = ""
    tagline: str = ""
    email: str
    is_guest: bool = False
    unlock_all: bool = False
    default_language: str = "cpp"
    elo_rating: int = 1000
    xp: int = 0
    streak_days: int = 0
    mentor_persona: PersonaId = "study_buddy"


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    session_user: str = ""
    user: AuthUserDTO


class DemoUserCardDTO(BaseModel):
    id: UUID
    username: str
    display_name: str
    tagline: str
    xp: int
    elo: int
    elo_rating: int
    unlocked_concepts_count: int
    total_concepts_count: int
    unlock_all: bool
    default_language: str = "cpp"
    mentor_persona: PersonaId = "study_buddy"
    streak_days: int = 0


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=50)
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)

    @field_validator("email")
    @classmethod
    def _validate_email_format(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Invalid email address")
        return cleaned


class LoginRequest(BaseModel):
    username: str | None = Field(default=None, min_length=1, max_length=255)
    username_or_email: str | None = Field(default=None, min_length=1, max_length=255)
    password: str | None = Field(default=None, min_length=1, max_length=128)


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=(settings.ENV == "production"),
        max_age=settings.AUTH_TOKEN_TTL_SECONDS,
        path="/",
    )


def _normalize_persona(raw: str | None) -> PersonaId:
    val = (raw or "study_buddy").strip()
    if val == "over_smart_rival":
        return "oversmart_rival"
    if val in ("study_buddy", "oversmart_rival", "storyteller_prof", "systems_architect"):
        return val  # type: ignore[return-value]
    return "study_buddy"


def _to_user_dto(user: User) -> AuthUserDTO:
    raw_persona = _normalize_persona(getattr(user, "mentor_persona", None))
    return AuthUserDTO(
        id=user.id,
        username=user.username,
        display_name=getattr(user, "display_name", "") or user.username,
        tagline=getattr(user, "tagline", "") or "",
        email=user.email,
        is_guest=bool(user.is_guest),
        unlock_all=bool(getattr(user, "unlock_all", False)),
        default_language=getattr(user, "default_language", None) or "cpp",
        elo_rating=int(user.elo_rating),
        xp=int(getattr(user, "xp", 0) or 0),
        streak_days=int(user.streak_days),
        mentor_persona=raw_persona,
    )


async def _seed_baseline_bkt_states(db: AsyncSession, user_id: UUID) -> None:
    """Initialize baseline LearnerBktState rows across all seeded ConceptNodes for a new user."""
    concepts = (await db.execute(select(ConceptNode))).scalars().all()
    for concept in concepts:
        db.add(
            LearnerBktState(
                user_id=user_id,
                concept_node_id=concept.id,
                p_mastery=float(concept.bkt_p_l0),
                error_taxonomy_counts=default_error_counts(),
                consecutive_failures=0,
                valid_attempts_count=0,
                transfer_passes_count=0,
                preferred_pedagogy="analogy_first",
            )
        )


@auth_router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_user(
    payload: RegisterRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthTokenResponse:
    """Register a new learner account, seed baseline BKT states, and set HTTP-only session cookie."""
    username = payload.username.strip()
    email = payload.email.strip().lower()

    existing = (
        await db.execute(
            select(User).where(
                or_(
                    func.lower(User.username) == username.lower(),
                    func.lower(User.email) == email,
                )
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username or email is already registered",
        )

    user = User(
        username=username,
        email=email,
        password_hash=hash_password(payload.password),
        is_guest=False,
    )
    db.add(user)
    await db.flush()
    await _seed_baseline_bkt_states(db, user.id)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(str(user.id))
    _set_session_cookie(response, token)
    return AuthTokenResponse(
        access_token=token,
        session_user=user.username,
        user=_to_user_dto(user),
    )


@auth_router.get("/demo-users", response_model=list[DemoUserCardDTO])
async def list_demo_users(
    db: AsyncSession = Depends(get_db),
) -> list[DemoUserCardDTO]:
    """Return the 6 demo user cards with live unlocked concept counts."""
    users = await ensure_demo_users_seeded(db)
    by_username = {u.username.lower(): u for u in users}
    cards: list[DemoUserCardDTO] = []
    for spec in DEMO_ACCOUNTS:
        u = by_username.get(spec.username.lower())
        if u is None:
            continue
        computed_nodes, _, _ = await compute_user_skill_tree_snapshot(db, u.id)
        total_count = len(computed_nodes)
        unlocked_count = (
            total_count
            if u.unlock_all
            else sum(1 for n in computed_nodes if n.status in ("UNLOCKED", "MASTERED"))
        )
        cards.append(
            DemoUserCardDTO(
                id=u.id,
                username=u.username,
                display_name=u.display_name or spec.display_name,
                tagline=u.tagline or spec.tagline,
                xp=int(getattr(u, "xp", 0) or 0),
                elo=int(u.elo_rating),
                elo_rating=int(u.elo_rating),
                unlocked_concepts_count=unlocked_count,
                total_concepts_count=total_count,
                unlock_all=bool(u.unlock_all),
                default_language=getattr(u, "default_language", None) or "cpp",
                mentor_persona=_normalize_persona(
                    getattr(u, "mentor_persona", None)
                ),
                streak_days=int(u.streak_days),
            )
        )
    return cards


@auth_router.post("/login", response_model=AuthTokenResponse)
async def login_user(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
) -> AuthTokenResponse:
    """Sign in via simple demo username or password credentials and issue a session token."""
    raw_ident = (payload.username or payload.username_or_email or "").strip().lower()
    if not raw_ident:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Username is required",
        )

    throttle_key = login_throttle_key(request, raw_ident)
    await check_login_throttle(redis_client, key=throttle_key)

    if raw_ident in DEMO_USERNAMES and not payload.password and settings.ENV != "production":
        await ensure_demo_users_seeded(db)

    user = (
        await db.execute(
            select(User).where(
                or_(
                    func.lower(User.username) == raw_ident,
                    func.lower(User.email) == raw_ident,
                )
            )
        )
    ).scalar_one_or_none()
    if user is None:
        await record_sliding_window_hit(redis_client, key=throttle_key, window_sec=900.0)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid demo username or credentials",
        )

    if payload.password:
        if not verify_password(payload.password, user.password_hash):
            await record_sliding_window_hit(redis_client, key=throttle_key, window_sec=900.0)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username/email or password",
            )
    elif user.password_hash is not None:
        await record_sliding_window_hit(redis_client, key=throttle_key, window_sec=900.0)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Password required for this account",
        )
    elif settings.ENV == "production" or user.is_guest or user.username.lower() not in DEMO_USERNAMES:
        await record_sliding_window_hit(redis_client, key=throttle_key, window_sec=900.0)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Password or valid session credentials required",
        )

    await clear_sliding_window(redis_client, key=throttle_key)

    if user.username.lower() == "huzaifa" or user.unlock_all:
        await ensure_huzaifa_full_unlock(db, user)
        await db.commit()
        await db.refresh(user)

    token = create_access_token(str(user.id))
    _set_session_cookie(response, token)
    return AuthTokenResponse(
        access_token=token,
        session_user=user.username,
        user=_to_user_dto(user),
    )


@auth_router.post(
    "/guest",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_guest_creation)],
)
async def create_guest_session(
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthTokenResponse:
    """Provision a fresh isolated ephemeral guest user with baseline BKT states."""
    suffix = uuid4().hex[:8]
    user = User(
        username=f"guest_{suffix}",
        email=f"guest_{suffix}@guest.codemon.local",
        password_hash=None,
        is_guest=True,
    )
    db.add(user)
    await db.flush()
    await _seed_baseline_bkt_states(db, user.id)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(str(user.id))
    _set_session_cookie(response, token)
    return AuthTokenResponse(
        access_token=token,
        session_user=user.username,
        user=_to_user_dto(user),
    )


@auth_router.get("/me", response_model=AuthUserDTO)
async def get_me(
    current_user: User | None = Depends(get_current_user),
) -> AuthUserDTO:
    """Return the active resolved learner profile."""
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No active user session",
        )
    return _to_user_dto(current_user)


@auth_router.post("/logout")
async def logout_user(response: Response) -> dict[str, bool]:
    """Clear the HTTP-only session cookie."""
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"ok": True}
