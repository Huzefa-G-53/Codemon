"""Active Pedagogical Policy (LearnerActionRouter) with 6-tier priority rules."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cognitive import (
    LearnerBktState,
    LearnerDiagnosticEvent,
    LearnerDoubt,
    UserSkillState,
)
from app.models.concept import ConceptNode, Question
from app.services.fsrs_engine import compute_retrievability
from app.services.pack_loader import get_item_skill_tags

ActionType = Literal[
    "guided_trace_remediation",
    "targeted_trace_checkpoint",
    "unassisted_isomorphic_drill",
    "timed_bot_drill",
    "spaced_retention_warmup",
    "advance_curriculum",
]


class PrescribedAction(BaseModel):
    action_type: ActionType
    priority: int = Field(..., ge=1, le=6)
    concept_slug: str
    target_skill_tag: str
    headline: str
    rationale_evidence: str
    cta_label: str
    target_route: str
    metadata: dict[str, Any] = Field(default_factory=dict)


def _as_utc(ts: datetime | None) -> datetime:
    if ts is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)


def _pick_isomorphic_question(
    questions: list[Question],
    concept_id: UUID | None,
    skill_tag: str,
    exclude_question_ids: set[str],
) -> str | None:
    if concept_id is None:
        return None
    same_concept = [q for q in questions if q.concept_node_id == concept_id]
    for q in same_concept:
        if q.id in exclude_question_ids:
            continue
        if skill_tag in get_item_skill_tags(q.id):
            return q.id
    for q in same_concept:
        if q.id not in exclude_question_ids:
            return q.id
    return same_concept[0].id if same_concept else None


def evaluate_action_policy(
    *,
    events: list[LearnerDiagnosticEvent],
    skill_states: list[UserSkillState],
    bronze_concept_slugs: set[str],
    concepts: list[ConceptNode] | None = None,
    questions: list[Question] | None = None,
    concept_slug_filter: str | None = None,
    now: datetime | None = None,
    fading_threshold: float = 0.82,
) -> PrescribedAction:
    """Evaluate 6-tier deterministic pedagogical priority policy and return highest-priority action."""
    ts = _as_utc(now or datetime.now(timezone.utc))
    scoped_events = sorted(
        (
            e
            for e in events
            if concept_slug_filter is None or e.concept_slug == concept_slug_filter
        ),
        key=lambda e: _as_utc(e.created_at),
    )
    scoped_skills = [
        s
        for s in skill_states
        if concept_slug_filter is None or s.concept_slug == concept_slug_filter
    ]
    concept_by_slug = {c.slug: c for c in (concepts or [])}
    all_questions = list(questions or [])

    # 1. Acute Comprehension Miss (within last 30 min without subsequent comprehension_hit)
    cutoff_30m = ts - timedelta(minutes=30)
    latest_teach_by_concept: dict[str, LearnerDiagnosticEvent] = {}
    for ev in scoped_events:
        if ev.source_mode == "mentor_teach" and ev.outcome in (
            "comprehension_miss",
            "comprehension_hit",
        ):
            latest_teach_by_concept[ev.concept_slug] = ev

    acute_misses = [
        ev
        for ev in latest_teach_by_concept.values()
        if ev.outcome == "comprehension_miss" and _as_utc(ev.created_at) >= cutoff_30m
    ]
    if acute_misses:
        ev = max(acute_misses, key=lambda e: _as_utc(e.created_at))
        target_skill = (ev.skill_tags or [f"{ev.concept_slug}:core"])[0]
        failed_strategy = ev.strategy_used or "analogy_first"
        return PrescribedAction(
            action_type="guided_trace_remediation",
            priority=1,
            concept_slug=ev.concept_slug,
            target_skill_tag=target_skill,
            headline=f"Switch Angle on {ev.concept_slug.replace('-', ' ').title()}",
            rationale_evidence=(
                f"Recent comprehension miss after '{failed_strategy}' explanation on {target_skill}; "
                "switching teaching modality with an interactive Memory Trace walkthrough."
            ),
            cta_label="Open Guided Trace",
            target_route=f"/workspace/{ev.concept_slug}?stage=learn&mode=trace",
            metadata={
                "exclude_strategy": failed_strategy,
                "focus_skill": target_skill,
                "error_category": ev.error_category or "conceptual_gap",
            },
        )

    # Group non-mentor events by skill_tag for Rules 2, 3, 4
    events_by_skill: dict[str, list[LearnerDiagnosticEvent]] = {}
    for ev in scoped_events:
        if ev.source_mode in (
            "practice",
            "trace_checkpoint",
            "arena_pvp",
            "arena_bot",
            "arena_boss",
            "arena_bughunt",
        ):
            for tag in ev.skill_tags or [f"{ev.concept_slug}:core"]:
                events_by_skill.setdefault(tag, []).append(ev)

    # 2. Repeated Skill Failure (>= 2 consecutive fail/timeout events on the same skill_tag)
    repeated_candidates: list[tuple[int, datetime, str, LearnerDiagnosticEvent]] = []
    for tag, evs in events_by_skill.items():
        streak = 0
        for ev in reversed(evs):
            if ev.outcome in ("fail", "timeout"):
                streak += 1
            else:
                break
        if streak >= 2:
            repeated_candidates.append((streak, _as_utc(evs[-1].created_at), tag, evs[-1]))
    if repeated_candidates:
        repeated_candidates.sort(key=lambda item: (-item[0], -item[1].timestamp(), item[2]))
        streak, _, target_skill, last_ev = repeated_candidates[0]
        err_cat = last_ev.error_category or "logic_state_mutation"
        return PrescribedAction(
            action_type="targeted_trace_checkpoint",
            priority=2,
            concept_slug=last_ev.concept_slug,
            target_skill_tag=target_skill,
            headline=f"Isolate {target_skill} in Memory Trace",
            rationale_evidence=(
                f"{streak} consecutive {err_cat} failures on '{target_skill}' "
                f"(latest in {last_ev.source_mode})."
            ),
            cta_label="Run Trace Checkpoint",
            target_route=f"/workspace/{last_ev.concept_slug}?stage=practice&tab=visualizer",
            metadata={
                "focus_skill": target_skill,
                "error_category": err_cat,
                "consecutive_failures": streak,
            },
        )

    # 3. Hint Dependency (latest pass on a skill_tag was hint_assisted_pass with hints_used >= 2 and no clean pass after)
    hint_dep_candidates: list[tuple[datetime, str, LearnerDiagnosticEvent]] = []
    for tag, evs in events_by_skill.items():
        pass_evs = [e for e in evs if e.outcome in ("pass", "hint_assisted_pass")]
        if not pass_evs:
            continue
        latest_pass = pass_evs[-1]
        if latest_pass.outcome == "hint_assisted_pass" and int(latest_pass.hints_used or 0) >= 2:
            hint_dep_candidates.append((_as_utc(latest_pass.created_at), tag, latest_pass))
    if hint_dep_candidates:
        hint_dep_candidates.sort(key=lambda item: (-item[0].timestamp(), item[1]))
        _, target_skill, last_hint_ev = hint_dep_candidates[0]
        c_node = concept_by_slug.get(last_hint_ev.concept_slug)
        used_qids = {
            e.source_ref_id.split(":", 1)[1]
            for e in events_by_skill.get(target_skill, [])
            if e.source_ref_id and e.source_ref_id.startswith("submission:")
        }
        next_qid = _pick_isomorphic_question(
            all_questions,
            c_node.id if c_node is not None else None,
            target_skill,
            used_qids,
        )
        return PrescribedAction(
            action_type="unassisted_isomorphic_drill",
            priority=3,
            concept_slug=last_hint_ev.concept_slug,
            target_skill_tag=target_skill,
            headline=f"Prove {target_skill} Unassisted",
            rationale_evidence=(
                f"Latest pass on '{target_skill}' required {int(last_hint_ev.hints_used)} coach hints "
                "with no unassisted follow-up pass yet."
            ),
            cta_label="Start Unassisted Drill",
            target_route=(
                f"/workspace/{last_hint_ev.concept_slug}?stage=practice&question={next_qid}&unassisted=1"
                if next_qid
                else f"/workspace/{last_hint_ev.concept_slug}?stage=practice&unassisted=1"
            ),
            metadata={
                "focus_skill": target_skill,
                "question_id": next_qid,
                "unassisted_challenge": True,
                "hints_used": int(last_hint_ev.hints_used or 0),
            },
        )

    # 4. Pressure Fragility (classification == pressure_fragile OR recent Arena fail/timeout after untimed practice pass)
    fragile_skill = next(
        (s for s in scoped_skills if s.classification == "pressure_fragile"),
        None,
    )
    if fragile_skill is None:
        for tag, evs in events_by_skill.items():
            has_practice_pass = any(
                e.source_mode == "practice" and e.outcome == "pass" for e in evs
            )
            arena_evs = [e for e in evs if e.source_mode.startswith("arena_")]
            if has_practice_pass and arena_evs and arena_evs[-1].outcome in ("fail", "timeout"):
                st = next((s for s in scoped_skills if s.skill_tag == tag), None)
                fragile_skill = st or UserSkillState(
                    concept_slug=arena_evs[-1].concept_slug,
                    skill_tag=tag,
                    arena_failures=sum(1 for e in arena_evs if e.outcome in ("fail", "timeout")),
                    clean_passes=sum(1 for e in evs if e.outcome == "pass"),
                    classification="pressure_fragile",
                )
                break
    if fragile_skill is not None:
        return PrescribedAction(
            action_type="timed_bot_drill",
            priority=4,
            concept_slug=fragile_skill.concept_slug,
            target_skill_tag=fragile_skill.skill_tag,
            headline=f"90s Speed Drill: {fragile_skill.skill_tag}",
            rationale_evidence=(
                f"Passed '{fragile_skill.skill_tag}' in untimed practice "
                f"({int(fragile_skill.clean_passes or 0)} clean passes) but struggled under Arena clock "
                f"({int(fragile_skill.arena_failures or 0)} Arena misses)."
            ),
            cta_label="Launch Calibrated Bot Drill",
            target_route=(
                f"/arena?mode=bot&focus_concept={fragile_skill.concept_slug}"
                f"&focus_skill={fragile_skill.skill_tag}"
            ),
            metadata={
                "focus_skill": fragile_skill.skill_tag,
                "focus_concept_slug": fragile_skill.concept_slug,
                "arena_failures": int(fragile_skill.arena_failures or 0),
            },
        )

    # 5. FSRS-6 Memory Decay (any practiced Bronze+ skill with live R(t, S) < 0.82)
    fading_candidates: list[tuple[float, UserSkillState]] = []
    for st in scoped_skills:
        if int(st.attempts or 0) < 1:
            continue
        if bronze_concept_slugs and st.concept_slug not in bronze_concept_slugs:
            continue
        stability = float(st.fsrs_stability or 0.0)
        if stability <= 0.0 or st.last_practiced_at is None:
            continue
        elapsed_days = max(0.0, (ts - _as_utc(st.last_practiced_at)).total_seconds() / 86400.0)
        r = compute_retrievability(elapsed_days, stability)
        if r < fading_threshold:
            fading_candidates.append((r, st))
    if fading_candidates:
        fading_candidates.sort(key=lambda item: (item[0], item[1].skill_tag))
        lowest_r, fading_st = fading_candidates[0]
        return PrescribedAction(
            action_type="spaced_retention_warmup",
            priority=5,
            concept_slug=fading_st.concept_slug,
            target_skill_tag=fading_st.skill_tag,
            headline=f"Retention Refresh: {fading_st.skill_tag}",
            rationale_evidence=(
                f"FSRS-6 retrievability on Bronze+ skill '{fading_st.skill_tag}' dropped to "
                f"{int(round(lowest_r * 100))}% (below {int(round(fading_threshold * 100))}% threshold)."
            ),
            cta_label="Run 1-Question Warmup",
            target_route=f"/workspace/{fading_st.concept_slug}?stage=practice&mode=warmup",
            metadata={
                "focus_skill": fading_st.skill_tag,
                "retrievability": round(lowest_r, 4),
            },
        )

    # 6. Curriculum Advancement (default when healthy)
    strong_suits = sorted(
        (s for s in skill_states if s.classification == "strong_suit"),
        key=lambda s: (-float(s.theta or 0.0), s.skill_tag),
    )
    anchor_tag = strong_suits[0].skill_tag if strong_suits else None
    target_slug = concept_slug_filter
    if not target_slug:
        if concepts:
            unmastered = [c for c in concepts if c.slug not in bronze_concept_slugs]
            target_slug = (unmastered[0] if unmastered else concepts[0]).slug
        elif scoped_skills:
            target_slug = scoped_skills[0].concept_slug
        else:
            target_slug = "variables-control-flow"

    target_skill = f"{target_slug}:core"
    rationale = (
        f"Current skills are healthy; advance to '{target_slug}' bridging from your strong suit '{anchor_tag}'."
        if anchor_tag
        else f"Current skills are healthy; ready to advance into '{target_slug}'."
    )
    return PrescribedAction(
        action_type="advance_curriculum",
        priority=6,
        concept_slug=target_slug,
        target_skill_tag=target_skill,
        headline=f"Advance to {target_slug.replace('-', ' ').title()}",
        rationale_evidence=rationale,
        cta_label="Continue Curriculum",
        target_route=f"/workspace/{target_slug}?stage=learn",
        metadata={
            "strong_suit_anchor": anchor_tag,
            "focus_skill": target_skill,
        },
    )


async def route_next_action(
    db: AsyncSession,
    user_id: UUID,
    *,
    concept_slug: str | None = None,
    now: datetime | None = None,
) -> PrescribedAction:
    """Query learner telemetry & skill states and compute the highest-priority next action."""
    events = list(
        (
            await db.execute(
                select(LearnerDiagnosticEvent)
                .where(LearnerDiagnosticEvent.user_id == user_id)
                .order_by(LearnerDiagnosticEvent.created_at.asc())
            )
        ).scalars().all()
    )
    skill_states = list(
        (
            await db.execute(
                select(UserSkillState).where(UserSkillState.user_id == user_id)
            )
        ).scalars().all()
    )
    concepts = list(
        (
            await db.execute(
                select(ConceptNode).order_by(
                    ConceptNode.difficulty_tier.asc(), ConceptNode.slug.asc()
                )
            )
        ).scalars().all()
    )
    concept_by_id = {c.id: c for c in concepts}
    bkt_rows = list(
        (
            await db.execute(
                select(LearnerBktState).where(LearnerBktState.user_id == user_id)
            )
        ).scalars().all()
    )
    bronze_slugs = {
        concept_by_id[b.concept_node_id].slug
        for b in bkt_rows
        if b.concept_node_id in concept_by_id
        and getattr(b, "card_league", "unranked") != "unranked"
    }
    questions = list(
        (
            await db.execute(
                select(Question).order_by(Question.difficulty.asc(), Question.id.asc())
            )
        ).scalars().all()
    )
    return evaluate_action_policy(
        events=events,
        skill_states=skill_states,
        bronze_concept_slugs=bronze_slugs,
        concepts=concepts,
        questions=questions,
        concept_slug_filter=concept_slug,
        now=now,
    )
