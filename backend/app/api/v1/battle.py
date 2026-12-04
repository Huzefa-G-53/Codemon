from datetime import datetime, timezone
import json
import secrets
from typing import Any, Literal, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.redis import get_redis
from app.models.cognitive import BattleMatch, LearnerBktState
from app.models.concept import ConceptNode, PrerequisiteEdge
from app.models.user import User
from app.schemas.battle import (
    BattleBossStateDTO,
    BattleCardDTO,
    BattleDrawRequest,
    BattleDrawResponse,
    BattleLobbyResponse,
    BattleMatchHistoryDTO,
    BattleResolveRequest,
    BattleStartRequest,
    BattleStateResponse,
    BattleTurnResponse,
    BossCatalogDTO,
    CardStatsDTO,
    LeaderboardEntryDTO,
    PvpAnswerRequest,
    PvpChallengeDTO,
    PvpCreateRequest,
    PvpJoinRequest,
    PvpPlayRequest,
    PvpRoomResponse,
    PvpRoundResultDTO,
    PvpSeatDTO,
)
from app.services.battle_engine import (
    BOSS_BY_SLUG,
    BOSS_CATALOG,
    CODE_PATCH_CHALLENGES,
    FALLBACK_CHALLENGE,
    CardStats,
    CodePatchChallenge,
    compute_base_attack,
    compute_card_power,
    compute_elo_update,
    compute_fifa_card_stats,
    resolve_turn_combat,
    select_challenge_for_concept,
)
from app.services.domain_types import (
    ConceptType,
    ExecutionResult,
    PedagogyStrategy,
    SandboxInfraError,
    SkillEdgeInput,
    SkillNodeInput,
)
from app.services.error_classifier import classify_error
from app.services.sandbox_runner import _scrub_trace_error, execute_code
from app.services.skill_tree_engine import compute_skill_tree

battle_router = APIRouter(prefix="/battle", tags=["battle"])

BATTLE_TTL_SECONDS = 1800
CHALLENGE_BY_ID: dict[str, CodePatchChallenge] = {
    c.challenge_id: c for c in CODE_PATCH_CHALLENGES
}
CHALLENGE_BY_ID[FALLBACK_CHALLENGE.challenge_id] = FALLBACK_CHALLENGE


def _battle_redis_key(battle_id: str) -> str:
    return f"codemon:battle:{battle_id}"


def _stats_from_dict(raw: dict[str, Any] | None) -> CardStats | None:
    if not raw:
        return None
    return CardStats(
        ovr=int(raw["ovr"]),
        rarity=raw["rarity"],
        logic=int(raw["logic"]),
        memory=int(raw["memory"]),
        syntax=int(raw["syntax"]),
        debug=int(raw["debug"]),
        tracing=int(raw["tracing"]),
        power=int(raw["power"]),
    )


def _build_patch_feedback(
    challenge: CodePatchChallenge, execution: ExecutionResult
) -> tuple[str | None, str | None]:
    """Return (classified_error_tag, scrubbed_feedback) for a failed code-patch run."""
    if execution.passed:
        return None, None

    error_tag = classify_error(
        language=challenge.language,
        phase=execution.phase,
        exit_code=execution.exit_code,
        stderr=execution.stderr,
        passed=False,
        timed_out=execution.timed_out,
    )
    if execution.timed_out:
        return error_tag, "Execution timed out — check loop termination or base cases."

    scrubbed_err = _scrub_trace_error(execution.stderr)
    if scrubbed_err:
        return error_tag, scrubbed_err[:600]

    for tc in execution.test_results:
        if not tc.passed:
            if tc.is_hidden:
                return error_tag, f"Failed hidden test case #{tc.index + 1}."
            return (
                error_tag,
                f"Output mismatch on sample test: expected {tc.expected_stdout.strip()!r}, got {tc.actual_stdout.strip()!r}.",
            )
    return error_tag, "Patch did not pass all verification test cases."


async def _grade_patch(
    challenge: CodePatchChallenge, submitted_code: str
) -> tuple[bool, str | None, str | None]:
    """Run submitted patch inside sandbox and return (passed, error_tag, feedback)."""
    try:
        execution = await execute_code(
            language=challenge.language,
            source_code=submitted_code,
            test_cases=list(challenge.test_cases),
            time_limit_ms=2000,
            memory_limit_mb=128,
        )
    except SandboxInfraError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Code execution sandbox unavailable",
        ) from exc

    error_tag, feedback = _build_patch_feedback(challenge, execution)
    return execution.passed, error_tag, feedback


