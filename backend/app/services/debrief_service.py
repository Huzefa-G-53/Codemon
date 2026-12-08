"""Dual-channel Post-Exam Teacher Debriefs for Arena & Boss Battles."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from typing import Any, Literal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.arena import ArenaMatchRound, ArenaRankedMatch
from app.models.cognitive import (
    LearnerDiagnosticEvent,
    MatchDebrief,
    UserSkillState,
)
from app.services.learner_action_router import route_next_action
from app.services.mentor_service import MentorLLMClient, _clean_voice_chunk
from app.services.pack_loader import get_item_skill_tags

DiagnosisType = Literal[
    "pressure_fragile",
    "conceptual_gap",
    "edge_case_trap",
    "clean_mastery",
]

_PERSONA_TONE_TEMPLATES: dict[str, dict[str, str]] = {
    "study_buddy": {
        "clean_mastery": "Awesome run out there... You swept all three rounds cleanly and stayed composed under the clock. Let's lock in this momentum and step up to the next concept.",
        "pressure_fragile": "Honestly, you clearly know this material in practice... The Arena timer just rushed your execution on the tricky round. Let's run one calm ninety-second drill so the pattern becomes muscle memory.",
        "edge_case_trap": "So close on that match... Your core logic was right there, and it was just a boundary or memory guard that tripped you up. Check the edge case tip on screen and you will nail it next time.",
        "conceptual_gap": "Good fight out there... A couple of state transitions didn't quite click under match conditions, and that is totally normal. Let's step through the memory trace together before your next duel.",
    },
    "oversmart_rival": {
        "clean_mastery": "Okay, I'll admit it... That was a clean three-for-three sweep. Don't get too comfortable though... higher Elo opponents won't go that easy.",
        "pressure_fragile": "You crush these untimed, then the ninety-second clock starts ticking and suddenly your pointers vanish... One focused speed drill and you won't flinch next match.",
        "edge_case_trap": "Your main loop held up, and then an edge case walked right past your guard... Tighten up that boundary check and come back for a rematch.",
        "conceptual_gap": "Bold strategy guessing through state updates mid-duel... Pause for two minutes, trace the exact transition in the visualizer, and then we run it back.",
    },
    "storyteller_prof": {
        "clean_mastery": "A well-paced performance from start to finish... Every round showed steady control of the underlying invariants. You are ready to carry that clarity into the next chapter.",
        "pressure_fragile": "In quiet study you have this concept well in hand... Yet under the Arena clock, haste disrupted your usual precision. A short timed rehearsal will bridge that gap smoothly.",
        "edge_case_trap": "The main structure of your solution stood firm... Only at the boundaries did the invariant slip. Review the failing round's guard condition and you will make it watertight.",
        "conceptual_gap": "Every difficult match reveals exactly where our mental model needs reinforcing... Take a calm look at the round breakdown on screen, then walk the trace step by step.",
    },
    "systems_architect": {
        "clean_mastery": "All three rounds passed cleanly... Execution was accurate and within budget. Proceed to the next concept or higher-rated opponent.",
        "pressure_fragile": "Diagnosis is pressure fragility... Untimed accuracy is solid, but timed Arena execution degraded. Run a targeted ninety-second bot drill on the flagged skill.",
        "edge_case_trap": "Core path succeeded, but boundary or memory safety checks failed... Inspect the failing round's invariant on screen and harden the guard condition.",
        "conceptual_gap": "State mutation diverged from the specification during the duel... Run a guided memory trace on the missed skill before re-entering ranked play.",
    },
}

_FIX_TIP_BY_CATEGORY: dict[str, str] = {
    "syntax_compile": "Verify syntax, semicolons, and symbol types before submitting.",
    "memory_safety": "Guard NULL/bounds before dereferencing and verify pointer lifetimes.",
    "logic_boundary": "Test empty, single-element, and tail boundary inputs explicitly.",
    "logic_state_mutation": "Save next/temporary state before mutating pointers or accumulators.",
    "timeout_pressure": "Sketch the invariant in 15 seconds first so you don't chase bugs under the clock.",
    "algorithmic_complexity": "Check loop termination and avoid nested linear scans where O(n) suffices.",
    "conceptual_gap": "Walk through a 3-step memory trace to verify each state transition.",
}


def _classify_diagnosis(
    *,
    rounds_data: list[dict[str, Any]],
    skill_states: list[UserSkillState],
) -> DiagnosisType:
    failed_rounds = [r for r in rounds_data if not r["passed"]]
    if not failed_rounds:
        return "clean_mastery"

    has_timeout = any(
        r.get("error_category") == "timeout_pressure" for r in failed_rounds
    )
    has_fragile_skill = any(
        s.classification == "pressure_fragile"
        or (int(s.clean_passes or 0) >= 1 and int(s.arena_failures or 0) >= 1)
        for s in skill_states
    )
    if has_timeout or has_fragile_skill:
        return "pressure_fragile"

    if any(
        r.get("error_category") in ("logic_boundary", "memory_safety")
        for r in failed_rounds
    ):
        return "edge_case_trap"

    return "conceptual_gap"


def _deterministic_headline(diagnosis: DiagnosisType, wins: int, total: int) -> str:
    if diagnosis == "clean_mastery":
        return f"Clean Sweep ({wins}/{total} Rounds Passed)"
    if diagnosis == "pressure_fragile":
        return f"Timed Execution Dip ({wins}/{total}) — Strong in Practice, Pressured in Arena"
    if diagnosis == "edge_case_trap":
        return f"Edge-Case & Safety Trap ({wins}/{total} Rounds Passed)"
    return f"Core State-Model Gap ({wins}/{total} Rounds Passed)"


def _deterministic_takeaway(diagnosis: DiagnosisType, rounds_data: list[dict[str, Any]]) -> str:
    failed = [r for r in rounds_data if not r["passed"]]
    if not failed:
        return "All drafted concepts held up under the 90-second clock; advance to tougher opponents or the next branch."
    focus = failed[0]
    cat = focus.get("error_category") or "conceptual_gap"
    tip = _FIX_TIP_BY_CATEGORY.get(cat, _FIX_TIP_BY_CATEGORY["conceptual_gap"])
    return f"Round {focus['round_number']} ({focus['concept_slug']}): {tip}"


def _sanitize_spoken_debrief(raw_text: str, fallback: str) -> str:
    cleaned = _clean_voice_chunk(raw_text)
    if not cleaned or len(cleaned) < 20:
        return fallback
    return cleaned[:700]


async def generate_or_fetch_match_debrief(
    db: AsyncSession,
    *,
    match_id: UUID,
    user_id: UUID,
    persona_id: str = "study_buddy",
    force_refresh: bool = False,
    llm_client: MentorLLMClient | None = None,
) -> dict[str, Any]:
    """Return cached or freshly synthesized dual-channel post-exam teacher debrief."""
    match = (
        await db.execute(
            select(ArenaRankedMatch).where(ArenaRankedMatch.id == match_id)
        )
    ).scalar_one_or_none()
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Ranked match not found"
        )
    if user_id != match.player1_id and user_id != match.player2_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not a participant in this match",
        )

    existing = (
        await db.execute(
            select(MatchDebrief).where(
                MatchDebrief.match_id == match_id,
                MatchDebrief.user_id == user_id,
                MatchDebrief.persona_id == persona_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None and not force_refresh:
        return {
            "match_id": str(existing.match_id),
            "user_id": str(existing.user_id),
            "persona_id": existing.persona_id,
            "diagnosis_type": existing.diagnosis_type,
            "cached": True,
            "whiteboard_debrief": dict(existing.whiteboard_debrief_json or {}),
            "spoken_debrief_script": existing.spoken_debrief_script,
            "created_at": existing.created_at.isoformat() if existing.created_at else None,
        }

    rounds = list(
        (
            await db.execute(
                select(ArenaMatchRound)
                .where(ArenaMatchRound.match_id == match_id)
                .order_by(ArenaMatchRound.round_number.asc())
            )
        ).scalars().all()
    )
    events = list(
        (
            await db.execute(
                select(LearnerDiagnosticEvent)
                .where(
                    LearnerDiagnosticEvent.user_id == user_id,
                    LearnerDiagnosticEvent.source_ref_id.like(f"match:{match_id}:%"),
                )
                .order_by(LearnerDiagnosticEvent.created_at.desc())
            )
        ).scalars().all()
    )
    drafted_slugs = [r.concept_slug for r in rounds]
    skill_states = list(
        (
            await db.execute(
                select(UserSkillState).where(
                    UserSkillState.user_id == user_id,
                    UserSkillState.concept_slug.in_(drafted_slugs),
                )
            )
        ).scalars().all()
    ) if drafted_slugs else []

    is_p1 = user_id == match.player1_id
    round_breakdowns: list[dict[str, Any]] = []
    for rnd in rounds:
        passed = bool(rnd.player1_passed if is_p1 else rnd.player2_passed)
        time_ms = rnd.player1_time_ms if is_p1 else rnd.player2_time_ms
        ref_prefix = f"match:{match_id}:r{rnd.round_number}:{user_id}"
        matched_ev = next(
            (e for e in events if (e.source_ref_id or "").startswith(ref_prefix)),
            None,
        )
        skill_tags = (
            list(matched_ev.skill_tags)
            if matched_ev is not None and matched_ev.skill_tags
            else (get_item_skill_tags(rnd.challenge_id) or [f"{rnd.concept_slug}:core"])
        )
        err_cat = matched_ev.error_category if matched_ev is not None else (
            None if passed else "conceptual_gap"
        )
        misconception_summary = (
            matched_ev.misconception_evidence
            if matched_ev is not None and matched_ev.misconception_evidence
            else (
                "Solved cleanly within the round clock."
                if passed
                else "Round did not pass all verification tests."
            )
        )
        fix_tip = (
            "Solid execution; keep this speed."
            if passed
            else _FIX_TIP_BY_CATEGORY.get(
                err_cat or "conceptual_gap", _FIX_TIP_BY_CATEGORY["conceptual_gap"]
            )
        )
        round_breakdowns.append(
            {
                "round_number": rnd.round_number,
                "concept_slug": rnd.concept_slug,
                "skill_tags": skill_tags,
                "passed": passed,
                "time_ms": time_ms,
                "error_category": err_cat,
                "misconception_summary": misconception_summary,
                "fix_tip": fix_tip,
            }
        )

    diagnosis_type = _classify_diagnosis(
        rounds_data=round_breakdowns, skill_states=skill_states
    )
    wins = sum(1 for r in round_breakdowns if r["passed"])
    headline = _deterministic_headline(diagnosis_type, wins, len(round_breakdowns))
    key_takeaway = _deterministic_takeaway(diagnosis_type, round_breakdowns)
    persona_templates = _PERSONA_TONE_TEMPLATES.get(
        persona_id, _PERSONA_TONE_TEMPLATES["study_buddy"]
    )
    spoken_script = persona_templates[diagnosis_type]

    # Optional fast LLM polish (strict 10s timeout, deterministic fallback on any failure)
    complete_json_fn = getattr(llm_client, "complete_json", None)
    if callable(complete_json_fn):
        fast_model = (
            (settings.MENTOR_CONVERSATIONAL_MODEL or "").strip()
            or (settings.MENTOR_MODEL or "").strip()
            or settings.OMNIROUTE_MODEL
        )
        sys_prompt = (
            f"You are Codemon's post-match teacher in the '{persona_id}' persona. "
            "Polish a concise post-exam debrief. Return ONLY valid JSON with keys: "
            "headline (<=90 chars), key_takeaway (1 sentence <=180 chars), "
            "spoken_debrief_script (3-5 conversational spoken sentences, ZERO markdown, ZERO code blocks, ZERO backticks, natural '...' pauses for TTS)."
        )
        user_msg = json.dumps(
            {
                "diagnosis_type": diagnosis_type,
                "rounds": round_breakdowns,
                "draft_headline": headline,
                "draft_takeaway": key_takeaway,
            }
        )
        try:
            raw = await complete_json_fn(
                sys_prompt,
                user_msg,
                max_tokens=360,
                timeout=10.0,
                model=fast_model,
            )
            if raw:
                m = re.search(r"\{.*\}", raw, re.DOTALL)
                if m:
                    parsed = json.loads(m.group(0))
                    if isinstance(parsed, dict):
                        if str(parsed.get("headline") or "").strip():
                            headline = str(parsed["headline"]).strip()[:120]
                        if str(parsed.get("key_takeaway") or "").strip():
                            key_takeaway = str(parsed["key_takeaway"]).strip()[:240]
                        if str(parsed.get("spoken_debrief_script") or "").strip():
                            spoken_script = _sanitize_spoken_debrief(
                                str(parsed["spoken_debrief_script"]), spoken_script
                            )
        except Exception:
            pass

    prescribed = await route_next_action(db, user_id)
    whiteboard_debrief = {
        "headline": headline,
        "diagnosis_type": diagnosis_type,
        "round_breakdowns": round_breakdowns,
        "key_takeaway": key_takeaway,
        "prescribed_next_action": prescribed.model_dump(mode="json"),
    }

    now_utc = datetime.now(timezone.utc)
    if existing is not None:
        existing.diagnosis_type = diagnosis_type
        existing.whiteboard_debrief_json = whiteboard_debrief
        existing.spoken_debrief_script = spoken_script
        existing.created_at = now_utc
        row = existing
    else:
        row = MatchDebrief(
            match_id=match_id,
            user_id=user_id,
            persona_id=persona_id,
            diagnosis_type=diagnosis_type,
            whiteboard_debrief_json=whiteboard_debrief,
            spoken_debrief_script=spoken_script,
            created_at=now_utc,
        )
        db.add(row)
    await db.commit()

    return {
        "match_id": str(match_id),
        "user_id": str(user_id),
        "persona_id": persona_id,
        "diagnosis_type": diagnosis_type,
        "cached": False,
        "whiteboard_debrief": whiteboard_debrief,
        "spoken_debrief_script": spoken_script,
        "created_at": now_utc.isoformat(),
    }
