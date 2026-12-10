import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import secrets
from typing import Any, AsyncIterator, Literal, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
import redis.asyncio as aioredis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_authenticated_user, resolve_authorized_user_id
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import rate_limit_execution
from app.core.redis import get_redis
from app.models.cognitive import (
    AttemptLog,
    BattleMatch,
    LearnerBktState,
    WorkspaceProcessEvent,
)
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
    CardFourStatsDTO,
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
    PvpStatusUpdateRequest,
    SynergyBonusDTO,
)
from app.services.battle_engine import (
    BOSS_BY_SLUG,
    BOSS_CATALOG,
    CODE_PATCH_CHALLENGES,
    FALLBACK_CHALLENGE,
    CardStats,
    CodePatchChallenge,
    SynergyBonus,
    compute_base_attack,
    compute_card_power,
    compute_elo_update,
    compute_fifa_card_stats,
    evaluate_loadout_synergies,
    resolve_turn_combat,
    select_challenge_for_concept,
)
from app.services.bkt_engine import compute_effective_mastery
from app.services.domain_types import (
    ConceptType,
    ExecutionResult,
    PedagogyStrategy,
    SandboxInfraError,
    SkillEdgeInput,
    SkillNodeInput,
    normalize_pedagogy_strategy,
)
from app.services.error_classifier import classify_error
from app.services.league_engine import (
    apply_arena_duel_outcome,
    compute_base_four_stats,
    compute_effective_stats,
    compute_next_league_info,
    is_arena_eligible,
    normalize_league,
    primary_stat_for_concept_type,
)
from app.services.cognitive_pipeline import process_diagnostic_event
from app.services.mistake_classifier import (
    SourceMode,
    build_diagnostic_event,
    classify_mistake_deterministic,
    resolve_scoped_doubts,
)
from app.services.pack_loader import get_item_difficulty_beta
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


def _synergies_to_dicts(synergies: list[SynergyBonus]) -> list[dict[str, Any]]:
    return [
        {
            "id": s.id,
            "name": s.name,
            "description": s.description,
            "bonus_type": s.bonus_type,
            "value": float(s.value),
        }
        for s in synergies
    ]


def _synergies_from_dicts(raw: list[dict[str, Any]] | None) -> list[SynergyBonus]:
    if not raw:
        return []
    return [
        SynergyBonus(
            id=str(item["id"]),
            name=str(item["name"]),
            description=str(item["description"]),
            bonus_type=cast(
                Literal["shield", "crit", "flat_damage"], item["bonus_type"]
            ),
            value=float(item["value"]),
        )
        for item in raw
    ]


def _resolve_loadout_synergies(
    deck: list[BattleCardDTO],
    loadout_slugs: list[str] | None,
) -> list[SynergyBonus]:
    chosen = (
        [s.strip() for s in loadout_slugs if s and s.strip()][:3]
        if loadout_slugs
        else [c.slug for c in deck[:3]]
    )
    return evaluate_loadout_synergies(chosen)