async def _build_player_deck(
    db: AsyncSession, user_id: UUID
) -> list[BattleCardDTO]:
    concepts = (
        await db.execute(
            select(ConceptNode).order_by(
                ConceptNode.difficulty_tier.asc(), ConceptNode.slug.asc()
            )
        )
    ).scalars().all()
    edges = (await db.execute(select(PrerequisiteEdge))).scalars().all()
    bkt_states = (
        await db.execute(
            select(LearnerBktState).where(LearnerBktState.user_id == user_id)
        )
    ).scalars().all()
    bkt_by_concept = {s.concept_node_id: s for s in bkt_states}
    error_counts_by_id = {
        str(s.concept_node_id): dict(s.error_taxonomy_counts or {})
        for s in bkt_states
    }

    node_inputs: list[SkillNodeInput] = []
    for concept in concepts:
        state = bkt_by_concept.get(concept.id)
        node_inputs.append(
            SkillNodeInput(
                id=str(concept.id),
                slug=concept.slug,
                title=concept.title,
                description=concept.description,
                concept_type=cast(ConceptType, concept.concept_type),
                difficulty_tier=concept.difficulty_tier,
                mastery_threshold=float(concept.mastery_threshold),
                p_mastery=(
                    float(state.p_mastery)
                    if state is not None
                    else float(concept.bkt_p_l0)
                ),
                valid_attempts_count=(
                    int(state.valid_attempts_count) if state is not None else 0
                ),
                preferred_pedagogy=cast(
                    PedagogyStrategy,
                    state.preferred_pedagogy
                    if state is not None
                    else "analogy_first",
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
        unlock_all=settings.CODEMON_UNLOCK_ALL_NODES,
    )

    deck: list[BattleCardDTO] = []
    for node in computed:
        if node.status in ("UNLOCKED", "MASTERED"):
            _, is_sealed = compute_card_power(
                node.p_mastery, node.valid_attempts_count
            )
            fifa = compute_fifa_card_stats(
                node.p_mastery,
                node.valid_attempts_count,
                error_counts_by_id.get(node.id),
            )
            attack_power = compute_base_attack(0, fifa)
            deck.append(
                BattleCardDTO(
                    concept_id=node.id,
                    slug=node.slug,
                    title=node.title,
                    concept_type=node.concept_type,
                    p_mastery=node.p_mastery,
                    attack_power=attack_power,
                    is_sealed=is_sealed,
                    ovr=fifa.ovr,
                    rarity=fifa.rarity,
                    stats=CardStatsDTO(
                        ovr=fifa.ovr,
                        rarity=fifa.rarity,
                        logic=fifa.logic,
                        memory=fifa.memory,
                        syntax=fifa.syntax,
                        debug=fifa.debug,
                        tracing=fifa.tracing,
                        power=fifa.power,
                    ),
                )
            )
    return deck


async def _build_guest_deck(db: AsyncSession) -> list[BattleCardDTO]:
    concepts = (
        await db.execute(
            select(ConceptNode)
            .order_by(ConceptNode.difficulty_tier.asc(), ConceptNode.slug.asc())
            .limit(6)
        )
    ).scalars().all()
    deck: list[BattleCardDTO] = []
    for concept in concepts:
        p_mastery = 0.50
        valid_attempts = 2
        _, is_sealed = compute_card_power(p_mastery, valid_attempts)
        fifa = compute_fifa_card_stats(p_mastery, valid_attempts, None)
        attack_power = compute_base_attack(0, fifa)
        deck.append(
            BattleCardDTO(
                concept_id=str(concept.id),
                slug=concept.slug,
                title=concept.title,
                concept_type=cast(ConceptType, concept.concept_type),
                p_mastery=p_mastery,
                attack_power=attack_power,
                is_sealed=is_sealed,
                ovr=fifa.ovr,
                rarity=fifa.rarity,
                stats=CardStatsDTO(
                    ovr=fifa.ovr,
                    rarity=fifa.rarity,
                    logic=fifa.logic,
                    memory=fifa.memory,
                    syntax=fifa.syntax,
                    debug=fifa.debug,
                    tracing=fifa.tracing,
                    power=fifa.power,
                ),
            )
        )
    return deck


def _to_battle_state_response(raw: dict[str, Any]) -> BattleStateResponse:
    return BattleStateResponse(
        battle_id=raw["battle_id"],
        user_id=UUID(raw["user_id"]),
        boss=BattleBossStateDTO(**raw["boss"]),
        player_max_hp=int(raw["player_max_hp"]),
        player_hp=int(raw["player_hp"]),
        turn=int(raw["turn"]),
        deck=[BattleCardDTO(**c) for c in raw["deck"]],
        status=cast(Literal["ACTIVE", "WIN", "LOSS"], raw["status"]),
        has_pending_challenge=raw.get("pending_challenge") is not None,
    )


@battle_router.get("/lobby/{user_id}", response_model=BattleLobbyResponse)
async def get_battle_lobby(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> BattleLobbyResponse:
    """Return playable concept deck, boss catalog, and recent match history."""
    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    deck = await _build_player_deck(db, user.id)
    matches = (
        await db.execute(
            select(BattleMatch)
            .where(BattleMatch.user_id == user.id)
            .order_by(BattleMatch.created_at.desc())
            .limit(5)
        )
    ).scalars().all()

    return BattleLobbyResponse(
        user_id=user.id,
        username=user.username,
        elo_rating=user.elo_rating,
        deck=deck,
        bosses=[
            BossCatalogDTO(
                slug=b.slug,
                name=b.name,
                tier=b.tier,
                boss_elo=b.boss_elo,
                max_hp=b.max_hp,
                attack_power=b.attack_power,
                specialty=b.specialty,
                description=b.description,
            )
            for b in BOSS_CATALOG
        ],
        recent_matches=[
            BattleMatchHistoryDTO(
                id=m.id,
                boss_slug=m.boss_slug,
                boss_name=m.boss_name,
                boss_elo=m.boss_elo,
                outcome=cast(Literal["WIN", "LOSS"], m.outcome),
                turns_taken=m.turns_taken,
                elo_before=m.elo_before,
                elo_after=m.elo_after,
                elo_delta=m.elo_delta,
                created_at=m.created_at,
            )
            for m in matches
        ],
    )


@battle_router.post("/start", response_model=BattleStateResponse)
async def start_battle(
    payload: BattleStartRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
) -> BattleStateResponse:
    """Initialize a new 1v1 TCG boss battle in Redis."""
    user = (
        await db.execute(select(User).where(User.id == payload.user_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    boss = BOSS_BY_SLUG.get(payload.boss_slug)
    if boss is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Boss not found"
        )

    deck = await _build_player_deck(db, user.id)
    if not deck:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Player has no unlocked concept cards",
        )

    battle_id = str(uuid4())
    battle_state: dict[str, Any] = {
        "battle_id": battle_id,
        "user_id": str(user.id),
        "boss": {
            "slug": boss.slug,
            "name": boss.name,
            "boss_elo": boss.boss_elo,
            "max_hp": boss.max_hp,
            "hp": boss.max_hp,
            "attack_power": boss.attack_power,
            "specialty": boss.specialty,
        },
        "player_max_hp": 100,
        "player_hp": 100,
        "turn": 1,
        "deck": [card.model_dump() for card in deck],
        "used_challenge_ids": [],
        "pending_challenge": None,
        "status": "ACTIVE",
    }

    await redis_client.set(
        _battle_redis_key(battle_id),
        json.dumps(battle_state),
        ex=BATTLE_TTL_SECONDS,
    )
    return _to_battle_state_response(battle_state)


@battle_router.post("/{battle_id}/draw", response_model=BattleDrawResponse)
async def draw_challenge(
    battle_id: str,
    payload: BattleDrawRequest,
    redis_client: aioredis.Redis = Depends(get_redis),
) -> BattleDrawResponse:
    """Draw a code-patch challenge for the selected concept card without leaking hidden test cases."""
    raw_json = await redis_client.get(_battle_redis_key(battle_id))
    if raw_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Battle session not found"
        )

    state = json.loads(raw_json)
    if state.get("status") != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Battle is already completed",
        )

    card = next(
        (c for c in state["deck"] if c["slug"] == payload.concept_slug), None
    )
    if card is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Selected card is not in player's deck",
        )

    used_ids: list[str] = list(state.get("used_challenge_ids", []))
    challenge = select_challenge_for_concept(payload.concept_slug, used_ids)
    used_ids.append(challenge.challenge_id)

    state["used_challenge_ids"] = used_ids
    state["pending_challenge"] = {
        "challenge_id": challenge.challenge_id,
        "concept_slug": payload.concept_slug,
        "card_attack_power": int(card["attack_power"]),
        "card_stats": card.get("stats"),
        "untimed": bool(payload.untimed),
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "time_limit_seconds": challenge.time_limit_seconds,
    }

    await redis_client.set(
        _battle_redis_key(battle_id),
        json.dumps(state),
        ex=BATTLE_TTL_SECONDS,
    )

    return BattleDrawResponse(
        challenge_id=challenge.challenge_id,
        concept_slug=payload.concept_slug,
        title=challenge.title,
        prompt=challenge.prompt,
        language=challenge.language,
        buggy_code=challenge.buggy_code,
        sample_input=challenge.sample_input,
        expected_output=challenge.expected_output,
        time_limit_seconds=challenge.time_limit_seconds,
        card_attack_power=int(card["attack_power"]),
        untimed=bool(payload.untimed),
    )


@battle_router.post("/{battle_id}/resolve", response_model=BattleTurnResponse)
async def resolve_turn(
    battle_id: str,
    payload: BattleResolveRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
) -> BattleTurnResponse:
    """Grade the submitted code patch in sandbox, resolve FIFA stat combat, and persist Elo on end."""
    raw_json = await redis_client.get(_battle_redis_key(battle_id))
    if raw_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Battle session not found"
        )

    state = json.loads(raw_json)
    if state.get("status") != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Battle is already completed",
        )

    pending = state.get("pending_challenge")
    if pending is None or pending.get("challenge_id") != payload.challenge_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No matching active challenge to resolve",
        )

    challenge = CHALLENGE_BY_ID.get(payload.challenge_id, FALLBACK_CHALLENGE)
    issued_at = datetime.fromisoformat(pending["issued_at"])
    elapsed_seconds = max(
        0.0, (datetime.now(timezone.utc) - issued_at).total_seconds()
    )

    # Grade code in isolated sandbox before acquiring any DB locks
    passed, error_tag, feedback = await _grade_patch(
        challenge, payload.submitted_code
    )

    boss_spec = BOSS_BY_SLUG.get(state["boss"]["slug"])
    boss_specialty = cast(
        ConceptType | None,
        state["boss"].get("specialty")
        or (boss_spec.specialty if boss_spec else None),
    )

    combat = resolve_turn_combat(
        attack_power=int(pending["card_attack_power"]),
        is_correct=passed,
        elapsed_seconds=elapsed_seconds,
        time_limit_seconds=float(pending["time_limit_seconds"]),
        boss_attack=int(state["boss"]["attack_power"]),
        card_stats=_stats_from_dict(pending.get("card_stats")),
        card_concept_slug=str(pending.get("concept_slug", "")),
        boss_specialty=boss_specialty,
        untimed=bool(pending.get("untimed", False)),
    )

    state["boss"]["hp"] = max(0, int(state["boss"]["hp"]) - combat.damage_to_boss)
    state["player_hp"] = max(
        0, int(state["player_hp"]) - combat.damage_to_player
    )
    state["pending_challenge"] = None

    turns_taken = int(state["turn"])
    elo_before: int | None = None
    elo_after: int | None = None
    elo_delta: int | None = None

    if state["boss"]["hp"] <= 0 or state["player_hp"] <= 0:
        won = state["boss"]["hp"] <= 0
        outcome: Literal["WIN", "LOSS"] = "WIN" if won else "LOSS"
        state["status"] = outcome

        user_uuid = UUID(state["user_id"])
        user = (
            await db.execute(
                select(User).where(User.id == user_uuid).with_for_update()
            )
        ).scalar_one_or_none()
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
            )

        elo_before = user.elo_rating
        new_elo, delta = compute_elo_update(
            player_elo=elo_before,
            boss_elo=int(state["boss"]["boss_elo"]),
            won=won,
        )
        user.elo_rating = new_elo
        elo_after = new_elo
        elo_delta = delta

        match_row = BattleMatch(
            user_id=user.id,
            boss_slug=state["boss"]["slug"],
            boss_name=state["boss"]["name"],
            boss_elo=int(state["boss"]["boss_elo"]),
            outcome=outcome,
            turns_taken=turns_taken,
            elo_before=elo_before,
            elo_after=new_elo,
            elo_delta=delta,
        )
        db.add(match_row)
        await db.commit()

        await redis_client.set(
            _battle_redis_key(battle_id),
            json.dumps(state),
            ex=300,
        )
    else:
        state["turn"] = turns_taken + 1
        await redis_client.set(
            _battle_redis_key(battle_id),
            json.dumps(state),
            ex=BATTLE_TTL_SECONDS,
        )

    return BattleTurnResponse(
        passed=combat.is_correct,
        is_correct=combat.is_correct,
        timed_out=combat.timed_out,
        is_crit=combat.is_crit,
        explanation=challenge.explanation,
        feedback=feedback,
        classified_error_tag=error_tag,
        modifiers_triggered=list(combat.modifiers_triggered),
        damage_to_boss=combat.damage_to_boss,
        damage_to_player=combat.damage_to_player,
        speed_bonus=combat.speed_bonus,
        elo_before=elo_before,
        elo_after=elo_after,
        elo_delta=elo_delta,
        battle=_to_battle_state_response(state),
    )


