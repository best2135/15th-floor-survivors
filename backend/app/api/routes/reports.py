from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import text
from sqlmodel import Session, col, select

from backend.app.api.deps import Coordinator, CurrentAgent, CurrentMember, Db
from backend.app.api.routes.agents import session_report
from backend.app.models import (
    AgentCredential,
    ContextRevision,
    CoordinationDecision,
    CoordinationDecisionView,
    DecisionResolutionInput,
    Member,
    PlanItem,
    PlanProposal,
    TaskClaim,
    TaskReport,
    TaskReportInput,
    TaskReportView,
    WorkSession,
    now,
    public_member,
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


def overlap_views(db: Session, report: TaskReport) -> list[dict]:
    claim = db.get(TaskClaim, report.claim_id)
    if claim is None:
        return []
    overlaps = []
    for other in db.exec(
        select(TaskClaim).where(
            TaskClaim.status == "active",
            TaskClaim.id != claim.id,
        )
    ).all():
        task = db.get(PlanItem, other.plan_item_id)
        context = db.get(ContextRevision, other.context_revision_id)
        if task is None or context is None:
            continue
        shared_contracts = sorted(
            set(report.contracts) & set(context.contracts)
        )
        other_reports = db.exec(
            select(TaskReport).where(TaskReport.claim_id == other.id)
        ).all()
        shared_files = sorted(
            set(report.changed_files).intersection(
                file
                for other_report in other_reports
                for file in other_report.changed_files
            )
        )
        reasons = [
            *(f"Shared contract: {item}" for item in shared_contracts),
            *(f"Changed file: {item}" for item in shared_files),
        ]
        if reasons:
            overlaps.append(
                {
                    "task_id": task.id,
                    "key": task.key,
                    "title": task.title,
                    "reasons": reasons,
                }
            )
    return overlaps


def report_view(db: Session, report: TaskReport) -> dict:
    claim = db.get(TaskClaim, report.claim_id)
    session = db.get(WorkSession, claim.work_session_id) if claim else None
    member = db.get(Member, claim.member_id) if claim else None
    credential = (
        db.get(AgentCredential, session.credential_id) if session else None
    )
    if (
        claim is None
        or session is None
        or member is None
        or credential is None
    ):
        raise HTTPException(409, "Task report records are incomplete.")
    return {
        "id": report.id,
        "report_key": report.report_key,
        "kind": report.kind,
        "blocker_kind": report.blocker_kind,
        "summary": report.summary,
        "changed_files": report.changed_files,
        "contracts": report.contracts,
        "evidence": report.evidence,
        "created_at": report.created_at,
        "author": public_member(member),
        "freshness": session_report(session, credential)["freshness"],
        "overlaps": overlap_views(db, report),
    }


def decision_view(db: Session, decision: CoordinationDecision) -> dict:
    report = db.get(TaskReport, decision.report_id)
    claim = db.get(TaskClaim, report.claim_id) if report else None
    author = db.get(Member, claim.member_id) if claim else None
    resolved_by = (
        db.get(Member, decision.resolved_by_id)
        if decision.resolved_by_id
        else None
    )
    if report is None or claim is None or author is None:
        raise HTTPException(409, "Decision records are incomplete.")
    affected_tasks = []
    for task_id in decision.affected_task_ids:
        task = db.get(PlanItem, UUID(task_id))
        if task is not None:
            affected_tasks.append(
                {"id": task.id, "key": task.key, "title": task.title}
            )
    return {
        "id": decision.id,
        "kind": decision.kind,
        "status": decision.status,
        "summary": report.summary,
        "evidence": report.evidence,
        "affected_tasks": affected_tasks,
        "reported_by": public_member(author),
        "created_at": decision.created_at,
        "resolution": decision.resolution,
        "resolved_by": public_member(resolved_by) if resolved_by else None,
        "resolved_at": decision.resolved_at,
    }


def report_views_for_task(db: Session, task_id: UUID) -> list[dict]:
    reports = db.exec(
        select(TaskReport)
        .join(TaskClaim, col(TaskReport.claim_id) == col(TaskClaim.id))
        .where(TaskClaim.plan_item_id == task_id)
        .order_by(col(TaskReport.created_at).desc())
    ).all()
    return [report_view(db, report) for report in reports]


def decision_views_for_task(db: Session, task_id: UUID) -> list[dict]:
    task_key = str(task_id)
    decisions = db.exec(
        select(CoordinationDecision).order_by(
            col(CoordinationDecision.created_at).desc()
        )
    ).all()
    return [
        decision_view(db, decision)
        for decision in decisions
        if task_key in decision.affected_task_ids
    ]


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
    decision.status = "resolved"
    decision.resolution = data.resolution
    decision.resolved_by_id = coordinator.id
    decision.resolved_at = now()
    db.add(decision)
    db.commit()
    db.refresh(decision)
    return decision_view(db, decision)