async def _record_arena_cognitive_outcome(
    db: AsyncSession,
    *,
    user_id: UUID,
    concept_slug: str,
    passed: bool,
    timed_out: bool,
    elapsed_ms: int,
    classified_error_tag: str | None,
    opponent_elo: int = 1100,
    source_mode: SourceMode = "arena_boss",
    challenge: CodePatchChallenge | None = None,
    source_code: str = "",
    under_time_pressure: bool = True,
    source_ref_id: str | None = None,
    stderr_text: str = "",
) -> str | None:
    """Write Arena patch outcomes back into LearnerBktState; return remediation URL on failure."""
    concept = (
        await db.execute(
            select(ConceptNode).where(ConceptNode.slug == concept_slug)
        )
    ).scalar_one_or_none()

    remediation_url: str | None = None
    if not passed or timed_out:
        err_tag = classified_error_tag or "logic_mismatch"
        remediation_url = (
            f"/workspace/{concept_slug}?stage=practice&focus_error={err_tag}"
        )

    if concept is None:
        return remediation_url

    bkt = (
        await db.execute(
            select(LearnerBktState).where(
                LearnerBktState.user_id == user_id,
                LearnerBktState.concept_node_id == concept.id,
            )
        )
    ).scalar_one_or_none()
    if bkt is None:
        bkt = LearnerBktState(
            user_id=user_id,
            concept_node_id=concept.id,
            p_mastery=float(concept.bkt_p_l0),
        )
        db.add(bkt)

    won = bool(passed and not timed_out)
    bkt.arena_patches_total = int(bkt.arena_patches_total or 0) + 1
    if won:
        bkt.arena_patches_passed = int(bkt.arena_patches_passed or 0) + 1
        clamped_ms = max(1, int(elapsed_ms))
        if (
            bkt.arena_best_repair_ms is None
            or clamped_ms < int(bkt.arena_best_repair_ms)
        ):
            bkt.arena_best_repair_ms = clamped_ms
        bkt.last_practiced_at = datetime.now(timezone.utc)
    else:
        err_tag = classified_error_tag or "logic_mismatch"
        counts = dict(bkt.error_taxonomy_counts or {})
        counts[err_tag] = int(counts.get(err_tag, 0)) + 1
        bkt.error_taxonomy_counts = counts

    base_stats = compute_base_four_stats(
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
        base_stats=base_stats,
        won=won,
        tested_stat=primary_stat_for_concept_type(concept.concept_type),
        opponent_elo=opponent_elo,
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

    diag_cls = classify_mistake_deterministic(
        language=challenge.language if challenge is not None else "python",
        phase="compile" if classified_error_tag == "syntax_error" else "run",
        exit_code=0 if won else 1,
        stderr=stderr_text,
        passed=won,
        timed_out=timed_out,
        under_time_pressure=under_time_pressure,
        source_code=source_code,
    )
    diag_event = build_diagnostic_event(
        user_id=user_id,
        concept_slug=concept_slug,
        source_mode=source_mode,
        outcome="timeout" if timed_out else ("pass" if won else "fail"),
        item_id=challenge.challenge_id if challenge is not None else None,
        error_category=diag_cls.error_category,
        error_tag=classified_error_tag,
        misconception_label=diag_cls.misconception_label,
        misconception_evidence=diag_cls.misconception_evidence,
        item_difficulty=0.75,
        time_spent_ms=max(0, int(elapsed_ms)),
        under_time_pressure=under_time_pressure,
        source_ref_id=source_ref_id,
    )
    db.add(diag_event)
    await process_diagnostic_event(
        db,
        diag_event,
        difficulty_beta=get_item_difficulty_beta(
            challenge.challenge_id if challenge is not None else None,
            fallback_difficulty=3,
        ),
    )
    if won:
        await resolve_scoped_doubts(
            db,
            user_id=user_id,
            concept_node_id=concept.id,
            passed_skill_tags=diag_event.skill_tags,
            is_high_proof=True,
        )

    return remediation_url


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
    bkt_by_id_str = {str(s.concept_node_id): s for s in bkt_states}
    error_counts_by_id = {
        str(s.concept_node_id): dict(s.error_taxonomy_counts or {})
        for s in bkt_states
    }

    attempt_rows = (
        await db.execute(
            select(AttemptLog.concept_node_id, func.count(AttemptLog.id))
            .where(AttemptLog.user_id == user_id)
            .group_by(AttemptLog.concept_node_id)
        )
    ).all()
    process_rows = (
        await db.execute(
            select(
                WorkspaceProcessEvent.concept_node_id,
                func.count(WorkspaceProcessEvent.id),
            )
            .where(WorkspaceProcessEvent.user_id == user_id)
            .group_by(WorkspaceProcessEvent.concept_node_id)
        )
    ).all()
    total_runs_by_id: dict[str, int] = {}
    for cid, cnt in attempt_rows:
        total_runs_by_id[str(cid)] = total_runs_by_id.get(str(cid), 0) + int(cnt)
    for cid, cnt in process_rows:
        total_runs_by_id[str(cid)] = total_runs_by_id.get(str(cid), 0) + int(cnt)

    now = datetime.now(timezone.utc)
    node_inputs: list[SkillNodeInput] = []
    for concept in concepts:
        state = bkt_by_concept.get(concept.id)
        raw_mastery = (
            float(state.p_mastery)
            if state is not None
            else float(concept.bkt_p_l0)
        )
        effective_mastery = compute_effective_mastery(
            raw_mastery,
            state.last_practiced_at if state is not None else None,
            now=now,
        )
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
                card_league=(
                    str(getattr(state, "card_league", "unranked") or "unranked")
                    if state is not None
                    else "unranked"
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

    deck: list[BattleCardDTO] = []
    for node in computed:
        if node.status in ("UNLOCKED", "MASTERED"):
            _, is_sealed = compute_card_power(
                node.p_mastery, node.valid_attempts_count
            )
            bkt_row = bkt_by_id_str.get(node.id)
            fifa = compute_fifa_card_stats(
                node.p_mastery,
                node.valid_attempts_count,
                error_counts_by_id.get(node.id),
                transfer_passes_count=node.transfer_passes_count,
                total_runs=total_runs_by_id.get(node.id, 0),
                arena_patches_passed=(
                    int(bkt_row.arena_patches_passed or 0) if bkt_row else 0
                ),
                arena_patches_total=(
                    int(bkt_row.arena_patches_total or 0) if bkt_row else 0
                ),
                arena_best_repair_ms=(
                    bkt_row.arena_best_repair_ms if bkt_row else None
                ),
                trace_predictions_passed=(
                    int(bkt_row.trace_predictions_passed or 0) if bkt_row else 0
                ),
                trace_predictions_total=(
                    int(bkt_row.trace_predictions_total or 0) if bkt_row else 0
                ),
            )
            attack_power = compute_base_attack(0, fifa)
            lg = normalize_league(
                getattr(bkt_row, "card_league", "unranked") if bkt_row else "unranked"
            )
            a_wins = int(getattr(bkt_row, "arena_wins", 0) or 0) if bkt_row else 0
            a_losses = int(getattr(bkt_row, "arena_losses", 0) or 0) if bkt_row else 0
            a_high = (
                int(getattr(bkt_row, "arena_high_elo_wins", 0) or 0)
                if bkt_row
                else 0
            )
            base_s = compute_base_four_stats(
                node.concept_type, node.difficulty_tier, slug=node.slug
            )
            eff_s = compute_effective_stats(
                base_s,
                lg,
                bonus_logic=int(getattr(bkt_row, "bonus_logic", 0) or 0) if bkt_row else 0,
                bonus_efficiency=int(getattr(bkt_row, "bonus_efficiency", 0) or 0) if bkt_row else 0,
                bonus_memory=int(getattr(bkt_row, "bonus_memory", 0) or 0) if bkt_row else 0,
                bonus_debugging=int(getattr(bkt_row, "bonus_debugging", 0) or 0) if bkt_row else 0,
            )
            next_lg, next_req = compute_next_league_info(
                lg,
                p_mastery=node.p_mastery,
                solved_practice_count=node.valid_attempts_count,
                arena_wins=a_wins,
                arena_losses=a_losses,
                arena_high_elo_wins=a_high,
            )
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
                    card_league=lg,
                    arena_eligible=is_arena_eligible(lg),
                    arena_wins=a_wins,
                    arena_losses=a_losses,
                    base_stats=CardFourStatsDTO(
                        logic=base_s.logic,
                        efficiency=base_s.efficiency,
                        memory=base_s.memory,
                        debugging=base_s.debugging,
                    ),
                    effective_stats=CardFourStatsDTO(
                        logic=eff_s.logic,
                        efficiency=eff_s.efficiency,
                        memory=eff_s.memory,
                        debugging=eff_s.debugging,
                    ),
                    next_league=next_lg,
                    next_league_requirements=next_req,
                )
            )
    return deck


