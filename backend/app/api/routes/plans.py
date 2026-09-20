from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import delete
from sqlmodel import Session, col, select

from backend.app.api.deps import Coordinator, CurrentAgent, CurrentMember, Db
from backend.app.core.security import encrypt_provider_secret
from backend.app.integrations.linear import (
    LinearAPIError,
    inspect_workspace,
)
from backend.app.models import (
    BranchLease,
    CollaborationSession,
    ContextRevision,
    DependencySyncOperation,
    LinearAPIKeyInput,
    LinearConnection,
    LinearConnectionInput,
    LinearConnectionView,
    LinearInspectionView,
    LinearMemberMapping,
    Member,
    PlanApprovalInput,
    PlanContent,
    PlanEdit,
    PlanItem,
    PlanProposal,
    PlanSubmission,
    PlanView,
    PromptRequest,
    SessionPromotion,
    SyncOperation,
    Workspace,
    now,
)
from backend.app.plan_sync import sync_plan

router = APIRouter(tags=["plans"])


def connection_view(db: Session, workspace_id: int) -> dict:
    connection = db.get(LinearConnection, workspace_id)
    if connection is None:
        return {"connected": False, "team": None, "mappings": []}
    mappings = db.exec(
        select(LinearMemberMapping)
        .where(LinearMemberMapping.workspace_id == workspace_id)
        .order_by(col(LinearMemberMapping.linear_name))
    ).all()
    return {
        "connected": True,
        "team": {"id": connection.team_id, "name": connection.team_name},
        "mappings": mappings,
    }


def find_plan(
    db: Session,
    proposal_id: UUID,
    workspace_id: int,
    *,
    lock: bool = False,
) -> PlanProposal:
    statement = select(PlanProposal).where(
        PlanProposal.id == proposal_id,
        PlanProposal.workspace_id == workspace_id,
    )
    if lock:
        statement = statement.with_for_update()
    proposal = db.exec(statement).first()
    if proposal is None:
        raise HTTPException(404, "Plan proposal not found.")
    return proposal


def plan_items(db: Session, proposal_id: UUID) -> list[PlanItem]:
    return list(
        db.exec(
            select(PlanItem)
            .where(PlanItem.proposal_id == proposal_id)
            .order_by(col(PlanItem.position))
        ).all()
    )


def plan_view(db: Session, proposal: PlanProposal) -> dict:
    return {
        "id": proposal.id,
        "collaboration_session_id": proposal.collaboration_session_id,
        "title": proposal.title,
        "status": proposal.status,
        "revision": proposal.revision,
        "approved_revision": proposal.approved_revision,
        "sync_state": proposal.sync_state,
        "sync_error": proposal.sync_error,
        "tasks": plan_items(db, proposal.id),
    }


def validate_owners(
    db: Session, workspace_id: int, content: PlanContent
) -> None:
    member_ids = set(
        db.exec(
            select(Member.id).where(Member.workspace_id == workspace_id)
        ).all()
    )
    owner_ids = {task.suggested_owner_member_id for task in content.tasks}
    if not owner_ids.issubset(member_ids):
        raise HTTPException(
            422, "Every task owner must be a workspace member."
        )


def replace_items(
    db: Session, proposal: PlanProposal, content: PlanContent
) -> None:
    db.exec(delete(PlanItem).where(col(PlanItem.proposal_id) == proposal.id))
    for position, task in enumerate(content.tasks):
        db.add(
            PlanItem(
                proposal_id=proposal.id,
                position=position,
                **task.model_dump(),
            )
        )


def plan_matches(
    db: Session, proposal: PlanProposal, content: PlanContent
) -> bool:
    items = plan_items(db, proposal.id)
    stored = [
        {
            "key": item.key,
            "title": item.title,
            "description": item.description,
            "acceptance_criteria": item.acceptance_criteria,
            "suggested_owner_member_id": item.suggested_owner_member_id,
            "owner_rationale": item.owner_rationale,
            "context": item.context,
            "contracts": item.contracts,
            "dependencies": item.dependencies,
        }
        for item in items
    ]
    requested = [task.model_dump() for task in content.tasks]
    return proposal.title == content.title and stored == requested


