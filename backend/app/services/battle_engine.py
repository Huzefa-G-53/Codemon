from dataclasses import dataclass
from typing import Literal

from app.services.domain_types import (
    MASTERY_THRESHOLD,
    ConceptType,
    Language,
    TestCaseSpec,
)
from app.services.pack_loader import load_all_tracks

CardRarity = Literal["BRONZE", "SILVER", "GOLD", "FOIL"]
SynergyBonusType = Literal["shield", "crit", "flat_damage"]


@dataclass(frozen=True)
class SynergyBonus:
    id: str
    name: str
    description: str
    bonus_type: SynergyBonusType
    value: float


_SLUG_ALIASES: dict[str, str] = {
    "pointers-and-memory": "pointers-references",
    "arrays-and-strings": "arrays-memory-layout",
    "linked-lists": "singly-linked-lists",
    "control-flow": "variables-control-flow",
    "functions-and-scope": "functions-call-stack",
    "recursion": "recursion-base-cases",
}

_DEFAULT_PREREQ_PAIRS: frozenset[tuple[str, str]] = frozenset(
    {
        ("variables-control-flow", "functions-call-stack"),
        ("variables-control-flow", "arrays-memory-layout"),
        ("arrays-memory-layout", "pointers-references"),
        ("functions-call-stack", "recursion-base-cases"),
        ("pointers-references", "singly-linked-lists"),
    }
)


def _canonical_slug(slug: str) -> str:
    return _SLUG_ALIASES.get(slug, slug)


def evaluate_loadout_synergies(
    loadout_slugs: list[str],
    prerequisite_pairs: set[tuple[str, str]] | None = None,
) -> list[SynergyBonus]:
    """Compute active 3-card hand synergies deterministically from loadout concept slugs."""
    canonical = {_canonical_slug(s) for s in loadout_slugs if s}
    synergies: list[SynergyBonus] = []

    if {"pointers-references", "arrays-memory-layout", "singly-linked-lists"}.issubset(
        canonical
    ):
        synergies.append(
            SynergyBonus(
                id="memory_triad",
                name="Memory Triad",
                description="Halves incoming boss damage on null_deref or out_of_bounds faults.",
                bonus_type="shield",
                value=0.50,
            )
        )

    if {
        "variables-control-flow",
        "functions-call-stack",
        "recursion-base-cases",
    }.issubset(canonical):
        synergies.append(
            SynergyBonus(
                id="call_stack_architect",
                name="Call-Stack Architect",
                description="Upgrades Speed Crit multiplier from 1.35x to 1.50x.",
                bonus_type="crit",
                value=1.50,
            )
        )

    pairs = (
        {(_canonical_slug(a), _canonical_slug(b)) for a, b in prerequisite_pairs}
        if prerequisite_pairs is not None
        else set(_DEFAULT_PREREQ_PAIRS)
    )
    if any(parent in canonical and child in canonical for parent, child in pairs):
        synergies.append(
            SynergyBonus(
                id="pointer_chain",
                name="Pointer Chain",
                description="+3 flat damage on every passing patch.",
                bonus_type="flat_damage",
                value=3.0,
            )
        )

    return synergies


@dataclass(frozen=True)
class CardStats:
    ovr: int
    rarity: CardRarity
    logic: int
    memory: int
    syntax: int
    debug: int
    tracing: int
    power: int


@dataclass(frozen=True)
class BossSpec:
    slug: str
    name: str
    tier: int
    boss_elo: int
    max_hp: int
    attack_power: int
    specialty: ConceptType
    description: str


@dataclass(frozen=True)
class CodePatchChallenge:
    challenge_id: str
    concept_slug: str
    title: str
    prompt: str
    language: Language
    buggy_code: str
    sample_input: str
    expected_output: str
    test_cases: tuple[TestCaseSpec, ...]
    explanation: str
    time_limit_seconds: int = 45


@dataclass(frozen=True)
class TurnCombatResult:
    is_correct: bool
    timed_out: bool
    is_crit: bool
    speed_bonus: int
    damage_to_boss: int
    damage_to_player: int
    modifiers_triggered: tuple[str, ...] = ()


SPECIALTY_TARGET_SLUGS: dict[ConceptType, frozenset[str]] = {
    "foundational_logic": frozenset(
        {"variables-control-flow", "functions-call-stack"}
    ),
    "memory_and_pointers": frozenset(
        {"arrays-memory-layout", "pointers-references"}
    ),
    "recursive_abstraction": frozenset({"recursion-base-cases"}),
    "pointer_data_structures": frozenset({"singly-linked-lists"}),
}