async def _build_guest_deck(db: AsyncSession) -> list[BattleCardDTO]:
    concepts = (
        await db.execute(
            select(ConceptNode)
            .order_by(ConceptNode.difficulty_tier.asc(), ConceptNode.slug.asc())
        )
    ).scalars().all()
    deck: list[BattleCardDTO] = []
    for concept in concepts:
        p_mastery = 0.50
        valid_attempts = 2
        _, is_sealed = compute_card_power(p_mastery, valid_attempts)
        fifa = compute_fifa_card_stats(p_mastery, valid_attempts, None)
        attack_power = compute_base_attack(0, fifa)
        base_s = compute_base_four_stats(
            concept.concept_type, concept.difficulty_tier, slug=concept.slug
        )
        eff_s = compute_effective_stats(base_s, "bronze")
        next_lg, next_req = compute_next_league_info("bronze")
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
                card_league="bronze",
                arena_eligible=True,
                arena_wins=0,
                arena_losses=0,
                base_stats=CardFourStatsDTO(
                    logic=base_s.logic,
                    efficiency=base_s.efficiency,
                    memory=base_s.memory,
                    debugging=base_s.debugging,
                ),
                effective_stats=CardFourStatsDTO(
                    logic=eff_s.logic,
                    efficiency=eff_s.efficiency,
                    memory=eff_s.memory,
                    debugging=eff_s.debugging,
                ),
                next_league=next_lg,
                next_league_requirements=next_req,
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
        active_synergies=[
            SynergyBonusDTO(**s) for s in raw.get("active_synergies", [])
        ],
        status=cast(Literal["ACTIVE", "WIN", "LOSS"], raw["status"]),
        has_pending_challenge=raw.get("pending_challenge") is not None,
    )


@battle_router.get("/lobby/{user_id}", response_model=BattleLobbyResponse)
async def get_battle_lobby(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_authenticated_user),
) -> BattleLobbyResponse:
    """Return playable concept deck, boss catalog, and recent match history."""
    authorized_uid = resolve_authorized_user_id(current_user, user_id)
    user = (
        await db.execute(select(User).where(User.id == authorized_uid))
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
    current_user: User = Depends(require_authenticated_user),
) -> BattleStateResponse:
    """Initialize a new 1v1 TCG boss battle in Redis."""
    authorized_uid = resolve_authorized_user_id(current_user, payload.user_id)
    user = (
        await db.execute(select(User).where(User.id == authorized_uid))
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

    active_synergies = _resolve_loadout_synergies(deck, payload.loadout_slugs)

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
        "active_synergies": _synergies_to_dicts(active_synergies),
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


_SOLO_BATTLE_LOCKS: dict[str, asyncio.Lock] = {}


@asynccontextmanager
async def _solo_battle_lock(
    redis_client: aioredis.Redis, battle_id: str
) -> AsyncIterator[None]:
    """Serialize solo battle state mutations across local workers and Redis."""
    local_lock = _SOLO_BATTLE_LOCKS.setdefault(battle_id, asyncio.Lock())
    lock_key = f"codemon:battle_lock:{battle_id}"
    lock_token = uuid4().hex
    acquired_redis = False
    async with local_lock:
        try:
            for _ in range(20):
                if await redis_client.set(lock_key, lock_token, nx=True, ex=15):
                    acquired_redis = True
                    break
                await asyncio.sleep(0.025)
        except Exception:
            acquired_redis = False
        try:
            yield
        finally:
            if acquired_redis:
                try:
                    cur = await redis_client.get(lock_key)
                    cur_s = cur.decode("utf-8") if isinstance(cur, bytes) else cur
                    if cur_s == lock_token:
                        await redis_client.delete(lock_key)
                except Exception:
                    pass


@battle_router.post("/{battle_id}/draw", response_model=BattleDrawResponse)
async def draw_challenge(
    battle_id: str,
    payload: BattleDrawRequest,
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> BattleDrawResponse:
    """Draw a code-patch challenge for the selected concept card without leaking hidden test cases."""
    async with _solo_battle_lock(redis_client, battle_id):
        raw_json = await redis_client.get(_battle_redis_key(battle_id))
        if raw_json is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Battle session not found"
            )

        state = json.loads(raw_json)
        if str(state.get("user_id")) != str(current_user.id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: battle belongs to another learner",
            )
        if state.get("status") != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Battle is already completed",
            )
        if state.get("pending_challenge") is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A challenge is already pending; resolve it before drawing another card",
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


