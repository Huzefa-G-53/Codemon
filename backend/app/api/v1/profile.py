"""Open Learner Model read, next-action prescription, skill override, and doubt dismissal APIs."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import compute_user_skill_tree_snapshot, get_current_user
from app.core.database import get_db
from app.models.arena import ArenaRankedMatch
from app.models.cognitive import (
    ArenaDsaAttempt,
    AttemptLog,
    BattleMatch,
    LearnerBktState,
    LearnerDiagnosticEvent,
    LearnerDoubt,
    UserBanditArmState,
    UserMemoryItem,
    UserSkillState,
)
from app.models.concept import ConceptNode, PrerequisiteEdge, Question
from app.models.user import User
from app.services.fsrs_engine import compute_retrievability
from app.services.learner_action_router import PrescribedAction, route_next_action
from app.services.memory_service import (
    EXTERNAL_MEMORY_EXPORT_PROMPT,
    MEMORY_EXPORT_INSTRUCTIONS,
    build_memory_summary_blurb,
    build_or_refresh_user_memory,
    compute_user_league,
    compute_user_level,
    ensure_initial_user_memory,
    get_user_memory_items,
    import_external_memory,
)
from app.services.pack_loader import get_item_skill_tags
from app.services.teaching_bandit import BANDIT_STRATEGIES, normalize_bandit_strategy

profile_router = APIRouter(prefix="/profile", tags=["profile"])


class ProfileUserDTO(BaseModel):
    id: UUID
    username: str
    display_name: str
    tagline: str
    unlock_all: bool
    default_language: str
    xp: int
    level: int
    elo: int
    league: str
    streak_days: int
    mentor_persona: str


class DsaSolvedBreakdownDTO(BaseModel):
    easy: int = 0
    medium: int = 0
    hard: int = 0
    total: int = 0


class ProfileStatsDTO(BaseModel):
    total_attempts: int = 0
    passed_attempts: int = 0
    pass_rate: float = 0.0
    concepts_unlocked: int = 0
    concepts_total: int = 0
    dsa_solved: DsaSolvedBreakdownDTO
    arena_wins: int = 0
    arena_matches: int = 0


class UnlockedConceptDTO(BaseModel):
    slug: str
    title: str
    category: str
    mastery_pct: int
    elo: int
    status: str
    is_due_review: bool = False
    last_practiced_at: datetime | None = None


class MemoryItemDTO(BaseModel):
    id: UUID
    category: str
    content: str
    source: str = "telemetry_summary"
    updated_at: datetime


class ProfileAiMemoryDTO(BaseModel):
    summary_blurb: str
    items: list[MemoryItemDTO]


class MemoryExportPromptResponse(BaseModel):
    prompt_text: str
    instructions: list[str]


class MemoryImportItemInput(BaseModel):
    category: Literal["learning_style", "strengths", "focus_areas", "coding_habits"]
    content: str = Field(..., min_length=1, max_length=200)


class MemoryImportRequest(BaseModel):
    source_ai: Literal["chatgpt", "gemini", "claude", "other"] = "chatgpt"
    raw_text: str = Field(default="", max_length=25_000)
    mode: Literal["preview", "commit"] = "preview"
    selected_items: list[MemoryImportItemInput] | None = None


class MemoryImportPreviewResponse(BaseModel):
    preview_items: list[MemoryImportItemInput]
    summary_blurb: str
    duplicate_skipped_count: int = 0
    mentor_preferences: dict[str, Any] = Field(default_factory=dict)


class MemoryImportCommitResponse(BaseModel):
    imported_count: int
    merged_count: int
    ai_memory: ProfileAiMemoryDTO


class ProfileMeResponse(BaseModel):
    user: ProfileUserDTO
    stats: ProfileStatsDTO
    unlocked_concepts: list[UnlockedConceptDTO]
    ai_memory: ProfileAiMemoryDTO


class DeleteMemoryResponse(BaseModel):
    ok: bool = True
    deleted_id: UUID
    ai_memory: ProfileAiMemoryDTO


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


def _to_memory_dto(
    user: User,
    rows: list[UserMemoryItem],
    *,
    override_blurb: str | None = None,
) -> ProfileAiMemoryDTO:
    return ProfileAiMemoryDTO(
        summary_blurb=build_memory_summary_blurb(
            user, rows, override_blurb=override_blurb
        ),
        items=[
            MemoryItemDTO(
                id=row.id,
                category=row.category,
                content=row.content,
                source=getattr(row, "source", None) or "telemetry_summary",
                updated_at=row.updated_at,
            )
            for row in rows
        ],
    )


@profile_router.get("/me", response_model=ProfileMeResponse)
async def get_profile_me(
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
) -> ProfileMeResponse:
    """Return active learner identity, aggregate stats, unlocked concepts + mastery, and AI memory."""
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No active learner session",
        )

    computed_nodes, _, _ = await compute_user_skill_tree_snapshot(db, current_user.id)
    concepts = list((await db.execute(select(ConceptNode))).scalars().all())
    concept_id_by_slug = {c.slug: c.id for c in concepts}

    bkt_rows = list(
        (
            await db.execute(
                select(LearnerBktState).where(LearnerBktState.user_id == current_user.id)
            )
        )
        .scalars()
        .all()
    )
    bkt_by_concept_id = {row.concept_node_id: row for row in bkt_rows}

    now = datetime.now(timezone.utc)
    skill_rows = list(
        (
            await db.execute(
                select(UserSkillState).where(UserSkillState.user_id == current_user.id)
            )
        )
        .scalars()
        .all()
    )
    due_slugs: set[str] = set()
    for sk in skill_rows:
        retrievability = compute_retrievability(
            sk.fsrs_stability, sk.last_practiced_at, now=now
        )
        if sk.next_review_at is not None and (
            sk.next_review_at.replace(tzinfo=timezone.utc) <= now or retrievability < 0.80
        ):
            due_slugs.add(sk.concept_slug)

    unlocked_concepts: list[UnlockedConceptDTO] = []
    for node in computed_nodes:
        is_unlocked = bool(current_user.unlock_all) or node.status in ("UNLOCKED", "MASTERED")
        if not is_unlocked:
            continue
        cid = concept_id_by_slug.get(node.slug)
        bkt = bkt_by_concept_id.get(cid) if cid is not None else None
        mastery_pct = max(0, min(100, int(round(node.effective_mastery * 100))))
        card_elo = int(round(900 + node.effective_mastery * 650 + int(node.arena_wins) * 35))
        unlocked_concepts.append(
            UnlockedConceptDTO(
                slug=node.slug,
                title=node.title,
                category=node.concept_type.replace("_", " ").title(),
                mastery_pct=mastery_pct,
                elo=card_elo,
                status=node.status,
                is_due_review=(node.slug in due_slugs)
                or (
                    node.days_since_last_practice is not None
                    and node.days_since_last_practice >= 7
                ),
                last_practiced_at=bkt.last_practiced_at if bkt is not None else None,
            )
        )

    unlocked_concepts.sort(key=lambda item: (-item.mastery_pct, item.title.lower()))

    total_attempts = int(
        (
            await db.execute(
                select(func.count(AttemptLog.id)).where(
                    AttemptLog.user_id == current_user.id
                )
            )
        ).scalar_one()
        or 0
    )
    passed_attempts = int(
        (
            await db.execute(
                select(func.count(AttemptLog.id)).where(
                    AttemptLog.user_id == current_user.id,
                    AttemptLog.passed.is_(True),
                )
            )
        ).scalar_one()
        or 0
    )

    dsa_rows = list(
        (
            await db.execute(
                select(
                    ArenaDsaAttempt.dsa_slug,
                    ArenaDsaAttempt.difficulty,
                    ArenaDsaAttempt.passed,
                ).where(ArenaDsaAttempt.user_id == current_user.id)
            )
        ).all()
    )
    solved_slugs: set[str] = set()
    dsa_counts = {"easy": 0, "medium": 0, "hard": 0}
    for dsa_slug, diff, passed in dsa_rows:
        if passed and dsa_slug not in solved_slugs:
            solved_slugs.add(dsa_slug)
            if diff in dsa_counts:
                dsa_counts[diff] += 1

    battle_rows = list(
        (
            await db.execute(
                select(BattleMatch.outcome).where(BattleMatch.user_id == current_user.id)
            )
        )
        .scalars()
        .all()
    )
    ranked_rows = list(
        (
            await db.execute(
                select(
                    ArenaRankedMatch.winner_id,
                    ArenaRankedMatch.player1_id,
                    ArenaRankedMatch.player2_id,
                ).where(
                    (ArenaRankedMatch.player1_id == current_user.id)
                    | (ArenaRankedMatch.player2_id == current_user.id)
                )
            )
        ).all()
    )
    arena_wins = sum(1 for o in battle_rows if o == "win") + sum(
        1 for w, _, _ in ranked_rows if w == current_user.id
    )
    arena_matches = len(battle_rows) + len(ranked_rows)

    mem_rows = await get_user_memory_items(db, current_user.id)
    if not mem_rows:
        mem_rows = await ensure_initial_user_memory(db, current_user)
        await db.commit()

    xp_val = int(getattr(current_user, "xp", 0) or 0)
    elo_val = int(current_user.elo_rating)
    pass_rate = round((passed_attempts / total_attempts) * 100.0, 1) if total_attempts > 0 else 0.0

    return ProfileMeResponse(
        user=ProfileUserDTO(
            id=current_user.id,
            username=current_user.username,
            display_name=getattr(current_user, "display_name", "") or current_user.username,
            tagline=getattr(current_user, "tagline", "") or "",
            unlock_all=bool(getattr(current_user, "unlock_all", False)),
            default_language=getattr(current_user, "default_language", None) or "cpp",
            xp=xp_val,
            level=compute_user_level(xp_val),
            elo=elo_val,
            league=compute_user_league(elo_val),
            streak_days=int(current_user.streak_days),
            mentor_persona=getattr(current_user, "mentor_persona", None) or "study_buddy",
        ),
        stats=ProfileStatsDTO(
            total_attempts=total_attempts,
            passed_attempts=passed_attempts,
            pass_rate=pass_rate,
            concepts_unlocked=len(unlocked_concepts),
            concepts_total=len(computed_nodes),
            dsa_solved=DsaSolvedBreakdownDTO(
                easy=dsa_counts["easy"],
                medium=dsa_counts["medium"],
                hard=dsa_counts["hard"],
                total=len(solved_slugs),
            ),
            arena_wins=arena_wins,
            arena_matches=arena_matches,
        ),
        unlocked_concepts=unlocked_concepts,
        ai_memory=_to_memory_dto(current_user, mem_rows),
    )


@profile_router.get("/memory/export-prompt", response_model=MemoryExportPromptResponse)
async def get_memory_export_prompt() -> MemoryExportPromptResponse:
    """Return the canonical ChatGPT/Gemini Learner Profile Brief prompt and 3-step instructions."""
    return MemoryExportPromptResponse(
        prompt_text=EXTERNAL_MEMORY_EXPORT_PROMPT,
        instructions=list(MEMORY_EXPORT_INSTRUCTIONS),
    )


@profile_router.post(
    "/memory/import",
    response_model=MemoryImportPreviewResponse | MemoryImportCommitResponse,
)
async def import_profile_memory(
    payload: MemoryImportRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
) -> MemoryImportPreviewResponse | MemoryImportCommitResponse:
    """Distill, deduplicate, and optionally persist external AI memories without touching XP/Elo/mastery."""
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No active learner session",
        )
    app_state = getattr(getattr(request, "app", None), "state", None)
    llm_client = getattr(app_state, "mentor_client", None) if app_state is not None else None
    try:
        result = await import_external_memory(
            db,
            current_user,
            source_ai=payload.source_ai,
            raw_text=payload.raw_text,
            mode=payload.mode,
            selected_items=(
                [item.model_dump() for item in payload.selected_items]
                if payload.selected_items is not None
                else None
            ),
            llm_client=llm_client,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if payload.mode == "preview":
        return MemoryImportPreviewResponse(
            preview_items=[
                MemoryImportItemInput(**item) for item in result["preview_items"]
            ],
            summary_blurb=result["summary_blurb"],
            duplicate_skipped_count=int(result["duplicate_skipped_count"]),
            mentor_preferences=dict(result["mentor_preferences"]),
        )

    await db.commit()
    return MemoryImportCommitResponse(
        imported_count=int(result["imported_count"]),
        merged_count=int(result["merged_count"]),
        ai_memory=_to_memory_dto(
            current_user,
            result["rows"],
            override_blurb=result["summary_blurb"],
        ),
    )


@profile_router.post("/memory/refresh", response_model=ProfileAiMemoryDTO)
async def refresh_profile_memory(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
) -> ProfileAiMemoryDTO:
    """Recompute and condense AI Memory items from the learner's latest telemetry."""
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No active learner session",
        )
    llm_client = getattr(getattr(request, "app", None), "state", None)
    client_obj = getattr(llm_client, "mentor_client", None) if llm_client is not None else None
    rows = await build_or_refresh_user_memory(db, current_user, llm_client=client_obj)
    await db.commit()
    return _to_memory_dto(current_user, rows)


@profile_router.delete("/memory/{item_id}", response_model=DeleteMemoryResponse)
async def delete_profile_memory_item(
    item_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
) -> DeleteMemoryResponse:
    """Remove an individual AI Memory item for the active learner."""
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No active learner session",
        )
    row = (
        await db.execute(
            select(UserMemoryItem).where(
                UserMemoryItem.id == item_id,
                UserMemoryItem.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Memory item not found",
        )
    await db.delete(row)
    await db.commit()
    remaining = await get_user_memory_items(db, current_user.id)
    return DeleteMemoryResponse(
        ok=True,
        deleted_id=item_id,
        ai_memory=_to_memory_dto(current_user, remaining),
    )
