from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from backend.app.api.deps import CurrentAgent, CurrentMember, Db
from backend.app.api.routes.agents import session_report
from backend.app.api.routes.reassignments import reassignment_for_task
from backend.app.api.routes.reports import (
    decision_views_for_task,
    report_views_for_task,
)
from backend.app.api.routes.reviews import handoff_for_task
from backend.app.core.security import decrypt_provider_secret
from backend.app.integrations.linear import LinearAPIError, issue_owner
from backend.app.models import (
    AcknowledgmentInput,
    AgentCredential,
    ClaimInput,
    ClaimView,
    ContextRevision,
    LinearConnection,
    LinearMemberMapping,
    Member,
    PlanItem,
    PlanProposal,
    ResumeView,
    TaskClaim,
    TaskDetailView,
    WorkSession,
    now,
    public_member,
)

router = APIRouter(tags=["claims"])


def latest_context(
    db: Session, task_id: UUID, *, valid_only: bool = True
) -> ContextRevision:
    statement = select(ContextRevision).where(
        ContextRevision.plan_item_id == task_id
    )
    if valid_only:
        statement = statement.where(col(ContextRevision.valid).is_(True))
    context = db.exec(
        statement.order_by(col(ContextRevision.revision).desc())
    ).first()
    if context is None:
        raise HTTPException(409, "This task has no valid approved context.")
    return context


def context_view(context: ContextRevision) -> dict:
    return {
        "id": context.id,
        "revision": context.revision,
        "approved_spec": context.approved_spec,
        "acceptance_criteria": context.acceptance_criteria,
        "context": context.context,
        "contracts": context.contracts,
        "dependencies": context.dependencies,
        "upstream_evidence": context.upstream_evidence,
        "blockers": context.blockers,
        "valid": context.valid,
        "repository_instructions": ["AGENTS.md"],
    }


def claim_view(db: Session, claim: TaskClaim) -> dict:
    task = db.get(PlanItem, claim.plan_item_id)
    context = db.get(ContextRevision, claim.context_revision_id)
    session = db.get(WorkSession, claim.work_session_id)
    credential = (
        db.get(AgentCredential, session.credential_id) if session else None
    )
    if (
        task is None
        or context is None
        or task.linear_identifier is None
        or session is None
        or credential is None
    ):
        raise HTTPException(409, "Claim records are incomplete.")
    acknowledged = (
        db.get(ContextRevision, claim.acknowledged_context_revision_id)
        if claim.acknowledged_context_revision_id
        else None
    )
    return {
        "id": claim.id,
        "status": claim.status,
        "member_id": claim.member_id,
        "work_session_id": claim.work_session_id,
        "branch": claim.branch,
        "worktree": claim.worktree,
        "claimed_at": claim.claimed_at,
        "acknowledged_context_revision": (
            acknowledged.revision if acknowledged else None
        ),
        "activity": session_report(session, credential),
        "task": {
            "id": task.id,
            "key": task.key,
            "title": task.title,
            "owner_member_id": task.suggested_owner_member_id,
            "linear_identifier": task.linear_identifier,
        },
        "context": context_view(context),
    }


def claim_prerequisites(
    db: Session, task_id: UUID, member: Member
) -> tuple[
    PlanItem,
    ContextRevision,
    LinearConnection,
    LinearMemberMapping,
]:
    task = db.get(PlanItem, task_id)
    if task is None:
        raise HTTPException(404, "Task not found.")
    proposal = db.get(PlanProposal, task.proposal_id)
    if proposal is None or proposal.workspace_id != member.workspace_id:
        raise HTTPException(404, "Task not found.")
    if task.suggested_owner_member_id != member.id:
        raise HTTPException(403, "This task belongs to another member.")
    if proposal.status != "approved" or proposal.sync_state != "synced":
        raise HTTPException(409, "This task is not in a synchronized batch.")
    if task.linear_issue_id is None or task.linear_identifier is None:
        raise HTTPException(409, "This task is not synchronized to Linear.")
    if task.dependencies:
        raise HTTPException(409, "Task dependencies are not yet supported.")
    context = latest_context(db, task.id)
    connection = db.get(LinearConnection, member.workspace_id)
    mapping = db.get(LinearMemberMapping, member.id)
    if connection is None or mapping is None:
        raise HTTPException(409, "Reconnect Linear before claiming work.")
    return task, context, connection, mapping