@battle_router.post(
    "/{battle_id}/resolve",
    response_model=BattleTurnResponse,
    dependencies=[Depends(rate_limit_execution)],
)
async def resolve_turn(
    battle_id: str,
    payload: BattleResolveRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> BattleTurnResponse:
    """Grade the submitted code patch in sandbox, resolve FIFA stat combat, and update boss rating."""
    raw_json = await redis_client.get(_battle_redis_key(battle_id))
    if raw_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Battle session not found"
        )

    state = json.loads(raw_json)
    if str(state.get("user_id")) != str(current_user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: battle belongs to another learner",
        )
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

    # Grade code in isolated sandbox before acquiring any Redis/DB locks
    passed, error_tag, feedback = await _grade_patch(
        challenge, payload.submitted_code
    )

    async with _solo_battle_lock(redis_client, battle_id):
        latest_raw = await redis_client.get(_battle_redis_key(battle_id))
        if latest_raw is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Battle session not found"
            )
        state = json.loads(latest_raw)
        if state.get("status") != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Battle was already completed by a concurrent request",
            )
        pending = state.get("pending_challenge")
        if pending is None or pending.get("challenge_id") != payload.challenge_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Challenge was already resolved",
            )

        boss_spec = BOSS_BY_SLUG.get(state["boss"]["slug"])
        boss_specialty = cast(
            ConceptType | None,
            state["boss"].get("specialty")
            or (boss_spec.specialty if boss_spec else None),
        )

        active_synergies = _synergies_from_dicts(state.get("active_synergies"))
        concept_slug = str(pending.get("concept_slug", challenge.concept_slug))

        combat = resolve_turn_combat(
            attack_power=int(pending["card_attack_power"]),
            is_correct=passed,
            elapsed_seconds=elapsed_seconds,
            time_limit_seconds=float(pending["time_limit_seconds"]),
            boss_attack=int(state["boss"]["attack_power"]),
            card_stats=_stats_from_dict(pending.get("card_stats")),
            card_concept_slug=concept_slug,
            boss_specialty=boss_specialty,
            untimed=bool(pending.get("untimed", False)),
            active_synergies=active_synergies,
            classified_error_tag=error_tag,
        )

        user_uuid = UUID(state["user_id"])
        remediation_url = await _record_arena_cognitive_outcome(
            db,
            user_id=user_uuid,
            concept_slug=concept_slug,
            passed=combat.is_correct,
            timed_out=combat.timed_out,
            elapsed_ms=int(elapsed_seconds * 1000),
            classified_error_tag=error_tag,
            source_mode="arena_boss",
            challenge=challenge,
            source_code=payload.submitted_code,
            under_time_pressure=not bool(pending.get("untimed", False)),
            source_ref_id=f"boss:{battle_id}:t{state['turn']}",
            stderr_text=feedback or "",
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

            user = (
                await db.execute(
                    select(User).where(User.id == user_uuid).with_for_update()
                )
            ).scalar_one_or_none()
            if user is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
                )

            # Boss raids track their own boss rating + XP and never inflate ranked PvP Elo.
            last_boss_rating = (
                await db.execute(
                    select(BattleMatch.elo_after)
                    .where(
                        BattleMatch.user_id == user.id,
                        ~BattleMatch.boss_slug.startswith("pvp-"),
                    )
                    .order_by(BattleMatch.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            elo_before = int(last_boss_rating) if last_boss_rating is not None else 1000
            new_boss_elo, delta = compute_elo_update(
                player_elo=elo_before,
                boss_elo=int(state["boss"]["boss_elo"]),
                won=won,
            )
            user.xp = int(getattr(user, "xp", 0) or 0) + (120 if won else 30)
            elo_after = new_boss_elo
            elo_delta = delta

            match_row = BattleMatch(
                user_id=user.id,
                boss_slug=state["boss"]["slug"],
                boss_name=state["boss"]["name"],
                boss_elo=int(state["boss"]["boss_elo"]),
                outcome=outcome,
                turns_taken=turns_taken,
                elo_before=elo_before,
                elo_after=new_boss_elo,
                elo_delta=delta,
                active_synergies_json=[s.id for s in active_synergies],
            )
            db.add(match_row)
            await db.commit()

            await redis_client.set(
                _battle_redis_key(battle_id),
                json.dumps(state),
                ex=300,
            )
        else:
            await db.commit()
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
        remediation_workspace_url=remediation_url,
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
_PVP_ROOM_LOCKS: dict[str, asyncio.Lock] = {}
_PVP_EVENT_QUEUES: dict[str, set[asyncio.Queue[str]]] = {}


def _pvp_redis_key(room_code: str) -> str:
    return f"codemon:pvp:{room_code.upper()}"


def _pvp_events_channel(room_code: str) -> str:
    return f"codemon:pvp:events:{room_code.upper()}"


def _get_pvp_room_lock(room_code: str) -> asyncio.Lock:
    code = room_code.upper()
    lock = _PVP_ROOM_LOCKS.get(code)
    if lock is None:
        lock = asyncio.Lock()
        _PVP_ROOM_LOCKS[code] = lock
    return lock


async def _publish_pvp_event(
    redis_client: aioredis.Redis,
    room_code: str,
    event: dict[str, Any],
) -> None:
    code = room_code.upper()
    payload_str = json.dumps(event)
    if hasattr(redis_client, "publish"):
        try:
            await redis_client.publish(_pvp_events_channel(code), payload_str)
        except Exception:
            pass
    for q in list(_PVP_EVENT_QUEUES.get(code, ())):
        try:
            q.put_nowait(payload_str)
        except asyncio.QueueFull:
            pass


_PVP_PLAY_LUA = """
local raw = redis.call('GET', KEYS[1])
if not raw then return {'ERR', '404', 'PvP room not found'} end
local state = cjson.decode(raw)
if state['status'] ~= 'ACTIVE' or state['round_phase'] ~= 'PICK' then
    return {'ERR', '400', 'Room is not in card selection phase'}
end
local seat = ARGV[1]
local seat_obj = state[seat]
if not seat_obj or seat_obj == cjson.null then
    return {'ERR', '400', 'Seat is not occupied'}
end
if tostring(seat_obj['token'] or '') ~= ARGV[2] then
    return {'ERR', '403', 'Invalid or missing seat authentication token'}
end
local found = false
for _, card in ipairs(seat_obj['deck']) do
    if card['slug'] == ARGV[3] then
        found = true
        break
    end
end
if not found then
    return {'ERR', '400', "Selected card is not in seat's deck"}
end
seat_obj['picked_slug'] = ARGV[3]
local encoded = cjson.encode(state)
redis.call('SET', KEYS[1], encoded, 'EX', tonumber(ARGV[4]))
return {'OK', encoded}
"""

_PVP_SET_CHALLENGE_LUA = """
local raw = redis.call('GET', KEYS[1])
if not raw then return raw end
local state = cjson.decode(raw)
if state['status'] ~= 'ACTIVE' or state['round_phase'] ~= 'PICK' then
    return raw
end
local hs = state['host']['picked_slug']
local gs = state['guest'] and state['guest'] ~= cjson.null and state['guest']['picked_slug'] or nil
if not hs or hs == cjson.null or not gs or gs == cjson.null then
    return raw
end
state['round_phase'] = 'CHALLENGE'
state['host']['answer'] = cjson.null
state['guest']['answer'] = cjson.null
state['active_challenge'] = cjson.decode(ARGV[1])
local used = state['used_challenge_ids'] or {}
table.insert(used, ARGV[2])
state['used_challenge_ids'] = used
local encoded = cjson.encode(state)
redis.call('SET', KEYS[1], encoded, 'EX', tonumber(ARGV[3]))
return encoded
"""

_PVP_RECORD_ANSWER_LUA = """
local raw = redis.call('GET', KEYS[1])
if not raw then return {'ERR', '404', 'PvP room not found'} end
local state = cjson.decode(raw)
if state['status'] ~= 'ACTIVE' or state['round_phase'] ~= 'CHALLENGE' then
    return {'ERR', '400', 'Room is not in active challenge phase'}
end
local chal = state['active_challenge']
if not chal or chal == cjson.null or chal['challenge_id'] ~= ARGV[3] then
    return {'ERR', '400', 'No matching active challenge'}
end
local seat = ARGV[1]
local seat_obj = state[seat]
if not seat_obj or seat_obj == cjson.null then
    return {'ERR', '400', 'Seat is not occupied'}
end
if tostring(seat_obj['token'] or '') ~= ARGV[2] then
    return {'ERR', '403', 'Invalid or missing seat authentication token'}
end
if seat_obj['answer'] ~= nil and seat_obj['answer'] ~= cjson.null then
    return {'ERR', '400', 'Seat already submitted an answer for this round'}
end
seat_obj['answer'] = cjson.decode(ARGV[4])
local ha = state['host']['answer']
local ga = state['guest'] and state['guest'] ~= cjson.null and state['guest']['answer'] or nil
local action = 'WAIT'
if ha ~= nil and ha ~= cjson.null and ga ~= nil and ga ~= cjson.null then
    state['round_phase'] = 'RESOLVING'
    action = 'RESOLVE'
end
local encoded = cjson.encode(state)
redis.call('SET', KEYS[1], encoded, 'EX', tonumber(ARGV[5]))
return {action, encoded}
"""


def _decode_redis_item(item: Any) -> str:
    if isinstance(item, bytes):
        return item.decode("utf-8")
    return str(item)


def _raise_lua_error(code_str: str, detail: str) -> None:
    code_int = int(code_str)
    raise HTTPException(status_code=code_int, detail=detail)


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
    remediation_workspace_url: str | None = None,
) -> PvpRoomResponse:
    host_raw = raw["host"]
    guest_raw = raw.get("guest")
    chal_raw = raw.get("active_challenge")
    res_raw = raw.get("last_round_result")
    raw_phase = raw.get("round_phase", "PICK")
    exposed_phase = "CHALLENGE" if raw_phase == "RESOLVING" else raw_phase
    synergies_raw = raw.get("active_synergies") or host_raw.get("active_synergies") or []

    return PvpRoomResponse(
        room_code=raw["room_code"],
        status=cast(Literal["WAITING", "ACTIVE", "WIN", "LOSS"], raw["status"]),
        ranked=bool(raw.get("ranked", False)),
        round_number=int(raw["round_number"]),
        round_phase=cast(Literal["PICK", "CHALLENGE", "DONE"], exposed_phase),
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
        active_synergies=[SynergyBonusDTO(**s) for s in synergies_raw],
        last_round_result=(
            PvpRoundResultDTO(**res_raw) if res_raw is not None else None
        ),
        remediation_workspace_url=remediation_workspace_url,
        elo_before=raw.get("elo_before"),
        elo_after=raw.get("elo_after"),
        elo_delta=raw.get("elo_delta"),
    )


@battle_router.post("/pvp/create", response_model=PvpRoomResponse)
async def create_pvp_room(
    payload: PvpCreateRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> PvpRoomResponse:
    """Create a 6-character PvP duel room in Redis and issue host's secret seat_token."""
    authorized_uid = resolve_authorized_user_id(current_user, payload.user_id)
    user = (
        await db.execute(select(User).where(User.id == authorized_uid))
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

    host_synergies = _resolve_loadout_synergies(deck, payload.loadout_slugs)
    host_synergies_dicts = _synergies_to_dicts(host_synergies)

    host_token = secrets.token_urlsafe(24)
    room_state: dict[str, Any] = {
        "room_code": room_code,
        "status": "WAITING",
        "ranked": bool(payload.ranked) and not bool(user.is_guest),
        "round_number": 1,
        "round_phase": "PICK",
        "active_synergies": host_synergies_dicts,
        "host": {
            "user_id": str(user.id),
            "token": host_token,
            "name": user.username,
            "elo": user.elo_rating,
            "hp": 100,
            "max_hp": 100,
            "deck": [c.model_dump() for c in deck],
            "active_synergies": host_synergies_dicts,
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
    current_user: User = Depends(require_authenticated_user),
) -> PvpRoomResponse:
    """Join an existing WAITING PvP duel room as Guest and issue guest's secret seat_token."""
    authorized_guest_uid = resolve_authorized_user_id(
        current_user, payload.guest_user_id
    )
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

    guest_user = (
        await db.execute(select(User).where(User.id == authorized_guest_uid))
    ).scalar_one_or_none()
    if guest_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Guest user not found",
        )
    guest_elo = guest_user.elo_rating
    guest_uid_str = str(guest_user.id)
    guest_deck = await _build_player_deck(db, guest_user.id)

    if not guest_deck:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Guest deck could not be built",
        )

    guest_synergies = _resolve_loadout_synergies(
        guest_deck, payload.loadout_slugs
    )
    guest_synergies_dicts = _synergies_to_dicts(guest_synergies)
    guest_token = secrets.token_urlsafe(24)
    host_uid_str = state["host"].get("user_id")
    is_ranked = bool(
        state.get("ranked", False)
        and not guest_user.is_guest
        and guest_uid_str
        and host_uid_str
        and guest_uid_str != host_uid_str
    )

    state["ranked"] = is_ranked
    state["guest"] = {
        "user_id": guest_uid_str,
        "token": guest_token,
        "name": payload.guest_name.strip(),
        "elo": guest_elo,
        "hp": 100,
        "max_hp": 100,
        "deck": [c.model_dump() for c in guest_deck],
        "active_synergies": guest_synergies_dicts,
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
    await _publish_pvp_event(
        redis_client,
        code,
        {"type": "room_updated", "room_code": code, "phase": "PICK"},
    )
    return _to_pvp_room_response(state, seat_token=guest_token)


@battle_router.get("/pvp/{room_code}", response_model=PvpRoomResponse)
async def get_pvp_room(
    room_code: str,
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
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
    current_user: User = Depends(require_authenticated_user),
) -> PvpRoomResponse:
    """Atomically lock in a seat's card choice; once both pick, alternate topic by odd/even round."""
    code = room_code.strip().upper()
    redis_key = _pvp_redis_key(code)

    async def _atomic_record_pick() -> dict[str, Any]:
        if hasattr(redis_client, "eval"):
            try:
                res = await redis_client.eval(
                    _PVP_PLAY_LUA,
                    1,
                    redis_key,
                    payload.seat,
                    payload.seat_token,
                    payload.concept_slug,
                    str(BATTLE_TTL_SECONDS),
                )
                tag = _decode_redis_item(res[0])
                if tag == "ERR":
                    _raise_lua_error(
                        _decode_redis_item(res[1]), _decode_redis_item(res[2])
                    )
                return json.loads(_decode_redis_item(res[1]))
            except HTTPException:
                raise
            except (AttributeError, NotImplementedError, TypeError):
                pass

        async with _get_pvp_room_lock(code):
            raw_json = await redis_client.get(redis_key)
            if raw_json is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="PvP room not found",
                )
            st = json.loads(raw_json)
            if st.get("status") != "ACTIVE" or st.get("round_phase") != "PICK":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Room is not in card selection phase",
                )
            seat_obj = st.get(payload.seat)
            if seat_obj is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Seat is not occupied",
                )
            _verify_seat_token(seat_obj, payload.seat_token)
            card = next(
                (c for c in seat_obj["deck"] if c["slug"] == payload.concept_slug),
                None,
            )
            if card is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Selected card is not in seat's deck",
                )
            seat_obj["picked_slug"] = payload.concept_slug
            await redis_client.set(
                redis_key, json.dumps(st), ex=BATTLE_TTL_SECONDS
            )
            return st

    state = await _atomic_record_pick()

    host_slug = state["host"].get("picked_slug")
    guest_slug = state["guest"].get("picked_slug") if state.get("guest") else None
    if host_slug and guest_slug and state.get("round_phase") == "PICK":
        host_card = next(
            c for c in state["host"]["deck"] if c["slug"] == host_slug
        )
        guest_card = next(
            c for c in state["guest"]["deck"] if c["slug"] == guest_slug
        )
        round_num = int(state["round_number"])
        target_slug = host_slug if (round_num % 2 == 1) else guest_slug

        used_ids: list[str] = list(state.get("used_challenge_ids", []))
        challenge = select_challenge_for_concept(target_slug, used_ids)

        active_challenge_dict: dict[str, Any] = {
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

        if hasattr(redis_client, "eval"):
            try:
                updated_raw = await redis_client.eval(
                    _PVP_SET_CHALLENGE_LUA,
                    1,
                    redis_key,
                    json.dumps(active_challenge_dict),
                    challenge.challenge_id,
                    str(BATTLE_TTL_SECONDS),
                )
                if updated_raw is not None:
                    state = json.loads(_decode_redis_item(updated_raw))
            except (AttributeError, NotImplementedError, TypeError):
                async with _get_pvp_room_lock(code):
                    cur_raw = await redis_client.get(redis_key)
                    if cur_raw is not None:
                        st = json.loads(cur_raw)
                        if (
                            st.get("status") == "ACTIVE"
                            and st.get("round_phase") == "PICK"
                            and st["host"].get("picked_slug")
                            and st.get("guest")
                            and st["guest"].get("picked_slug")
                        ):
                            st["used_challenge_ids"] = [
                                *st.get("used_challenge_ids", []),
                                challenge.challenge_id,
                            ]
                            st["round_phase"] = "CHALLENGE"
                            st["host"]["answer"] = None
                            st["guest"]["answer"] = None
                            st["active_challenge"] = active_challenge_dict
                            await redis_client.set(
                                redis_key, json.dumps(st), ex=BATTLE_TTL_SECONDS
                            )
                        state = st
        else:
            async with _get_pvp_room_lock(code):
                cur_raw = await redis_client.get(redis_key)
                if cur_raw is not None:
                    st = json.loads(cur_raw)
                    if (
                        st.get("status") == "ACTIVE"
                        and st.get("round_phase") == "PICK"
                        and st["host"].get("picked_slug")
                        and st.get("guest")
                        and st["guest"].get("picked_slug")
                    ):
                        st["used_challenge_ids"] = [
                            *st.get("used_challenge_ids", []),
                            challenge.challenge_id,
                        ]
                        st["round_phase"] = "CHALLENGE"
                        st["host"]["answer"] = None
                        st["guest"]["answer"] = None
                        st["active_challenge"] = active_challenge_dict
                        await redis_client.set(
                            redis_key, json.dumps(st), ex=BATTLE_TTL_SECONDS
                        )
                    state = st

    await _publish_pvp_event(
        redis_client,
        code,
        {
            "type": "room_updated",
            "room_code": code,
            "seat": payload.seat,
            "phase": state.get("round_phase"),
        },
    )
    return _to_pvp_room_response(state)


@battle_router.post(
    "/pvp/{room_code}/answer",
    response_model=PvpRoomResponse,
    dependencies=[Depends(rate_limit_execution)],
)
async def answer_pvp_challenge(
    room_code: str,
    payload: PvpAnswerRequest,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> PvpRoomResponse:
    """Grade a seat's code patch; atomically record answers and resolve combat once both submit."""
    code = room_code.strip().upper()
    redis_key = _pvp_redis_key(code)

    # Pre-validate and grade outside any Redis/DB lock so sandbox runs concurrently.
    raw_json = await redis_client.get(redis_key)
    if raw_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PvP room not found"
        )

    snapshot = json.loads(raw_json)
    if (
        snapshot.get("status") != "ACTIVE"
        or snapshot.get("round_phase") != "CHALLENGE"
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Room is not in active challenge phase",
        )

    chal = snapshot.get("active_challenge")
    if chal is None or chal.get("challenge_id") != payload.challenge_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No matching active challenge",
        )

    snap_seat = snapshot.get(payload.seat)
    if snap_seat is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Seat is not occupied"
        )
    _verify_seat_token(snap_seat, payload.seat_token)
    if snap_seat.get("answer") is not None:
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
    answer_payload = {
        "passed": passed,
        "error_tag": error_tag,
        "feedback": feedback,
        "elapsed_seconds": elapsed_seconds,
    }

    # Record cognitive outcome for DB-backed player
    remediation_url: str | None = None
    seat_user_id_str = snap_seat.get("user_id")
    if seat_user_id_str:
        timed_out_flag = elapsed_seconds > float(chal["time_limit_seconds"])
        remediation_url = await _record_arena_cognitive_outcome(
            db,
            user_id=UUID(seat_user_id_str),
            concept_slug=str(chal.get("concept_slug", challenge_obj.concept_slug)),
            passed=passed and not timed_out_flag,
            timed_out=timed_out_flag,
            elapsed_ms=int(elapsed_seconds * 1000),
            classified_error_tag=error_tag,
        )
        await db.commit()
    elif not passed:
        err_tag = error_tag or "logic_mismatch"
        remediation_url = (
            f"/workspace/{chal.get('concept_slug', challenge_obj.concept_slug)}"
            f"?stage=practice&focus_error={err_tag}"
        )

    async def _atomic_record_answer() -> tuple[str, dict[str, Any]]:
        if hasattr(redis_client, "eval"):
            try:
                res = await redis_client.eval(
                    _PVP_RECORD_ANSWER_LUA,
                    1,
                    redis_key,
                    payload.seat,
                    payload.seat_token,
                    payload.challenge_id,
                    json.dumps(answer_payload),
                    str(BATTLE_TTL_SECONDS),
                )
                tag = _decode_redis_item(res[0])
                if tag == "ERR":
                    _raise_lua_error(
                        _decode_redis_item(res[1]), _decode_redis_item(res[2])
                    )
                return tag, json.loads(_decode_redis_item(res[1]))
            except HTTPException:
                raise
            except (AttributeError, NotImplementedError, TypeError):
                pass

        async with _get_pvp_room_lock(code):
            cur_raw = await redis_client.get(redis_key)
            if cur_raw is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="PvP room not found",
                )
            st = json.loads(cur_raw)
            if (
                st.get("status") != "ACTIVE"
                or st.get("round_phase") != "CHALLENGE"
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Room is not in active challenge phase",
                )
            cur_chal = st.get("active_challenge")
            if cur_chal is None or cur_chal.get("challenge_id") != payload.challenge_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="No matching active challenge",
                )
            cur_seat = st.get(payload.seat)
            if cur_seat is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Seat is not occupied",
                )
            _verify_seat_token(cur_seat, payload.seat_token)
            if cur_seat.get("answer") is not None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Seat already submitted an answer for this round",
                )
            cur_seat["answer"] = answer_payload
            action = "WAIT"
            if (
                st["host"].get("answer") is not None
                and st.get("guest") is not None
                and st["guest"].get("answer") is not None
            ):
                st["round_phase"] = "RESOLVING"
                action = "RESOLVE"
            await redis_client.set(
                redis_key, json.dumps(st), ex=BATTLE_TTL_SECONDS
            )
            return action, st

    action, state = await _atomic_record_answer()

    if action == "RESOLVE":
        host_ans = state["host"]["answer"]
        guest_ans = state["guest"]["answer"]
        chal_now = state["active_challenge"]
        time_limit = float(chal_now["time_limit_seconds"])
        host_stats = _stats_from_dict(chal_now.get("host_stats"))
        guest_stats = _stats_from_dict(chal_now.get("guest_stats"))
        host_synergies = _synergies_from_dicts(
            state["host"].get("active_synergies") or state.get("active_synergies")
        )
        guest_synergies = _synergies_from_dicts(
            state["guest"].get("active_synergies")
        )

        host_combat = resolve_turn_combat(
            attack_power=int(chal_now["host_attack"]),
            is_correct=bool(host_ans["passed"]),
            elapsed_seconds=float(host_ans["elapsed_seconds"]),
            time_limit_seconds=time_limit,
            boss_attack=0,
            card_stats=host_stats,
            active_synergies=host_synergies,
            classified_error_tag=host_ans.get("error_tag"),
        )
        guest_combat = resolve_turn_combat(
            attack_power=int(chal_now["guest_attack"]),
            is_correct=bool(guest_ans["passed"]),
            elapsed_seconds=float(guest_ans["elapsed_seconds"]),
            time_limit_seconds=time_limit,
            boss_attack=0,
            card_stats=guest_stats,
            active_synergies=guest_synergies,
            classified_error_tag=guest_ans.get("error_tag"),
        )

        host_dmg = host_combat.damage_to_boss
        guest_dmg = guest_combat.damage_to_boss
        host_mods = list(host_combat.modifiers_triggered)
        guest_mods = list(guest_combat.modifiers_triggered)

        # Apply Memory Shield mitigation when defender fails and holds MEM >= 80
        if (
            host_dmg > 0
            and not guest_combat.is_correct
            and guest_stats
            and guest_stats.memory >= 80
        ):
            host_dmg = int(host_dmg * 0.65 + 0.5)
            guest_mods.append("Memory Shield -35%")
        if (
            guest_dmg > 0
            and not host_combat.is_correct
            and host_stats
            and host_stats.memory >= 80
        ):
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
            "classified_error_tag": host_ans.get("error_tag")
            or guest_ans.get("error_tag"),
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
                            active_synergies_json=[s.id for s in host_synergies],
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
                            active_synergies_json=[s.id for s in guest_synergies],
                        ),
                    ]
                )
                await db.commit()
            else:
                host_elo = int(state["host"]["elo"])
                state["elo_before"] = host_elo
                state["elo_after"] = host_elo
                state["elo_delta"] = 0

            await redis_client.set(redis_key, json.dumps(state), ex=300)
        else:
            state["round_number"] = rounds_taken + 1
            state["round_phase"] = "PICK"
            await redis_client.set(
                redis_key, json.dumps(state), ex=BATTLE_TTL_SECONDS
            )

    await _publish_pvp_event(
        redis_client,
        code,
        {
            "type": "room_updated",
            "room_code": code,
            "seat": payload.seat,
            "phase": state.get("round_phase"),
        },
    )
    return _to_pvp_room_response(
        state, remediation_workspace_url=remediation_url
    )


