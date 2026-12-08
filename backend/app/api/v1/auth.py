"""Multi-user authentication & 1-click isolated guest sandbox endpoints."""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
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
from app.services.domain_types import PersonaId

auth_router = APIRouter(prefix="/auth", tags=["auth"])


class AuthUserDTO(BaseModel):
    id: UUID
    username: str
    email: str
    is_guest: bool = False
    elo_rating: int = 1000
    streak_days: int = 0
    mentor_persona: PersonaId = "study_buddy"


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: AuthUserDTO


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=50)
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    username_or_email: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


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


def _to_user_dto(user: User) -> AuthUserDTO:
    raw_persona = getattr(user, "mentor_persona", None) or "study_buddy"
    return AuthUserDTO(
        id=user.id,
        username=user.username,
        email=user.email,
        is_guest=bool(user.is_guest),
        elo_rating=int(user.elo_rating),
        streak_days=int(user.streak_days),
        mentor_persona=raw_persona,  # type: ignore[arg-type]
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
    return AuthTokenResponse(access_token=token, user=_to_user_dto(user))


@auth_router.post("/login", response_model=AuthTokenResponse)
async def login_user(
    payload: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthTokenResponse:
    """Authenticate an existing learner by username or email and issue a signed session token."""
    ident = payload.username_or_email.strip().lower()
    user = (
        await db.execute(
            select(User).where(
                or_(
                    func.lower(User.username) == ident,
                    func.lower(User.email) == ident,
                )
            )
        )
    ).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password",
        )

    token = create_access_token(str(user.id))
    _set_session_cookie(response, token)
    return AuthTokenResponse(access_token=token, user=_to_user_dto(user))


@auth_router.post(
    "/guest",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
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
    return AuthTokenResponse(access_token=token, user=_to_user_dto(user))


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
