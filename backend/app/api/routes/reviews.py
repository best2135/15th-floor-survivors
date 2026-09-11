import re
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from backend.app.api.deps import CurrentAgent, CurrentMember, Db
from backend.app.core.security import decrypt_provider_secret
from backend.app.integrations.github import (
    GitHubAPIError,
    inspect_repository,
    pull_request,
    pull_request_evidence,
)
from backend.app.integrations.linear import (
    LinearAPIError,
    LinearUncertainError,
    complete_issue,
)
from backend.app.models import (
    AgentCredential,
    ContextRevision,
    GitHubConnection,
    GitHubMemberMapping,
    LinearConnection,
    PlanItem,
    PlanProposal,
    ReviewHandoff,
    ReviewHandoffInput,
    ReviewHandoffView,
    TaskClaim,
    WorkSession,
    now,
)

router = APIRouter(tags=["reviews"])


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


def claim_records(
    db: Session,
    claim_id: UUID,
    credential: AgentCredential,
) -> tuple[
    TaskClaim,
    WorkSession,
    PlanItem,
    PlanProposal,
    ContextRevision,
    GitHubConnection,
    GitHubMemberMapping,
]:
    claim = db.get(TaskClaim, claim_id)
    session = db.get(WorkSession, claim.work_session_id) if claim else None
    task = db.get(PlanItem, claim.plan_item_id) if claim else None
    proposal = db.get(PlanProposal, task.proposal_id) if task else None
    context = (
        db.get(ContextRevision, claim.context_revision_id) if claim else None
    )
    connection = (
        db.get(GitHubConnection, proposal.workspace_id) if proposal else None
    )
    mapping = db.get(GitHubMemberMapping, claim.member_id) if claim else None
    if (
        claim is None
        or session is None
        or session.credential_id != credential.id
        or task is None
        or proposal is None
        or context is None
    ):
        raise HTTPException(404, "Claim not found for this connection.")
    if session.superseded:
        raise HTTPException(409, "This work session has been superseded.")
    if connection is None or mapping is None:
        raise HTTPException(409, "Connect and map GitHub before handoff.")
    return claim, session, task, proposal, context, connection, mapping


def same_handoff(handoff: ReviewHandoff, data: ReviewHandoffInput) -> bool:
    return (
        handoff.pull_number == data.pull_number
        and handoff.verification_evidence == data.verification_evidence
    )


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
    claim = db.get(TaskClaim, claim_id)
    if claim is None:
        raise HTTPException(404, "Claim not found for this connection.")
    db.connection().execute(
        text("SELECT pg_advisory_xact_lock(:key)"),
        {"key": claim.plan_item_id.int % (2**63 - 1)},
    )
    db.expire_all()
    records = claim_records(db, claim_id, credential)
    claim, session, task, _, context, connection, mapping = records
    existing = db.exec(
        select(ReviewHandoff).where(ReviewHandoff.claim_id == claim.id)
    ).first()
    if existing is not None:
        if not same_handoff(existing, data):
            raise HTTPException(409, "This claim already has another handoff.")
        response.status_code = 200
        return handoff_view(db, existing)
    if claim.status != "active":
        raise HTTPException(409, "Only an active claim can enter review.")
    if (
        not context.valid
        or claim.acknowledged_context_revision_id != context.id
    ):
        raise HTTPException(409, "Acknowledge valid current context first.")
    try:
        pull = pull_request(
            decrypt_provider_secret(connection.token_ciphertext),
            connection.repository,
            data.pull_number,
        )
    except GitHubAPIError:
        raise HTTPException(
            503, "GitHub could not verify this pull request."
        ) from None
    task_reference = task.linear_identifier or task.key
    if (
        pull["head_repository_id"] != connection.repository_id
        or pull["base_repository_id"] != connection.repository_id
        or pull["base_branch"] != connection.default_branch
    ):
        raise HTTPException(
            409, "Use a pull request in the connected repository."
        )
    if pull["author_id"] != mapping.github_user_id:
        raise HTTPException(
            409, "The task owner must author the pull request."
        )
    if pull["head_branch"] != claim.branch:
        raise HTTPException(
            409, "The pull request must use the claimed branch."
        )
    if pull["draft"] or pull["state"] != "open" or pull["merged"]:
        raise HTTPException(409, "Submit an open, non-draft pull request.")
    reference_pattern = (
        rf"(?<![A-Za-z0-9-]){re.escape(task_reference)}"
        r"(?![A-Za-z0-9-])"
    )
    if not re.search(reference_pattern, f"{pull['title']}\n{pull['body']}"):
        raise HTTPException(409, "Reference the task in the pull request.")
    linked = db.exec(
        select(ReviewHandoff).where(
            ReviewHandoff.repository_id == connection.repository_id,
            ReviewHandoff.pull_request_id == pull["id"],
        )
    ).first()
    if linked is not None:
        raise HTTPException(409, "This pull request is already linked.")
    handoff = ReviewHandoff(
        claim_id=claim.id,
        context_revision_id=context.id,
        repository_id=connection.repository_id,
        pull_request_id=pull["id"],
        pull_number=pull["number"],
        pull_request_url=pull["url"],
        base_branch=pull["base_branch"],
        head_branch=pull["head_branch"],
        head_sha=pull["head_sha"],
        verification_evidence=data.verification_evidence,
    )
    claim.status = "released"
    session.summary = f"Awaiting review: PR #{handoff.pull_number}."
    session.last_reported_at = now()
    db.add(handoff)
    db.add(claim)
    db.add(session)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, "This pull request is already linked."
        ) from None
    db.refresh(handoff)
    return handoff_view(db, handoff)