@battle_router.post("/pvp/{room_code}/status")
async def update_pvp_status(
    room_code: str,
    payload: PvpStatusUpdateRequest,
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> dict[str, Any]:
    """Publish live opponent telemetry ('editing' | 'compiling' | 'fault') over PvP SSE."""
    code = room_code.strip().upper()
    raw_json = await redis_client.get(_pvp_redis_key(code))
    if raw_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PvP room not found"
        )
    state = json.loads(raw_json)
    seat_obj = state.get(payload.seat)
    if seat_obj is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Seat is not occupied"
        )
    _verify_seat_token(seat_obj, payload.seat_token)

    event = {
        "type": "opponent_status",
        "room_code": code,
        "seat": payload.seat,
        "status": payload.status,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    await _publish_pvp_event(redis_client, code, event)
    return {"ok": True, **event}


@battle_router.get("/pvp/{room_code}/events")
async def stream_pvp_events(
    room_code: str,
    redis_client: aioredis.Redis = Depends(get_redis),
    current_user: User = Depends(require_authenticated_user),
) -> StreamingResponse:
    """Server-Sent Events stream for live PvP opponent telemetry and room updates."""
    code = room_code.strip().upper()
    raw_json = await redis_client.get(_pvp_redis_key(code))
    if raw_json is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="PvP room not found"
        )

    async def _event_generator() -> AsyncIterator[str]:
        yield f"data: {json.dumps({'type': 'connected', 'room_code': code})}\n\n"

        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=64)
        listeners = _PVP_EVENT_QUEUES.setdefault(code, set())
        listeners.add(queue)

        pubsub = None
        if hasattr(redis_client, "pubsub"):
            try:
                pubsub = redis_client.pubsub()
                await pubsub.subscribe(_pvp_events_channel(code))
            except Exception:
                pubsub = None

        try:
            while True:
                if pubsub is not None:
                    try:
                        msg = await pubsub.get_message(
                            ignore_subscribe_messages=True, timeout=0.5
                        )
                        if msg and msg.get("data"):
                            data_str = _decode_redis_item(msg["data"])
                            yield f"data: {data_str}\n\n"
                            continue
                    except Exception:
                        pubsub = None

                try:
                    data_str = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {data_str}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            listeners.discard(queue)
            if not listeners:
                _PVP_EVENT_QUEUES.pop(code, None)
            if pubsub is not None:
                try:
                    await pubsub.unsubscribe(_pvp_events_channel(code))
                    await pubsub.aclose()
                except Exception:
                    pass

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@battle_router.get("/leaderboard", response_model=list[LeaderboardEntryDTO])
async def get_battle_leaderboard(
    db: AsyncSession = Depends(get_db),
) -> list[LeaderboardEntryDTO]:
    """Return top 10 users ordered by Elo rating with mastery and duel stats."""
    top_users = (
        await db.execute(
            select(User)
            .where(User.is_guest.is_(False))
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
            username=u.username,
            elo_rating=u.elo_rating,
            mastered_concepts=mastered_by_user.get(u.id, 0),
            total_wins=wins_by_user.get(u.id, 0),
            total_matches=matches_by_user.get(u.id, 0),
        )
        for idx, u in enumerate(top_users, start=1)
    ]