# ---------------------------------------------------------------------------
# 1v1 Friend PvP Room Duels (Hardened Seat Tokens, Alternating Topics, Ranked Guard)
# ---------------------------------------------------------------------------

PVP_ROOM_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _pvp_redis_key(room_code: str) -> str:
    return f"codemon:pvp:{room_code.upper()}"


def _generate_room_code() -> str:
    return "".join(secrets.choice(PVP_ROOM_ALPHABET) for _ in range(6))


def _verify_seat_token(seat_obj: dict[str, Any], provided_token: str) -> None:
    expected = str(seat_obj.get("token") or "")
    if not expected or not secrets.compare_digest(provided_token, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing seat authentication token",
        )


def _to_pvp_room_response(
    raw: dict[str, Any],
    *,
    seat_token: str | None = None,
) -> PvpRoomResponse:
    host_raw = raw["host"]
    guest_raw = raw.get("guest")
    chal_raw = raw.get("active_challenge")
    res_raw = raw.get("last_round_result")

    return PvpRoomResponse(
        room_code=raw["room_code"],
        status=cast(Literal["WAITING", "ACTIVE", "WIN", "LOSS"], raw["status"]),
        ranked=bool(raw.get("ranked", False)),
        round_number=int(raw["round_number"]),
        round_phase=cast(Literal["PICK", "CHALLENGE", "DONE"], raw["round_phase"]),
        seat_token=seat_token,
        host=PvpSeatDTO(
            name=host_raw["name"],
            elo=int(host_raw["elo"]),
            hp=int(host_raw["hp"]),
            max_hp=int(host_raw["max_hp"]),
            picked_slug=host_raw.get("picked_slug"),
            has_answered=host_raw.get("answer") is not None,
            deck=[BattleCardDTO(**c) for c in host_raw["deck"]],
        ),
        guest=(
            PvpSeatDTO(
                name=guest_raw["name"],
                elo=int(guest_raw["elo"]),
                hp=int(guest_raw["hp"]),
                max_hp=int(guest_raw["max_hp"]),
                picked_slug=guest_raw.get("picked_slug"),
                has_answered=guest_raw.get("answer") is not None,
                deck=[BattleCardDTO(**c) for c in guest_raw["deck"]],
            )
            if guest_raw is not None
            else None
        ),
        active_challenge=(
            PvpChallengeDTO(
                challenge_id=chal_raw["challenge_id"],
                concept_slug=chal_raw["concept_slug"],
                title=chal_raw["title"],
                prompt=chal_raw["prompt"],
                language=chal_raw["language"],
                buggy_code=chal_raw["buggy_code"],
                sample_input=chal_raw["sample_input"],
                expected_output=chal_raw["expected_output"],
                time_limit_seconds=int(chal_raw["time_limit_seconds"]),
            )
            if chal_raw is not None
            else None
        ),
        last_round_result=(
            PvpRoundResultDTO(**res_raw) if res_raw is not None else None
        ),
        elo_before=raw.get("elo_before"),
        elo_after=raw.get("elo_after"),
        elo_delta=raw.get("elo_delta"),
    )


