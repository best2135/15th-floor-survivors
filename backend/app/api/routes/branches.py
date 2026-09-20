from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlmodel import col, select

from backend.app.api.deps import Coordinator, CurrentMember, Db
from backend.app.branch_leases import (
    abandon_lease,
    approve_move,
    branch_lease_view,
    confirm_checkout,
    confirm_move,
    owned_lease,
    record_evidence,
    request_move,
    reserve_prompt_branch,
)
from backend.app.models import (
    BranchAbandonInput,
    BranchCheckoutConfirmationInput,
    BranchEvidenceInput,
    BranchLease,
    BranchLeaseView,
    BranchMoveApprovalInput,
    BranchMoveRequestInput,
    BranchReservationInput,
    CollaborationSession,
    PromptRequest,
)

router = APIRouter(tags=["branches"])


@router.get("/api/branch-leases", response_model=list[BranchLeaseView])
def list_branch_leases(member: CurrentMember, db: Db):
    leases = db.exec(
        select(BranchLease)
        .where(BranchLease.workspace_id == member.workspace_id)
        .order_by(col(BranchLease.updated_at).desc())
    ).all()
    return [branch_lease_view(db, lease) for lease in leases]


@router.post(
    "/api/prompt-requests/{prompt_id}/branch-lease",
    response_model=BranchLeaseView,
)
def reserve_prompt_lease(
    prompt_id: UUID,
    data: BranchReservationInput,
    member: CurrentMember,
    db: Db,
):
    prompt = db.exec(
        select(PromptRequest)
        .where(PromptRequest.id == prompt_id)
        .with_for_update()
    ).first()
    if prompt is None:
        raise HTTPException(404, "Prompt request not found for this owner.")
    db.exec(
        select(CollaborationSession)
        .where(CollaborationSession.id == prompt.session_id)
        .with_for_update()
    ).one()
    lease = reserve_prompt_branch(db, prompt, member, data)
    db.commit()
    db.refresh(lease)
    return branch_lease_view(db, lease)


@router.post(
    "/api/branch-leases/{lease_id}/confirm",
    response_model=BranchLeaseView,
)
def confirm_branch_checkout(
    lease_id: UUID,
    data: BranchCheckoutConfirmationInput,
    member: CurrentMember,
    db: Db,
):
    lease = owned_lease(db, lease_id, member.workspace_id, lock=True)
    confirm_checkout(lease, member, data)
    db.add(lease)
    db.commit()
    db.refresh(lease)
    return branch_lease_view(db, lease)


@router.post(
    "/api/branch-leases/{lease_id}/evidence",
    response_model=BranchLeaseView,
)
def report_branch_evidence(
    lease_id: UUID,
    data: BranchEvidenceInput,
    member: CurrentMember,
    db: Db,
):
    lease = owned_lease(db, lease_id, member.workspace_id, lock=True)
    record_evidence(lease, member, data)
    db.add(lease)
    db.commit()
    db.refresh(lease)
    return branch_lease_view(db, lease)


@router.post(
    "/api/branch-leases/{lease_id}/move-request",
    response_model=BranchLeaseView,
)
def request_branch_move(
    lease_id: UUID,
    data: BranchMoveRequestInput,
    member: CurrentMember,
    db: Db,
):
    lease = owned_lease(db, lease_id, member.workspace_id, lock=True)
    request_move(db, lease, member, data)
    db.add(lease)
    db.commit()
    db.refresh(lease)
    return branch_lease_view(db, lease)


@router.post(
    "/api/branch-leases/{lease_id}/move-decision",
    response_model=BranchLeaseView,
)
def decide_branch_move(
    lease_id: UUID,
    data: BranchMoveApprovalInput,
    coordinator: Coordinator,
    db: Db,
):
    lease = owned_lease(db, lease_id, coordinator.workspace_id, lock=True)
    approve_move(lease, coordinator, data)
    db.add(lease)
    db.commit()
    db.refresh(lease)
    return branch_lease_view(db, lease)


@router.post(
    "/api/branch-leases/{lease_id}/move-confirmation",
    response_model=BranchLeaseView,
)
def confirm_branch_move(
    lease_id: UUID,
    data: BranchCheckoutConfirmationInput,
    member: CurrentMember,
    db: Db,
):
    lease = owned_lease(db, lease_id, member.workspace_id, lock=True)
    confirm_move(lease, member, data)
    db.add(lease)
    db.commit()
    db.refresh(lease)
    return branch_lease_view(db, lease)


@router.post(
    "/api/branch-leases/{lease_id}/abandon",
    response_model=BranchLeaseView,
)
def abandon_branch(
    lease_id: UUID,
    data: BranchAbandonInput,
    coordinator: Coordinator,
    db: Db,
):
    lease = owned_lease(db, lease_id, coordinator.workspace_id, lock=True)
    abandon_lease(lease, coordinator, data)
    db.add(lease)
    db.commit()
    db.refresh(lease)
    return branch_lease_view(db, lease)
