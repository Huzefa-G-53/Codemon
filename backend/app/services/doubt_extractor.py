from datetime import datetime, timezone
import re
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.cognitive import LearnerDoubt
from app.services.domain_types import DoubtTag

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


def _clean_summary(message: str) -> str:
    collapsed = re.sub(r"\s+", " ", message).strip()
    if len(collapsed) <= 120:
        return collapsed
    return collapsed[:117].rstrip() + "..."


def classify_doubt(message: str) -> tuple[DoubtTag, str] | None:
    """Classify a conceptual learner question into (DoubtTag, <=120-char summary) or None."""
    normalized = re.sub(r"\s+", " ", message).strip()
    if not normalized:
        return None

    lowered = normalized.lower()
    if any(pattern in lowered for pattern in _DEBUG_EXCLUSION_PATTERNS):
        return None
    if any(pattern in lowered for pattern in _META_PROMPT_PATTERNS):
        return None
    if _HINT_WORD_RE.search(lowered):
        return None
    if lowered in {"continue", "continue?", "next", "next?", "help", "help?"}:
        return None

    for tag, keywords in _DOUBT_RULES:
        if any(kw in lowered for kw in keywords):
            return tag, _clean_summary(normalized)

    if "?" in normalized:
        return "other", _clean_summary(normalized)

    return None


async def extract_and_store_doubt(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: UUID,
    concept_node_id: UUID,
    message: str,
    source_log_id: UUID | None,
) -> None:
    """Extract conceptual doubt from a message and persist it via an isolated session."""
    classified = classify_doubt(message)
    if classified is None:
        return

    doubt_tag, summary = classified
    try:
        async with session_factory() as session:
            async with session.begin():
                doubt = LearnerDoubt(
                    user_id=user_id,
                    concept_node_id=concept_node_id,
                    doubt_tag=doubt_tag,
                    summary=summary,
                    status="open",
                    source_log_id=source_log_id,
                    created_at=datetime.now(timezone.utc),
                )
                session.add(doubt)
    except Exception:
        # Doubt extraction is strictly best-effort and must never fail HTTP responses
        return