@router.post(
    "/api/linear/inspect",
    response_model=LinearInspectionView,
)
def inspect_linear(data: LinearAPIKeyInput, coordinator: Coordinator):
    try:
        return inspect_workspace(data.api_key.get_secret_value())
    except LinearAPIError:
        raise HTTPException(
            502, "Could not connect to Linear. Check the API key and retry."
        ) from None


@router.get(
    "/api/linear/connection",
    response_model=LinearConnectionView,
)
def get_linear_connection(member: CurrentMember, db: Db):
    return connection_view(db, member.workspace_id)


@router.post(
    "/api/linear/connection",
    response_model=LinearConnectionView,
)
def connect_linear(
    data: LinearConnectionInput, coordinator: Coordinator, db: Db
):
    api_key = data.api_key.get_secret_value()
    try:
        inspection = inspect_workspace(api_key)
    except LinearAPIError:
        raise HTTPException(
            502, "Could not connect to Linear. Check the API key and retry."
        ) from None
    team = next(
        (team for team in inspection["teams"] if team["id"] == data.team_id),
        None,
    )
    if team is None:
        raise HTTPException(422, "Select a team available to this API key.")
    workspace_members = db.exec(
        select(Member).where(Member.workspace_id == coordinator.workspace_id)
    ).all()
    mappings = {mapping.member_id: mapping for mapping in data.mappings}
    if set(mappings) != {member.id for member in workspace_members}:
        raise HTTPException(422, "Map every workspace member exactly once.")
    linear_members = {member["id"]: member for member in team["members"]}
    if any(
        mapping.linear_user_id not in linear_members
        for mapping in data.mappings
    ):
        raise HTTPException(
            422, "Every mapping must use a selected team member."
        )

    db.exec(
        select(Workspace)
        .where(Workspace.id == coordinator.workspace_id)
        .with_for_update()
    ).one()
    connection = db.get(LinearConnection, coordinator.workspace_id)
    unsynced = db.exec(
        select(PlanProposal.id).where(
            PlanProposal.workspace_id == coordinator.workspace_id,
            PlanProposal.status == "approved",
            col(PlanProposal.sync_state) != "synced",
        )
    ).first()
    if connection is not None and unsynced is not None:
        current_mappings = {
            mapping.member_id: mapping.linear_user_id
            for mapping in db.exec(
                select(LinearMemberMapping).where(
                    LinearMemberMapping.workspace_id
                    == coordinator.workspace_id
                )
            ).all()
        }
        requested_mappings = {
            mapping.member_id: mapping.linear_user_id
            for mapping in data.mappings
        }
        if (
            data.team_id != connection.team_id
            or requested_mappings != current_mappings
        ):
            raise HTTPException(
                409,
                "Finish pending Linear synchronization before changing "
                "the team or member mappings.",
            )
    db.exec(
        delete(LinearMemberMapping).where(
            col(LinearMemberMapping.workspace_id) == coordinator.workspace_id
        )
    )
    if connection is None:
        connection = LinearConnection(
            workspace_id=coordinator.workspace_id,
            team_id=team["id"],
            team_name=team["name"],
            api_key_ciphertext=encrypt_provider_secret(api_key),
            connected_by_id=coordinator.id,
        )
    else:
        connection.team_id = team["id"]
        connection.team_name = team["name"]
        connection.api_key_ciphertext = encrypt_provider_secret(api_key)
        connection.connected_by_id = coordinator.id
        connection.connected_at = now()
    db.add(connection)
    for member in workspace_members:
        mapping = mappings[member.id]
        linear_member = linear_members[mapping.linear_user_id]
        db.add(
            LinearMemberMapping(
                member_id=member.id,
                workspace_id=coordinator.workspace_id,
                linear_user_id=linear_member["id"],
                linear_name=linear_member["name"],
                linear_email=linear_member["email"],
            )
        )
    db.commit()
    return connection_view(db, coordinator.workspace_id)


