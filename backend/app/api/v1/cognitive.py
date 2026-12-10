from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_authenticated_user
from app.core.database import get_db
from app.models.cognitive import LearnerDoubt
from app.models.concept import ConceptNode
from app.models.user import User
from app.schemas.cognitive import DoubtResolveResponse

cognitive_router = APIRouter(prefix="/cognitive", tags=["cognitive"])


@cognitive_router.post("/evaluate", status_code=status.HTTP_410_GONE)
async def disabled_client_evaluate() -> None:
    """Reject client-trusted BKT evaluation; grading requires server-side sandbox execution."""
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="Client-trusted evaluation is disabled; submit code via POST /api/v1/workspace/submit.",
    )


@cognitive_router.patch(
    "/doubts/{doubt_id}/resolve",
    response_model=DoubtResolveResponse,
)
async def resolve_learner_doubt(
    doubt_id: UUID,
    current_user: User = Depends(require_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> DoubtResolveResponse:
    """Mark an open conceptual doubt as resolved and record its resolution timestamp."""
    await db.execute(
        update(LearnerDoubt)
        .where(LearnerDoubt.status == "RESOLVED")
        .values(status="resolved")
    )
    doubt = (
        await db.execute(select(LearnerDoubt).where(LearnerDoubt.id == doubt_id))
    ).scalar_one_or_none()
    if doubt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Doubt not found"
        )
    if doubt.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: doubt belongs to another learner",
        )

    concept = (
        await db.execute(
            select(ConceptNode).where(ConceptNode.id == doubt.concept_node_id)
        )
    ).scalar_one_or_none()

    doubt.status = "resolved"
    doubt.resolved_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(doubt)

    return DoubtResolveResponse(
        doubt_id=doubt.id,
        concept_slug=concept.slug if concept is not None else "",
        concept_title=concept.title if concept is not None else "",
        doubt_tag=doubt.doubt_tag,
        summary=doubt.summary,
        doubt_summary=doubt.summary,
        category=doubt.category,
        linked_error_tag=doubt.linked_error_tag,
        confidence=float(doubt.confidence),
        status=doubt.status,
        resolved_at=doubt.resolved_at,
    )
