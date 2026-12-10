"""Concurrency-safe Redis ±100 Elo shared-concept matchmaking, 3-concept drafting & settlement."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import random
import time
from typing import Any, AsyncIterator
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, HTTPException, status
import redis.asyncio as aioredis
from redis.exceptions import WatchError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.arena import ArenaMatchRound, ArenaRankedMatch
from app.models.cognitive import (
    LearnerBktState,
    LearnerDiagnosticEvent,
    UserSkillState,
)
from app.models.concept import ConceptNode
from app.models.user import User
from app.schemas.arena import (
    DraftedCardSnapshotDTO,
    MatchmakingStatusResponse,
    MatchSettlementDTO,
    RankedMatchStateResponse,
    RankedRoundChallengeDTO,
    RoundProgressionDeltaDTO,
    RoundSubmitResponse,
)
from app.services.battle_engine import (
    CODE_PATCH_CHALLENGES,
    CodePatchChallenge,
    FALLBACK_CHALLENGE,
)
from app.services.domain_types import Language, SandboxInfraError, TestCaseSpec
from app.services.league_engine import (
    apply_arena_duel_outcome,
    compute_base_four_stats,
    compute_effective_stats,
    compute_ranked_elo_update,
    normalize_league,
    primary_stat_for_concept_type,
)
from app.services.cognitive_pipeline import process_diagnostic_event
from app.services.fsrs_engine import get_fading_skills
from app.services.mistake_classifier import (
    build_diagnostic_event,
    classify_mistake_deterministic,
    enrich_misconception_async,
    resolve_scoped_doubts,
)
from app.services.pack_loader import get_item_difficulty_beta, get_item_skill_tags
from app.services.sandbox_runner import execute_code

QUEUE_KEY = "arena:queue:elo"
TICKET_PREFIX = "arena:ticket:"
ACTIVE_MATCH_PREFIX = "arena:active_match:"
ROOM_PREFIX = "arena:room:"
BOT_WINS_PREFIX = "arena:bot_wins:"
LOCK_PREFIX = "arena:lock:"
EVENTS_PREFIX = "arena:events:"
HEARTBEAT_PREFIX = "arena:hb:"

MIN_BRONZE_CONCEPTS = 3
ELO_WINDOW = 100
TICKET_TTL_SECONDS = 120
ROOM_TTL_SECONDS = 1800
BOT_WINS_TTL_SECONDS = 172800
BOT_DAILY_WIN_CAP = 3
BOT_FALLBACK_SECONDS = 10.0
ROUND_DURATION_SECONDS = 90
HEARTBEAT_TTL_SECONDS = 15
LOCK_TTL_MS = 5000
MAX_WATCH_RETRIES = 5

_BOT_ROSTER = (
    "KernelBot-Alpha",
    "HeapWarden-MK2",
    "StackSentinel-9",
    "PointerViper-X",
    "GraphOracle-7",
)

_CHALLENGE_BY_ID: dict[str, CodePatchChallenge] = {
    ch.challenge_id: ch for ch in CODE_PATCH_CHALLENGES
}


def _ticket_key(user_id: UUID | str) -> str:
    return f"{TICKET_PREFIX}{user_id}"


def _active_match_key(user_id: UUID | str) -> str:
    return f"{ACTIVE_MATCH_PREFIX}{user_id}"


def _room_key(match_id: UUID | str) -> str:
    return f"{ROOM_PREFIX}{match_id}"


def _bot_wins_key(user_id: UUID | str, concept_slug: str, day_utc: str) -> str:
    return f"{BOT_WINS_PREFIX}{user_id}:{concept_slug}:{day_utc}"


def _lock_key(match_id: UUID | str) -> str:
    return f"{LOCK_PREFIX}{match_id}"


def match_events_channel(match_id: UUID | str) -> str:
    return f"{EVENTS_PREFIX}{match_id}"


def _heartbeat_key(match_id: UUID | str, user_id: UUID | str) -> str:
    return f"{HEARTBEAT_PREFIX}{match_id}:{user_id}"


@asynccontextmanager
async def _acquire_match_lock(
    redis_client: aioredis.Redis, match_id: UUID | str
) -> AsyncIterator[None]:
    """Per-match distributed Redis lock (`SET NX PX 5000`) with bounded retry."""
    key = _lock_key(match_id)
    token = uuid4().hex
    acquired = False
    for _ in range(25):
        if await redis_client.set(key, token, nx=True, px=LOCK_TTL_MS):
            acquired = True
            break
        await asyncio.sleep(0.05)
    try:
        yield
    finally:
        if acquired:
            cur = await redis_client.get(key)
            if cur == token:
                await redis_client.delete(key)


async def touch_player_heartbeat(
    redis_client: aioredis.Redis,
    match_id: UUID | str,
    user_id: UUID | str,
) -> None:
    await redis_client.set(
        _heartbeat_key(match_id, user_id), "1", ex=HEARTBEAT_TTL_SECONDS
    )


async def _publish_match_event(
    redis_client: aioredis.Redis,
    state: RankedMatchStateResponse,
) -> None:
    payload = state.model_dump_json()
    await redis_client.set(_room_key(state.match_id), payload, ex=ROOM_TTL_SECONDS)
    await redis_client.publish(match_events_channel(state.match_id), payload)


async def get_eligible_bronze_slugs(
    db: AsyncSession, user_id: UUID
) -> list[str]:
    """Return sorted concept slugs where the user has card_league != 'unranked'."""
    rows = (
        await db.execute(
            select(ConceptNode.slug)
            .join(
                LearnerBktState,
                LearnerBktState.concept_node_id == ConceptNode.id,
            )
            .where(
                LearnerBktState.user_id == user_id,
                LearnerBktState.card_league != "unranked",
            )
            .order_by(ConceptNode.slug.asc())
        )
    ).scalars().all()
    return list(rows)


def draft_three_concepts(
    shared_slugs: list[str],
    duel_counts_by_slug: dict[str, int],
    rng: random.Random | None = None,
) -> list[str]:
    """Pick 3 distinct concepts weighted inversely by (1 + p1_duels + p2_duels)."""
    pool = sorted(set(shared_slugs))
    if len(pool) < 3:
        raise ValueError("Need at least 3 shared Bronze+ concepts to draft a match")
    generator = rng or random.Random()
    chosen: list[str] = []
    remaining = list(pool)
    for _ in range(3):
        weights = [
            1.0 / (1.0 + max(0, int(duel_counts_by_slug.get(slug, 0))))
            for slug in remaining
        ]
        total = sum(weights)
        pick = generator.uniform(0.0, total)
        acc = 0.0
        selected_idx = len(remaining) - 1
        for idx, w in enumerate(weights):
            acc += w
            if pick <= acc:
                selected_idx = idx
                break
        chosen.append(remaining.pop(selected_idx))
    return chosen


def draft_bot_three_concepts(
    eligible_slugs: list[str],
    duel_counts_by_slug: dict[str, int],
    *,
    skill_states: list[UserSkillState],
    fading_skills: list[dict[str, Any]],
    focus_concept_slug: str | None = None,
    focus_skill_tag: str | None = None,
    rng: random.Random | None = None,
) -> tuple[list[str], dict[str, str]]:
    """Draft 3 distinct concepts for Bot Drills: guarantee focused Round 1 and 3.0x weight weak/fading skills."""
    pool = sorted(set(eligible_slugs))
    if len(pool) < 3:
        raise ValueError("Need at least 3 Bronze+ concepts to draft a bot drill")
    generator = rng or random.Random()

    weak_or_fragile_by_slug: dict[str, list[UserSkillState]] = {}
    skill_to_slug: dict[str, str] = {}
    for st in skill_states:
        skill_to_slug[st.skill_tag] = st.concept_slug
        if st.classification in ("weak_area", "pressure_fragile"):
            weak_or_fragile_by_slug.setdefault(st.concept_slug, []).append(st)

    fading_by_slug: dict[str, dict[str, Any]] = {}
    for fs in fading_skills:
        slug = str(fs.get("concept_slug") or "")
        if slug and slug not in fading_by_slug:
            fading_by_slug[slug] = fs

    # Determine Round 1 focus slug if requested and Bronze+ eligible
    resolved_focus: str | None = None
    if focus_concept_slug and focus_concept_slug in pool:
        resolved_focus = focus_concept_slug
    elif focus_skill_tag:
        mapped_slug = skill_to_slug.get(focus_skill_tag)
        if mapped_slug and mapped_slug in pool:
            resolved_focus = mapped_slug
        else:
            for ch in CODE_PATCH_CHALLENGES:
                if ch.concept_slug in pool and focus_skill_tag in get_item_skill_tags(ch.challenge_id):
                    resolved_focus = ch.concept_slug
                    break

    chosen: list[str] = []
    reasons: dict[str, str] = {}
    remaining = list(pool)

    if resolved_focus is not None:
        chosen.append(resolved_focus)
        remaining.remove(resolved_focus)
        if focus_skill_tag:
            reasons[resolved_focus] = f"Targeted drill: focused on {focus_skill_tag}"
        else:
            reasons[resolved_focus] = f"Targeted drill: focused on {resolved_focus}"

    while len(chosen) < 3 and remaining:
        weights: list[float] = []
        for slug in remaining:
            base_w = 1.0 / (1.0 + max(0, int(duel_counts_by_slug.get(slug, 0))))
            if slug in weak_or_fragile_by_slug or slug in fading_by_slug:
                base_w *= 3.0
            weights.append(base_w)
        total = sum(weights)
        pick = generator.uniform(0.0, total)
        acc = 0.0
        selected_idx = len(remaining) - 1
        for idx, w in enumerate(weights):
            acc += w
            if pick <= acc:
                selected_idx = idx
                break
        picked = remaining.pop(selected_idx)
        chosen.append(picked)
        if picked in weak_or_fragile_by_slug:
            st = weak_or_fragile_by_slug[picked][0]
            if st.classification == "pressure_fragile":
                reasons[picked] = (
                    f"Targeted drill: pressure-fragile on {st.skill_tag} "
                    f"({int(st.arena_failures or 0)} recent Arena misses)"
                )
            else:
                reasons[picked] = f"Targeted drill: weak area on {st.skill_tag}"
        elif picked in fading_by_slug:
            fs = fading_by_slug[picked]
            r_pct = int(round(float(fs.get("retrievability", 0.0)) * 100))
            reasons[picked] = (
                f"Retention drill: {fs.get('skill_tag', picked)} recall fading ({r_pct}%)"
            )
        else:
            reasons[picked] = "Calibrated breadth round"

    return chosen, reasons


def _pick_challenge_for_concept(
    concept_slug: str,
    seed_text: str,
    *,
    focus_skill_tag: str | None = None,
) -> CodePatchChallenge:
    candidates = [
        ch for ch in CODE_PATCH_CHALLENGES if ch.concept_slug == concept_slug
    ]
    if not candidates:
        return FALLBACK_CHALLENGE
    if focus_skill_tag:
        skill_matched = [
            ch for ch in candidates if focus_skill_tag in get_item_skill_tags(ch.challenge_id)
        ]
        if skill_matched:
            candidates = skill_matched
    cpp_candidates = [ch for ch in candidates if ch.language == "cpp"]
    if cpp_candidates:
        candidates = cpp_candidates
    digest = int(hashlib.sha256(seed_text.encode("utf-8")).hexdigest()[:8], 16)
    return candidates[digest % len(candidates)]


def simulate_bot_round_outcome(
    match_id: UUID,
    round_number: int,
    bot_elo: int,
) -> tuple[bool, int]:
    """Deterministically simulate bot pass/fail & solve time calibrated to bot_elo."""
    h = hashlib.sha256(f"{match_id}:{round_number}:{bot_elo}".encode("utf-8")).digest()
    roll = int.from_bytes(h[:4], "big") / float(2**32)
    speed_roll = int.from_bytes(h[4:8], "big") / float(2**32)
    # Pass rate scales smoothly from ~0.45 at 800 Elo to ~0.92 at 2000+ Elo
    pass_prob = min(0.92, max(0.45, 0.45 + ((bot_elo - 800) / 1200.0) * 0.47))
    passed = roll < pass_prob
    # Solve time scales faster for higher Elo (8s..38s)
    base_ms = max(8000, int(34000 - ((bot_elo - 800) / 1200.0) * 20000))
    jitter_ms = int((speed_roll - 0.5) * 8000)
    time_ms = max(4000, base_ms + jitter_ms)
    return passed, time_ms


async def _snapshot_player_cards(
    db: AsyncSession,
    user_id: UUID | None,
    drafted_slugs: list[str],
    bot_elo: int | None = None,
) -> list[dict[str, Any]]:
    concepts = (
        await db.execute(
            select(ConceptNode).where(ConceptNode.slug.in_(drafted_slugs))
        )
    ).scalars().all()
    concept_by_slug = {c.slug: c for c in concepts}

    bkt_by_cid: dict[UUID, LearnerBktState] = {}
    if user_id is not None:
        bkt_rows = (
            await db.execute(
                select(LearnerBktState).where(LearnerBktState.user_id == user_id)
            )
        ).scalars().all()
        bkt_by_cid = {r.concept_node_id: r for r in bkt_rows}

    snapshots: list[dict[str, Any]] = []
    for slug in drafted_slugs:
        c = concept_by_slug.get(slug)
        c_type = c.concept_type if c is not None else "foundational_logic"
        tier = c.difficulty_tier if c is not None else 1
        base = compute_base_four_stats(c_type, tier)
        if user_id is None:
            bot_lg = "silver" if (bot_elo or 1000) >= 1200 else "bronze"
            eff = compute_effective_stats(base, bot_lg)
            snapshots.append(
                {
                    "concept_slug": slug,
                    "card_league": bot_lg,
                    "logic": eff.logic,
                    "efficiency": eff.efficiency,
                    "memory": eff.memory,
                    "debugging": eff.debugging,
                }
            )
        else:
            bkt = bkt_by_cid.get(c.id) if c is not None else None
            lg = normalize_league(
                getattr(bkt, "card_league", "unranked") if bkt else "unranked"
            )
            eff = compute_effective_stats(
                base,
                lg,
                bonus_logic=int(getattr(bkt, "bonus_logic", 0) or 0) if bkt else 0,
                bonus_efficiency=int(getattr(bkt, "bonus_efficiency", 0) or 0) if bkt else 0,
                bonus_memory=int(getattr(bkt, "bonus_memory", 0) or 0) if bkt else 0,
                bonus_debugging=int(getattr(bkt, "bonus_debugging", 0) or 0) if bkt else 0,
            )
            snapshots.append(
                {
                    "concept_slug": slug,
                    "card_league": lg,
                    "logic": eff.logic,
                    "efficiency": eff.efficiency,
                    "memory": eff.memory,
                    "debugging": eff.debugging,
                }
            )
    return snapshots


async def _create_ranked_match(
    db: AsyncSession,
    redis_client: aioredis.Redis,
    *,
    p1: User,
    p1_slugs: list[str],
    p2: User | None,
    p2_slugs: list[str],
    is_bot_match: bool,
    focus_concept_slug: str | None = None,
    focus_skill_tag: str | None = None,
) -> ArenaRankedMatch:
    shared_slugs = sorted(set(p1_slugs) & set(p2_slugs))
    if len(shared_slugs) < MIN_BRONZE_CONCEPTS:
        raise ValueError("Insufficient shared Bronze+ concepts")

    # Gather duel counts for weighted inverse drafting
    user_ids = [p1.id] + ([p2.id] if p2 is not None else [])
    bkt_rows = (
        await db.execute(
            select(ConceptNode.slug, LearnerBktState.arena_wins, LearnerBktState.arena_losses)
            .join(ConceptNode, ConceptNode.id == LearnerBktState.concept_node_id)
            .where(
                LearnerBktState.user_id.in_(user_ids),
                ConceptNode.slug.in_(shared_slugs),
            )
        )
    ).all()
    duel_counts: dict[str, int] = {s: 0 for s in shared_slugs}
    for slug, wins, losses in bkt_rows:
        duel_counts[slug] = duel_counts.get(slug, 0) + int(wins or 0) + int(losses or 0)

    calibration_reasons: dict[str, str] = {}
    if is_bot_match:
        skill_states = list(
            (
                await db.execute(
                    select(UserSkillState).where(UserSkillState.user_id == p1.id)
                )
            ).scalars().all()
        )
        fading_skills = await get_fading_skills(db, p1.id, threshold=0.82)
        drafted_slugs, calibration_reasons = draft_bot_three_concepts(
            shared_slugs,
            duel_counts,
            skill_states=skill_states,
            fading_skills=fading_skills,
            focus_concept_slug=focus_concept_slug,
            focus_skill_tag=focus_skill_tag,
        )
    else:
        # Human PvP strictly ignores focus hints and uses unbiased shared-concept drafting
        drafted_slugs = draft_three_concepts(shared_slugs, duel_counts)
    match_id = uuid4()

    bot_name: str | None = None
    bot_elo: int | None = None
    if is_bot_match:
        bot_name = random.choice(_BOT_ROSTER)
        bot_elo = max(800, min(2200, int(p1.elo_rating) + random.randint(-45, 45)))
        p2_elo_before = bot_elo
    else:
        assert p2 is not None
        p2_elo_before = int(p2.elo_rating)

    p1_cards = await _snapshot_player_cards(db, p1.id, drafted_slugs)
    p2_cards = await _snapshot_player_cards(
        db, None if is_bot_match else p2.id, drafted_slugs, bot_elo=bot_elo  # type: ignore[union-attr]
    )

    now_utc = datetime.now(timezone.utc)
    match = ArenaRankedMatch(
        id=match_id,
        player1_id=p1.id,
        player2_id=None if is_bot_match else p2.id,  # type: ignore[union-attr]
        is_bot_match=is_bot_match,
        bot_name=bot_name,
        bot_elo=bot_elo,
        status="active",
        state_version=1,
        round_started_at=now_utc,
        round_deadline_at=now_utc + timedelta(seconds=ROUND_DURATION_SECONDS),
        player1_elo_before=int(p1.elo_rating),
        player2_elo_before=p2_elo_before,
        draft_snapshot_json={
            "drafted_concepts": drafted_slugs,
            "player1_cards": p1_cards,
            "player2_cards": p2_cards,
            "calibration_reasons": calibration_reasons,
        },
    )
    db.add(match)
    await db.flush()

    rounds_meta: list[dict[str, Any]] = []
    for r_idx, slug in enumerate(drafted_slugs, start=1):
        ch = _pick_challenge_for_concept(
            slug,
            f"{match_id}:{r_idx}:{slug}",
            focus_skill_tag=(focus_skill_tag if (is_bot_match and r_idx == 1) else None),
        )
        db.add(
            ArenaMatchRound(
                match_id=match_id,
                round_number=r_idx,
                concept_slug=slug,
                challenge_id=ch.challenge_id,
            )
        )
        rounds_meta.append(
            {
                "round_number": r_idx,
                "concept_slug": slug,
                "challenge_id": ch.challenge_id,
            }
        )

    await db.commit()

    room_cache = {
        "match_id": str(match_id),
        "status": "active",
        "is_bot_match": is_bot_match,
        "player1_id": str(p1.id),
        "player2_id": None if is_bot_match else str(p2.id),  # type: ignore[union-attr]
        "bot_name": bot_name,
        "bot_elo": bot_elo,
        "drafted_concepts": drafted_slugs,
        "rounds": rounds_meta,
    }
    await redis_client.set(
        _room_key(match_id), json.dumps(room_cache), ex=ROOM_TTL_SECONDS
    )
    await redis_client.set(
        _active_match_key(p1.id), str(match_id), ex=ROOM_TTL_SECONDS
    )
    await touch_player_heartbeat(redis_client, match_id, p1.id)
    if not is_bot_match and p2 is not None:
        await redis_client.set(
            _active_match_key(p2.id), str(match_id), ex=ROOM_TTL_SECONDS
        )
        await touch_player_heartbeat(redis_client, match_id, p2.id)
    return match


async def _active_match_status_response(
    db: AsyncSession,
    redis_client: aioredis.Redis,
    user_id: UUID,
) -> MatchmakingStatusResponse | None:
    match_id_str = await redis_client.get(_active_match_key(user_id))
    if not match_id_str:
        return None
    try:
        mid = UUID(str(match_id_str))
    except ValueError:
        await redis_client.delete(_active_match_key(user_id))
        return None

    match = (
        await db.execute(
            select(ArenaRankedMatch).where(ArenaRankedMatch.id == mid)
        )
    ).scalar_one_or_none()
    if match is None or match.status != "active":
        await redis_client.delete(_active_match_key(user_id))
        return None

    opp_name: str | None = match.bot_name if match.is_bot_match else None
    opp_elo: int | None = match.bot_elo if match.is_bot_match else None
    if not match.is_bot_match:
        opp_id = match.player2_id if match.player1_id == user_id else match.player1_id
        if opp_id is not None:
            opp = (
                await db.execute(select(User).where(User.id == opp_id))
            ).scalar_one_or_none()
            if opp is not None:
                opp_name = opp.username
                opp_elo = int(opp.elo_rating)

    drafted = list((match.draft_snapshot_json or {}).get("drafted_concepts", []))  # type: ignore[arg-type]
    return MatchmakingStatusResponse(
        status="matched",
        match_id=match.id,
        is_bot_match=match.is_bot_match,
        opponent_name=opp_name,
        opponent_elo=opp_elo,
        drafted_concepts=drafted,
    )


async def enqueue_player(
    db: AsyncSession,
    redis_client: aioredis.Redis,
    user_id: UUID,
    *,
    prefer_bot: bool = False,
    focus_concept_slug: str | None = None,
    focus_skill_tag: str | None = None,
) -> MatchmakingStatusResponse:
    """Enqueue player into ±100 Elo shared-concept queue or spawn a calibrated bot."""
    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    existing = await _active_match_status_response(db, redis_client, user_id)
    if existing is not None:
        return existing

    bronze_slugs = await get_eligible_bronze_slugs(db, user_id)
    if len(bronze_slugs) < MIN_BRONZE_CONCEPTS:
        needed = MIN_BRONZE_CONCEPTS - len(bronze_slugs)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Ranked matchmaking requires at least {MIN_BRONZE_CONCEPTS} Bronze+ concepts; "
                f"promote {needed} more concept(s) to Bronze to unlock matchmaking."
            ),
        )

    if prefer_bot:
        await cancel_matchmaking(redis_client, user_id)
        match = await _create_ranked_match(
            db,
            redis_client,
            p1=user,
            p1_slugs=bronze_slugs,
            p2=None,
            p2_slugs=bronze_slugs,
            is_bot_match=True,
            focus_concept_slug=focus_concept_slug,
            focus_skill_tag=focus_skill_tag,
        )
        return MatchmakingStatusResponse(
            status="matched",
            match_id=match.id,
            is_bot_match=True,
            opponent_name=match.bot_name,
            opponent_elo=match.bot_elo,
            drafted_concepts=list(
                (match.draft_snapshot_json or {}).get("drafted_concepts", [])  # type: ignore[arg-type]
            ),
        )

    uid_str = str(user_id)
    user_elo = int(user.elo_rating)
    user_slug_set = set(bronze_slugs)

    # Atomic WATCH/MULTI/EXEC matchmaking loop (up to 5 retries)
    for _ in range(MAX_WATCH_RETRIES):
        raw_candidates = await redis_client.zrangebyscore(
            QUEUE_KEY, user_elo - ELO_WINDOW, user_elo + ELO_WINDOW, withscores=True
        )
        compatible: list[tuple[int, float, str, list[str]]] = []
        for member, score in raw_candidates:
            cand_id_str = (
                member.decode("utf-8") if isinstance(member, bytes) else str(member)
            )
            if cand_id_str == uid_str:
                continue
            ticket_raw = await redis_client.hgetall(_ticket_key(cand_id_str))
            if not ticket_raw:
                await redis_client.zrem(QUEUE_KEY, cand_id_str)
                continue
            try:
                cand_slugs = json.loads(ticket_raw.get("bronze_slugs", "[]"))
                cand_elo = int(float(ticket_raw.get("elo", score)))
                cand_enq = float(ticket_raw.get("enqueued_at", 0.0))
            except Exception:
                continue
            if len(user_slug_set & set(cand_slugs)) >= MIN_BRONZE_CONCEPTS:
                compatible.append(
                    (abs(cand_elo - user_elo), cand_enq, cand_id_str, cand_slugs)
                )

        compatible.sort(key=lambda item: (item[0], item[1]))
        if not compatible:
            break

        _, _, chosen_id_str, chosen_slugs = compatible[0]
        watch_keys = [QUEUE_KEY, _ticket_key(chosen_id_str), _ticket_key(uid_str)]
        async with redis_client.pipeline(transaction=True) as pipe:
            try:
                await pipe.watch(*watch_keys)
                still_in_queue = await pipe.zscore(QUEUE_KEY, chosen_id_str)
                still_has_ticket = await pipe.exists(_ticket_key(chosen_id_str))
                if still_in_queue is None or not still_has_ticket:
                    await pipe.unwatch()
                    continue
                pipe.multi()
                pipe.zrem(QUEUE_KEY, chosen_id_str, uid_str)
                pipe.delete(_ticket_key(chosen_id_str), _ticket_key(uid_str))
                await pipe.execute()
            except WatchError:
                continue

        opponent = (
            await db.execute(select(User).where(User.id == UUID(chosen_id_str)))
        ).scalar_one_or_none()
        if opponent is None:
            continue

        match = await _create_ranked_match(
            db,
            redis_client,
            p1=opponent,
            p1_slugs=chosen_slugs,
            p2=user,
            p2_slugs=bronze_slugs,
            is_bot_match=False,
        )
        return MatchmakingStatusResponse(
            status="matched",
            match_id=match.id,
            is_bot_match=False,
            opponent_name=opponent.username,
            opponent_elo=int(opponent.elo_rating),
            drafted_concepts=list(
                (match.draft_snapshot_json or {}).get("drafted_concepts", [])  # type: ignore[arg-type]
            ),
        )

    # No compatible human opponent waiting -> enqueue in Redis
    now_epoch = time.time()
    ticket_id = uuid4().hex[:16]
    await redis_client.zadd(QUEUE_KEY, {uid_str: float(user_elo)})
    await redis_client.hset(
        _ticket_key(uid_str),
        mapping={
            "ticket_id": ticket_id,
            "elo": str(user_elo),
            "bronze_slugs": json.dumps(bronze_slugs),
            "enqueued_at": str(now_epoch),
        },
    )
    await redis_client.expire(_ticket_key(uid_str), TICKET_TTL_SECONDS)
    return MatchmakingStatusResponse(
        status="queued",
        ticket_id=ticket_id,
        queue_wait_seconds=0.0,
    )


async def poll_matchmaking_status(
    db: AsyncSession,
    redis_client: aioredis.Redis,
    user_id: UUID,
) -> MatchmakingStatusResponse:
    """Return matched room, queued wait time, or spawn calibrated Bot after 10s."""
    existing = await _active_match_status_response(db, redis_client, user_id)
    if existing is not None:
        return existing

    uid_str = str(user_id)
    ticket = await redis_client.hgetall(_ticket_key(uid_str))
    if not ticket:
        return MatchmakingStatusResponse(status="idle")

    enqueued_at = float(ticket.get("enqueued_at", time.time()))
    wait_seconds = max(0.0, time.time() - enqueued_at)
    if wait_seconds < BOT_FALLBACK_SECONDS:
        return MatchmakingStatusResponse(
            status="queued",
            ticket_id=str(ticket.get("ticket_id", "")),
            queue_wait_seconds=round(wait_seconds, 2),
        )

    # >= 10s waited -> atomically pop ticket and spawn calibrated Bot
    bronze_slugs = json.loads(ticket.get("bronze_slugs", "[]"))
    async with redis_client.pipeline(transaction=True) as pipe:
        try:
            await pipe.watch(QUEUE_KEY, _ticket_key(uid_str))
            if not await pipe.exists(_ticket_key(uid_str)):
                await pipe.unwatch()
                existing_after = await _active_match_status_response(
                    db, redis_client, user_id
                )
                return existing_after or MatchmakingStatusResponse(status="idle")
            pipe.multi()
            pipe.zrem(QUEUE_KEY, uid_str)
            pipe.delete(_ticket_key(uid_str))
            await pipe.execute()
        except WatchError:
            existing_after = await _active_match_status_response(
                db, redis_client, user_id
            )
            return existing_after or MatchmakingStatusResponse(status="idle")

    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    match = await _create_ranked_match(
        db,
        redis_client,
        p1=user,
        p1_slugs=bronze_slugs,
        p2=None,
        p2_slugs=bronze_slugs,
        is_bot_match=True,
    )
    return MatchmakingStatusResponse(
        status="matched",
        match_id=match.id,
        is_bot_match=True,
        opponent_name=match.bot_name,
        opponent_elo=match.bot_elo,
        drafted_concepts=list(
            (match.draft_snapshot_json or {}).get("drafted_concepts", [])  # type: ignore[arg-type]
        ),
    )


async def cancel_matchmaking(
    redis_client: aioredis.Redis,
    user_id: UUID,
) -> bool:
    uid_str = str(user_id)
    removed = await redis_client.zrem(QUEUE_KEY, uid_str)
    deleted = await redis_client.delete(_ticket_key(uid_str))
    return bool(removed or deleted)


def _resolve_round_winner(
    match: ArenaRankedMatch, rnd: ArenaMatchRound
) -> UUID | None:
    if rnd.player1_passed and not rnd.player2_passed:
        return match.player1_id
    if rnd.player2_passed and not rnd.player1_passed:
        return match.player2_id
    if rnd.player1_passed and rnd.player2_passed:
        if (rnd.player1_time_ms or 10**9) <= (rnd.player2_time_ms or 10**9):
            return match.player1_id
        return match.player2_id
    return None


def _build_match_state_dto(
    match: ArenaRankedMatch,
    rounds: list[ArenaMatchRound],
    *,
    caller_user_id: UUID | None = None,
    opponent_online: bool = True,
) -> RankedMatchStateResponse:
    p1_score = 0
    p2_score = 0
    current_round = 3
    found_open = False
    round_dtos: list[RankedRoundChallengeDTO] = []
    for rnd in rounds:
        if rnd.round_winner_id is not None:
            if rnd.round_winner_id == match.player1_id:
                p1_score += 1
            elif match.player2_id is not None and rnd.round_winner_id == match.player2_id:
                p2_score += 1
        elif match.is_bot_match and rnd.player1_passed is not None and rnd.player2_passed is not None:
            if rnd.player2_passed and (
                not rnd.player1_passed
                or (rnd.player2_time_ms or 10**9) < (rnd.player1_time_ms or 10**9)
            ):
                p2_score += 1

        if not found_open and (rnd.player1_passed is None or rnd.player2_passed is None):
            current_round = rnd.round_number
            found_open = True

        ch = _CHALLENGE_BY_ID.get(rnd.challenge_id, FALLBACK_CHALLENGE)
        cal_reasons = (match.draft_snapshot_json or {}).get("calibration_reasons") or {}
        round_dtos.append(
            RankedRoundChallengeDTO(
                round_number=rnd.round_number,
                concept_slug=rnd.concept_slug,
                challenge_id=rnd.challenge_id,
                title=ch.title,
                prompt=ch.prompt,
                language=ch.language,
                buggy_code=ch.buggy_code,
                sample_input=ch.sample_input,
                expected_output=ch.expected_output,
                time_limit_seconds=ch.time_limit_seconds,
                player1_passed=rnd.player1_passed,
                player1_time_ms=rnd.player1_time_ms,
                player2_passed=rnd.player2_passed,
                player2_time_ms=rnd.player2_time_ms,
                round_winner_id=rnd.round_winner_id,
                calibration_reason=(
                    str(cal_reasons.get(rnd.concept_slug))
                    if isinstance(cal_reasons, dict) and rnd.concept_slug in cal_reasons
                    else None
                ),
            )
        )

    # Derive live opponent status without exposing opponent code
    active_rnd = next(
        (r for r in rounds if r.round_number == current_round), None
    )
    opp_status = "Opponent coding..."
    if match.status != "active":
        opp_status = "Match completed" if match.status == "completed" else "Opponent forfeited"
    elif not match.is_bot_match and not opponent_online:
        opp_status = "Opponent reconnecting..."
    elif active_rnd is not None:
        is_p1 = caller_user_id is None or caller_user_id == match.player1_id
        opp_passed = active_rnd.player2_passed if is_p1 else active_rnd.player1_passed
        opp_ms = active_rnd.player2_time_ms if is_p1 else active_rnd.player1_time_ms
        if opp_passed is not None:
            sec = (opp_ms or 0) / 1000.0
            opp_status = f"Opponent submitted ({sec:.1f}s)"

    snap = match.draft_snapshot_json or {}
    drafted = list(snap.get("drafted_concepts", []))  # type: ignore[arg-type]
    p1_cards = [
        DraftedCardSnapshotDTO(**c)
        for c in snap.get("player1_cards", [])  # type: ignore[union-attr]
    ]
    p2_cards = [
        DraftedCardSnapshotDTO(**c)
        for c in snap.get("player2_cards", [])  # type: ignore[union-attr]
    ]
    settlement_dto: MatchSettlementDTO | None = None
    raw_settlement = snap.get("settlement")
    if isinstance(raw_settlement, dict):
        try:
            settlement_dto = MatchSettlementDTO(**raw_settlement)
        except Exception:
            settlement_dto = None

    return RankedMatchStateResponse(
        match_id=match.id,
        status=match.status,  # type: ignore[arg-type]
        state_version=int(getattr(match, "state_version", 1) or 1),
        server_time=datetime.now(timezone.utc),
        round_started_at=match.round_started_at,
        round_deadline_at=match.round_deadline_at,
        settled_at=match.settled_at,
        is_bot_match=match.is_bot_match,
        player1_id=match.player1_id,
        player2_id=match.player2_id,
        bot_name=match.bot_name,
        bot_elo=match.bot_elo,
        player1_elo_before=match.player1_elo_before,
        player2_elo_before=match.player2_elo_before,
        player1_elo_after=match.player1_elo_after,
        player2_elo_after=match.player2_elo_after,
        winner_id=match.winner_id,
        current_round=current_round,
        player1_score=p1_score,
        player2_score=p2_score,
        opponent_status=opp_status,
        drafted_concepts=drafted,
        player1_cards=p1_cards,
        player2_cards=p2_cards,
        rounds=round_dtos,
        settlement=settlement_dto,
        created_at=match.created_at,
        completed_at=match.completed_at,
    )


async def get_ranked_match_state(
    db: AsyncSession,
    match_id: UUID,
    *,
    redis_client: aioredis.Redis | None = None,
    caller_user_id: UUID | None = None,
) -> RankedMatchStateResponse:
    match = (
        await db.execute(
            select(ArenaRankedMatch).where(ArenaRankedMatch.id == match_id)
        )
    ).scalar_one_or_none()
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Ranked match not found"
        )
    if caller_user_id is not None and caller_user_id not in (
        match.player1_id,
        match.player2_id,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: user is not a participant in this match",
        )

    opponent_online = True
    if redis_client is not None and match.status == "active":
        if caller_user_id is not None and caller_user_id in (
            match.player1_id,
            match.player2_id,
        ):
            await touch_player_heartbeat(redis_client, match_id, caller_user_id)

        # Check human opponent disconnect forfeit (>15s missing heartbeat)
        if not match.is_bot_match and match.player2_id is not None and caller_user_id in (
            match.player1_id,
            match.player2_id,
        ):
            opp_id = (
                match.player2_id
                if caller_user_id == match.player1_id
                else match.player1_id
            )
            opp_alive = bool(await redis_client.exists(_heartbeat_key(match_id, opp_id)))
            opponent_online = opp_alive
            if not opp_alive:
                async with _acquire_match_lock(redis_client, match_id):
                    locked = (
                        await db.execute(
                            select(ArenaRankedMatch)
                            .where(ArenaRankedMatch.id == match_id)
                            .with_for_update()
                        )
                    ).scalar_one()
                    if locked.status == "active" and locked.settled_at is None:
                        all_rounds = list(
                            (
                                await db.execute(
                                    select(ArenaMatchRound)
                                    .where(ArenaMatchRound.match_id == match_id)
                                    .order_by(ArenaMatchRound.round_number.asc())
                                )
                            ).scalars().all()
                        )
                        await _settle_completed_match(
                            db,
                            redis_client,
                            locked,
                            all_rounds,
                            caller_user_id,
                            forfeit_winner_id=caller_user_id,
                        )
                        match = locked

        # Check round deadline expiration
        now_utc = datetime.now(timezone.utc)
        if (
            match.status == "active"
            and match.round_deadline_at is not None
            and now_utc >= match.round_deadline_at
        ):
            async with _acquire_match_lock(redis_client, match_id):
                locked = (
                    await db.execute(
                        select(ArenaRankedMatch)
                        .where(ArenaRankedMatch.id == match_id)
                        .with_for_update()
                    )
                ).scalar_one()
                if (
                    locked.status == "active"
                    and locked.round_deadline_at is not None
                    and datetime.now(timezone.utc) >= locked.round_deadline_at
                ):
                    all_rounds = list(
                        (
                            await db.execute(
                                select(ArenaMatchRound)
                                .where(ArenaMatchRound.match_id == match_id)
                                .order_by(ArenaMatchRound.round_number.asc())
                            )
                        ).scalars().all()
                    )
                    open_rnd = next(
                        (
                            r
                            for r in all_rounds
                            if r.player1_passed is None or r.player2_passed is None
                        ),
                        None,
                    )
                    if open_rnd is not None:
                        arena_mode = "arena_bot" if locked.is_bot_match else "arena_pvp"
                        timeout_ts = datetime.now(timezone.utc)
                        if open_rnd.player1_passed is None:
                            open_rnd.player1_passed = False
                            open_rnd.player1_time_ms = ROUND_DURATION_SECONDS * 1000
                            p1_timeout_ev = build_diagnostic_event(
                                user_id=locked.player1_id,
                                concept_slug=open_rnd.concept_slug,
                                source_mode=arena_mode,
                                outcome="timeout",
                                item_id=open_rnd.challenge_id,
                                error_category="timeout_pressure",
                                misconception_label="round_deadline_expired",
                                misconception_evidence="Arena round timer expired before submission.",
                                item_difficulty=0.7,
                                time_spent_ms=ROUND_DURATION_SECONDS * 1000,
                                under_time_pressure=True,
                                source_ref_id=f"match:{locked.id}:r{open_rnd.round_number}:{locked.player1_id}:timeout",
                                created_at=timeout_ts,
                            )
                            db.add(p1_timeout_ev)
                            await process_diagnostic_event(
                                db,
                                p1_timeout_ev,
                                difficulty_beta=get_item_difficulty_beta(
                                    open_rnd.challenge_id, fallback_difficulty=3
                                ),
                                now=timeout_ts,
                            )
                        if open_rnd.player2_passed is None:
                            if locked.is_bot_match:
                                bp, bms = simulate_bot_round_outcome(
                                    locked.id,
                                    open_rnd.round_number,
                                    int(locked.bot_elo or 1000),
                                )
                                open_rnd.player2_passed = bp
                                open_rnd.player2_time_ms = bms
                            else:
                                open_rnd.player2_passed = False
                                open_rnd.player2_time_ms = ROUND_DURATION_SECONDS * 1000
                                if locked.player2_id is not None:
                                    db.add(
                                        build_diagnostic_event(
                                            user_id=locked.player2_id,
                                            concept_slug=open_rnd.concept_slug,
                                            source_mode="arena_pvp",
                                            outcome="timeout",
                                            item_id=open_rnd.challenge_id,
                                            error_category="timeout_pressure",
                                            misconception_label="round_deadline_expired",
                                            misconception_evidence="Arena round timer expired before submission.",
                                            item_difficulty=0.7,
                                            time_spent_ms=ROUND_DURATION_SECONDS * 1000,
                                            under_time_pressure=True,
                                            source_ref_id=f"match:{locked.id}:r{open_rnd.round_number}:{locked.player2_id}:timeout",
                                            created_at=timeout_ts,
                                        )
                                    )
                        open_rnd.round_winner_id = _resolve_round_winner(
                            locked, open_rnd
                        )
                        locked.state_version = int(locked.state_version or 1) + 1
                        all_done = all(
                            r.player1_passed is not None
                            and r.player2_passed is not None
                            for r in all_rounds
                        )
                        if all_done:
                            await _settle_completed_match(
                                db,
                                redis_client,
                                locked,
                                all_rounds,
                                caller_user_id or locked.player1_id,
                            )
                        else:
                            t_now = datetime.now(timezone.utc)
                            locked.round_started_at = t_now
                            locked.round_deadline_at = t_now + timedelta(
                                seconds=ROUND_DURATION_SECONDS
                            )
                            await db.commit()
                            dto = _build_match_state_dto(
                                locked,
                                all_rounds,
                                caller_user_id=caller_user_id,
                                opponent_online=opponent_online,
                            )
                            await _publish_match_event(redis_client, dto)
                    match = locked

    rounds = list(
        (
            await db.execute(
                select(ArenaMatchRound)
                .where(ArenaMatchRound.match_id == match_id)
                .order_by(ArenaMatchRound.round_number.asc())
            )
        ).scalars().all()
    )
    return _build_match_state_dto(
        match,
        rounds,
        caller_user_id=caller_user_id,
        opponent_online=opponent_online,
    )


async def _settle_completed_match(
    db: AsyncSession,
    redis_client: aioredis.Redis,
    match: ArenaRankedMatch,
    rounds: list[ArenaMatchRound],
    requesting_user_id: UUID,
    *,
    forfeit_winner_id: UUID | None = None,
) -> MatchSettlementDTO:
    # Exactly-once idempotency guard
    if match.settled_at is not None:
        raw_s = (match.draft_snapshot_json or {}).get("settlement")
        if isinstance(raw_s, dict):
            return MatchSettlementDTO(**raw_s)
        return MatchSettlementDTO(
            winner_id=match.winner_id,
            player1_score=0,
            player2_score=0,
            player1_elo_before=match.player1_elo_before,
            player1_elo_after=match.player1_elo_after or match.player1_elo_before,
            elo_delta=(match.player1_elo_after or match.player1_elo_before)
            - match.player1_elo_before,
            player2_elo_after=match.player2_elo_after,
            round_deltas=[],
        )

    p1_wins = 0
    p2_wins = 0
    p1_time = 0
    p2_time = 0
    for r in rounds:
        p1_time += int(r.player1_time_ms or 0)
        p2_time += int(r.player2_time_ms or 0)
        if r.round_winner_id == match.player1_id:
            p1_wins += 1
        elif match.player2_id is not None and r.round_winner_id == match.player2_id:
            p2_wins += 1
        elif match.is_bot_match and r.player2_passed and (
            not r.player1_passed
            or (r.player2_time_ms or 10**9) < (r.player1_time_ms or 10**9)
        ):
            p2_wins += 1

    if forfeit_winner_id is not None:
        winner_id: UUID | None = forfeit_winner_id
        p1_score_f = 1.0 if forfeit_winner_id == match.player1_id else 0.0
    elif p1_wins > p2_wins:
        p1_score_f = 1.0
        winner_id = match.player1_id
    elif p2_wins > p1_wins:
        p1_score_f = 0.0
        winner_id = match.player2_id
    elif p1_time < p2_time:
        p1_score_f = 1.0
        winner_id = match.player1_id
    elif p2_time < p1_time:
        p1_score_f = 0.0
        winner_id = match.player2_id
    else:
        p1_score_f = 0.5
        winner_id = None

    p1 = (
        await db.execute(select(User).where(User.id == match.player1_id))
    ).scalar_one()
    p1_new_elo, p1_elo_delta = compute_ranked_elo_update(
        match.player1_elo_before,
        match.player2_elo_before,
        p1_score_f,
        is_bot_match=match.is_bot_match,
    )
    p1.elo_rating = p1_new_elo
    match.player1_elo_after = p1_new_elo

    p2_new_elo: int | None = None
    p2_elo_delta: int | None = None
    if not match.is_bot_match and match.player2_id is not None:
        p2 = (
            await db.execute(select(User).where(User.id == match.player2_id))
        ).scalar_one_or_none()
        if p2 is not None:
            p2_new_elo, p2_elo_delta = compute_ranked_elo_update(
                match.player2_elo_before,
                match.player1_elo_before,
                1.0 - p1_score_f,
                is_bot_match=False,
            )
            p2.elo_rating = p2_new_elo
            match.player2_elo_after = p2_new_elo
    else:
        match.player2_elo_after = match.player2_elo_before

    now_done = datetime.now(timezone.utc)
    match.winner_id = winner_id
    match.status = "forfeited" if forfeit_winner_id is not None else "completed"
    match.completed_at = now_done
    match.settled_at = now_done
    match.state_version = int(match.state_version or 1) + 1

    # Settle per-round concept BKT + league + earned stat bonuses
    day_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    slugs = [r.concept_slug for r in rounds]
    concepts = (
        await db.execute(select(ConceptNode).where(ConceptNode.slug.in_(slugs)))
    ).scalars().all()
    concept_by_slug = {c.slug: c for c in concepts}

    async def _settle_for_player(
        uid: UUID, is_p1: bool, opp_elo: int
    ) -> list[RoundProgressionDeltaDTO]:
        deltas: list[RoundProgressionDeltaDTO] = []
        for rnd in rounds:
            concept = concept_by_slug.get(rnd.concept_slug)
            if concept is None:
                continue
            bkt = (
                await db.execute(
                    select(LearnerBktState).where(
                        LearnerBktState.user_id == uid,
                        LearnerBktState.concept_node_id == concept.id,
                    )
                )
            ).scalar_one_or_none()
            if bkt is None:
                bkt = LearnerBktState(
                    user_id=uid,
                    concept_node_id=concept.id,
                    p_mastery=float(concept.bkt_p_l0),
                )
                db.add(bkt)

            won_round = (rnd.round_winner_id == uid)
            bot_win_counted = True
            bot_cap_reached = False
            if match.is_bot_match and won_round:
                bw_key = _bot_wins_key(uid, rnd.concept_slug, day_utc)
                cur_count = int((await redis_client.get(bw_key)) or 0)
                if cur_count >= BOT_DAILY_WIN_CAP:
                    bot_win_counted = False
                    bot_cap_reached = True
                else:
                    new_cnt = await redis_client.incr(bw_key)
                    await redis_client.expire(bw_key, BOT_WINS_TTL_SECONDS)
                    if new_cnt > BOT_DAILY_WIN_CAP:
                        bot_win_counted = False
                        bot_cap_reached = True

            base_s = compute_base_four_stats(
                concept.concept_type, concept.difficulty_tier
            )
            delta = apply_arena_duel_outcome(
                current_league=getattr(bkt, "card_league", "unranked"),
                p_mastery=float(bkt.p_mastery),
                solved_practice_count=int(bkt.valid_attempts_count or 0),
                arena_wins=int(getattr(bkt, "arena_wins", 0) or 0),
                arena_losses=int(getattr(bkt, "arena_losses", 0) or 0),
                arena_high_elo_wins=int(getattr(bkt, "arena_high_elo_wins", 0) or 0),
                bonus_logic=int(getattr(bkt, "bonus_logic", 0) or 0),
                bonus_efficiency=int(getattr(bkt, "bonus_efficiency", 0) or 0),
                bonus_memory=int(getattr(bkt, "bonus_memory", 0) or 0),
                bonus_debugging=int(getattr(bkt, "bonus_debugging", 0) or 0),
                base_stats=base_s,
                won=won_round,
                tested_stat=primary_stat_for_concept_type(concept.concept_type),
                opponent_elo=opp_elo,
                is_bot_match=match.is_bot_match,
                bot_win_counted=bot_win_counted,
            )
            bkt.p_mastery = delta.p_mastery_after
            bkt.card_league = delta.new_league
            bkt.arena_wins = delta.arena_wins
            bkt.arena_losses = delta.arena_losses
            bkt.arena_high_elo_wins = delta.arena_high_elo_wins
            bkt.bonus_logic = delta.bonus_logic
            bkt.bonus_efficiency = delta.bonus_efficiency
            bkt.bonus_memory = delta.bonus_memory
            bkt.bonus_debugging = delta.bonus_debugging
            bkt.last_practiced_at = datetime.now(timezone.utc)

            deltas.append(
                RoundProgressionDeltaDTO(
                    round_number=rnd.round_number,
                    concept_slug=rnd.concept_slug,
                    previous_league=delta.previous_league,
                    new_league=delta.new_league,
                    promoted=delta.promoted,
                    stat_increased=delta.stat_increased,
                    new_effective_stats={
                        "logic": delta.new_effective_stats.logic,
                        "efficiency": delta.new_effective_stats.efficiency,
                        "memory": delta.new_effective_stats.memory,
                        "debugging": delta.new_effective_stats.debugging,
                    },
                    p_mastery_before=delta.p_mastery_before,
                    p_mastery_after=delta.p_mastery_after,
                    bot_cap_reached=bot_cap_reached,
                )
            )
        return deltas

    p1_deltas = await _settle_for_player(
        match.player1_id, True, match.player2_elo_before
    )
    p2_deltas: list[RoundProgressionDeltaDTO] = []
    if not match.is_bot_match and match.player2_id is not None:
        p2_deltas = await _settle_for_player(
            match.player2_id, False, match.player1_elo_before
        )

    settlement_dto = MatchSettlementDTO(
        winner_id=winner_id,
        player1_score=p1_wins,
        player2_score=p2_wins,
        player1_elo_before=match.player1_elo_before,
        player1_elo_after=p1_new_elo,
        elo_delta=p1_elo_delta if requesting_user_id == match.player1_id else (p2_elo_delta or 0),
        player2_elo_after=p2_new_elo,
        player2_elo_delta=p2_elo_delta,
        round_deltas=p1_deltas if requesting_user_id == match.player1_id else p2_deltas,
    )
    snap = dict(match.draft_snapshot_json or {})
    snap["settlement"] = settlement_dto.model_dump(mode="json")
    match.draft_snapshot_json = snap

    await db.commit()
    await redis_client.delete(_active_match_key(match.player1_id))
    if match.player2_id is not None:
        await redis_client.delete(_active_match_key(match.player2_id))
    final_dto = _build_match_state_dto(
        match, rounds, caller_user_id=requesting_user_id, opponent_online=False
    )
    await _publish_match_event(redis_client, final_dto)
    return settlement_dto


async def submit_match_round(
    db: AsyncSession,
    redis_client: aioredis.Redis,
    *,
    match_id: UUID,
    round_number: int,
    user_id: UUID,
    source_code: str,
    language: Language | None = None,
    elapsed_ms: int | None = None,
    background_tasks: BackgroundTasks | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    llm_client: object | None = None,
) -> RoundSubmitResponse:
    """Execute a player's round submission via sandbox, advance round, or settle after Round 3."""
    if round_number not in (1, 2, 3):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="round_number must be 1, 2, or 3",
        )

    match = (
        await db.execute(
            select(ArenaRankedMatch).where(ArenaRankedMatch.id == match_id)
        )
    ).scalar_one_or_none()
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Ranked match not found"
        )
    if match.status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ranked match is already completed",
        )
    if user_id != match.player1_id and user_id != match.player2_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not a participant in this match",
        )

    rnd = (
        await db.execute(
            select(ArenaMatchRound).where(
                ArenaMatchRound.match_id == match_id,
                ArenaMatchRound.round_number == round_number,
            )
        )
    ).scalar_one_or_none()
    if rnd is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Match round not found"
        )

    # Reject duplicate submission for the same (match_id, round_number, user_id) with 409
    already_submitted = (
        rnd.player1_passed is not None
        if user_id == match.player1_id
        else rnd.player2_passed is not None
    )
    if already_submitted:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Already submitted for this round",
        )

    submission_received_at = datetime.now(timezone.utc)
    round_start = match.round_started_at or match.created_at
    if round_start.tzinfo is None:
        round_start = round_start.replace(tzinfo=timezone.utc)
    server_solve_ms = max(
        1, int((submission_received_at - round_start).total_seconds() * 1000)
    )

    await touch_player_heartbeat(redis_client, match_id, user_id)

    ch = _CHALLENGE_BY_ID.get(rnd.challenge_id, FALLBACK_CHALLENGE)
    exec_lang: Language = language or ch.language
    specs = [
        TestCaseSpec(
            stdin=tc.stdin,
            expected_stdout=tc.expected_stdout,
            is_hidden=tc.is_hidden,
        )
        for tc in ch.test_cases
    ]
    await db.commit()

    try:
        execution = await execute_code(
            language=exec_lang,
            source_code=source_code,
            test_cases=specs,
            time_limit_ms=2000,
            memory_limit_mb=128,
        )
    except SandboxInfraError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Code execution sandbox unavailable",
        ) from exc

    settlement: MatchSettlementDTO | None = None
    next_round: int | None = None
    round_resolved = False
    round_winner_id: UUID | None = None

    async with _acquire_match_lock(redis_client, match_id):
        match = (
            await db.execute(
                select(ArenaRankedMatch)
                .where(ArenaRankedMatch.id == match_id)
                .with_for_update()
            )
        ).scalar_one()
        rnd = (
            await db.execute(
                select(ArenaMatchRound).where(
                    ArenaMatchRound.match_id == match_id,
                    ArenaMatchRound.round_number == round_number,
                )
            )
        ).scalar_one()

        dup_locked = (
            rnd.player1_passed is not None
            if user_id == match.player1_id
            else rnd.player2_passed is not None
        )
        if dup_locked:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Already submitted for this round",
            )

        if user_id == match.player1_id:
            rnd.player1_passed = execution.passed
            rnd.player1_time_ms = server_solve_ms
        else:
            rnd.player2_passed = execution.passed
            rnd.player2_time_ms = server_solve_ms

        arena_source_mode = "arena_bot" if match.is_bot_match else "arena_pvp"
        arena_cls = classify_mistake_deterministic(
            language=exec_lang,
            phase=execution.phase,
            exit_code=execution.exit_code,
            stderr=execution.stderr,
            passed=execution.passed,
            timed_out=execution.timed_out,
            test_results=execution.test_results,
            under_time_pressure=True,
            source_code=source_code,
        )
        arena_outcome = (
            "timeout"
            if execution.timed_out
            else ("pass" if execution.passed else "fail")
        )
        arena_diag_event = build_diagnostic_event(
            user_id=user_id,
            concept_slug=rnd.concept_slug,
            source_mode=arena_source_mode,
            outcome=arena_outcome,
            item_id=rnd.challenge_id,
            error_category=arena_cls.error_category,
            misconception_label=arena_cls.misconception_label,
            misconception_evidence=arena_cls.misconception_evidence,
            item_difficulty=0.7,
            time_spent_ms=server_solve_ms,
            under_time_pressure=True,
            source_ref_id=f"match:{match.id}:r{round_number}:{user_id}",
            created_at=submission_received_at,
        )
        db.add(arena_diag_event)
        await db.flush()
        await process_diagnostic_event(
            db,
            arena_diag_event,
            difficulty_beta=get_item_difficulty_beta(
                rnd.challenge_id, fallback_difficulty=3
            ),
            now=submission_received_at,
        )
        if execution.passed:
            concept_row = (
                await db.execute(
                    select(ConceptNode.id).where(ConceptNode.slug == rnd.concept_slug)
                )
            ).scalar_one_or_none()
            if concept_row is not None:
                await resolve_scoped_doubts(
                    db,
                    user_id=user_id,
                    concept_node_id=concept_row,
                    passed_skill_tags=arena_diag_event.skill_tags,
                    is_high_proof=True,
                    now=submission_received_at,
                )
        if (
            arena_cls.error_category in ("logic_boundary", "logic_state_mutation")
            and background_tasks is not None
            and session_factory is not None
            and llm_client is not None
        ):
            failed_tcs = [tc for tc in execution.test_results if not tc.passed]
            fail_summary = f"{len(failed_tcs)}/{len(execution.test_results)} arena tests failed"
            background_tasks.add_task(
                enrich_misconception_async,
                session_factory,
                arena_diag_event.id,
                problem_statement=ch.prompt,
                source_code=source_code,
                failing_test_summary=fail_summary,
                llm_client=llm_client,  # type: ignore[arg-type]
            )

        if match.is_bot_match and rnd.player2_passed is None:
            bot_passed, bot_ms = simulate_bot_round_outcome(
                match.id, round_number, int(match.bot_elo or 1000)
            )
            rnd.player2_passed = bot_passed
            rnd.player2_time_ms = bot_ms

        round_resolved = (rnd.player1_passed is not None) and (
            rnd.player2_passed is not None
        )
        if round_resolved:
            rnd.round_winner_id = _resolve_round_winner(match, rnd)
            round_winner_id = rnd.round_winner_id

        match.state_version = int(match.state_version or 1) + 1
        all_rounds = list(
            (
                await db.execute(
                    select(ArenaMatchRound)
                    .where(ArenaMatchRound.match_id == match_id)
                    .order_by(ArenaMatchRound.round_number.asc())
                )
            ).scalars().all()
        )
        all_done = all(
            r.player1_passed is not None and r.player2_passed is not None
            for r in all_rounds
        )

        if all_done and match.status == "active" and match.settled_at is None:
            settlement = await _settle_completed_match(
                db, redis_client, match, all_rounds, user_id
            )
        else:
            if round_resolved and not all_done:
                t_now = datetime.now(timezone.utc)
                match.round_started_at = t_now
                match.round_deadline_at = t_now + timedelta(
                    seconds=ROUND_DURATION_SECONDS
                )
            await db.commit()
            next_round = next(
                (
                    r.round_number
                    for r in all_rounds
                    if r.player1_passed is None or r.player2_passed is None
                ),
                None,
            )
            pub_dto = _build_match_state_dto(
                match, all_rounds, caller_user_id=user_id, opponent_online=True
            )
            await _publish_match_event(redis_client, pub_dto)

    return RoundSubmitResponse(
        match_id=match.id,
        round_number=round_number,
        state_version=int(match.state_version or 1),
        server_time=datetime.now(timezone.utc),
        passed=execution.passed,
        runtime_ms=execution.runtime_ms,
        solve_time_ms=server_solve_ms,
        stderr=execution.stderr,
        round_resolved=round_resolved,
        round_winner_id=round_winner_id,
        match_status=match.status,  # type: ignore[arg-type]
        next_round=next_round,
        settlement=settlement,
    )
