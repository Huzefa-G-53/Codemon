import pytest

from app.seed import SEED_CONCEPTS, SEED_QUESTIONS, verify_seed_content


def test_seed_structure_completeness() -> None:
    """Every seeded question has valid supported_languages, starter/solution keys, and 3 test cases."""
    assert len(SEED_CONCEPTS) == 6
    assert len(SEED_QUESTIONS) == 24
    for concept in SEED_CONCEPTS:
        c_slug = concept["slug"]
        assert sum(1 for q in SEED_QUESTIONS if q["concept_slug"] == c_slug) == 4

    pointer_slugs = {"pointers-references", "singly-linked-lists"}
    for q in SEED_QUESTIONS:
        slug = str(q["concept_slug"])
        langs = list(q["supported_languages"])  # type: ignore[arg-type]
        if slug in pointer_slugs:
            assert langs == ["c"]
        else:
            assert set(langs) == {"python", "c"}

        starter = dict(q["starter_code_json"])  # type: ignore[arg-type]
        solutions = dict(q["reference_solution_json"])  # type: ignore[arg-type]
        assert set(starter.keys()) == set(langs)
        assert set(solutions.keys()) == set(langs)

        prompt = str(q["prompt_markdown"])
        assert "## Problem" in prompt
        assert "## Input Format" in prompt
        assert "## Output Format" in prompt

        cases = list(q["test_cases_json"])  # type: ignore[arg-type]
        assert len(cases) == 3
        assert sum(1 for c in cases if c.get("is_hidden")) == 1


@pytest.mark.asyncio
async def test_all_reference_solutions_verify() -> None:
    """All 12 reference solutions pass 100% of their test cases in sandbox (or syntax check offline)."""
    await verify_seed_content()
