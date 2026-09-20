from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlmodel import Session, col, select

from backend.app.branch_leases import branch_lease_view
from backend.app.dependencies import dependency_views, task_eligibility
from backend.app.models import (
    AgentCredential,
    BranchLease,
    ContextRevision,
    CoordinationDecision,
    GitHubConnection,
    Member,
    PlanItem,
    PlanProposal,
    ReviewHandoff,
    TaskClaim,
    TaskReassignment,
    TaskReport,
    WorkSession,
    now,
    public_member,
)
from backend.app.reassessments import (
    context_diff,
    reassessment_for_task,
    reassessment_view,
)


def session_report(session: WorkSession, credential: AgentCredential) -> dict:
    recent = (
        session.last_reported_at > now() - timedelta(minutes=5)
        and not credential.revoked
        and credential.expires_at > now()
        and not session.superseded
    )
    return {
        "id": str(session.id),
        "member_id": str(session.member_id),
        "label": session.label,
        "summary": session.summary,
        "last_reported_at": session.last_reported_at,
        "freshness": "recent" if recent else "unknown",
    }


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
    lease = db.exec(
        select(BranchLease).where(BranchLease.plan_item_id == task.id)
    ).first()
    if lease is None:
        raise HTTPException(409, "Claim branch lease is unavailable.")
    package = context_view(context)
    dependencies = dependency_views(db, task)
    package["upstream_evidence"] = [
        *package["upstream_evidence"],
        *(
            f"{item['key']} merged: {item['evidence_url']}"
            for item in dependencies
            if item["status"] == "merged" and item["evidence_url"]
        ),
        *(
            f"{item['key']} early start: {item['contract']}"
            for item in dependencies
            if item["status"] == "early_start"
        ),
    ]
    return {
        "id": claim.id,
        "status": claim.status,
        "member_id": claim.member_id,
        "work_session_id": claim.work_session_id,
        "branch": claim.branch,
        "worktree": claim.worktree,
        "branch_lease": branch_lease_view(db, lease),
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
        "context": package,
    }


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


def handoff_workspace(db: Session, handoff: ReviewHandoff) -> int:
    claim = db.get(TaskClaim, handoff.claim_id)
    task = db.get(PlanItem, claim.plan_item_id) if claim else None
    proposal = db.get(PlanProposal, task.proposal_id) if task else None
    if claim is None or task is None or proposal is None:
        raise HTTPException(409, "Review handoff records are incomplete.")
    return proposal.workspace_id


def handoff_view(db: Session, handoff: ReviewHandoff) -> dict:
    workspace_id = handoff_workspace(db, handoff)
    connection = db.get(GitHubConnection, workspace_id)
    claim = db.get(TaskClaim, handoff.claim_id)
    task = db.get(PlanItem, claim.plan_item_id) if claim else None
    if (
        connection is None
        or claim is None
        or task is None
        or task.linear_identifier is None
    ):
        raise HTTPException(409, "Reconnect GitHub to inspect this handoff.")
    return {
        "id": handoff.id,
        "claim_id": handoff.claim_id,
        "member_id": claim.member_id,
        "task": {
            "id": task.id,
            "key": task.key,
            "title": task.title,
            "owner_member_id": task.suggested_owner_member_id,
            "linear_identifier": task.linear_identifier,
        },
        "pull_number": handoff.pull_number,
        "pull_request_url": handoff.pull_request_url,
        "base_branch": handoff.base_branch,
        "head_branch": handoff.head_branch,
        "head_sha": handoff.head_sha,
        "status": handoff.status,
        "verification_evidence": handoff.verification_evidence,
        "required_checks": connection.required_checks,
        "required_checks_known": connection.required_checks_known,
        "checks": handoff.checks,
        "peer_review": handoff.peer_review,
        "policy_status": handoff.policy_status,
        "policy_violations": handoff.policy_violations,
        "merge_commit_sha": handoff.merge_commit_sha,
        "linear_sync_state": handoff.linear_sync_state,
        "last_error": handoff.last_error,
        "submitted_at": handoff.submitted_at,
        "refreshed_at": handoff.refreshed_at,
        "merged_at": handoff.merged_at,
    }


def handoff_for_task(db: Session, task_id: UUID) -> dict | None:
    handoff = db.exec(
        select(ReviewHandoff)
        .join(TaskClaim, col(ReviewHandoff.claim_id) == col(TaskClaim.id))
        .where(TaskClaim.plan_item_id == task_id)
        .order_by(col(ReviewHandoff.submitted_at).desc())
    ).first()
    return handoff_view(db, handoff) if handoff else None


def task_detail_view(db: Session, task_id: UUID, workspace_id: int) -> dict:
    task = db.get(PlanItem, task_id)
    if task is None:
        raise HTTPException(404, "Task not found.")
    proposal = db.get(PlanProposal, task.proposal_id)
    owner = db.get(Member, task.suggested_owner_member_id)
    if (
        proposal is None
        or proposal.workspace_id != workspace_id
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
    reassessment = reassessment_for_task(db, task.id)
    return {
        "task": task,
        "owner": public_member(owner),
        "context": context_view(context),
        "claim": claim_view(db, claim) if claim else None,
        "reports": report_views_for_task(db, task.id),
        "decisions": decision_views_for_task(db, task.id),
        "reassignment": reassignment_for_task(db, task.id),
        "handoff": handoff_for_task(db, task.id),
        "dependencies": dependency_views(db, task),
        "eligibility": task_eligibility(db, task),
        "reassessment": (
            reassessment_view(db, reassessment) if reassessment else None
        ),
        "context_diff": context_diff(db, reassessment),
    }
    (BranchLease,)