BOSS_CATALOG: tuple[BossSpec, ...] = (
    BossSpec(
        slug="null-pointer-sentinel",
        name="Null-Pointer Sentinel",
        tier=1,
        boss_elo=1150,
        max_hp=100,
        attack_power=18,
        specialty="memory_and_pointers",
        description="Guards the memory boundary. Punishes uninitialized pointers and off-by-one reads.",
    ),
    BossSpec(
        slug="stack-overflow-hydra",
        name="Stack Overflow Hydra",
        tier=2,
        boss_elo=1250,
        max_hp=135,
        attack_power=24,
        specialty="recursive_abstraction",
        description="Spawns endless call frames whenever a base case is missing or malformed.",
    ),
    BossSpec(
        slug="segfault-lich",
        name="Segfault Lich of Undefined Behavior",
        tier=3,
        boss_elo=1380,
        max_hp=170,
        attack_power=30,
        specialty="pointer_data_structures",
        description="Corrupts orphaned heap nodes and dangling head pointers in C17.",
    ),
)

BOSS_BY_SLUG: dict[str, BossSpec] = {boss.slug: boss for boss in BOSS_CATALOG}


def _load_code_patch_challenges() -> tuple[CodePatchChallenge, ...]:
    challenges: list[CodePatchChallenge] = []
    for pack in load_all_tracks():
        for concept in pack.concepts:
            for ch in concept.arena_challenges:
                challenges.append(
                    CodePatchChallenge(
                        challenge_id=ch.challenge_id,
                        concept_slug=concept.slug,
                        title=ch.title,
                        prompt=ch.prompt,
                        language=ch.language,
                        buggy_code=ch.buggy_code,
                        sample_input=ch.sample_input,
                        expected_output=ch.expected_output,
                        test_cases=tuple(
                            TestCaseSpec(
                                stdin=tc.stdin,
                                expected_stdout=tc.expected_stdout,
                                is_hidden=tc.is_hidden,
                            )
                            for tc in ch.test_cases
                        ),
                        explanation=ch.explanation,
                        time_limit_seconds=ch.time_limit_seconds,
                    )
                )
    return tuple(challenges)


CODE_PATCH_CHALLENGES: tuple[CodePatchChallenge, ...] = (
    _load_code_patch_challenges()
)

FALLBACK_CHALLENGE = CODE_PATCH_CHALLENGES[0]


def _round_half_up(value: float) -> int:
    return int(value + 0.5)


def compute_card_power(
    p_mastery: float, valid_attempts_count: int
) -> tuple[int, bool]:
    """Compute BKT-scaled card attack power and Mastery Seal status."""
    _ = valid_attempts_count
    clamped = max(0.0, min(1.0, p_mastery))
    base_damage = _round_half_up(16.0 + 34.0 * clamped)
    if p_mastery >= MASTERY_THRESHOLD:
        return _round_half_up(base_damage * 1.25), True
    return base_damage, False


def _clamp_stat(value: float) -> int:
    return max(40, min(99, _round_half_up(value)))


