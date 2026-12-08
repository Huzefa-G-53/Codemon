from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.cognitive import LearnerDoubt
from app.services.domain_types import DoubtTag
from app.services.mentor_service import MentorLLMClient

DoubtCategory = Literal[
    "pointer_mental_model",
    "control_flow_logic",
    "memory_safety",
    "complexity_design",
    "conceptual_gap",
]


class DoubtClassification(BaseModel):
    is_genuine_conceptual_doubt: bool
    distilled_doubt: str = Field(..., max_length=240)
    category: DoubtCategory = "conceptual_gap"
    linked_error_tag: str | None = None
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)


_DEBUG_EXCLUSION_PATTERNS = (
    "fix my code",
    "fix this code",
    "why is line",
    "compile error",
    "compiler error",
    "segfault",
    "segmentation fault",
    "syntax error",
    "traceback",
    "debug my",
    "what is wrong with my code",
    "what's wrong with my code",
)

_META_PROMPT_PATTERNS = (
    "give me a hint",
    "socratic hint",
    "can you help",
    "help me",
    "show solution",
    "show me the solution",
    "give me the solution",
    "give me the answer",
    "what next",
    "what's next",
    "what should i do next",
    "what do i do next",
    "solve this",
    "write the code",
)
_BARE_META_MESSAGES = frozenset(
    {
        "continue",
        "continue?",
        "next",
        "next?",
        "help",
        "help?",
        "hint",
        "hint?",
        "explain",
        "explain?",
        "solution",
        "answer",
    }
)
_HINT_WORD_RE = re.compile(r"\bhints?\b")

_DOUBT_RULES: list[tuple[DoubtTag, tuple[str, ...]]] = [
    (
        "why_needed",
        (
            "why do we need",
            "why do i need",
            "why use",
            "when to use",
            "what is the point",
            "why",
        ),
    ),
    (
        "terminology",
        (
            "what is",
            "what's",
            "what does",
            "meaning of",
            "define",
            "difference between",
            "difference",
        ),
    ),
    (
        "edge_case",
        (
            "edge case",
            "empty",
            "null",
            "zero",
            "overflow",
            "boundary",
            "what if",
        ),
    ),
    (
        "trace_execution",
        (
            "trace",
            "step by step",
            "walk through",
            "walk me through",
        ),
    ),
    (
        "mental_model",
        (
            "don't understand",
            "do not understand",
            "confused",
            "how does",
            "how do",
            "mental model",
            "analogy",
            "concept",
        ),
    ),
]

_STOP_WORDS = frozenset(
    {
        "a", "an", "the", "is", "are", "was", "were", "do", "does", "did",
        "to", "of", "in", "on", "for", "with", "at", "by", "from", "it",
        "this", "that", "my", "i", "we", "you", "be", "or", "and",
    }
)


def _clean_summary(message: str, limit: int = 120) -> str:
    collapsed = re.sub(r"\s+", " ", message).strip()
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 3].rstrip() + "..."


def _is_meta_or_noise(normalized: str) -> bool:
    lowered = normalized.lower()
    if lowered in _BARE_META_MESSAGES:
        return True
    if any(pattern in lowered for pattern in _DEBUG_EXCLUSION_PATTERNS):
        return True
    if any(pattern in lowered for pattern in _META_PROMPT_PATTERNS):
        return True
    if _HINT_WORD_RE.search(lowered):
        return True
    # Reject bare "explain" / "explain this" without a conceptual subject
    if re.fullmatch(r"explain(\s+(this|it|please))?[?!.]*", lowered):
        return True
    return False


def _infer_category(lowered: str, active_error_tag: str | None) -> DoubtCategory:
    if any(
        kw in lowered
        for kw in (
            "free",
            "freeing",
            "malloc",
            "calloc",
            "realloc",
            "leak",
            "use-after-free",
            "double free",
            "buffer overflow",
            "out of bounds",
            "corrupt",
            "dangling",
            "heap",
        )
    ) or active_error_tag in ("memory_corruption", "out_of_bounds"):
        return "memory_safety"
    if any(
        kw in lowered
        for kw in (
            "pointer",
            "dereferenc",
            "address",
            "&",
            "->",
            "null",
            "head->next",
            "linked list",
            "node",
            "pass by",
            "reference",
        )
    ) or active_error_tag == "null_deref":
        return "pointer_mental_model"
    if any(
        kw in lowered
        for kw in (
            "loop",
            "recursion",
            "recursive",
            "base case",
            "termination",
            "branch",
            "if ",
            "else",
            "condition",
            "off-by-one",
            "iterate",
        )
    ) or active_error_tag in ("recursion_or_loop", "logic_mismatch"):
        return "control_flow_logic"
    if any(
        kw in lowered
        for kw in ("big-o", "time complexity", "space complexity", "o(n)", "tradeoff", "design")
    ):
        return "complexity_design"
    return "conceptual_gap"


def normalized_token_overlap(a: str, b: str) -> float:
    """Compute Jaccard overlap over normalized non-stopword tokens."""
    toks_a = {t for t in re.findall(r"[a-z0-9_]+", a.lower()) if t not in _STOP_WORDS}
    toks_b = {t for t in re.findall(r"[a-z0-9_]+", b.lower()) if t not in _STOP_WORDS}
    if not toks_a or not toks_b:
        return 0.0
    return len(toks_a & toks_b) / len(toks_a | toks_b)


