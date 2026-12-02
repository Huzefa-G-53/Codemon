from collections import defaultdict, deque

from app.services.domain_types import (
    MASTERY_THRESHOLD,
    ComputedSkillNode,
    NodeStatus,
    SkillEdgeInput,
    SkillNodeInput,
)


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
    """Compute LOCKED / UNLOCKED / MASTERED status and unlock progress for all nodes."""
    validate_dag_acyclic([n.id for n in nodes], edges)

    node_by_id: dict[str, SkillNodeInput] = {n.id: n for n in nodes}
    parents_by_child: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        parents_by_child[edge.child_node_id].append(edge.parent_node_id)

    is_mastered_by_id: dict[str, bool] = {}
    for n in nodes:
        threshold = n.mastery_threshold or MASTERY_THRESHOLD
        is_mastered_by_id[n.id] = (
            n.p_mastery >= threshold and n.valid_attempts_count >= 4
        )

    computed: list[ComputedSkillNode] = []
    for n in nodes:
        prereq_ids = list(parents_by_child.get(n.id, []))
        total_prereqs = len(prereq_ids)
        missing_titles = [
            node_by_id[pid].title
            for pid in prereq_ids
            if not is_mastered_by_id[pid]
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
                p_mastery=n.p_mastery,
                valid_attempts_count=n.valid_attempts_count,
                preferred_pedagogy=n.preferred_pedagogy,
                status=node_status,
                prerequisite_ids=prereq_ids,
                missing_prerequisite_titles=missing_titles,
                unlock_progress=unlock_progress,
            )
        )

    return computed