@battle_router.post("/pvp/create", response_model=PvpRoomResponse)
async def create_pvp_room(
    payload: PvpCreateRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
) -> PvpRoomResponse:
    """Create a 6-character PvP duel room in Redis and issue host's secret seat_token."""
    user = (
        await db.execute(select(User).where(User.id == payload.user_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    deck = await _build_player_deck(db, user.id)
    if not deck:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Host has no unlocked concept cards",
        )

    room_code = _generate_room_code()
    for _ in range(5):
        if await redis_client.get(_pvp_redis_key(room_code)) is None:
            break
        room_code = _generate_room_code()

    host_token = secrets.token_urlsafe(24)
    room_state: dict[str, Any] = {
        "room_code": room_code,
        "status": "WAITING",
        "ranked": False,
        "round_number": 1,
        "round_phase": "PICK",
        "host": {
            "user_id": str(user.id),
            "token": host_token,
            "name": user.username,
            "elo": user.elo_rating,
            "hp": 100,
            "max_hp": 100,
            "deck": [c.model_dump() for c in deck],
            "picked_slug": None,
            "answer": None,
        },
        "guest": None,
        "used_challenge_ids": [],
        "active_challenge": None,
        "last_round_result": None,
        "elo_before": None,
        "elo_after": None,
        "elo_delta": None,
    }

    await redis_client.set(
        _pvp_redis_key(room_code),
        json.dumps(room_state),
        ex=BATTLE_TTL_SECONDS,
    )
    return _to_pvp_room_response(room_state, seat_token=host_token)


@battle_router.post("/pvp/join", response_model=PvpRoomResponse)
async def join_pvp_room(
    payload: PvpJoinRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
) -> PvpRoomResponse:
    """Join an existing WAITING PvP duel room as Guest and issue guest's secret seat_token."""
    code = payload.room_code.strip().upper()
    raw_json = await redis_client.get(_pvp_redis_key(code))
    if raw_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PvP room not found"
        )

    state = json.loads(raw_json)
    if state.get("status") != "WAITING" or state.get("guest") is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PvP room is not open for joining",
        )

    guest_elo = 1200
    guest_uid_str: str | None = None
    if payload.guest_user_id is not None:
        guest_user = (
            await db.execute(
                select(User).where(User.id == payload.guest_user_id)
            )
        ).scalar_one_or_none()
        if guest_user is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Guest user not found",
            )
        guest_elo = guest_user.elo_rating
        guest_uid_str = str(guest_user.id)
        guest_deck = await _build_player_deck(db, guest_user.id)
    else:
        guest_deck = await _build_guest_deck(db)

    if not guest_deck:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Guest deck could not be built",
        )

    guest_token = secrets.token_urlsafe(24)
    host_uid_str = state["host"].get("user_id")
    is_ranked = bool(guest_uid_str and host_uid_str and guest_uid_str != host_uid_str)

    state["ranked"] = is_ranked
    state["guest"] = {
        "user_id": guest_uid_str,
        "token": guest_token,
        "name": payload.guest_name.strip(),
        "elo": guest_elo,
        "hp": 100,
        "max_hp": 100,
        "deck": [c.model_dump() for c in guest_deck],
        "picked_slug": None,
        "answer": None,
    }
    state["status"] = "ACTIVE"
    state["round_phase"] = "PICK"

    await redis_client.set(
        _pvp_redis_key(code),
        json.dumps(state),
        ex=BATTLE_TTL_SECONDS,
    )
    return _to_pvp_room_response(state, seat_token=guest_token)


