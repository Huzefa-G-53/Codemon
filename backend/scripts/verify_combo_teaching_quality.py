"""Live single-combo OmniRoute verification script across 4 real teaching/coaching scenarios."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.services.bkt_engine import default_error_counts
from app.services.domain_types import (
    ConceptSnapshot,
    CrossConceptProfile,
    LearnerStateSnapshot,
)
from app.services.mentor_service import MentorLLMClient, parse_coordinated_lesson_plan
from app.services.pack_loader import get_concept_grounding
from app.services.prompt_compiler import COORDINATED_BEAT_INTENTS, compile_mentor_system_prompt
from app.services.speech_director import classify_mentor_intent, direct_speech_turn
from app.services.teaching_verifier import verify_and_sanitize_lesson_plan

OUT_DIR = Path(__file__).resolve().parents[1] / "artifacts" / "combo_teaching_verification"


def _build_snapshot(slug: str, title: str, description: str, concept_type: str) -> ConceptSnapshot:
    g = get_concept_grounding(slug)
    return ConceptSnapshot(
        slug=slug,
        title=title,
        description=description,
        mastery_threshold=0.80,
        bkt_p_t=0.08,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
        concept_type=str(g.get("concept_type") or concept_type),
        prerequisites=list(g.get("prerequisites") or []),
        subtopics=list(g.get("subtopics") or []),
        lecture_excerpt=str(g.get("lecture_excerpt") or ""),
        core_invariants=list(g.get("core_invariants") or []),
        common_pitfalls=list(g.get("common_pitfalls") or []),
        verified_facts=list(g.get("verified_facts") or []),
    )


async def run_verification() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    client = MentorLLMClient(settings)
    if settings.MENTOR_MODE != "live":
        raise RuntimeError(f"Expected MENTOR_MODE='live', got {settings.MENTOR_MODE!r}")

    profile = CrossConceptProfile(
        is_cold_start=False,
        mastered_topics=["Variables", "Arrays"],
        weak_topics=[],
        prior_concept_status=[],
        top_error_patterns=[],
        best_pedagogy="step_trace",
        pedagogy_confidence="medium",
        open_doubts=[],
    )

    scenarios = [
        {
            "id": "01_sorting_teach",
            "slug": "sorting-algorithms",
            "title": "Divide & Conquer Sorting & Partitioning",
            "desc": "Stable Merge Sort, Quicksort partitioning, Quickselect, and Dutch National Flag.",
            "ctype": "recursive_abstraction",
            "language": "c",
            "mode": "teach",
            "persona": "systems_architect",
            "message": "Teach me this topic step by step",
            "code": None,
            "stderr": None,
        },
        {
            "id": "02_recursion_teach",
            "slug": "recursion-base-cases",
            "title": "Recursion & Base Case Termination",
            "desc": "Self-referential decomposition, base cases, and call-stack unwinding.",
            "ctype": "recursive_abstraction",
            "language": "cpp",
            "mode": "teach",
            "persona": "storyteller_prof",
            "message": "Teach me recursion from scratch",
            "code": None,
            "stderr": None,
        },
        {
            "id": "03_pointers_coach",
            "slug": "pointers-references",
            "title": "Pointers, Addresses & Dereferencing",
            "desc": "Memory addresses, pointer arithmetic, null safety, and aliasing.",
            "ctype": "memory_and_pointers",
            "language": "c",
            "mode": "coach",
            "persona": "study_buddy",
            "message": "Why am I getting a segfault?",
            "code": (
                "#include <stdio.h>\n\n"
                "int main(void) {\n"
                "    int x = 10;\n"
                "    int y = 20;\n"
                "    int sum = x + y;\n"
                "    printf(\"sum=%d\\n\", sum);\n"
                "    int *ptr;\n"
                "    int z = 5;\n"
                "    printf(\"z=%d\\n\", z);\n"
                "    *ptr = 42;\n"
                "    return 0;\n"
                "}"
            ),
            "stderr": "Program received signal SIGSEGV, Segmentation fault at line 11.",
        },
        {
            "id": "04_linked_lists_confusion",
            "slug": "singly-linked-lists",
            "title": "Singly Linked Lists & Node Manipulation",
            "desc": "Dynamic node linking, pointer rewiring, and safe traversal.",
            "ctype": "pointer_data_structures",
            "language": "cpp",
            "mode": "teach",
            "persona": "oversmart_rival",
            "message": "I still don't understand why we need a prev pointer when reversing",
            "code": None,
            "stderr": None,
        },
    ]

    summary_rows: list[dict[str, object]] = []
    try:
        for sc in scenarios:
            snap = _build_snapshot(sc["slug"], sc["title"], sc["desc"], sc["ctype"])
            state = LearnerStateSnapshot(
                p_mastery=0.35,
                error_taxonomy_counts=default_error_counts(),
                consecutive_failures=1 if sc["mode"] == "coach" else 0,
                valid_attempts_count=1,
                preferred_pedagogy="minimal_code_example",
                last_strategy_used=None,
                last_strategy_helped=None,
                last_error_tag="null_deref" if sc["mode"] == "coach" else None,
            )
            intent = classify_mentor_intent(
                mode=sc["mode"],
                user_message=sc["message"],
                code_snapshot=sc["code"],
                stderr_snapshot=sc["stderr"],
            )
            direction = direct_speech_turn(
                persona=sc["persona"],
                mode=sc["mode"],
                user_message=sc["message"],
                has_active_error=bool(sc["stderr"]),
            )
            sys_prompt = compile_mentor_system_prompt(
                concept=snap,
                state=state,
                language=sc["language"],
                code_snapshot=sc["code"],
                stderr_snapshot=sc["stderr"],
                active_error_tag="null_deref" if sc["mode"] == "coach" else None,
                video_context=None,
                mode=sc["mode"],
                cross_profile=profile,
                persona=sc["persona"],
                include_spoken_script=True,
                speech_direction=direction,
                user_message=sc["message"],
                intent=intent,
            )

            t0 = time.perf_counter()
            chunks: list[str] = []
            async for ch in client.stream_chat(
                system_prompt=sys_prompt,
                user_message=sc["message"],
                strategy="step_trace",
                concept_title=snap.title,
                mode=sc["mode"],
            ):
                chunks.append(ch)
            elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
            raw_out = "".join(chunks)

            meta = dict(client.last_call_metadata or {})
            record: dict[str, object] = {
                "scenario": sc["id"],
                "intent": intent,
                "resolved_upstream_model": meta.get("resolved_upstream_model"),
                "finish_reason": meta.get("finish_reason"),
                "ttft_ms": meta.get("ttft_ms"),
                "total_llm_ms": meta.get("total_llm_ms") or elapsed_ms,
                "prompt_tokens": meta.get("prompt_tokens"),
                "completion_tokens": meta.get("completion_tokens"),
            }

            if sc["mode"] == "teach" and intent in COORDINATED_BEAT_INTENTS:
                plan, parse_mode, parse_err = parse_coordinated_lesson_plan(raw_out)
                record["parse_mode"] = parse_mode
                record["parse_err"] = parse_err
                if plan is not None:
                    ver = verify_and_sanitize_lesson_plan(plan, ordered_subtopics=snap.subtopics)
                    record["beat_count"] = len(plan.beats)
                    record["code_verified"] = ver.code_verified
                    record["input_consistent"] = ver.input_consistent
                    record["array_conserved"] = ver.array_conserved
                    record["warnings"] = ver.warnings
                    record["lesson_plan"] = plan.model_dump()
                else:
                    record["beat_count"] = 0
                    record["code_verified"] = None
                    record["input_consistent"] = None
                    record["raw_output"] = raw_out
            else:
                record["parse_mode"] = "speech_first_markdown"
                record["beat_count"] = 1
                record["code_verified"] = None
                record["input_consistent"] = True
                record["raw_output"] = raw_out

            (OUT_DIR / f"{sc['id']}.json").write_text(
                json.dumps(record, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            summary_rows.append(
                {
                    k: v
                    for k, v in record.items()
                    if k not in {"raw_output", "lesson_plan"}
                }
            )
            print(f"[{sc['id']}]", json.dumps(summary_rows[-1]))

        (OUT_DIR / "summary.json").write_text(
            json.dumps(summary_rows, indent=2), encoding="utf-8"
        )
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(run_verification())
