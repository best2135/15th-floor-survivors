from uuid import UUID

from fastapi import APIRouter, Response

from backend.app.api.deps import CurrentAgent, CurrentMember, Db
from backend.app.models import ReviewHandoffInput, ReviewHandoffView
from backend.app.review_handoffs import (
    list_review_handoffs,
    refresh_review_handoff,
    submit_review_handoff,
)

router = APIRouter(tags=["reviews"])


@router.post(
    "/api/agent/claims/{claim_id}/review-handoff",
    response_model=ReviewHandoffView,
    status_code=201,
)
def submit_handoff(
    claim_id: UUID,
    data: ReviewHandoffInput,
    response: Response,
    credential: CurrentAgent,
    db: Db,
):
    handoff, created = submit_review_handoff(db, claim_id, data, credential)
    if not created:
        response.status_code = 200
    return handoff


@router.post(
    "/api/review-handoffs/{handoff_id}/refresh",
    response_model=ReviewHandoffView,
)
def refresh_handoff(
    handoff_id: UUID,
    member: CurrentMember,
    db: Db,
):
    return refresh_review_handoff(db, handoff_id, member.workspace_id)


@router.get(
    "/api/review-handoffs",
    response_model=list[ReviewHandoffView],
)
def review_handoffs(member: CurrentMember, db: Db):
    return list_review_handoffs(db, member.workspace_id)
