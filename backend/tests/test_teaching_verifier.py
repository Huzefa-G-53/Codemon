"""Tests for deterministic teaching_verifier checks (syntax, array conservation, consistency, speech & scope)."""

from __future__ import annotations

from app.schemas.lesson_beats import BeatVisual, CoordinatedLessonPlan, LessonBeat, LessonCheckIn
from app.services.solution_guard import inspect_coach_response
from app.services.teaching_verifier import verify_and_sanitize_lesson_plan


def test_verifier_passes_valid_code_and_conserved_arrays() -> None:
    plan = CoordinatedLessonPlan(
        lesson_title="Merge Sort",
        active_subtopic="Merge Sort (Splitting, Merging & Half-Open Bounds)",
        subtopics_remaining=["Quicksort & Partitioning"],
        beats=[
            LessonBeat(
                id="b1",
                title="Array Trace",
                speech="[excited] Look at [5, 2, 8, 1] splitting cleanly!",
                visual=BeatVisual(
                    type="array_states",
                    heading="Split & Merge [5, 2, 8, 1]",
                    array_steps=[
                        {"label": "Initial", "groups": [[5, 2, 8, 1]]},
                        {"label": "Halves", "groups": [[5, 2], [8, 1]]},
                        {"label": "Sorted", "groups": [[1, 2, 5, 8]]},
                    ],
                ),
            ),
            LessonBeat(
                id="b2",
                title="C17 Code",
                speech="Check `half_open` bounds carefully...",
                visual=BeatVisual(
                    type="code_snippet",
                    heading="C17 Example",
                    language="c",
                    code="#include <stdio.h>\nint main(void) {\n    int a[4] = {5, 2, 8, 1};\n    return a[0] > 0 ? 0 : 1;\n}\n",
                ),
            ),
        ],
        check_in=LessonCheckIn(
            question="Ready for Quicksort?",
            suggested_replies=["Trace another example", "Move on to Quicksort"],
        ),
    )

    summary = verify_and_sanitize_lesson_plan(plan)
    assert summary.code_verified is True
    assert summary.input_consistent is True
    assert summary.array_conserved is True
    assert "[excited]" not in plan.beats[0].speech
    assert "`" not in plan.beats[1].speech


def test_verifier_catches_broken_code_array_mismatch_and_lost_element() -> None:
    plan = CoordinatedLessonPlan(
        lesson_title="Broken Lesson",
        active_subtopic="Merge Sort",
        beats=[
            LessonBeat(
                id="b1",
                title="Corrupt Trace",
                speech="Look at these elements.",
                visual=BeatVisual(
                    type="array_states",
                    heading="Broken Steps",
                    array_steps=[
                        {"label": "Start", "groups": [[5, 2, 8, 1]]},
                        {"label": "Dropped 8", "groups": [[5, 2, 9, 1]]},
                    ],
                ),
            ),
            LessonBeat(
                id="b2",
                title="Mismatched Broken Code",
                speech="Walk me through this code.",
                visual=BeatVisual(
                    type="code_snippet",
                    heading="Broken C",
                    language="c",
                    code="#include <stdio.h>\nint main(void) {\n    int arr[] = {10, 20, 30, 40, 50, 60}\n    return 0;\n}\n",
                ),
            ),
        ],
        check_in=LessonCheckIn(
            question="Question?",
            suggested_replies=["Walk me through line 4"],
        ),
    )

    summary = verify_and_sanitize_lesson_plan(plan)
    assert summary.code_verified is False
    assert len(summary.code_errors) >= 1
    assert summary.input_consistent is False
    assert summary.array_conserved is False
    assert all("line 4" not in r.lower() for r in (plan.check_in.suggested_replies if plan.check_in else []))


def test_coach_solution_guardrail_still_blocks_leaked_code() -> None:
    ref_code = (
        "#include <stdio.h>\n"
        "void swap_ints(int *a, int *b) {\n"
        "    if (!a || !b) return;\n"
        "    int tmp = *a;\n"
        "    *a = *b;\n"
        "    *b = tmp;\n"
        "}\n"
    )
    verdict = inspect_coach_response(
        f"Here is the exact fix:\n```c\n{ref_code}\n```",
        ref_code,
        "c",
        error_tag="null_deref",
        question_title="Swap Two Integers via Pointers",
    )
    assert verdict.leaked is True
    assert "*b = tmp;" not in verdict.sanitized_text
