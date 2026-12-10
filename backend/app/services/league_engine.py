"""Pure-function Card League promotion & live stat progression engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.services.domain_types import ConceptType

CardLeague = Literal["unranked", "bronze", "silver", "gold", "diamond"]
StatName = Literal["logic", "efficiency", "memory", "debugging"]

LEAGUE_ORDER: tuple[CardLeague, ...] = (
    "unranked",
    "bronze",
    "silver",
    "gold",
    "diamond",
)
LEAGUE_RANK: dict[CardLeague, int] = {lg: idx for idx, lg in enumerate(LEAGUE_ORDER)}
LEAGUE_FLAT_BONUS: dict[CardLeague, int] = {
    "unranked": 0,
    "bronze": 4,
    "silver": 8,
    "gold": 13,
    "diamond": 18,
}
EARNED_STAT_CAP: int = 15
BOT_EARNED_STAT_CAP: int = 4
BOT_MAX_LEAGUE: CardLeague = "silver"
BOT_ELO_GAIN_CEILING: int = 1350
MIN_ELO_FLOOR: int = 800

_CONCEPT_TYPE_PRIMARY_STAT: dict[str, StatName] = {
    "foundational_logic": "logic",
    "memory_and_pointers": "memory",
    "recursive_abstraction": "efficiency",
    "pointer_data_structures": "debugging",
}


@dataclass(frozen=True)
class CardFourStats:
    logic: int
    efficiency: int
    memory: int
    debugging: int


@dataclass(frozen=True)
class ProgressionDelta:
    previous_league: CardLeague
    new_league: CardLeague
    promoted: bool
    stat_increased: StatName | None
    p_mastery_before: float
    p_mastery_after: float
    new_effective_stats: CardFourStats
    arena_wins: int
    arena_losses: int
    arena_high_elo_wins: int
    bonus_logic: int
    bonus_efficiency: int
    bonus_memory: int
    bonus_debugging: int


def normalize_league(raw: str | None) -> CardLeague:
    if raw in LEAGUE_RANK:
        return raw  # type: ignore[return-value]
    return "unranked"


def is_arena_eligible(league: CardLeague) -> bool:
    return league != "unranked"


def primary_stat_for_concept_type(concept_type: str) -> StatName:
    return _CONCEPT_TYPE_PRIMARY_STAT.get(concept_type, "debugging")


_SLUG_STAT_OFFSETS: dict[str, tuple[int, int, int, int]] = {
    "variables-control-flow": (4, 2, -2, 0),
    "functions-call-stack": (-2, 5, 3, 4),
    "arrays-memory-layout": (1, 3, 4, -2),
    "recursion-base-cases": (3, 4, -1, 2),
    "pointers-references": (2, -1, 5, 4),
    "singly-linked-lists": (0, 2, 5, 3),
}


def compute_base_four_stats(
    concept_type: ConceptType | str,
    difficulty_tier: int,
    slug: str | None = None,
) -> CardFourStats:
    """Deterministic base stats per concept anchored by tier, archetype, and concept slug."""
    tier_base = 64 + max(0, min(5, int(difficulty_tier)) - 1) * 4
    logic = tier_base
    efficiency = tier_base
    memory = tier_base
    debugging = tier_base
    if concept_type == "foundational_logic":
        logic += 6
        debugging += 2
    elif concept_type == "memory_and_pointers":
        memory += 6
        debugging += 4
    elif concept_type == "recursive_abstraction":
        efficiency += 6
        logic += 4
    elif concept_type == "pointer_data_structures":
        memory += 4
        efficiency += 4
        debugging += 4
    if slug:
        d_log, d_eff, d_mem, d_dbg = _SLUG_STAT_OFFSETS.get(slug, (0, 0, 0, 0))
        logic += d_log
        efficiency += d_eff
        memory += d_mem
        debugging += d_dbg
    return CardFourStats(
        logic=logic,
        efficiency=efficiency,
        memory=memory,
        debugging=debugging,
    )


def evaluate_card_league(
    *,
    current_league: CardLeague | str = "unranked",
    p_mastery: float,
    solved_practice_count: int = 0,
    arena_wins: int = 0,
    arena_losses: int = 0,
    arena_high_elo_wins: int = 0,
) -> CardLeague:
    """Monotonically evaluate the highest qualifying CardLeague (never downgrades)."""
    cur = normalize_league(current_league)
    total_duels = arena_wins + arena_losses
    win_rate = (arena_wins / total_duels) if total_duels > 0 else 0.0

    qualified: CardLeague = "unranked"
    if p_mastery >= 0.95 and arena_wins >= 20 and arena_high_elo_wins >= 3:
        qualified = "diamond"
    elif p_mastery >= 0.90 and arena_wins >= 8 and win_rate >= 0.55:
        qualified = "gold"
    elif p_mastery >= 0.80 and (solved_practice_count >= 4 or arena_wins >= 3):
        qualified = "silver"
    elif p_mastery >= 0.65 or solved_practice_count >= 2:
        qualified = "bronze"

    return LEAGUE_ORDER[max(LEAGUE_RANK[cur], LEAGUE_RANK[qualified])]


def compute_effective_stats(
    base_stats: CardFourStats,
    league: CardLeague | str,
    *,
    bonus_logic: int = 0,
    bonus_efficiency: int = 0,
    bonus_memory: int = 0,
    bonus_debugging: int = 0,
) -> CardFourStats:
    """effective_stat = base_card_stat + league_flat_bonus + min(EARNED_STAT_CAP, earned_bonus)."""
    lg = normalize_league(league)
    flat = LEAGUE_FLAT_BONUS[lg]
    return CardFourStats(
        logic=base_stats.logic + flat + min(EARNED_STAT_CAP, max(0, bonus_logic)),
        efficiency=base_stats.efficiency
        + flat
        + min(EARNED_STAT_CAP, max(0, bonus_efficiency)),
        memory=base_stats.memory + flat + min(EARNED_STAT_CAP, max(0, bonus_memory)),
        debugging=base_stats.debugging
        + flat
        + min(EARNED_STAT_CAP, max(0, bonus_debugging)),
    )


def compute_next_league_info(
    league: CardLeague | str,
    *,
    p_mastery: float = 0.0,
    solved_practice_count: int = 0,
    arena_wins: int = 0,
    arena_losses: int = 0,
    arena_high_elo_wins: int = 0,
) -> tuple[CardLeague | None, str]:
    """Return (next_league, human-readable requirement text)."""
    lg = normalize_league(league)
    if lg == "unranked":
        return (
            "bronze",
            "Reach 65% mastery or solve 2 practice questions for Bronze",
        )
    if lg == "bronze":
        return (
            "silver",
            "Reach 80% mastery and solve 4 practice questions or win 3 Arena duels for Silver",
        )
    if lg == "silver":
        return (
            "gold",
            "Reach 90% mastery and 8 Arena wins (55%+ win rate) for Gold",
        )
    if lg == "gold":
        return (
            "diamond",
            "Reach 95% mastery and 20 Arena wins (3+ vs 1300+ Elo) for Diamond",
        )
    return (None, "Maximum Diamond league achieved")


def compute_ranked_elo_update(
    player_elo: int,
    opponent_elo: int,
    score: float,
    *,
    is_bot_match: bool = False,
) -> tuple[int, int]:
    """Compute (new_elo, delta) using K=24 for human PvP, K=12 for bots, floor 800, bot cap 1350."""
    k_factor = 12 if is_bot_match else 24
    expected = 1.0 / (1.0 + 10.0 ** ((opponent_elo - player_elo) / 400.0))
    raw_delta = int(round(k_factor * (score - expected)))
    if is_bot_match and raw_delta > 0:
        if player_elo >= BOT_ELO_GAIN_CEILING:
            raw_delta = 0
        elif player_elo + raw_delta > BOT_ELO_GAIN_CEILING:
            raw_delta = BOT_ELO_GAIN_CEILING - player_elo
    new_elo = max(MIN_ELO_FLOOR, player_elo + raw_delta)
    return new_elo, new_elo - player_elo


def apply_arena_duel_outcome(
    *,
    current_league: CardLeague | str,
    p_mastery: float,
    solved_practice_count: int,
    arena_wins: int,
    arena_losses: int,
    arena_high_elo_wins: int,
    bonus_logic: int,
    bonus_efficiency: int,
    bonus_memory: int,
    bonus_debugging: int,
    base_stats: CardFourStats,
    won: bool,
    tested_stat: StatName,
    opponent_elo: int = 1100,
    is_bot_match: bool = False,
    bot_win_counted: bool = True,
) -> ProgressionDelta:
    """Apply an Arena duel outcome (win/loss) with bot anti-farming guardrails."""
    prev_league = normalize_league(current_league)
    p_before = float(p_mastery)
    next_wins = max(0, int(arena_wins))
    next_losses = max(0, int(arena_losses))
    next_high_wins = max(0, int(arena_high_elo_wins))
    b_logic = max(0, int(bonus_logic))
    b_eff = max(0, int(bonus_efficiency))
    b_mem = max(0, int(bonus_memory))
    b_dbg = max(0, int(bonus_debugging))
    stat_increased: StatName | None = None

    stat_cap = BOT_EARNED_STAT_CAP if is_bot_match else EARNED_STAT_CAP

    if won:
        if is_bot_match and not bot_win_counted:
            p_after = p_before
        else:
            p_after = min(0.98, round(p_before + 0.06, 4))
            next_wins += 1
            if not is_bot_match and opponent_elo >= 1300:
                next_high_wins += 1
            if tested_stat == "logic" and b_logic < stat_cap:
                b_logic += 1
                stat_increased = "logic"
            elif tested_stat == "efficiency" and b_eff < stat_cap:
                b_eff += 1
                stat_increased = "efficiency"
            elif tested_stat == "memory" and b_mem < stat_cap:
                b_mem += 1
                stat_increased = "memory"
            elif tested_stat == "debugging" and b_dbg < stat_cap:
                b_dbg += 1
                stat_increased = "debugging"
    else:
        p_after = max(0.10, round(p_before - 0.02, 4))
        next_losses += 1

    evaluated = evaluate_card_league(
        current_league=prev_league,
        p_mastery=p_after,
        solved_practice_count=solved_practice_count,
        arena_wins=next_wins,
        arena_losses=next_losses,
        arena_high_elo_wins=next_high_wins,
    )
    if is_bot_match:
        # Bot wins can promote up to Silver max (Gold/Diamond strictly require human PvP)
        capped_rank = max(
            LEAGUE_RANK[prev_league],
            min(LEAGUE_RANK[evaluated], LEAGUE_RANK[BOT_MAX_LEAGUE]),
        )
        new_league = LEAGUE_ORDER[capped_rank]
    else:
        new_league = evaluated

    eff_stats = compute_effective_stats(
        base_stats,
        new_league,
        bonus_logic=b_logic,
        bonus_efficiency=b_eff,
        bonus_memory=b_mem,
        bonus_debugging=b_dbg,
    )

    return ProgressionDelta(
        previous_league=prev_league,
        new_league=new_league,
        promoted=(LEAGUE_RANK[new_league] > LEAGUE_RANK[prev_league]),
        stat_increased=stat_increased,
        p_mastery_before=p_before,
        p_mastery_after=p_after,
        new_effective_stats=eff_stats,
        arena_wins=next_wins,
        arena_losses=next_losses,
        arena_high_elo_wins=next_high_wins,
        bonus_logic=b_logic,
        bonus_efficiency=b_eff,
        bonus_memory=b_mem,
        bonus_debugging=b_dbg,
    )
