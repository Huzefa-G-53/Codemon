"""Full 22-concept Q-Matrix coverage and zero-orphan micro-skill verification gate."""

from __future__ import annotations

from collections import Counter

from app.services.pack_loader import load_all_tracks

# Cross-topic transfer tags permitted as an optional 3rd tag on another concept
TRANSFER_TAGS: frozenset[str] = frozenset({"null-guard", "base-case-guard"})

# Pilot concepts tagged in Step 2 (have 1 specialized single-item tag each)
STEP2_PILOT_SLUGS: frozenset[str] = frozenset(
    {"pointers-references", "singly-linked-lists"}
)


def test_all_22_concepts_have_complete_qmatrix_tags_and_beta() -> None:
    """Every question and Arena challenge across all 22 concepts has 2-3 skill_tags and valid difficulty_beta."""
    packs = load_all_tracks()
    concepts = [c for p in packs for c in p.concepts]
    assert len(concepts) == 22

    total_questions = 0
    total_arena = 0

    for concept in concepts:
        tag_counts: Counter[str] = Counter()

        for q in concept.questions:
            total_questions += 1
            assert 2 <= len(q.skill_tags) <= 3, (
                f"{concept.slug}/{q.id}: expected 2-3 skill_tags, got {q.skill_tags}"
            )
            assert q.difficulty_beta is not None, (
                f"{concept.slug}/{q.id}: missing difficulty_beta"
            )
            assert -2.0 <= q.difficulty_beta <= 2.0, (
                f"{concept.slug}/{q.id}: difficulty_beta={q.difficulty_beta} out of [-2.0, 2.0]"
            )
            for tag in q.skill_tags:
                tag_counts[tag] += 1

        for ch in concept.arena_challenges:
            total_arena += 1
            assert 2 <= len(ch.skill_tags) <= 3, (
                f"{concept.slug}/{ch.challenge_id}: expected 2-3 skill_tags, got {ch.skill_tags}"
            )
            assert ch.difficulty_beta is not None, (
                f"{concept.slug}/{ch.challenge_id}: missing difficulty_beta"
            )
            assert -2.0 <= ch.difficulty_beta <= 2.0, (
                f"{concept.slug}/{ch.challenge_id}: difficulty_beta={ch.difficulty_beta} out of [-2.0, 2.0]"
            )
            for tag in ch.skill_tags:
                tag_counts[tag] += 1

        # Zero orphan primary skill tags: every non-transfer primary tag must appear >= 2 times
        if concept.slug not in STEP2_PILOT_SLUGS:
            for tag, count in tag_counts.items():
                if tag in TRANSFER_TAGS and count == 1:
                    continue
                assert count >= 2, (
                    f"{concept.slug}: orphan primary skill tag '{tag}' appears only {count} time(s)"
                )

    assert total_questions >= 88
    assert total_arena >= 44