@battle_router.get("/pvp/{room_code}", response_model=PvpRoomResponse)
async def get_pvp_room(
    room_code: str,
    redis_client: aioredis.Redis = Depends(get_redis),
) -> PvpRoomResponse:
    """Poll sanitized PvP room state (never exposes seat tokens or hidden test cases)."""
    raw_json = await redis_client.get(_pvp_redis_key(room_code))
    if raw_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PvP room not found"
        )
    return _to_pvp_room_response(json.loads(raw_json))


@battle_router.post("/pvp/{room_code}/play", response_model=PvpRoomResponse)
async def play_pvp_card(
    room_code: str,
    payload: PvpPlayRequest,
    redis_client: aioredis.Redis = Depends(get_redis),
) -> PvpRoomResponse:
    """Lock in a seat's card choice; once both pick, alternate topic by odd/even round."""
    code = room_code.strip().upper()
    raw_json = await redis_client.get(_pvp_redis_key(code))
    if raw_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PvP room not found"
        )

    state = json.loads(raw_json)
    if state.get("status") != "ACTIVE" or state.get("round_phase") != "PICK":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Room is not in card selection phase",
        )

    seat_obj = state.get(payload.seat)
    if seat_obj is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Seat is not occupied",
        )
    _verify_seat_token(seat_obj, payload.seat_token)

    card = next(
        (c for c in seat_obj["deck"] if c["slug"] == payload.concept_slug), None
    )
    if card is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Selected card is not in seat's deck",
        )

    seat_obj["picked_slug"] = payload.concept_slug

    host_slug = state["host"].get("picked_slug")
    guest_slug = state["guest"].get("picked_slug")
    if host_slug and guest_slug:
        host_card = next(
            c for c in state["host"]["deck"] if c["slug"] == host_slug
        )
        guest_card = next(
            c for c in state["guest"]["deck"] if c["slug"] == guest_slug
        )
        # Alternate challenge topic: host_slug on odd rounds (1,3,..), guest_slug on even rounds (2,4,..)
        round_num = int(state["round_number"])
        target_slug = host_slug if (round_num % 2 == 1) else guest_slug

        used_ids: list[str] = list(state.get("used_challenge_ids", []))
        challenge = select_challenge_for_concept(target_slug, used_ids)
        used_ids.append(challenge.challenge_id)

        state["used_challenge_ids"] = used_ids
        state["round_phase"] = "CHALLENGE"
        state["host"]["answer"] = None
        state["guest"]["answer"] = None
        state["active_challenge"] = {
            "challenge_id": challenge.challenge_id,
            "concept_slug": challenge.concept_slug,
            "title": challenge.title,
            "prompt": challenge.prompt,
            "language": challenge.language,
            "buggy_code": challenge.buggy_code,
            "sample_input": challenge.sample_input,
            "expected_output": challenge.expected_output,
            "issued_at": datetime.now(timezone.utc).isoformat(),
            "time_limit_seconds": challenge.time_limit_seconds,
            "host_attack": int(host_card["attack_power"]),
            "guest_attack": int(guest_card["attack_power"]),
            "host_stats": host_card.get("stats"),
            "guest_stats": guest_card.get("stats"),
        }

    await redis_client.set(
        _pvp_redis_key(code),
        json.dumps(state),
        ex=BATTLE_TTL_SECONDS,
    )
    return _to_pvp_room_response(state)


