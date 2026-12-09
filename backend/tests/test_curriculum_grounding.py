"""Tests for deep curriculum grounding via YAML packs and ConceptSnapshot."""

from __future__ import annotations

from app.models.concept import ConceptNode
from app.services.pack_loader import get_concept_grounding, load_all_tracks
from app.services.state_mapper import to_concept_snapshot


def test_sorting_algorithms_grounding_and_verified_allocation_fact() -> None:
    grounding = get_concept_grounding("sorting-algorithms")
    assert grounding["subtopics"] == [
        "Divide & Conquer Mental Model (Merge Sort vs. Quicksort contrast)",
        "Merge Sort (Splitting, Merging & Half-Open Bounds)",
        "Quicksort & Partitioning (Lomuto / Hoare & Pivot Choice)",
        "Quickselect & Dutch National Flag 3-Way Partitioning",
    ]
    assert "Key Invariants" in grounding["lecture_excerpt"]
    assert any(
        "O(n) allocation operations" in fact and "O(n log n) cumulative allocated bytes" in fact
        for fact in grounding["verified_facts"]
    )
    assert len(grounding["common_pitfalls"]) >= 3


def test_all_22_concepts_have_nonempty_curriculum_grounding() -> None:
    packs = load_all_tracks()
    all_concepts = [c for p in packs for c in p.concepts]
    assert len(all_concepts) == 22

    for pack_concept in all_concepts:
        orm_stub = ConceptNode(
            slug=pack_concept.slug,
            title=pack_concept.title,
            description=pack_concept.description,
            difficulty_tier=pack_concept.tier,
            mastery_threshold=pack_concept.mastery_threshold,
            bkt_p_l0=pack_concept.bkt_p_l0,
            bkt_p_t=pack_concept.bkt_p_t,
            bkt_p_g=pack_concept.bkt_p_g,
            bkt_p_s=pack_concept.bkt_p_s,
            concept_type=pack_concept.concept_type,
        )
        snap = to_concept_snapshot(orm_stub)
        assert snap.lecture_excerpt.strip(), f"{pack_concept.slug} missing lecture_excerpt"
        assert len(snap.subtopics) >= 1, f"{pack_concept.slug} missing subtopics"
        assert len(snap.common_pitfalls) >= 1, f"{pack_concept.slug} missing common_pitfalls"