def compute_fifa_card_stats(
    p_mastery: float,
    valid_attempts_count: int,
    error_counts: dict[str, int] | None = None,
    *,
    transfer_passes_count: int = 0,
    total_runs: int | None = None,
    arena_patches_passed: int = 0,
    arena_patches_total: int = 0,
    arena_best_repair_ms: int | None = None,
    trace_predictions_passed: int = 0,
    trace_predictions_total: int = 0,
) -> CardStats:
    """Compute FIFA-style OVR (40-99), rarity tier, and 6 independent psychometric sub-stats."""
    m = max(0.0, min(1.0, p_mastery))
    counts = error_counts or {}

    # 1. LOG (Logic): difficulty-weighted passes + transfer passes + effective mastery
    logic = _clamp_stat(
        40.0
        + 44.0 * m
        + min(10.0, valid_attempts_count * 2.0)
        + min(5.0, transfer_passes_count * 5.0)
    )

    # 2. MEM (Memory Safety): clean memory execution ratio (neutral prior 50 when 0 runs)
    mem_faults = (
        int(counts.get("null_deref", 0))
        + int(counts.get("out_of_bounds", 0))
        + int(counts.get("memory_corruption", 0))
    )
    eff_runs = max(
        int(total_runs or 0),
        int(valid_attempts_count) + sum(int(v) for v in counts.values()),
    )
    if eff_runs <= 0:
        memory = 50
    elif mem_faults == 0 and eff_runs >= 3:
        memory = 99
    else:
        clean_mem = max(0.0, 1.0 - (mem_faults / max(eff_runs, 1)))
        raw_mem = 40.0 + 59.0 * clean_mem
        weight = min(1.0, eff_runs / 3.0)
        memory = _clamp_stat(50.0 * (1.0 - weight) + raw_mem * weight)

    # 3. SYN (Syntax Precision): clean first-compile ratio (neutral prior 52 when 0 runs)
    syn_faults = int(counts.get("syntax_error", 0)) + int(
        counts.get("type_or_symbol", 0)
    )
    if eff_runs <= 0:
        syntax = 52
    else:
        clean_syn = max(0.0, 1.0 - (syn_faults / max(eff_runs, 1)))
        raw_syn = 40.0 + 59.0 * clean_syn
        weight = min(1.0, eff_runs / 2.0)
        syntax = _clamp_stat(52.0 * (1.0 - weight) + raw_syn * weight)

    # 4. DBG (Debugging): live Arena code-patch win rate + fast-repair bonus
    if arena_patches_total <= 0:
        debug = 50
    else:
        dbg_rate = max(0.0, min(1.0, arena_patches_passed / arena_patches_total))
        speed_bonus = (
            8.0
            if (
                arena_patches_passed > 0
                and arena_best_repair_ms is not None
                and arena_best_repair_ms < 15000
            )
            else 0.0
        )
        debug = _clamp_stat(40.0 + 51.0 * dbg_rate + speed_bonus)

    # 5. TRN (Execution Tracing): Predict-Before-Step accuracy (neutral prior 50 when 0)
    if trace_predictions_total <= 0:
        tracing = 50
    else:
        trn_rate = max(
            0.0, min(1.0, trace_predictions_passed / trace_predictions_total)
        )
        tracing = _clamp_stat(40.0 + 59.0 * trn_rate)

    # 6. PWR & OVR: weighted composite across all 5 independent dimensions
    pwr_raw = (
        0.25 * logic
        + 0.25 * memory
        + 0.15 * syntax
        + 0.20 * debug
        + 0.15 * tracing
    )
    power = _clamp_stat(pwr_raw)
    ovr = max(40, min(99, round(pwr_raw)))
    if ovr >= 90:
        rarity: CardRarity = "FOIL"
    elif ovr >= 80:
        rarity = "GOLD"
    elif ovr >= 65:
        rarity = "SILVER"
    else:
        rarity = "BRONZE"

    return CardStats(
        ovr=ovr,
        rarity=rarity,
        logic=logic,
        memory=memory,
        syntax=syntax,
        debug=debug,
        tracing=tracing,
        power=power,
    )


def compute_crit_window_seconds(card_stats: CardStats | None) -> int:
    """Scale speed-crit threshold from 15s up to 22s based on DBG + TRN."""
    if card_stats is None:
        return 15
    return max(
        15,
        min(22, 15 + round((card_stats.debug + card_stats.tracing - 100) / 14)),
    )


def compute_base_attack(
    attack_power: int,
    card_stats: CardStats | None = None,
) -> int:
    """Compute base attack from FIFA OVR, PWR, and LOG when stats are available."""
    if card_stats is None:
        return max(1, attack_power)
    return max(
        10,
        _round_half_up(
            8.0
            + 0.16 * card_stats.ovr
            + 0.14 * card_stats.power
            + 0.10 * card_stats.logic
        ),
    )