def lock_claim(db: Session, session_id: UUID, task_id: UUID) -> None:
    for key in sorted(
        {
            session_id.int % (2**63 - 1),
            task_id.int % (2**63 - 1),
        }
    ):
        db.connection().execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": key}
        )


def active_session_claim(db: Session, session_id: UUID) -> TaskClaim | None:
    return db.exec(
        select(TaskClaim).where(
            TaskClaim.work_session_id == session_id,
            TaskClaim.status == "active",
        )
    ).first()


def return_existing_claim(
    db: Session,
    claim: TaskClaim,
    data: ClaimInput,
    response: Response,
) -> dict:
    if (
        claim.plan_item_id != data.task_id
        or claim.branch != data.branch
        or claim.worktree != data.worktree
    ):
        raise HTTPException(
            409, "This work session already has an active claim."
        )
    response.status_code = 200
    return claim_view(db, claim)


@router.post(
    "/api/agent/work-sessions/{session_id}/claims",
    response_model=ClaimView,
    status_code=201,
)
def claim_task(
    session_id: UUID,
    data: ClaimInput,
    response: Response,
    credential: CurrentAgent,
    db: Db,
):
    session = db.get(WorkSession, session_id)
    member = db.get(Member, credential.member_id)
    if (
        session is None
        or session.credential_id != credential.id
        or session.superseded
        or member is None
    ):
        raise HTTPException(404, "Work session not found for this connection.")
    existing = active_session_claim(db, session_id)
    if existing is not None:
        return return_existing_claim(db, existing, data, response)
    lock_claim(db, session_id, data.task_id)
    session = db.get(WorkSession, session_id)
    if (
        session is None
        or session.credential_id != credential.id
        or session.superseded
    ):
        raise HTTPException(404, "Work session not found for this connection.")
    task, context, connection, mapping = claim_prerequisites(
        db, data.task_id, member
    )
    issue_id = task.linear_issue_id
    if issue_id is None:
        raise HTTPException(409, "This task is not synchronized to Linear.")
    try:
        ownership = issue_owner(
            decrypt_provider_secret(connection.api_key_ciphertext), issue_id
        )
    except LinearAPIError:
        raise HTTPException(
            503, "Linear ownership is unavailable. Retry the claim."
        ) from None
    if (
        ownership["team_id"] != connection.team_id
        or ownership["assignee_id"] != mapping.linear_user_id
    ):
        raise HTTPException(409, "Linear assigns this task to another member.")
    session_claim = active_session_claim(db, session_id)
    if session_claim is not None:
        return return_existing_claim(db, session_claim, data, response)
    task_claim = db.exec(
        select(TaskClaim).where(
            TaskClaim.plan_item_id == task.id,
            TaskClaim.status == "active",
        )
    ).first()
    if task_claim is not None:
        raise HTTPException(409, "This task already has an active claim.")
    claim = TaskClaim(
        plan_item_id=task.id,
        work_session_id=session.id,
        member_id=member.id,
        context_revision_id=context.id,
        branch=data.branch,
        worktree=data.worktree,
    )
    db.add(claim)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, "Task or session already has a claim."
        ) from None
    db.refresh(claim)
    return claim_view(db, claim)


@router.post(
    "/api/agent/claims/{claim_id}/acknowledgments",
    response_model=ClaimView,
)
def acknowledge_context(
    claim_id: UUID,
    data: AcknowledgmentInput,
    credential: CurrentAgent,
    db: Db,
):
    claim = db.get(TaskClaim, claim_id)
    if claim is None:
        raise HTTPException(404, "Active claim not found.")
    session = db.get(WorkSession, claim.work_session_id)
    if session is not None:
        lock_claim(db, session.id, claim.plan_item_id)
        db.refresh(claim)
        db.refresh(session)
    if (
        claim.status != "active"
        or session is None
        or session.credential_id != credential.id
        or session.superseded
    ):
        raise HTTPException(404, "Active claim not found.")
    context = db.get(ContextRevision, data.context_revision_id)
    if (
        context is None
        or context.id != claim.context_revision_id
        or context.plan_item_id != claim.plan_item_id
        or not context.valid
    ):
        raise HTTPException(409, "Acknowledge the claim's current context.")
    claim.acknowledged_context_revision_id = context.id
    claim.acknowledged_at = now()
    db.add(claim)
    db.commit()
    db.refresh(claim)
    return claim_view(db, claim)


