from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlmodel import col, select

from backend.app.api.deps import Coordinator, CurrentAgent, CurrentMember, Db
from backend.app.api.routes.sessions import append_event, session_record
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
    Member,
    PlanItem,
    PlanProposal,
    PromptRequest,
)

router = APIRouter(tags=["branches"])


def append_branch_event(
    db: Db,
    lease: BranchLease,
    member: CurrentMember,
    *,
    event_key: str,
    body: str,
) -> None:
    session_id = None
    if lease.prompt_request_id is not None:
        prompt = db.get(PromptRequest, lease.prompt_request_id)
        session_id = prompt.session_id if prompt else None
    elif lease.plan_item_id is not None:
        task = db.get(PlanItem, lease.plan_item_id)
        proposal = db.get(PlanProposal, task.proposal_id) if task else None
        session_id = proposal.collaboration_session_id if proposal else None
    if session_id is None:
        return
    record = session_record(db, session_id, member.workspace_id, lock=True)
    append_event(
        db,
        record,
        event_key=event_key,
        kind="system",
        body=body,
        author_member_id=member.id,
        data={
            "branch_lease_id": str(lease.id),
            "branch": lease.branch,
            "status": lease.status,
        },
    )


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
    append_branch_event(
        db,
        lease,
        member,
        event_key=f"branch-{lease.id}-reserved",
        body=f"{member.name} reserved {lease.branch} for this work.",
    )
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
    append_branch_event(
        db,
        lease,
        member,
        event_key=f"branch-{lease.id}-{data.confirmation_key}",
        body=f"{member.name} confirmed {lease.branch} in T3.",
    )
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
    append_branch_event(
        db,
        lease,
        member,
        event_key=f"branch-{lease.id}-{data.event_key}",
        body=(
            f"{member.name} reported that {lease.branch} needs attention."
            if lease.status == "needs_attention"
            else f"{member.name} refreshed {lease.branch}."
        ),
    )
    db.add(lease)
    db.commit()
    db.refresh(lease)
    return branch_lease_view(db, lease)


@router.post(
    "/api/agent/branch-leases/{lease_id}/confirm",
    response_model=BranchLeaseView,
)
def agent_confirm_branch_checkout(
    lease_id: UUID,
    data: BranchCheckoutConfirmationInput,
    credential: CurrentAgent,
    db: Db,
):
    member = db.get(Member, credential.member_id)
    if member is None:
        raise HTTPException(404, "Branch owner is unavailable.")
    lease = owned_lease(db, lease_id, member.workspace_id, lock=True)
    confirm_checkout(lease, member, data)
    append_branch_event(
        db,
        lease,
        member,
        event_key=f"branch-{lease.id}-{data.confirmation_key}",
        body=f"{member.name} confirmed {lease.branch} in Codex.",
    )
    db.add(lease)
    db.commit()
    db.refresh(lease)
    return branch_lease_view(db, lease)


@router.post(
    "/api/agent/branch-leases/{lease_id}/evidence",
    response_model=BranchLeaseView,
)
def agent_report_branch_evidence(
    lease_id: UUID,
    data: BranchEvidenceInput,
    credential: CurrentAgent,
    db: Db,
):
    member = db.get(Member, credential.member_id)
    if member is None:
        raise HTTPException(404, "Branch owner is unavailable.")
    lease = owned_lease(db, lease_id, member.workspace_id, lock=True)
    record_evidence(lease, member, data)
    append_branch_event(
        db,
        lease,
        member,
        event_key=f"branch-{lease.id}-{data.event_key}",
        body=(
            f"{member.name} reported that {lease.branch} needs attention."
            if lease.status == "needs_attention"
            else f"{member.name} refreshed {lease.branch}."
        ),
    )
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
    append_branch_event(
        db,
        lease,
        member,
        event_key=f"branch-{lease.id}-move-{data.request_key}",
        body=f"{member.name} requested a move to {data.branch}.",
    )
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
    append_branch_event(
        db,
        lease,
        coordinator,
        event_key=f"branch-{lease.id}-move-decision-{data.request_key}",
        body=(
            f"{coordinator.name} approved the branch move."
            if data.approved
            else f"{coordinator.name} declined the branch move."
        ),
    )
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
    append_branch_event(
        db,
        lease,
        member,
        event_key=f"branch-{lease.id}-move-confirm-{data.confirmation_key}",
        body=f"{member.name} moved this work to {lease.branch}.",
    )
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
    append_branch_event(
        db,
        lease,
        coordinator,
        event_key=f"branch-{lease.id}-abandon-{data.event_key}",
        body=f"{coordinator.name} abandoned {lease.branch}.",
    )
    db.add(lease)
    db.commit()
    db.refresh(lease)
    return branch_lease_view(db, lease)
