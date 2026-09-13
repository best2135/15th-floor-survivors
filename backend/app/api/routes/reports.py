from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import text
from sqlmodel import Session, col, select

from backend.app.api.deps import Coordinator, CurrentAgent, CurrentMember, Db
from backend.app.models import (
    AgentCredential,
    ContextRevision,
    CoordinationDecision,
    CoordinationDecisionView,
    DecisionResolutionInput,
    PlanItem,
    PlanProposal,
    TaskClaim,
    TaskReport,
    TaskReportInput,
    TaskReportView,
    WorkSession,
    now,
)
from backend.app.reassessments import (
    approve_reassessment,
    create_reassessment,
    task_state,
)
from backend.app.task_details import (
    decision_view,
    decision_views_for_task,
    overlap_views,
    report_view,
)

router = APIRouter(tags=["reports"])


def claim_for_agent(
    db: Session,
    claim_id: UUID,
    credential: AgentCredential,
) -> tuple[TaskClaim, WorkSession]:
    claim = db.get(TaskClaim, claim_id)
    session = db.get(WorkSession, claim.work_session_id) if claim else None
    if (
        claim is None
        or claim.status != "active"
        or session is None
        or session.credential_id != credential.id
        or session.superseded
    ):
        raise HTTPException(404, "Active claim not found.")
    return claim, session


def same_report(report: TaskReport, data: TaskReportInput) -> bool:
    return (
        report.kind == data.kind
        and report.blocker_kind == data.blocker_kind
        and report.summary == data.summary
        and report.changed_files == data.changed_files
        and report.contracts == data.contracts
        and report.evidence == data.evidence
    )


@router.post(
    "/api/agent/claims/{claim_id}/reports",
    response_model=TaskReportView,
    status_code=201,
)
def create_report(
    claim_id: UUID,
    data: TaskReportInput,
    response: Response,
    credential: CurrentAgent,
    db: Db,
):
    claim, session = claim_for_agent(db, claim_id, credential)
    db.connection().execute(
        text("SELECT pg_advisory_xact_lock(:key)"),
        {"key": claim.plan_item_id.int % (2**63 - 1)},
    )
    db.refresh(claim)
    db.refresh(session)
    if claim.status != "active" or session.superseded:
        raise HTTPException(404, "Active claim not found.")
    existing = db.exec(
        select(TaskReport).where(
            TaskReport.claim_id == claim.id,
            TaskReport.report_key == data.report_key,
        )
    ).first()
    if existing is not None:
        if not same_report(existing, data):
            raise HTTPException(409, "This report key contains other content.")
        response.status_code = 200
        return report_view(db, existing)
    context = db.get(ContextRevision, claim.context_revision_id)
    if context is None or not context.valid:
        raise HTTPException(409, "This claim requires context reassessment.")
    if claim.acknowledged_context_revision_id != context.id:
        raise HTTPException(409, "Acknowledge the current context first.")
    report = TaskReport(
        claim_id=claim.id,
        context_revision_id=context.id,
        report_key=data.report_key,
        kind=data.kind,
        blocker_kind=data.blocker_kind,
        summary=data.summary,
        changed_files=data.changed_files,
        contracts=data.contracts,
        evidence=data.evidence,
    )
    db.add(report)
    db.flush()
    session.summary = data.summary
    session.last_reported_at = now()
    db.add(session)
    if data.blocker_kind in {"scope", "contract"}:
        task = db.get(PlanItem, claim.plan_item_id)
        proposal = db.get(PlanProposal, task.proposal_id) if task else None
        if task is None or proposal is None:
            raise HTTPException(409, "Claim records are incomplete.")
        affected = [str(task.id)]
        affected.extend(
            str(overlap["task_id"]) for overlap in overlap_views(db, report)
        )
        decision = CoordinationDecision(
            workspace_id=proposal.workspace_id,
            report_id=report.id,
            kind=data.blocker_kind,
            affected_task_ids=list(dict.fromkeys(affected)),
        )
        db.add(decision)
        for task_id in decision.affected_task_ids:
            affected_context = db.exec(
                select(ContextRevision)
                .where(ContextRevision.plan_item_id == UUID(task_id))
                .order_by(col(ContextRevision.revision).desc())
            ).first()
            if affected_context is not None:
                affected_context.valid = False
                affected_context.blockers = [
                    *affected_context.blockers,
                    data.summary,
                ]
                db.add(affected_context)
    db.commit()
    db.refresh(report)
    return report_view(db, report)


@router.get(
    "/api/agent/claims/{claim_id}/decisions",
    response_model=list[CoordinationDecisionView],
)
def claim_decisions(
    claim_id: UUID,
    credential: CurrentAgent,
    db: Db,
):
    claim, _ = claim_for_agent(db, claim_id, credential)
    return decision_views_for_task(db, claim.plan_item_id)


@router.get(
    "/api/decisions",
    response_model=list[CoordinationDecisionView],
)
def decisions(member: CurrentMember, db: Db):
    records = db.exec(
        select(CoordinationDecision)
        .where(CoordinationDecision.workspace_id == member.workspace_id)
        .order_by(
            col(CoordinationDecision.status),
            col(CoordinationDecision.created_at).desc(),
        )
    ).all()
    return [decision_view(db, decision) for decision in records]


@router.post(
    "/api/decisions/{decision_id}/resolve",
    response_model=CoordinationDecisionView,
)
def resolve_decision(
    decision_id: UUID,
    data: DecisionResolutionInput,
    coordinator: Coordinator,
    db: Db,
):
    decision = db.exec(
        select(CoordinationDecision)
        .where(
            CoordinationDecision.id == decision_id,
            CoordinationDecision.workspace_id == coordinator.workspace_id,
        )
        .with_for_update()
    ).first()
    if decision is None:
        raise HTTPException(404, "Decision not found.")
    if decision.status == "resolved":
        if decision.resolution != data.resolution:
            raise HTTPException(409, "This decision is already resolved.")
        return decision_view(db, decision)
    report = db.get(TaskReport, decision.report_id)
    claim = db.get(TaskClaim, report.claim_id) if report else None
    task = db.get(PlanItem, claim.plan_item_id) if claim else None
    if report is None or claim is None or task is None:
        raise HTTPException(409, "Decision records are incomplete.")
    after = task_state(task)
    if decision.kind == "contract" and report.contracts:
        after["contracts"] = report.contracts
    resolution_context = f"Coordinator resolution: {data.resolution}"
    after["context"] = "\n\n".join(
        value for value in (str(after["context"]), resolution_context) if value
    )
    reassessment = create_reassessment(
        db,
        task,
        after,
        source="decision",
        source_key=str(report.id),
        summary=(f"Decision resolved: {report.summary} — {data.resolution}"),
        affected_task_ids=[UUID(item) for item in decision.affected_task_ids],
    )
    if reassessment is None:
        raise HTTPException(409, "The decision does not revise task context.")
    approve_reassessment(db, reassessment.id, coordinator)
    db.refresh(decision)
    decision.status = "resolved"
    decision.resolution = data.resolution
    decision.resolved_by_id = coordinator.id
    decision.resolved_at = now()
    db.add(decision)
    db.commit()
    db.refresh(decision)
    return decision_view(db, decision)
