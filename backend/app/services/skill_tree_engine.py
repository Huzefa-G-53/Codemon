from collections import defaultdict, deque

from app.services.domain_types import (
    MASTERY_THRESHOLD,
    ComputedSkillNode,
    NodeStatus,
    SkillEdgeInput,
    SkillNodeInput,
)

EFFECTIVE_CALIBRATION_FLOOR: float = 0.75


def validate_dag_acyclic(
    node_ids: list[str], edges: list[SkillEdgeInput]
) -> None:
    """Validate that all edges reference valid node IDs and form an acyclic DAG via Kahn's sort."""
    valid_ids = set(node_ids)
    in_degree: dict[str, int] = {nid: 0 for nid in valid_ids}
    adjacency: dict[str, list[str]] = defaultdict(list)

    for edge in edges:
        if edge.parent_node_id not in valid_ids:
            raise ValueError(
                f"Dangling parent_node_id in prerequisite edge: {edge.parent_node_id}"
            )
        if edge.child_node_id not in valid_ids:
            raise ValueError(
                f"Dangling child_node_id in prerequisite edge: {edge.child_node_id}"
            )
        if edge.parent_node_id == edge.child_node_id:
            raise ValueError(
                f"Self-loop prerequisite edge detected on node: {edge.parent_node_id}"
            )
        adjacency[edge.parent_node_id].append(edge.child_node_id)
        in_degree[edge.child_node_id] += 1

    queue: deque[str] = deque(
        nid for nid, deg in in_degree.items() if deg == 0
    )
    visited = 0

    while queue:
        current = queue.popleft()
        visited += 1
        for nxt in adjacency[current]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    if visited != len(valid_ids):
        raise ValueError("Cycle detected in prerequisite DAG")


def compute_skill_tree(
    nodes: list[SkillNodeInput],
    edges: list[SkillEdgeInput],
    unlock_all: bool = False,
) -> list[ComputedSkillNode]:
    """Compute LOCKED / UNLOCKED / MASTERED status with 3-condition & decay calibration gate."""
    validate_dag_acyclic([n.id for n in nodes], edges)

    node_by_id: dict[str, SkillNodeInput] = {n.id: n for n in nodes}
    parents_by_child: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        parents_by_child[edge.child_node_id].append(edge.parent_node_id)

    is_mastered_by_id: dict[str, bool] = {}
    is_prereq_satisfied_by_id: dict[str, bool] = {}
    needs_cal_by_id: dict[str, bool] = {}
    raw_by_id: dict[str, float] = {}
    eff_by_id: dict[str, float] = {}

    for n in nodes:
        threshold = n.mastery_threshold or MASTERY_THRESHOLD
        raw_val = n.raw_mastery if n.raw_mastery is not None else n.p_mastery
        eff_val = n.effective_mastery if n.effective_mastery is not None else n.p_mastery
        raw_by_id[n.id] = raw_val
        eff_by_id[n.id] = eff_val

        has_earned_mastery = (
            raw_val >= threshold
            and n.valid_attempts_count >= 4
            and n.transfer_passes_count >= 1
        )
        needs_cal = has_earned_mastery and eff_val < EFFECTIVE_CALIBRATION_FLOOR
        needs_cal_by_id[n.id] = needs_cal
        is_mastered = has_earned_mastery and eff_val >= EFFECTIVE_CALIBRATION_FLOOR
        is_mastered_by_id[n.id] = is_mastered
        has_bronze_plus = n.card_league in ("bronze", "silver", "gold", "diamond")
        is_prereq_satisfied_by_id[n.id] = is_mastered or (
            has_bronze_plus and not needs_cal
        )

    computed: list[ComputedSkillNode] = []
    for n in nodes:
        prereq_ids = list(parents_by_child.get(n.id, []))
        total_prereqs = len(prereq_ids)
        missing_titles = [
            node_by_id[pid].title
            for pid in prereq_ids
            if not is_prereq_satisfied_by_id[pid]
        ]
        mastered_prereqs = total_prereqs - len(missing_titles)

        if is_mastered_by_id[n.id]:
            node_status: NodeStatus = "MASTERED"
        elif unlock_all or total_prereqs == 0 or mastered_prereqs == total_prereqs:
            node_status = "UNLOCKED"
        else:
            node_status = "LOCKED"

        unlock_progress = (
            1.0 if total_prereqs == 0 else mastered_prereqs / total_prereqs
        )

        computed.append(
            ComputedSkillNode(
                id=n.id,
                slug=n.slug,
                title=n.title,
                description=n.description,
                concept_type=n.concept_type,
                difficulty_tier=n.difficulty_tier,
                mastery_threshold=n.mastery_threshold,
                p_mastery=eff_by_id[n.id],
                valid_attempts_count=n.valid_attempts_count,
                preferred_pedagogy=n.preferred_pedagogy,
                status=node_status,
                prerequisite_ids=prereq_ids,
                missing_prerequisite_titles=missing_titles,
                unlock_progress=unlock_progress,
                raw_mastery=raw_by_id[n.id],
                effective_mastery=eff_by_id[n.id],
                transfer_passes_count=n.transfer_passes_count,
                needs_calibration=needs_cal_by_id[n.id],
                days_since_last_practice=n.days_since_last_practice,
                card_league=n.card_league,
                arena_wins=n.arena_wins,
                arena_losses=n.arena_losses,
                arena_high_elo_wins=n.arena_high_elo_wins,
                bonus_logic=n.bonus_logic,
                bonus_efficiency=n.bonus_efficiency,
                bonus_memory=n.bonus_memory,
                bonus_debugging=n.bonus_debugging,
            )
        )

    return computed


def compute_remediation_targets(
    node: ComputedSkillNode,
    nodes_by_id: dict[str, ComputedSkillNode],
    failed_attempts_count: int,
) -> list[dict[str, str]]:
    """Return upstream prerequisite remediation targets when decayed or after >=3 failures."""
    targets: list[dict[str, str]] = []
    seen_slugs: set[str] = set()

    prereqs = [
        nodes_by_id[pid] for pid in node.prerequisite_ids if pid in nodes_by_id
    ]
    for prereq in prereqs:
        if prereq.needs_calibration and prereq.slug not in seen_slugs:
            seen_slugs.add(prereq.slug)
            targets.append(
                {
                    "concept_slug": prereq.slug,
                    "concept_title": prereq.title,
                    "reason": f"{prereq.title} retention decayed — recalibrate before advancing.",
                    "recommended_stage": "practice",
                }
            )

    if failed_attempts_count >= 3 and prereqs:
        weakest = min(prereqs, key=lambda p: (p.effective_mastery, p.slug))
        if weakest.slug not in seen_slugs:
            seen_slugs.add(weakest.slug)
            targets.append(
                {
                    "concept_slug": weakest.slug,
                    "concept_title": weakest.title,
                    "reason": (
                        f"{failed_attempts_count} failed attempts on {node.title} — "
                        f"reinforce prerequisite {weakest.title}."
                    ),
                    "recommended_stage": "practice",
                }
            )

    return targets