def resolve_turn_combat(
    attack_power: int,
    is_correct: bool,
    elapsed_seconds: float,
    time_limit_seconds: float,
    boss_attack: int,
    *,
    card_stats: CardStats | None = None,
    card_concept_slug: str | None = None,
    boss_specialty: ConceptType | None = None,
    untimed: bool = False,
    active_synergies: list[SynergyBonus] | None = None,
    classified_error_tag: str | None = None,
) -> TurnCombatResult:
    """Resolve one turn of TCG combat with mechanical FIFA sub-stats, specialty counters, and hand synergies."""
    timed_out = False if untimed else (elapsed_seconds > time_limit_seconds + 2.0)
    modifiers: list[str] = []
    synergies = active_synergies or []

    if is_correct and not timed_out:
        damage = float(compute_base_attack(attack_power, card_stats))

        # Clean Compile Bonus (SYN >= 80): +4 flat damage
        if card_stats is not None and card_stats.syntax >= 80:
            damage += 4.0
            modifiers.append("Clean Compile +4")

        # Flat-damage hand synergies (e.g., Pointer Chain +3)
        for syn in synergies:
            if syn.bonus_type == "flat_damage":
                damage += syn.value
                modifiers.append(f"{syn.name} +{int(syn.value)}")

        # Boss Specialty Counter (1.30x): card concept targets boss specialty
        if (
            card_concept_slug
            and boss_specialty
            and card_concept_slug in SPECIALTY_TARGET_SLUGS.get(boss_specialty, frozenset())
        ):
            damage *= 1.30
            modifiers.append("Specialty Counter 1.3x")

        pre_crit = _round_half_up(damage)
        crit_window = compute_crit_window_seconds(card_stats)
        is_crit = (not untimed) and (elapsed_seconds <= float(crit_window))

        if is_crit:
            crit_mult = 1.35
            crit_synergy_name: str | None = None
            for syn in synergies:
                if syn.bonus_type == "crit" and syn.value > crit_mult:
                    crit_mult = syn.value
                    crit_synergy_name = syn.name
            final_damage = _round_half_up(damage * crit_mult)
            speed_bonus = max(1, final_damage - pre_crit)
            modifiers.append(
                f"{crit_synergy_name} {crit_mult:.2f}x"
                if crit_synergy_name
                else "Speed Crit"
            )
        else:
            final_damage = pre_crit
            speed_bonus = 0

        return TurnCombatResult(
            is_correct=True,
            timed_out=False,
            is_crit=is_crit,
            speed_bonus=speed_bonus,
            damage_to_boss=final_damage,
            damage_to_player=0,
            modifiers_triggered=tuple(modifiers),
        )

    # Failed or timed-out turn -> Boss counterattack, mitigated by Memory Shield & Shield Synergies
    incoming = max(0, boss_attack)
    if incoming > 0 and card_stats is not None and card_stats.memory >= 80:
        incoming = _round_half_up(incoming * 0.65)
        modifiers.append("Memory Shield -35%")

    if incoming > 0:
        for syn in synergies:
            if syn.bonus_type == "shield" and (
                classified_error_tag in ("null_deref", "out_of_bounds", "memory_corruption")
                or boss_specialty in ("memory_and_pointers", "pointer_data_structures")
            ):
                incoming = _round_half_up(incoming * (1.0 - syn.value))
                modifiers.append(f"{syn.name} -{int(syn.value * 100)}%")

    return TurnCombatResult(
        is_correct=False,
        timed_out=timed_out,
        is_crit=False,
        speed_bonus=0,
        damage_to_boss=0,
        damage_to_player=incoming,
        modifiers_triggered=tuple(modifiers),
    )


def compute_elo_update(
    player_elo: int,
    boss_elo: int,
    won: bool,
    k_factor: int = 32,
) -> tuple[int, int]:
    """Compute standard K=32 Elo rating update and delta."""
    expected = 1.0 / (1.0 + 10.0 ** ((boss_elo - player_elo) / 400.0))
    score = 1.0 if won else 0.0
    delta = round(k_factor * (score - expected))
    new_elo = max(100, player_elo + delta)
    return new_elo, new_elo - player_elo


def select_challenge_for_concept(
    concept_slug: str,
    used_challenge_ids: list[str],
) -> CodePatchChallenge:
    """Pick an unused code-patch challenge for a concept slug, preferring C++ when available."""
    candidates = [
        c for c in CODE_PATCH_CHALLENGES if c.concept_slug == concept_slug
    ]
    if not candidates:
        return FALLBACK_CHALLENGE
    used_set = set(used_challenge_ids)
    unused = [c for c in candidates if c.challenge_id not in used_set]
    pool = unused if unused else candidates
    cpp_pool = [c for c in pool if c.language == "cpp"]
    if cpp_pool:
        return cpp_pool[0] if unused else cpp_pool[len(used_challenge_ids) % len(cpp_pool)]
    return pool[0] if unused else candidates[len(used_challenge_ids) % len(candidates)]
