"""Open Learner Model read, next-action prescription, skill override, and doubt dismissal APIs."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.cognitive import (
    LearnerDiagnosticEvent,
    LearnerDoubt,
    UserBanditArmState,
    UserSkillState,
)
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.models.user import User
from app.services.fsrs_engine import compute_retrievability
from app.services.learner_action_router import PrescribedAction, route_next_action
from app.services.pack_loader import get_item_skill_tags
from app.services.teaching_bandit import BANDIT_STRATEGIES, normalize_bandit_strategy

profile_router = APIRouter(prefix="/profile", tags=["profile"])


class SkillOverrideRequest(BaseModel):
    action: Literal["mark_understood", "dispute", "request_recheck"]
    note: str | None = Field(default=None, max_length=300)


class SkillOverrideResponse(BaseModel):
    skill_tag: str
    concept_slug: str
    classification: str
    user_override_status: str
    recheck_recommended: bool = False
    verification_target: dict[str, Any] | None = None


class ProfileDoubtDismissResponse(BaseModel):
    doubt_id: UUID
    status: str
    resolved_at: datetime


def _require_user_id(explicit_id: UUID | None, current_user: User | None) -> UUID:
    if explicit_id is not None:
        return explicit_id
    if current_user is not None:
        return current_user.id
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication or user_id required",
    )


@profile_router.get("/next-action", response_model=PrescribedAction)
async def get_profile_next_action(
    concept_slug: str | None = Query(default=None),
    user_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
) -> PrescribedAction:
    """Return the highest-priority pedagogical next action from LearnerActionRouter."""
    uid = _require_user_id(user_id, current_user)
    return await route_next_action(db, uid, concept_slug=concept_slug)


@profile_router.get("/cognitive-overview")
async def get_profile_cognitive_overview(
    user_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
) -> dict[str, Any]:
    """Open Learner Model overview: prescribed action, micro-skills with evidence, mistakes, doubts, and learning style."""
    uid = _require_user_id(user_id, current_user)
    now = datetime.now(timezone.utc)

    recommended_action = await route_next_action(db, uid, now=now)

    skill_rows = list(
        (
            await db.execute(
                select(UserSkillState)
                .where(UserSkillState.user_id == uid)
                .order_by(UserSkillState.concept_slug.asc(), UserSkillState.skill_tag.asc())
            )
        ).scalars().all()
    )
    events = list(
        (
            await db.execute(
                select(LearnerDiagnosticEvent)
                .where(LearnerDiagnosticEvent.user_id == uid)
                .order_by(LearnerDiagnosticEvent.created_at.desc())
            )
        ).scalars().all()
    )

    events_by_skill: dict[str, list[dict[str, Any]]] = {}
    mistake_breakdown: dict[str, dict[str, int]] = {"practice": {}, "arena": {}}
    for ev in events:
        if ev.error_category:
            bucket_key = "arena" if ev.source_mode.startswith("arena_") else "practice"
            mistake_breakdown[bucket_key][ev.error_category] = (
                mistake_breakdown[bucket_key].get(ev.error_category, 0) + 1
            )
        summary = {
            "source_mode": ev.source_mode,
            "outcome": ev.outcome,
            "error_category": ev.error_category,
            "misconception_evidence": ev.misconception_evidence,
            "created_at": ev.created_at.isoformat() if ev.created_at else None,
        }
        for tag in ev.skill_tags or []:
            lst = events_by_skill.setdefault(tag, [])
            if len(lst) < 3:
                lst.append(summary)

    skills_out: list[dict[str, Any]] = []
    strong_suits: list[str] = []
    weak_areas: list[str] = []
    pressure_fragile: list[str] = []
    fading_skills: list[str] = []

    for row in skill_rows:
        stability = float(row.fsrs_stability or 0.0)
        if row.last_practiced_at is not None and stability > 0.0:
            last_ts = (
                row.last_practiced_at
                if row.last_practiced_at.tzinfo is not None
                else row.last_practiced_at.replace(tzinfo=timezone.utc)
            )
            elapsed_days = max(0.0, (now - last_ts).total_seconds() / 86400.0)
            retrievability = round(compute_retrievability(elapsed_days, stability), 4)
        else:
            retrievability = 0.0 if int(row.attempts or 0) == 0 else 1.0

        if row.classification == "strong_suit":
            strong_suits.append(row.skill_tag)
        elif row.classification == "weak_area":
            weak_areas.append(row.skill_tag)
        elif row.classification == "pressure_fragile":
            pressure_fragile.append(row.skill_tag)
        if int(row.attempts or 0) >= 1 and stability > 0.0 and retrievability < 0.82:
            fading_skills.append(row.skill_tag)

        skills_out.append(
            {
                "skill_tag": row.skill_tag,
                "concept_slug": row.concept_slug,
                "theta": round(float(row.theta or 0.0), 4),
                "learning_velocity": round(float(row.learning_velocity or 0.0), 4),
                "attempts": int(row.attempts or 0),
                "clean_passes": int(row.clean_passes or 0),
                "hint_passes": int(row.hint_passes or 0),
                "arena_passes": int(row.arena_passes or 0),
                "arena_failures": int(row.arena_failures or 0),
                "classification": row.classification,
                "retrievability": retrievability,
                "user_override_status": row.user_override_status,
                "recent_evidence": events_by_skill.get(row.skill_tag, []),
            }
        )

    concepts = list((await db.execute(select(ConceptNode))).scalars().all())
    concept_by_id = {c.id: c for c in concepts}
    edges = list((await db.execute(select(PrerequisiteEdge))).scalars().all())
    parent_ids_with_children = {e.parent_node_id for e in edges}

    open_doubt_rows = list(
        (
            await db.execute(
                select(LearnerDoubt)
                .where(
                    LearnerDoubt.user_id == uid,
                    func.lower(LearnerDoubt.status) == "open",
                )
                .order_by(LearnerDoubt.created_at.desc())
            )
        ).scalars().all()
    )
    open_doubts = [
        {
            "doubt_id": str(d.id),
            "concept_slug": (
                concept_by_id[d.concept_node_id].slug
                if d.concept_node_id in concept_by_id
                else ""
            ),
            "doubt_tag": d.doubt_tag,
            "summary": d.summary,
            "category": d.category,
            "skill_tags": list(getattr(d, "skill_tags", None) or []),
            "is_prerequisite_inherited": d.concept_node_id in parent_ids_with_children,
            "status": d.status,
        }
        for d in open_doubt_rows
    ]

    arm_rows = list(
        (
            await db.execute(
                select(UserBanditArmState).where(UserBanditArmState.user_id == uid)
            )
        ).scalars().all()
    )
    agg: dict[str, list[float]] = {}
    for arm in arm_rows:
        strat = normalize_bandit_strategy(arm.strategy)
        bucket = agg.setdefault(strat, [0.0, 0.0, 0.0])
        bucket[0] += float(arm.alpha)
        bucket[1] += float(arm.beta)
        bucket[2] += float(arm.pulls or 0)

    learning_style_profile = []
    for strat in BANDIT_STRATEGIES:
        if strat in agg:
            a_sum, b_sum, pulls = agg[strat]
            mean = a_sum / max(0.01, a_sum + b_sum)
        else:
            a_sum, b_sum, pulls = 1.5, 1.5, 0.0
            mean = 0.5
        learning_style_profile.append(
            {
                "strategy": strat,
                "posterior_mean": round(mean, 4),
                "total_pulls": int(pulls),
            }
        )
    learning_style_profile.sort(
        key=lambda x: (-float(x["posterior_mean"]), -int(x["total_pulls"]), str(x["strategy"]))
    )

    return {
        "recommended_action": recommended_action.model_dump(mode="json"),
        "skills": skills_out,
        "summary_buckets": {
            "strong_suits": {"count": len(strong_suits), "skills": strong_suits},
            "weak_areas": {"count": len(weak_areas), "skills": weak_areas},
            "pressure_fragile": {
                "count": len(pressure_fragile),
                "skills": pressure_fragile,
            },
            "fading_skills": {"count": len(fading_skills), "skills": fading_skills},
        },
        "mistake_breakdown": mistake_breakdown,
        "open_doubts": open_doubts,
        "learning_style_profile": learning_style_profile,
    }


@profile_router.post(
    "/skills/{skill_tag}/override",
    response_model=SkillOverrideResponse,
)
async def override_skill_state(
    skill_tag: str,
    payload: SkillOverrideRequest,
    user_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
) -> SkillOverrideResponse:
    """Allow a learner to mark a skill understood or dispute/request an unassisted recheck."""
    uid = _require_user_id(user_id, current_user)
    skill = (
        await db.execute(
            select(UserSkillState).where(
                UserSkillState.user_id == uid,
                UserSkillState.skill_tag == skill_tag,
            )
        )
    ).scalar_one_or_none()
    if skill is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Skill '{skill_tag}' not found for learner",
        )

    now = datetime.now(timezone.utc)
    verification_target: dict[str, Any] | None = None
    recheck_recommended = False

    if payload.action == "mark_understood":
        skill.user_override_status = "marked_understood"
        if skill.classification == "weak_area":
            skill.classification = "developing"
        skill.updated_at = now
        recheck_recommended = True
    else:
        skill.user_override_status = "disputed"
        skill.updated_at = now
        recheck_recommended = True
        concept = (
            await db.execute(
                select(ConceptNode).where(ConceptNode.slug == skill.concept_slug)
            )
        ).scalar_one_or_none()
        target_qid: str | None = None
        if concept is not None:
            q_rows = list(
                (
                    await db.execute(
                        select(Question)
                        .where(Question.concept_node_id == concept.id)
                        .order_by(Question.difficulty.desc())
                    )
                ).scalars().all()
            )
            matched = next(
                (q for q in q_rows if skill_tag in get_item_skill_tags(q.id)),
                q_rows[0] if q_rows else None,
            )
            if matched is not None:
                target_qid = matched.id
        verification_target = {
            "concept_slug": skill.concept_slug,
            "skill_tag": skill.skill_tag,
            "question_id": target_qid,
            "target_route": (
                f"/workspace/{skill.concept_slug}?stage=practice&question={target_qid}&unassisted=1"
                if target_qid
                else f"/workspace/{skill.concept_slug}?stage=practice&tab=visualizer"
            ),
        }

    await db.commit()
    return SkillOverrideResponse(
        skill_tag=skill.skill_tag,
        concept_slug=skill.concept_slug,
        classification=skill.classification,
        user_override_status=skill.user_override_status or "",
        recheck_recommended=recheck_recommended,
        verification_target=verification_target,
    )


@profile_router.post(
    "/doubts/{doubt_id}/resolve",
    response_model=ProfileDoubtDismissResponse,
)
async def dismiss_user_doubt(
    doubt_id: UUID,
    user_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
) -> ProfileDoubtDismissResponse:
    """Allow a learner to dismiss their own open doubt (`status = 'dismissed_by_user'`)."""
    uid = _require_user_id(user_id, current_user)
    doubt = (
        await db.execute(
            select(LearnerDoubt).where(
                LearnerDoubt.id == doubt_id,
                LearnerDoubt.user_id == uid,
            )
        )
    ).scalar_one_or_none()
    if doubt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Doubt not found"
        )

    now = datetime.now(timezone.utc)
    doubt.status = "dismissed_by_user"
    doubt.resolved_at = now
    await db.commit()
    return ProfileDoubtDismissResponse(
        doubt_id=doubt.id,
        status=doubt.status,
        resolved_at=now,
    )
