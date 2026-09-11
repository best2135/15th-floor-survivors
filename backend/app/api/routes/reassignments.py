from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import text
from sqlmodel import Session, col, select

from backend.app.api.deps import Coordinator, Db
from backend.app.core.security import decrypt_provider_secret
from backend.app.integrations.linear import (
    LinearAPIError,
    LinearUncertainError,
    assign_issue,
    issue_owner,
)
from backend.app.models import (
    ContextRevision,
    LinearConnection,
    LinearMemberMapping,
    Member,
    PlanItem,
    PlanProposal,
    ReassignmentInput,
    ReassignmentView,
    TaskClaim,
    TaskReassignment,
    WorkSession,
    now,
    public_member,
)

router = APIRouter(tags=["reassignments"])


def lock_task(db: Session, task_id: UUID) -> None:
    db.connection().execute(
        text("SELECT pg_advisory_xact_lock(:key)"),
        {"key": task_id.int % (2**63 - 1)},
    )


def reassignment_view(db: Session, reassignment: TaskReassignment) -> dict:
    previous = db.get(Member, reassignment.previous_owner_member_id)
    new = db.get(Member, reassignment.new_owner_member_id)
    if previous is None or new is None:
        raise HTTPException(409, "Reassignment records are incomplete.")
    return {
        "id": reassignment.id,
        "task_id": reassignment.plan_item_id,
        "request_key": reassignment.request_key,
        "previous_owner": public_member(previous),
        "new_owner": public_member(new),
        "unfinished_work": reassignment.unfinished_work,
        "state": reassignment.state,
        "attempts": reassignment.attempts,
        "last_error": reassignment.last_error,
        "created_at": reassignment.created_at,
        "completed_at": reassignment.completed_at,
    }


def reassignment_for_task(db: Session, task_id: UUID) -> dict | None:
    reassignment = db.exec(
        select(TaskReassignment)
        .where(TaskReassignment.plan_item_id == task_id)
        .order_by(col(TaskReassignment.created_at).desc())
    ).first()
    return reassignment_view(db, reassignment) if reassignment else None


def set_failure(
    db: Session,
    reassignment: TaskReassignment,
    state: str,
    message: str,
) -> dict:
    reassignment.state = state
    reassignment.last_error = message
    db.add(reassignment)
    db.commit()
    db.refresh(reassignment)
    return reassignment_view(db, reassignment)


def finish_reassignment(
    db: Session,
    reassignment_id: UUID,
) -> dict:
    reassignment = db.get(TaskReassignment, reassignment_id)
    if reassignment is None:
        raise HTTPException(404, "Reassignment not found.")
    lock_task(db, reassignment.plan_item_id)
    db.refresh(reassignment)
    if reassignment.state == "synced":
        return reassignment_view(db, reassignment)
    task = db.get(PlanItem, reassignment.plan_item_id)
    if task is None:
        return set_failure(
            db, reassignment, "failed", "The reassigned task is unavailable."
        )
    if task.suggested_owner_member_id not in {
        reassignment.previous_owner_member_id,
        reassignment.new_owner_member_id,
    }:
        return set_failure(
            db,
            reassignment,
            "failed",
            "The task owner changed during reassignment.",
        )
    latest = db.exec(
        select(ContextRevision)
        .where(ContextRevision.plan_item_id == task.id)
        .order_by(col(ContextRevision.revision).desc())
    ).first()
    if latest is None:
        return set_failure(
            db, reassignment, "failed", "The task context is unavailable."
        )
    if task.suggested_owner_member_id != reassignment.new_owner_member_id:
        task.suggested_owner_member_id = reassignment.new_owner_member_id
        task.owner_rationale = "Reassigned by the coordinator."
        db.add(task)
    latest.valid = False
    db.add(latest)
    pending_marker = f"Reassignment pending: {reassignment.unfinished_work}"
    remaining_blockers = [
        blocker for blocker in latest.blockers if blocker != pending_marker
    ]
    db.add(
        ContextRevision(
            plan_item_id=task.id,
            revision=latest.revision + 1,
            source_plan_revision=latest.source_plan_revision,
            approved_spec=latest.approved_spec,
            acceptance_criteria=latest.acceptance_criteria,
            context=latest.context,
            contracts=latest.contracts,
            dependencies=latest.dependencies,
            upstream_evidence=[
                *latest.upstream_evidence,
                f"Unfinished work: {reassignment.unfinished_work}",
            ],
            blockers=remaining_blockers,
            valid=not remaining_blockers,
        )
    )
    reassignment.state = "synced"
    reassignment.last_error = None
    reassignment.completed_at = now()
    db.add(reassignment)
    db.commit()
    db.refresh(reassignment)
    return reassignment_view(db, reassignment)