@battle_router.post("/pvp/{room_code}/answer", response_model=PvpRoomResponse)
async def answer_pvp_challenge(
    room_code: str,
    payload: PvpAnswerRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
) -> PvpRoomResponse:
    """Grade a seat's code patch; once both submit, resolve combat and apply Elo if ranked."""
    code = room_code.strip().upper()
    raw_json = await redis_client.get(_pvp_redis_key(code))
    if raw_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PvP room not found"
        )

    state = json.loads(raw_json)
    if state.get("status") != "ACTIVE" or state.get("round_phase") != "CHALLENGE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Room is not in active challenge phase",
        )

    chal = state.get("active_challenge")
    if chal is None or chal.get("challenge_id") != payload.challenge_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No matching active challenge",
        )

    seat_obj = state.get(payload.seat)
    if seat_obj is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Seat is not occupied"
        )
    _verify_seat_token(seat_obj, payload.seat_token)

    if seat_obj.get("answer") is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Seat already submitted an answer for this round",
        )

    challenge_obj = CHALLENGE_BY_ID.get(chal["challenge_id"], FALLBACK_CHALLENGE)
    issued_at = datetime.fromisoformat(chal["issued_at"])
    elapsed_seconds = max(
        0.0, (datetime.now(timezone.utc) - issued_at).total_seconds()
    )

    passed, error_tag, feedback = await _grade_patch(
        challenge_obj, payload.submitted_code
    )
    seat_obj["answer"] = {
        "passed": passed,
        "error_tag": error_tag,
        "feedback": feedback,
        "elapsed_seconds": elapsed_seconds,
    }

    host_ans = state["host"].get("answer")
    guest_ans = state["guest"].get("answer")

    if host_ans is not None and guest_ans is not None:
        time_limit = float(chal["time_limit_seconds"])
        host_stats = _stats_from_dict(chal.get("host_stats"))
        guest_stats = _stats_from_dict(chal.get("guest_stats"))

        host_combat = resolve_turn_combat(
            attack_power=int(chal["host_attack"]),
            is_correct=bool(host_ans["passed"]),
            elapsed_seconds=float(host_ans["elapsed_seconds"]),
            time_limit_seconds=time_limit,
            boss_attack=0,
            card_stats=host_stats,
        )
        guest_combat = resolve_turn_combat(
            attack_power=int(chal["guest_attack"]),
            is_correct=bool(guest_ans["passed"]),
            elapsed_seconds=float(guest_ans["elapsed_seconds"]),
            time_limit_seconds=time_limit,
            boss_attack=0,
            card_stats=guest_stats,
        )

        host_dmg = host_combat.damage_to_boss
        guest_dmg = guest_combat.damage_to_boss
        host_mods = list(host_combat.modifiers_triggered)
        guest_mods = list(guest_combat.modifiers_triggered)

        # Apply Memory Shield mitigation when defender fails and holds MEM >= 80
        if host_dmg > 0 and not guest_combat.is_correct and guest_stats and guest_stats.memory >= 80:
            host_dmg = int(host_dmg * 0.65 + 0.5)
            guest_mods.append("Memory Shield -35%")
        if guest_dmg > 0 and not host_combat.is_correct and host_stats and host_stats.memory >= 80:
            guest_dmg = int(guest_dmg * 0.65 + 0.5)
            host_mods.append("Memory Shield -35%")

        state["guest"]["hp"] = max(0, int(state["guest"]["hp"]) - host_dmg)
        state["host"]["hp"] = max(0, int(state["host"]["hp"]) - guest_dmg)

        combined_mods = list(dict.fromkeys([*host_mods, *guest_mods]))
        state["last_round_result"] = {
            "explanation": challenge_obj.explanation,
            "host_correct": host_combat.is_correct,
            "guest_correct": guest_combat.is_correct,
            "host_damage_dealt": host_dmg,
            "guest_damage_dealt": guest_dmg,
            "modifiers_triggered": combined_mods,
            "host_modifiers": host_mods,
            "guest_modifiers": guest_mods,
            "feedback": host_ans.get("feedback") or guest_ans.get("feedback"),
            "host_feedback": host_ans.get("feedback"),
            "guest_feedback": guest_ans.get("feedback"),
            "classified_error_tag": host_ans.get("error_tag") or guest_ans.get("error_tag"),
            "host_error_tag": host_ans.get("error_tag"),
            "guest_error_tag": guest_ans.get("error_tag"),
        }
        state["active_challenge"] = None
        state["host"]["picked_slug"] = None
        state["guest"]["picked_slug"] = None
        state["host"]["answer"] = None
        state["guest"]["answer"] = None

        rounds_taken = int(state["round_number"])
        if state["guest"]["hp"] <= 0 or state["host"]["hp"] <= 0:
            host_won = state["guest"]["hp"] <= 0 and state["host"]["hp"] > 0
            outcome: Literal["WIN", "LOSS"] = "WIN" if host_won else "LOSS"
            state["status"] = outcome
            state["round_phase"] = "DONE"

            if state.get("ranked"):
                host_uuid = UUID(state["host"]["user_id"])
                guest_uuid = UUID(state["guest"]["user_id"])
                host_user = (
                    await db.execute(
                        select(User).where(User.id == host_uuid).with_for_update()
                    )
                ).scalar_one_or_none()
                guest_user = (
                    await db.execute(
                        select(User).where(User.id == guest_uuid).with_for_update()
                    )
                ).scalar_one_or_none()
                if host_user is None or guest_user is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Ranked PvP participant not found",
                    )

                host_before = host_user.elo_rating
                guest_before = guest_user.elo_rating
                new_host_elo, host_delta = compute_elo_update(
                    player_elo=host_before,
                    boss_elo=guest_before,
                    won=host_won,
                )
                new_guest_elo, guest_delta = compute_elo_update(
                    player_elo=guest_before,
                    boss_elo=host_before,
                    won=not host_won,
                )
                host_user.elo_rating = new_host_elo
                guest_user.elo_rating = new_guest_elo
                state["elo_before"] = host_before
                state["elo_after"] = new_host_elo
                state["elo_delta"] = host_delta

                db.add_all(
                    [
                        BattleMatch(
                            user_id=host_user.id,
                            boss_slug=f"pvp-{code}",
                            boss_name=f"PvP vs {guest_user.username}",
                            boss_elo=guest_before,
                            outcome=outcome,
                            turns_taken=rounds_taken,
                            elo_before=host_before,
                            elo_after=new_host_elo,
                            elo_delta=host_delta,
                        ),
                        BattleMatch(
                            user_id=guest_user.id,
                            boss_slug=f"pvp-{code}",
                            boss_name=f"PvP vs {host_user.username}",
                            boss_elo=host_before,
                            outcome="LOSS" if host_won else "WIN",
                            turns_taken=rounds_taken,
                            elo_before=guest_before,
                            elo_after=new_guest_elo,
                            elo_delta=guest_delta,
                        ),
                    ]
                )
                await db.commit()
            else:
                host_elo = int(state["host"]["elo"])
                state["elo_before"] = host_elo
                state["elo_after"] = host_elo
                state["elo_delta"] = 0

            await redis_client.set(
                _pvp_redis_key(code),
                json.dumps(state),
                ex=300,
            )
        else:
            state["round_number"] = rounds_taken + 1
            state["round_phase"] = "PICK"
            await redis_client.set(
                _pvp_redis_key(code),
                json.dumps(state),
                ex=BATTLE_TTL_SECONDS,
            )
    else:
        await redis_client.set(
            _pvp_redis_key(code),
            json.dumps(state),
            ex=BATTLE_TTL_SECONDS,
        )

    return _to_pvp_room_response(state)