@router.post(
    "/api/agent/plans",
    response_model=PlanView,
    status_code=201,
)
def submit_plan(
    data: PlanSubmission,
    response: Response,
    credential: CurrentAgent,
    db: Db,
):
    member = db.get(Member, credential.member_id)
    if member is None or member.role != "coordinator":
        raise HTTPException(403, "Only the coordinator's agent submits plans.")
    db.exec(
        select(Workspace)
        .where(Workspace.id == member.workspace_id)
        .with_for_update()
    ).one()
    existing = db.exec(
        select(PlanProposal).where(
            PlanProposal.workspace_id == member.workspace_id,
            PlanProposal.submission_key == data.submission_key,
        )
    ).first()
    if existing is not None:
        if (
            existing.collaboration_session_id != data.collaboration_session_id
            or not plan_matches(db, existing, data)
        ):
            raise HTTPException(
                409, "This submission key already belongs to another plan."
            )
        response.status_code = 200
        return plan_view(db, existing)
    validate_owners(db, member.workspace_id, data)
    if data.collaboration_session_id is not None:
        collaboration = db.get(
            CollaborationSession,
            data.collaboration_session_id,
        )
        promotion = db.get(
            SessionPromotion,
            data.collaboration_session_id,
        )
        if (
            collaboration is None
            or collaboration.workspace_id != member.workspace_id
            or collaboration.workflow != "structured"
            or promotion is None
        ):
            raise HTTPException(
                409,
                "Promote this session before submitting its structured plan.",
            )
    proposal = PlanProposal(
        workspace_id=member.workspace_id,
        submission_key=data.submission_key,
        collaboration_session_id=data.collaboration_session_id,
        title=data.title,
        submitted_by_id=member.id,
    )
    db.add(proposal)
    db.flush()
    replace_items(db, proposal, data)
    db.commit()
    db.refresh(proposal)
    return plan_view(db, proposal)


@router.get("/api/plans", response_model=list[PlanView])
def list_plans(member: CurrentMember, db: Db):
    statement = select(PlanProposal).where(
        PlanProposal.workspace_id == member.workspace_id
    )
    if member.role != "coordinator":
        statement = statement.where(PlanProposal.status == "approved")
    proposals = db.exec(
        statement.order_by(col(PlanProposal.created_at).desc())
    ).all()
    return [plan_view(db, proposal) for proposal in proposals]


@router.get("/api/plans/{proposal_id}", response_model=PlanView)
def get_plan(proposal_id: UUID, member: CurrentMember, db: Db):
    proposal = find_plan(db, proposal_id, member.workspace_id)
    if proposal.status == "draft" and member.role != "coordinator":
        raise HTTPException(404, "Plan proposal not found.")
    return plan_view(db, proposal)


@router.patch("/api/plans/{proposal_id}", response_model=PlanView)
def edit_plan(
    proposal_id: UUID,
    data: PlanEdit,
    coordinator: Coordinator,
    db: Db,
):
    proposal = find_plan(
        db,
        proposal_id,
        coordinator.workspace_id,
        lock=True,
    )
    if proposal.status != "draft":
        raise HTTPException(409, "Approved plans cannot be edited.")
    if proposal.revision != data.revision:
        raise HTTPException(409, "This plan changed. Reload before editing.")
    validate_owners(db, coordinator.workspace_id, data)
    proposal.title = data.title
    proposal.revision += 1
    replace_items(db, proposal, data)
    db.add(proposal)
    db.commit()
    db.refresh(proposal)
    return plan_view(db, proposal)