def latest_peer_review(
    db: Session,
    reviews: list[dict[str, str]],
    workspace_id: int,
    owner_id: UUID,
    head_sha: str,
) -> dict[str, str] | None:
    mappings = db.exec(
        select(GitHubMemberMapping).where(
            GitHubMemberMapping.workspace_id == workspace_id,
            GitHubMemberMapping.member_id != owner_id,
        )
    ).all()
    reviewer_ids = {mapping.github_user_id for mapping in mappings}
    latest = {}
    for review in sorted(reviews, key=lambda item: item["submitted_at"]):
        if review["user_id"] in reviewer_ids:
            latest[review["user_id"]] = review
    return next(
        (
            review
            for review in latest.values()
            if review["state"] == "APPROVED"
            and review["commit_id"] == head_sha
        ),
        None,
    )


def policy_violations(
    required_checks: list[str],
    required_checks_known: bool,
    checks: list[dict[str, str | None]],
    review: dict[str, str] | None,
    head_changed: bool,
    stale_context: bool,
) -> list[str]:
    successful = {
        check["name"]
        for check in checks
        if check["status"] == "completed" and check["conclusion"] == "success"
    }
    violations = [
        f"Required check not successful: {name}"
        for name in required_checks
        if name not in successful
    ]
    if not required_checks_known:
        violations.append("Required-check policy is unavailable from GitHub.")
    if not required_checks:
        violations.extend(
            f"Check not successful: {check['name']}"
            for check in checks
            if check["status"] != "completed"
            or check["conclusion"] != "success"
        )
    if review is None:
        violations.append(
            "Another mapped team member has not approved this commit."
        )
    if head_changed:
        violations.append(
            "The pull request changed after verification handoff."
        )
    if stale_context:
        violations.append("The review handoff uses stale or invalid context.")
    return violations