def synchronize_reassignment(
    db: Session,
    reassignment: TaskReassignment,
) -> dict:
    lock_task(db, reassignment.plan_item_id)
    db.refresh(reassignment)
    if reassignment.state == "synced":
        return reassignment_view(db, reassignment)
    task = db.get(PlanItem, reassignment.plan_item_id)
    proposal = db.get(PlanProposal, task.proposal_id) if task else None
    connection = (
        db.get(LinearConnection, proposal.workspace_id) if proposal else None
    )
    previous_mapping = db.get(
        LinearMemberMapping, reassignment.previous_owner_member_id
    )
    new_mapping = db.get(LinearMemberMapping, reassignment.new_owner_member_id)
    if (
        task is None
        or proposal is None
        or connection is None
        or previous_mapping is None
        or new_mapping is None
        or task.linear_issue_id is None
    ):
        return set_failure(
            db,
            reassignment,
            "failed",
            "Reconnect Linear and map both owners before retrying.",
        )
    reassignment.attempts += 1
    reassignment.state = "pending"
    reassignment.last_error = None
    db.add(reassignment)
    db.flush()
    token = decrypt_provider_secret(connection.api_key_ciphertext)
    try:
        ownership = issue_owner(token, task.linear_issue_id)
    except LinearAPIError:
        return set_failure(
            db,
            reassignment,
            "failed",
            "Linear ownership is unavailable. Retry synchronization.",
        )
    if ownership["team_id"] != connection.team_id:
        return set_failure(
            db, reassignment, "failed", "The Linear team changed."
        )
    if ownership["assignee_id"] == new_mapping.linear_user_id:
        return finish_reassignment(db, reassignment.id)
    if ownership["assignee_id"] != previous_mapping.linear_user_id:
        return set_failure(
            db,
            reassignment,
            "failed",
            "Linear assigns this task to an unexpected owner.",
        )
    try:
        assign_issue(token, task.linear_issue_id, new_mapping.linear_user_id)
    except LinearUncertainError:
        return set_failure(
            db,
            reassignment,
            "uncertain",
            "Linear did not confirm reassignment. Retry synchronization.",
        )
    return finish_reassignment(db, reassignment.id)


@router.post(
    "/api/tasks/{task_id}/reassign",
    response_model=ReassignmentView,
    status_code=201,
)
def reassign_task(
    task_id: UUID,
    data: ReassignmentInput,
    response: Response,
    coordinator: Coordinator,
    db: Db,
):
    lock_task(db, task_id)
    task = db.get(PlanItem, task_id)
    proposal = db.get(PlanProposal, task.proposal_id) if task else None
    new_owner = db.get(Member, data.new_owner_member_id)
    if (
        task is None
        or proposal is None
        or proposal.workspace_id != coordinator.workspace_id
        or new_owner is None
        or new_owner.workspace_id != coordinator.workspace_id
    ):
        raise HTTPException(404, "Task or new owner not found.")
    existing = db.exec(
        select(TaskReassignment).where(
            TaskReassignment.plan_item_id == task.id,
            TaskReassignment.request_key == data.request_key,
        )
    ).first()
    if existing is not None:
        if (
            existing.new_owner_member_id != data.new_owner_member_id
            or existing.unfinished_work != data.unfinished_work
        ):
            raise HTTPException(409, "This request key has other content.")
        response.status_code = 200
        return synchronize_reassignment(db, existing)
    open_reassignment = db.exec(
        select(TaskReassignment).where(
            TaskReassignment.plan_item_id == task.id,
            TaskReassignment.state != "synced",
        )
    ).first()
    if open_reassignment is not None:
        raise HTTPException(
            409, "This task already has a pending reassignment."
        )
    if task.suggested_owner_member_id == new_owner.id:
        raise HTTPException(409, "Choose another task owner.")
    connection = db.get(LinearConnection, coordinator.workspace_id)
    previous_mapping = db.get(
        LinearMemberMapping, task.suggested_owner_member_id
    )
    new_mapping = db.get(LinearMemberMapping, new_owner.id)
    if (
        proposal.status != "approved"
        or proposal.sync_state != "synced"
        or task.linear_issue_id is None
        or task.linear_identifier is None
    ):
        raise HTTPException(409, "Reassign only synchronized approved work.")
    if (
        connection is None
        or previous_mapping is None
        or new_mapping is None
        or previous_mapping.workspace_id != coordinator.workspace_id
        or new_mapping.workspace_id != coordinator.workspace_id
    ):
        raise HTTPException(409, "Connect and map both Linear owners first.")
    current_context = db.exec(
        select(ContextRevision)
        .where(ContextRevision.plan_item_id == task.id)
        .order_by(col(ContextRevision.revision).desc())
    ).first()
    if current_context is None:
        raise HTTPException(409, "The task context is unavailable.")
    reassignment = TaskReassignment(
        plan_item_id=task.id,
        request_key=data.request_key,
        previous_owner_member_id=task.suggested_owner_member_id,
        new_owner_member_id=new_owner.id,
        initiated_by_id=coordinator.id,
        unfinished_work=data.unfinished_work,
    )
    active_claim = db.exec(
        select(TaskClaim).where(
            TaskClaim.plan_item_id == task.id,
            TaskClaim.status == "active",
        )
    ).first()
    if active_claim is not None:
        active_claim.status = "invalidated"
        session = db.exec(
            select(WorkSession)
            .where(WorkSession.id == active_claim.work_session_id)
            .with_for_update()
        ).first()
        if session is not None:
            session.superseded = True
            db.add(session)
        db.add(active_claim)
    current_context.valid = False
    current_context.blockers = [
        *current_context.blockers,
        f"Reassignment pending: {data.unfinished_work}",
    ]
    db.add(current_context)
    db.add(reassignment)
    db.commit()
    db.refresh(reassignment)
    return synchronize_reassignment(db, reassignment)


@router.post(
    "/api/reassignments/{reassignment_id}/retry",
    response_model=ReassignmentView,
)
def retry_reassignment(
    reassignment_id: UUID,
    coordinator: Coordinator,
    db: Db,
):
    reassignment = db.get(TaskReassignment, reassignment_id)
    if reassignment is None:
        raise HTTPException(404, "Reassignment not found.")
    task = db.get(PlanItem, reassignment.plan_item_id)
    proposal = db.get(PlanProposal, task.proposal_id) if task else None
    if proposal is None or proposal.workspace_id != coordinator.workspace_id:
        raise HTTPException(404, "Reassignment not found.")
    return synchronize_reassignment(db, reassignment)