def classify_doubt(message: str) -> tuple[DoubtTag, str] | None:
    """Classify a conceptual learner question into (DoubtTag, <=120-char summary) or None."""
    normalized = re.sub(r"\s+", " ", message).strip()
    if not normalized or _is_meta_or_noise(normalized):
        return None

    lowered = normalized.lower()
    for tag, keywords in _DOUBT_RULES:
        if any(kw in lowered for kw in keywords):
            return tag, _clean_summary(normalized, 120)

    if "?" in normalized:
        return "other", _clean_summary(normalized, 120)

    return None


async def classify_learner_doubt(
    message: str,
    concept_title: str,
    active_error_tag: str | None = None,
    llm_client: MentorLLMClient | None = None,
) -> DoubtClassification | None:
    """Classify learner messages into structured DoubtClassification with zero-token pre-filtering."""
    normalized = re.sub(r"\s+", " ", message).strip()
    if not normalized or _is_meta_or_noise(normalized):
        return None

    # Try lightweight structured JSON extraction when live LLM client is available
    complete_json_fn = getattr(llm_client, "complete_json", None)
    if callable(complete_json_fn):
        sys_prompt = (
            "Classify whether the learner's message expresses a genuine conceptual doubt "
            f"about '{concept_title}'. Return ONLY valid JSON with keys: "
            "is_genuine_conceptual_doubt (bool), distilled_doubt (1 sentence, <=240 chars), "
            "category (one of pointer_mental_model, control_flow_logic, memory_safety, "
            "complexity_design, conceptual_gap), linked_error_tag (string or null), "
            "confidence (float 0.0-1.0)."
        )
        raw_json = await complete_json_fn(
            sys_prompt,
            f"Active error tag: {active_error_tag or 'none'}\nMessage: {normalized}",
            max_tokens=180,
            timeout=4.0,
        )
        if raw_json:
            try:
                match = re.search(r"\{.*\}", raw_json, re.DOTALL)
                if match:
                    parsed = DoubtClassification.model_validate(json.loads(match.group(0)))
                    return parsed if parsed.is_genuine_conceptual_doubt else None
            except Exception:
                pass

    # Deterministic rule fallback
    legacy = classify_doubt(normalized)
    if legacy is None:
        return None

    lowered = normalized.lower()
    category = _infer_category(lowered, active_error_tag)
    confidence = 0.85 if category != "conceptual_gap" else 0.72
    return DoubtClassification(
        is_genuine_conceptual_doubt=True,
        distilled_doubt=_clean_summary(normalized, 240),
        category=category,
        linked_error_tag=active_error_tag,
        confidence=confidence,
    )


def infer_doubt_skill_tags(
    concept_slug: str,
    message: str,
    category: DoubtCategory,
    doubt_tag: DoubtTag,
) -> list[str]:
    """Deterministically infer skill_tags for a LearnerDoubt from its concept and text."""
    slug = (concept_slug or "").strip()
    if not slug:
        return []
    low = (message or "").lower()
    tags: list[str] = []
    if any(kw in low for kw in ("rewir", "relink", "head->next", "->next", ".next", "prev", "pointer")):
        tags.append(f"{slug}:pointer-rewiring")
    if category == "memory_safety":
        tags.append(f"{slug}:memory-safety")
    if doubt_tag == "edge_case":
        tags.append(f"{slug}:edge-cases")
    if not tags:
        tags.append(f"{slug}:core")
    return list(dict.fromkeys(tags))


async def extract_and_store_doubt(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: UUID,
    concept_node_id: UUID,
    message: str,
    source_log_id: UUID | None,
    *,
    concept_title: str = "",
    concept_slug: str = "",
    active_error_tag: str | None = None,
    llm_client: MentorLLMClient | None = None,
) -> None:
    """Classify, deduplicate, and persist a conceptual doubt via an isolated session."""
    classified = await classify_learner_doubt(
        message=message,
        concept_title=concept_title,
        active_error_tag=active_error_tag,
        llm_client=llm_client,
    )
    if (
        classified is None
        or not classified.is_genuine_conceptual_doubt
        or classified.confidence < 0.65
    ):
        return

    legacy = classify_doubt(message)
    doubt_tag: DoubtTag = legacy[0] if legacy is not None else "mental_model"
    summary = classified.distilled_doubt[:240]

    try:
        async with session_factory() as session:
            async with session.begin():
                existing_open = (
                    await session.execute(
                        select(LearnerDoubt.summary).where(
                            LearnerDoubt.user_id == user_id,
                            LearnerDoubt.concept_node_id == concept_node_id,
                            func.lower(LearnerDoubt.status) == "open",
                        )
                    )
                ).scalars().all()
                if any(
                    normalized_token_overlap(prev, summary) >= 0.70
                    for prev in existing_open
                ):
                    return

                doubt = LearnerDoubt(
                    user_id=user_id,
                    concept_node_id=concept_node_id,
                    doubt_tag=doubt_tag,
                    summary=summary,
                    category=classified.category,
                    linked_error_tag=classified.linked_error_tag,
                    confidence=classified.confidence,
                    skill_tags=infer_doubt_skill_tags(
                        concept_slug, message, classified.category, doubt_tag
                    ),
                    status="open",
                    source_log_id=source_log_id,
                    created_at=datetime.now(timezone.utc),
                )
                session.add(doubt)
    except Exception:
        # Doubt extraction is strictly best-effort and must never fail HTTP responses
        return