@router.post("/api/plans/{proposal_id}/approve", response_model=PlanView)
def approve_plan(
    proposal_id: UUID,
    coordinator: Coordinator,
    db: Db,
    data: PlanApprovalInput | None = None,
):
    db.exec(
        select(Workspace)
        .where(Workspace.id == coordinator.workspace_id)
        .with_for_update()
    ).one()
    proposal = find_plan(
        db,
        proposal_id,
        coordinator.workspace_id,
        lock=True,
    )
    items = plan_items(db, proposal.id)
    if proposal.status == "draft":
        if db.get(LinearConnection, coordinator.workspace_id) is None:
            raise HTTPException(409, "Connect Linear before approving a plan.")
        mapped_member_ids = set(
            db.exec(
                select(LinearMemberMapping.member_id).where(
                    LinearMemberMapping.workspace_id
                    == coordinator.workspace_id
                )
            ).all()
        )
        if any(
            item.suggested_owner_member_id not in mapped_member_ids
            for item in items
        ):
            raise HTTPException(409, "Map every task owner before approval.")
        continuation_lease = None
        if proposal.collaboration_session_id is not None:
            continuation_lease = db.exec(
                select(BranchLease)
                .join(
                    PromptRequest,
                    col(BranchLease.prompt_request_id)
                    == col(PromptRequest.id),
                )
                .where(
                    PromptRequest.session_id
                    == proposal.collaboration_session_id,
                    col(BranchLease.status).in_(
                        [
                            "reserved",
                            "active",
                            "review",
                            "needs_attention",
                            "reassigned",
                        ]
                    ),
                )
                .with_for_update()
            ).first()
        if continuation_lease is not None:
            continuation_task_id = data.continuation_task_id if data else None
            continuation_task = next(
                (item for item in items if item.id == continuation_task_id),
                None,
            )
            if continuation_task is None:
                raise HTTPException(
                    422,
                    "Choose which approved task continues the Prompt branch.",
                )
            if (
                continuation_task.suggested_owner_member_id
                != continuation_lease.owner_member_id
            ):
                raise HTTPException(
                    409,
                    "The continuation task must retain the branch owner.",
                )
            continuation_lease.prompt_request_id = None
            continuation_lease.plan_item_id = continuation_task.id
            continuation_lease.updated_at = now()
            db.add(continuation_lease)
        proposal.status = "approved"
        proposal.approved_revision = proposal.revision
        proposal.approved_by_id = coordinator.id
        proposal.approved_at = now()
        proposal.sync_state = "pending"
        db.add(proposal)
        items_by_key = {item.key: item for item in items}
        for item in items:
            db.add(
                ContextRevision(
                    plan_item_id=item.id,
                    source_plan_revision=proposal.revision,
                    approved_spec={
                        "title": proposal.title,
                        "task_description": item.description,
                    },
                    acceptance_criteria=item.acceptance_criteria,
                    context=item.context,
                    contracts=item.contracts,
                    dependencies=item.dependencies,
                )
            )
            db.add(SyncOperation(plan_item_id=item.id))
            for dependency_key in item.dependencies:
                db.add(
                    DependencySyncOperation(
                        plan_item_id=item.id,
                        prerequisite_plan_item_id=items_by_key[
                            dependency_key
                        ].id,
                    )
                )
        db.commit()
    sync_plan(db, proposal)
    db.refresh(proposal)
    return plan_view(db, proposal)


@router.post("/api/plans/{proposal_id}/sync", response_model=PlanView)
def retry_plan_sync(proposal_id: UUID, coordinator: Coordinator, db: Db):
    proposal = find_plan(
        db,
        proposal_id,
        coordinator.workspace_id,
        lock=True,
    )
    if proposal.status != "approved":
        raise HTTPException(409, "Approve this plan before synchronizing it.")
    db.commit()
    sync_plan(db, proposal)
    db.refresh(proposal)
    return plan_view(db, proposal)