@battle_router.get("/leaderboard", response_model=list[LeaderboardEntryDTO])
async def get_battle_leaderboard(
    db: AsyncSession = Depends(get_db),
) -> list[LeaderboardEntryDTO]:
    """Return top 10 users ordered by Elo rating with mastery and duel stats."""
    top_users = (
        await db.execute(
            select(User)
            .order_by(
                User.elo_rating.desc(),
                User.created_at.asc(),
                User.username.asc(),
            )
            .limit(10)
        )
    ).scalars().all()
    if not top_users:
        return []

    user_ids = [u.id for u in top_users]
    concepts = (await db.execute(select(ConceptNode))).scalars().all()
    threshold_by_concept = {
        c.id: float(c.mastery_threshold) for c in concepts
    }

    bkt_rows = (
        await db.execute(
            select(LearnerBktState).where(LearnerBktState.user_id.in_(user_ids))
        )
    ).scalars().all()
    mastered_by_user: dict[UUID, int] = {uid: 0 for uid in user_ids}
    for row in bkt_rows:
        threshold = threshold_by_concept.get(row.concept_node_id, 0.80)
        if float(row.p_mastery) >= threshold and int(row.valid_attempts_count) >= 4:
            mastered_by_user[row.user_id] = mastered_by_user.get(row.user_id, 0) + 1

    match_rows = (
        await db.execute(
            select(BattleMatch).where(BattleMatch.user_id.in_(user_ids))
        )
    ).scalars().all()
    wins_by_user: dict[UUID, int] = {uid: 0 for uid in user_ids}
    matches_by_user: dict[UUID, int] = {uid: 0 for uid in user_ids}
    for m in match_rows:
        matches_by_user[m.user_id] = matches_by_user.get(m.user_id, 0) + 1
        if m.outcome == "WIN":
            wins_by_user[m.user_id] = wins_by_user.get(m.user_id, 0) + 1

    return [
        LeaderboardEntryDTO(
            rank=idx,
            user_id=u.id,
            username=u.username,
            elo_rating=u.elo_rating,
            mastered_concepts=mastered_by_user.get(u.id, 0),
            total_wins=wins_by_user.get(u.id, 0),
            total_matches=matches_by_user.get(u.id, 0),
        )
        for idx, u in enumerate(top_users, start=1)
    ]