@router.post(
    "/api/agent/work-sessions/{session_id}/resume",
    response_model=ResumeView,
)
def resume_work(
    session_id: UUID,
    credential: CurrentAgent,
    db: Db,
):
    session = db.get(WorkSession, session_id)
    if (
        session is None
        or session.credential_id != credential.id
        or session.member_id != credential.member_id
        or session.superseded
    ):
        raise HTTPException(404, "Work session not found for this connection.")
    claims = db.exec(
        select(TaskClaim).where(
            TaskClaim.member_id == credential.member_id,
            TaskClaim.status == "active",
        )
    ).all()
    if not claims:
        return {"claim": None, "decisions": []}
    if len(claims) > 1:
        raise HTTPException(
            409, "Multiple active claims require coordination."
        )
    claim = claims[0]
    lock_claim(db, session_id, claim.plan_item_id)
    db.refresh(claim)
    db.refresh(session)
    if claim.status != "active":
        return {"claim": None, "decisions": []}
    old_session = db.exec(
        select(WorkSession)
        .where(WorkSession.id == claim.work_session_id)
        .with_for_update()
    ).first()
    if old_session is None:
        raise HTTPException(409, "Claim records are incomplete.")
    if claim.work_session_id != session.id:
        old_credential = db.get(AgentCredential, old_session.credential_id)
        if old_credential is None or not old_credential.revoked:
            raise HTTPException(409, "Reconnect the agent credential first.")
        session.summary = old_session.summary
        session.last_reported_at = old_session.last_reported_at
        old_session.superseded = True
        claim.work_session_id = session.id
        db.add(old_session)
        db.add(session)
        db.add(claim)
        db.commit()
        db.refresh(claim)
    return {
        "claim": claim_view(db, claim),
        "decisions": decision_views_for_task(db, claim.plan_item_id),
    }


@router.get("/api/claims", response_model=list[ClaimView])
def active_claims(member: CurrentMember, db: Db):
    claims = db.exec(
        select(TaskClaim)
        .join(PlanItem, col(TaskClaim.plan_item_id) == col(PlanItem.id))
        .join(PlanProposal, col(PlanItem.proposal_id) == col(PlanProposal.id))
        .where(
            PlanProposal.workspace_id == member.workspace_id,
            TaskClaim.status == "active",
        )
        .order_by(col(TaskClaim.claimed_at).desc())
    ).all()
    return [claim_view(db, claim) for claim in claims]


@router.get("/api/tasks/{task_id}", response_model=TaskDetailView)
def task_detail(task_id: UUID, member: CurrentMember, db: Db):
    task = db.get(PlanItem, task_id)
    if task is None:
        raise HTTPException(404, "Task not found.")
    proposal = db.get(PlanProposal, task.proposal_id)
    owner = db.get(Member, task.suggested_owner_member_id)
    if (
        proposal is None
        or proposal.workspace_id != member.workspace_id
        or owner is None
    ):
        raise HTTPException(404, "Task not found.")
    context = latest_context(db, task.id, valid_only=False)
    claim = db.exec(
        select(TaskClaim).where(
            TaskClaim.plan_item_id == task.id,
            TaskClaim.status == "active",
        )
    ).first()
    return {
        "task": task,
        "owner": public_member(owner),
        "context": context_view(context),
        "claim": claim_view(db, claim) if claim else None,
        "reports": report_views_for_task(db, task.id),
        "decisions": decision_views_for_task(db, task.id),
        "reassignment": reassignment_for_task(db, task.id),
        "handoff": handoff_for_task(db, task.id),
    }