@router.post(
    "/api/review-handoffs/{handoff_id}/refresh",
    response_model=ReviewHandoffView,
)
def refresh_handoff(
    handoff_id: UUID,
    member: CurrentMember,
    db: Db,
):
    handoff = db.exec(
        select(ReviewHandoff)
        .where(ReviewHandoff.id == handoff_id)
        .with_for_update()
    ).first()
    if (
        handoff is None
        or handoff_workspace(db, handoff) != member.workspace_id
    ):
        raise HTTPException(404, "Review handoff not found.")
    claim = db.get(TaskClaim, handoff.claim_id)
    task = db.get(PlanItem, claim.plan_item_id) if claim else None
    connection = db.get(GitHubConnection, member.workspace_id)
    linear = db.get(LinearConnection, member.workspace_id)
    if claim is None or task is None or connection is None:
        raise HTTPException(409, "Review handoff records are incomplete.")
    current_context = db.exec(
        select(ContextRevision)
        .where(ContextRevision.plan_item_id == task.id)
        .order_by(col(ContextRevision.revision).desc())
    ).first()
    stale_context = (
        current_context is None
        or not current_context.valid
        or current_context.id != handoff.context_revision_id
    )
    token = decrypt_provider_secret(connection.token_ciphertext)
    try:
        inspection = inspect_repository(token, connection.repository)
        repository = inspection["repository"]
        if repository["id"] != connection.repository_id:
            raise HTTPException(409, "Connected repository identity changed.")
        connection.required_checks = repository["required_checks"]
        connection.required_checks_known = repository["required_checks_known"]
        db.add(connection)
        pull = pull_request(token, connection.repository, handoff.pull_number)
        evidence = pull_request_evidence(
            token,
            connection.repository,
            handoff.pull_number,
            pull["head_sha"],
        )
    except GitHubAPIError:
        raise HTTPException(
            503, "GitHub review evidence is unavailable."
        ) from None
    if (
        pull["id"] != handoff.pull_request_id
        or pull["head_repository_id"] != handoff.repository_id
        or pull["base_repository_id"] != handoff.repository_id
        or pull["base_branch"] != handoff.base_branch
        or pull["head_branch"] != handoff.head_branch
    ):
        raise HTTPException(409, "Pull request identity changed.")
    review = latest_peer_review(
        db,
        evidence["reviews"],
        member.workspace_id,
        claim.member_id,
        pull["head_sha"],
    )
    violations = policy_violations(
        connection.required_checks,
        connection.required_checks_known,
        evidence["checks"],
        review,
        pull["head_sha"] != handoff.head_sha,
        stale_context,
    )
    if pull["state"] == "closed" and not pull["merged"]:
        violations.append("Pull request closed without merge.")
    handoff.checks = evidence["checks"]
    handoff.peer_review = review
    handoff.policy_violations = violations
    handoff.refreshed_at = now()
    if pull["merged"]:
        merged_at = pull["merged_at"]
        merge_sha = pull["merge_commit_sha"]
        if (
            not isinstance(merged_at, str)
            or not isinstance(merge_sha, str)
            or not merge_sha
        ):
            raise HTTPException(
                503, "GitHub returned incomplete merge evidence."
            )
        try:
            parsed_merged_at = datetime.fromisoformat(
                merged_at.replace("Z", "+00:00")
            )
        except ValueError:
            raise HTTPException(
                503, "GitHub returned incomplete merge evidence."
            ) from None
        if parsed_merged_at.tzinfo is None:
            raise HTTPException(
                503, "GitHub returned incomplete merge evidence."
            )
        handoff.status = "merged"
        handoff.merged_at = parsed_merged_at
        handoff.merge_commit_sha = merge_sha
        handoff.policy_status = "violation" if violations else "compliant"
        if handoff.linear_sync_state != "synced":
            handoff.linear_sync_state = "pending"
            handoff.last_error = None
    db.add(handoff)
    db.commit()
    if handoff.status != "merged" or handoff.linear_sync_state == "synced":
        return handoff_view(db, handoff)
    if linear is None or task.linear_issue_id is None:
        handoff.linear_sync_state = "failed"
        handoff.last_error = "Reconnect Linear before completing this task."
        db.add(handoff)
        db.commit()
        return handoff_view(db, handoff)
    try:
        complete_issue(
            decrypt_provider_secret(linear.api_key_ciphertext),
            task.linear_issue_id,
        )
    except LinearUncertainError:
        handoff.linear_sync_state = "uncertain"
        handoff.last_error = "Linear did not confirm task completion."
    except LinearAPIError:
        handoff.linear_sync_state = "failed"
        handoff.last_error = "Linear could not complete this task."
    else:
        handoff.linear_sync_state = "synced"
        handoff.last_error = None
    db.add(handoff)
    db.commit()
    db.refresh(handoff)
    return handoff_view(db, handoff)


@router.get(
    "/api/review-handoffs",
    response_model=list[ReviewHandoffView],
)
def review_handoffs(member: CurrentMember, db: Db):
    handoffs = db.exec(
        select(ReviewHandoff)
        .join(TaskClaim, col(ReviewHandoff.claim_id) == col(TaskClaim.id))
        .join(PlanItem, col(TaskClaim.plan_item_id) == col(PlanItem.id))
        .join(PlanProposal, col(PlanItem.proposal_id) == col(PlanProposal.id))
        .where(PlanProposal.workspace_id == member.workspace_id)
        .order_by(col(ReviewHandoff.submitted_at).desc())
    ).all()
    return [handoff_view(db, handoff) for handoff in handoffs]
