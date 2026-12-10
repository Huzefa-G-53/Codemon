"""Hybrid mistake classifier, skill-tag resolver, and unified diagnostic ledger helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import re
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.models.cognitive import (
    LearnerDiagnosticEvent,
    LearnerDoubt,
    MentorInteractionLog,
)
from app.services.domain_types import Language, Phase, TestCaseResult
from app.services.error_classifier import classify_error, detect_sanitizer_fault
from app.services.mentor_service import MentorLLMClient
from app.services.pack_loader import get_item_skill_tags

SourceMode = Literal[
    "mentor_teach",
    "mentor_coach",
    "practice",
    "trace_checkpoint",
    "arena_pvp",
    "arena_bot",
    "arena_boss",
    "arena_dsa",
    "arena_bughunt",
]
DiagnosticOutcome = Literal[
    "pass",
    "fail",
    "hint_assisted_pass",
    "timeout",
    "comprehension_miss",
    "comprehension_hit",
]
ErrorCategory = Literal[
    "syntax_compile",
    "memory_safety",
    "logic_boundary",
    "logic_state_mutation",
    "algorithmic_complexity",
    "timeout_pressure",
    "conceptual_gap",
]


@dataclass(frozen=True)
class MistakeClassification:
    error_category: ErrorCategory | None
    misconception_label: str | None
    misconception_evidence: str | None


_CONFUSION_SIGNALS: tuple[str, ...] = (
    "don't understand",
    "do not understand",
    "still confused",
    "didn't get",
    "did not get",
    "explain again",
    "what do you mean",
    "lost me",
    "makes no sense",
    "i'm confused",
    "im confused",
)

_CONFIRMATION_SIGNALS: tuple[str, ...] = (
    "got it",
    "makes sense",
    "i understand",
    "understood",
    "clear now",
    "that makes sense",
)

_OFF_BY_ONE_CODE_RE = re.compile(
    r"(?:<=\s*len\(|<=\s*[a-zA-Z_]\w*\.size\(\)|<=\s*[a-zA-Z_]\w*\.length\b|range\s*\(\s*1\s*,|<=\s*n\b)"
)
_POINTER_NEXT_RE = re.compile(r"(?:->next|\.next)\b")
_HEAD_ASSIGN_RE = re.compile(r"\bhead\s*=")
_MALLOC_RE = re.compile(r"\b(?:malloc|calloc|realloc|new)\b")
_FREE_RE = re.compile(r"\b(?:free|delete)\b")


def _slugify_label(text: str, fallback: str = "logic_error") -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug[:96] or fallback


def _first_clean_line(stderr: str, fallback: str) -> str:
    for line in (stderr or "").splitlines():
        cleaned = line.strip()
        if cleaned:
            return cleaned[:220]
    return fallback


def resolve_skill_tags(
    concept_slug: str,
    *,
    explicit_tags: list[str] | None = None,
    item_id: str | None = None,
    error_category: str | None = None,
    error_tag: str | None = None,
) -> list[str]:
    """Resolve non-empty skill tags from explicit YAML/DB tags or deterministic fallbacks."""
    tags: list[str] = []
    if explicit_tags:
        tags.extend(str(t).strip() for t in explicit_tags if str(t).strip())
    elif item_id:
        tags.extend(get_item_skill_tags(item_id))

    if not tags:
        tags.append(f"{concept_slug}:core")

    if error_category == "memory_safety" or error_tag in (
        "null_deref",
        "memory_corruption",
        "out_of_bounds",
    ):
        tags.append(f"{concept_slug}:memory-safety")

    if error_category == "logic_boundary" or error_tag == "off_by_one":
        tags.append(f"{concept_slug}:edge-cases")

    # Deduplicate while preserving order
    seen: set[str] = set()
    deduped: list[str] = []
    for tag in tags:
        if tag not in seen:
            seen.add(tag)
            deduped.append(tag)
    return deduped


def classify_mistake_deterministic(
    *,
    language: Language,
    phase: Phase,
    exit_code: int,
    stderr: str,
    passed: bool,
    timed_out: bool = False,
    test_results: list[TestCaseResult] | None = None,
    under_time_pressure: bool = False,
    source_code: str = "",
    suspected_pitfall_label: str | None = None,
    suspected_pitfall_hint: str | None = None,
) -> MistakeClassification:
    """Zero-latency (<5ms) deterministic mistake classification from execution artifacts."""
    if passed and not timed_out:
        return MistakeClassification(None, None, None)

    stderr_low = (stderr or "").lower()

    if timed_out:
        if under_time_pressure:
            return MistakeClassification(
                error_category="timeout_pressure",
                misconception_label="timed_out_under_pressure",
                misconception_evidence="Execution or round clock expired under time pressure.",
            )
        return MistakeClassification(
            error_category="algorithmic_complexity",
            misconception_label="non_terminating_or_slow_loop",
            misconception_evidence="Execution timed out; check loop termination, recursion base case, or time complexity.",
        )

    sanitizer_tag, sanitizer_summary = detect_sanitizer_fault(stderr)
    base_tag = classify_error(
        language=language,
        phase=phase,
        exit_code=exit_code,
        stderr=stderr,
        passed=passed,
        timed_out=timed_out,
    )

    if phase == "compile" or base_tag in ("syntax_error", "type_or_symbol"):
        label = (
            "type_or_symbol_error"
            if base_tag == "type_or_symbol"
            else "syntax_or_compile_error"
        )
        return MistakeClassification(
            error_category="syntax_compile",
            misconception_label=label,
            misconception_evidence=_first_clean_line(
                stderr, "Code failed to compile or parse."
            ),
        )

    has_memory_sig = (
        sanitizer_tag in ("null_deref", "memory_corruption", "out_of_bounds")
        or base_tag in ("null_deref", "memory_corruption", "out_of_bounds")
        or any(
            sig in stderr_low
            for sig in (
                "heap-use-after-free",
                "buffer-overflow",
                "leaksanitizer",
                "detected memory leaks",
                "sigsegv",
                "segmentation fault",
                "null dereference",
                "nullpointerexception",
            )
        )
    )
    if has_memory_sig:
        if "use-after-free" in stderr_low:
            label = "use_after_free"
        elif "leak" in stderr_low or (
            _MALLOC_RE.search(source_code) and not _FREE_RE.search(source_code)
        ):
            label = "unfreed_heap_block"
        elif "buffer-overflow" in stderr_low or base_tag == "out_of_bounds":
            label = "buffer_out_of_bounds"
        elif (
            base_tag == "null_deref"
            or "null" in stderr_low
            or "sigsegv" in stderr_low
            or "segmentation fault" in stderr_low
        ):
            label = "missing_null_guard"
        else:
            label = "memory_safety_violation"
        return MistakeClassification(
            error_category="memory_safety",
            misconception_label=label,
            misconception_evidence=sanitizer_summary
            or _first_clean_line(stderr, "Memory safety violation detected at runtime."),
        )

    if base_tag in ("infinite_loop", "recursion_overflow", "recursion_or_loop"):
        cat: ErrorCategory = (
            "timeout_pressure" if under_time_pressure else "algorithmic_complexity"
        )
        label = (
            "missing_recursion_base_case"
            if ("recursion" in stderr_low or "stackoverflow" in stderr_low)
            else "non_terminating_loop"
        )
        return MistakeClassification(
            error_category=cat,
            misconception_label=label,
            misconception_evidence=_first_clean_line(
                stderr, "Loop or recursion failed to terminate within limits."
            ),
        )

    # Logic failure with valid syntax and clean runtime exit
    results = test_results or []
    total_count = len(results)
    passed_count = sum(1 for r in results if r.passed)

    if total_count > 0 and 0 < passed_count < total_count:
        if _OFF_BY_ONE_CODE_RE.search(source_code):
            label = "off_by_one_loop_bound"
        elif suspected_pitfall_label:
            label = _slugify_label(suspected_pitfall_label, "boundary_edge_case_failure")
        else:
            label = "boundary_edge_case_failure"
        evidence = (
            suspected_pitfall_hint
            or f"Passed {passed_count}/{total_count} test cases; failed on boundary or edge-case input."
        )
        return MistakeClassification(
            error_category="logic_boundary",
            misconception_label=label,
            misconception_evidence=evidence,
        )

    if _POINTER_NEXT_RE.search(source_code) and _HEAD_ASSIGN_RE.search(source_code):
        label = "lost_head_pointer"
    elif suspected_pitfall_label:
        label = _slugify_label(suspected_pitfall_label, "incorrect_state_mutation")
    else:
        label = "incorrect_state_mutation"
    evidence = (
        suspected_pitfall_hint
        or (
            f"Failed core functional tests ({passed_count}/{total_count} passed)."
            if total_count > 0
            else "Output did not match expected functional behavior."
        )
    )
    return MistakeClassification(
        error_category="logic_state_mutation",
        misconception_label=label,
        misconception_evidence=evidence,
    )


async def enrich_misconception_async(
    session_factory: async_sessionmaker[AsyncSession],
    event_id: UUID,
    *,
    problem_statement: str,
    source_code: str,
    failing_test_summary: str,
    llm_client: MentorLLMClient | None = None,
) -> None:
    """Best-effort background LLM enricher for logic_boundary / logic_state_mutation events."""
    if llm_client is None:
        return
    complete_json_fn = getattr(llm_client, "complete_json", None)
    if not callable(complete_json_fn):
        return

    fast_model = (
        (settings.MENTOR_CONVERSATIONAL_MODEL or "").strip()
        or (settings.MENTOR_MODEL or "").strip()
        or settings.OMNIROUTE_MODEL
    )
    sys_prompt = (
        "Identify the learner's primary programming misconception from their failing submission. "
        "Return ONLY valid JSON with keys: "
        "misconception_label (short snake_case identifier, <=64 chars, e.g. off_by_one_loop_bound), "
        "misconception_evidence (1 concise sentence <=200 chars explaining why their code failed)."
    )
    user_msg = (
        f"Problem: {problem_statement[:500]}\n"
        f"Failing tests: {failing_test_summary[:400]}\n"
        f"Code:\n{source_code[:2000]}"
    )

    try:
        raw = await complete_json_fn(
            sys_prompt,
            user_msg,
            max_tokens=180,
            timeout=8.0,
            model=fast_model,
        )
        if not raw:
            return
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if not match:
            return
        parsed = json.loads(match.group(0))
        if not isinstance(parsed, dict):
            return
        label = str(parsed.get("misconception_label") or "").strip()
        evidence = str(parsed.get("misconception_evidence") or "").strip()
        if not label:
            return
        clean_label = _slugify_label(label)[:128]
        clean_evidence = evidence[:400] if evidence else None

        async with session_factory() as session:
            async with session.begin():
                values: dict[str, object] = {"misconception_label": clean_label}
                if clean_evidence is not None:
                    values["misconception_evidence"] = clean_evidence
                await session.execute(
                    update(LearnerDiagnosticEvent)
                    .where(LearnerDiagnosticEvent.id == event_id)
                    .values(**values)
                )
    except Exception:
        # Strictly best-effort; never fail or stall a submission
        return


def detect_confusion_signal(message: str) -> bool:
    """Return True if the learner message signals first-pass comprehension confusion."""
    low = re.sub(r"\s+", " ", (message or "").strip().lower())
    return any(sig in low for sig in _CONFUSION_SIGNALS)


def detect_comprehension_confirmation(message: str) -> bool:
    """Return True if the learner explicitly confirms understanding without confusion."""
    low = re.sub(r"\s+", " ", (message or "").strip().lower())
    if not low or detect_confusion_signal(low):
        return False
    return any(sig in low for sig in _CONFIRMATION_SIGNALS)


def build_diagnostic_event(
    *,
    user_id: UUID,
    concept_slug: str,
    source_mode: SourceMode,
    outcome: DiagnosticOutcome,
    skill_tags: list[str] | None = None,
    item_id: str | None = None,
    error_category: ErrorCategory | None = None,
    error_tag: str | None = None,
    misconception_label: str | None = None,
    misconception_evidence: str | None = None,
    item_difficulty: float = 0.5,
    time_spent_ms: int | None = None,
    hints_used: int = 0,
    under_time_pressure: bool = False,
    strategy_used: str | None = None,
    source_ref_id: str | None = None,
    created_at: datetime | None = None,
) -> LearnerDiagnosticEvent:
    """Construct a normalized LearnerDiagnosticEvent with guaranteed non-empty skill_tags."""
    resolved_tags = resolve_skill_tags(
        concept_slug,
        explicit_tags=skill_tags,
        item_id=item_id,
        error_category=error_category,
        error_tag=error_tag,
    )
    clamped_diff = round(max(0.0, min(1.0, float(item_difficulty))), 3)
    return LearnerDiagnosticEvent(
        user_id=user_id,
        concept_slug=concept_slug,
        skill_tags=resolved_tags,
        source_mode=source_mode,
        outcome=outcome,
        error_category=error_category,
        misconception_label=misconception_label,
        misconception_evidence=misconception_evidence,
        item_difficulty=clamped_diff,
        time_spent_ms=time_spent_ms,
        hints_used=max(0, int(hints_used)),
        under_time_pressure=bool(under_time_pressure),
        strategy_used=strategy_used,
        source_ref_id=source_ref_id,
        created_at=created_at or datetime.now(timezone.utc),
    )


async def resolve_scoped_doubts(
    db: AsyncSession,
    *,
    user_id: UUID,
    concept_node_id: UUID,
    passed_skill_tags: list[str],
    is_high_proof: bool = False,
    now: datetime | None = None,
) -> int:
    """Resolve only open doubts whose skill_tags overlap the passed item (or high-proof if empty)."""
    ts = now or datetime.now(timezone.utc)
    open_doubts = (
        await db.execute(
            select(LearnerDoubt).where(
                LearnerDoubt.user_id == user_id,
                LearnerDoubt.concept_node_id == concept_node_id,
                func.lower(LearnerDoubt.status) == "open",
            )
        )
    ).scalars().all()

    passed_set = {str(t).strip() for t in passed_skill_tags if str(t).strip()}
    resolved_count = 0
    for doubt in open_doubts:
        doubt_tags = {
            str(t).strip()
            for t in (getattr(doubt, "skill_tags", None) or [])
            if str(t).strip()
        }
        is_generic_only = (not doubt_tags) or all(
            tag.endswith(":core") for tag in doubt_tags
        )
        should_resolve = (
            bool(doubt_tags & passed_set)
            or (bool(is_high_proof) and is_generic_only)
        )
        if should_resolve:
            doubt.status = "resolved_by_proof"
            doubt.resolved_at = ts
            resolved_count += 1
    return resolved_count


async def resolve_pending_comprehension(
    db: AsyncSession,
    *,
    user_id: UUID,
    concept_node_id: UUID,
    concept_slug: str,
    passed: bool,
    evidence: str | None = None,
    now: datetime | None = None,
) -> LearnerDiagnosticEvent | None:
    """Resolve the latest pending mentor_teach comprehension check into a diagnostic event."""
    pending = (
        await db.execute(
            select(MentorInteractionLog)
            .where(
                MentorInteractionLog.user_id == user_id,
                MentorInteractionLog.concept_node_id == concept_node_id,
                MentorInteractionLog.mode == "teach",
                MentorInteractionLog.comprehension_pending.is_(True),
            )
            .order_by(MentorInteractionLog.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if pending is None:
        return None

    pending.comprehension_pending = False
    event = build_diagnostic_event(
        user_id=user_id,
        concept_slug=concept_slug,
        source_mode="mentor_teach",
        outcome="comprehension_hit" if passed else "comprehension_miss",
        error_category=None if passed else "conceptual_gap",
        misconception_label=None if passed else "first_pass_explanation_miss",
        misconception_evidence=evidence,
        strategy_used=pending.strategy_used,
        source_ref_id=f"mentor:{pending.id}",
        created_at=now or datetime.now(timezone.utc),
    )
    db.add(event)
    return event
