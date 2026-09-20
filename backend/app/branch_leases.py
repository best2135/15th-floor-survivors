import re
from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from backend.app.models import (
    BranchAbandonInput,
    BranchCheckoutConfirmationInput,
    BranchEvidenceInput,
    BranchLease,
    BranchMoveApprovalInput,
    BranchMoveRequestInput,
    BranchReservationInput,
    GitHubConnection,
    Member,
    PlanItem,
    PlanProposal,
    PromptRequest,
    now,
    public_member,
)

OPEN_BRANCH_STATUSES = {
    "reserved",
    "active",
    "review",
    "needs_attention",
    "reassigned",
}
FRESH_EVIDENCE_FOR = timedelta(minutes=5)
INVALID_BRANCH = re.compile(r"[\x00-\x20\x7f~^:?*\\\[]")


def normalize_branch(value: str) -> str:
    branch = value.strip()
    invalid = (
        not branch
        or branch in {".", "..", "@"}
        or branch.startswith(("/", "."))
        or branch.endswith(("/", ".", ".lock"))
        or ".." in branch
        or "//" in branch
        or "@{" in branch
        or INVALID_BRANCH.search(branch) is not None
    )
    if invalid:
        raise HTTPException(422, "Choose a valid Git branch.")
    return branch.casefold()


def branch_lease_view(db: Session, lease: BranchLease) -> dict:
    owner = db.get(Member, lease.owner_member_id)
    if owner is None:
        raise HTTPException(409, "Branch owner is unavailable.")
    return {
        "id": lease.id,
        "repository": lease.repository,
        "branch": lease.branch,
        "plan_item_id": lease.plan_item_id,
        "prompt_request_id": lease.prompt_request_id,
        "owner": public_member(owner),
        "environment_key": lease.environment_key,
        "base_branch": lease.base_branch,
        "base_commit": lease.base_commit,
        "head_commit": lease.head_commit,
        "ahead_count": lease.ahead_count,
        "behind_count": lease.behind_count,
        "working_tree_clean": lease.working_tree_clean,
        "run_active": lease.run_active,
        "status": lease.status,
        "pending_branch": lease.pending_branch,
        "move_requested_by_id": lease.move_requested_by_id,
        "move_approved_by_id": lease.move_approved_by_id,
        "move_request_key": lease.move_request_key,
        "last_error": lease.last_error,
        "freshness_at": lease.freshness_at,
        "created_at": lease.created_at,
        "confirmed_at": lease.confirmed_at,
        "updated_at": lease.updated_at,
        "closed_at": lease.closed_at,
    }


def lock_branch(
    db: Session,
    workspace_id: int,
    repository: str,
    branch: str,
) -> None:
    key = f"{workspace_id}:{repository.casefold()}:{branch.casefold()}"
    db.connection().execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": key},
    )


def workspace_repository(db: Session, workspace_id: int) -> GitHubConnection:
    connection = db.get(GitHubConnection, workspace_id)
    if connection is None:
        raise HTTPException(409, "Connect GitHub before choosing a branch.")
    return connection


def owned_lease(
    db: Session,
    lease_id: UUID,
    workspace_id: int,
    *,
    lock: bool = False,
) -> BranchLease:
    statement = select(BranchLease).where(
        BranchLease.id == lease_id,
        BranchLease.workspace_id == workspace_id,
    )
    if lock:
        statement = statement.with_for_update()
    lease = db.exec(statement).first()
    if lease is None:
        raise HTTPException(404, "Branch lease not found.")
    return lease


def prompt_lease(db: Session, prompt_id: UUID) -> BranchLease | None:
    direct = db.exec(
        select(BranchLease).where(BranchLease.prompt_request_id == prompt_id)
    ).first()
    if direct is not None:
        return direct
    prompt = db.get(PromptRequest, prompt_id)
    if prompt is None:
        return None
    return db.exec(
        select(BranchLease)
        .join(
            PromptRequest,
            col(BranchLease.prompt_request_id) == col(PromptRequest.id),
        )
        .where(
            PromptRequest.session_id == prompt.session_id,
            col(BranchLease.status).in_(OPEN_BRANCH_STATUSES),
        )
    ).first()


def task_lease(db: Session, task_id: UUID) -> BranchLease | None:
    return db.exec(
        select(BranchLease).where(BranchLease.plan_item_id == task_id)
    ).first()


def reserve_prompt_branch(
    db: Session,
    prompt: PromptRequest,
    member: Member,
    data: BranchReservationInput,
) -> BranchLease:
    if prompt.target_member_id != member.id:
        raise HTTPException(404, "Prompt request not found for this owner.")
    if prompt.permission_mode != "workspace_write":
        raise HTTPException(409, "Read-only prompts do not use branches.")
    if prompt.status not in {"approved", "failed", "cancelled", "interrupted"}:
        raise HTTPException(
            409, "Approve this prompt before choosing a branch."
        )
    connection = workspace_repository(db, member.workspace_id)
    existing = prompt_lease(db, prompt.id)
    if existing is not None:
        if (
            existing.owner_member_id != member.id
            or existing.normalized_branch != normalize_branch(data.branch)
        ):
            raise HTTPException(
                409,
                "This Prompt session already uses another owned branch.",
            )
        return existing
    return reserve_branch(
        db,
        workspace_id=member.workspace_id,
        repository=connection.repository,
        default_branch=connection.default_branch,
        branch=data.branch,
        reservation_key=data.reservation_key,
        owner_member_id=member.id,
        prompt_request_id=prompt.id,
    )


def reserve_task_branch(
    db: Session,
    task: PlanItem,
    member: Member,
    reservation_key: str,
) -> BranchLease:
    if task.suggested_owner_member_id != member.id:
        raise HTTPException(403, "This task belongs to another member.")
    proposal = db.get(PlanProposal, task.proposal_id)
    if proposal is None or proposal.workspace_id != member.workspace_id:
        raise HTTPException(404, "Task not found.")
    existing = task_lease(db, task.id)
    if existing is not None:
        if existing.owner_member_id != member.id:
            raise HTTPException(
                409, "This task branch belongs to another owner."
            )
        if existing.status not in OPEN_BRANCH_STATUSES:
            raise HTTPException(409, "This task branch lease is closed.")
        return existing
    connection = workspace_repository(db, member.workspace_id)
    return reserve_branch(
        db,
        workspace_id=member.workspace_id,
        repository=connection.repository,
        default_branch=connection.default_branch,
        branch=f"codex/{task.key}",
        reservation_key=reservation_key,
        owner_member_id=member.id,
        plan_item_id=task.id,
    )


def reserve_branch(
    db: Session,
    *,
    workspace_id: int,
    repository: str,
    default_branch: str,
    branch: str,
    reservation_key: str,
    owner_member_id: UUID,
    plan_item_id: UUID | None = None,
    prompt_request_id: UUID | None = None,
) -> BranchLease:
    normalized = normalize_branch(branch)
    if normalized == normalize_branch(default_branch):
        raise HTTPException(409, "The repository default branch is read-only.")
    existing_statement = select(BranchLease)
    if plan_item_id is not None:
        existing_statement = existing_statement.where(
            BranchLease.plan_item_id == plan_item_id
        )
    else:
        existing_statement = existing_statement.where(
            BranchLease.prompt_request_id == prompt_request_id
        )
    existing = db.exec(existing_statement).first()
    if existing is not None:
        if (
            existing.normalized_branch != normalized
            or existing.reservation_key != reservation_key
            or existing.owner_member_id != owner_member_id
        ):
            raise HTTPException(
                409, "This work already reserved another branch."
            )
        return existing
    lock_branch(db, workspace_id, repository, normalized)
    lease = BranchLease(
        workspace_id=workspace_id,
        repository=repository.casefold(),
        branch=branch,
        normalized_branch=normalized,
        plan_item_id=plan_item_id,
        prompt_request_id=prompt_request_id,
        owner_member_id=owner_member_id,
        reservation_key=reservation_key,
        base_branch=default_branch,
    )
    db.add(lease)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This branch is already reserved.") from None
    return lease


def confirm_checkout(
    lease: BranchLease,
    member: Member,
    data: BranchCheckoutConfirmationInput,
) -> None:
    if lease.owner_member_id != member.id:
        raise HTTPException(403, "Only the branch owner can confirm checkout.")
    if lease.status == "active":
        if (
            lease.confirmation_key != data.confirmation_key
            or lease.environment_key != data.environment_key
            or lease.base_commit != data.base_commit.casefold()
            or lease.head_commit != data.head_commit.casefold()
        ):
            raise HTTPException(409, "This checkout was already confirmed.")
        return
    if lease.status not in {"reserved", "reassigned", "needs_attention"}:
        raise HTTPException(409, "This branch cannot confirm checkout now.")
    if not data.clean:
        raise HTTPException(409, "Confirm a clean isolated worktree.")
    lease.confirmation_key = data.confirmation_key
    lease.environment_key = data.environment_key
    lease.base_commit = data.base_commit.casefold()
    lease.head_commit = data.head_commit.casefold()
    lease.ahead_count = data.ahead_count
    lease.behind_count = data.behind_count
    lease.working_tree_clean = data.clean
    lease.run_active = False
    lease.status = "active"
    lease.last_error = None
    lease.freshness_at = now()
    lease.confirmed_at = lease.confirmed_at or now()
    lease.updated_at = now()


def record_evidence(
    lease: BranchLease,
    member: Member,
    data: BranchEvidenceInput,
) -> None:
    if lease.owner_member_id != member.id:
        raise HTTPException(403, "Only the branch owner can report evidence.")
    if lease.status not in OPEN_BRANCH_STATUSES:
        raise HTTPException(409, "This branch lease is closed.")
    if lease.environment_key != data.environment_key:
        raise HTTPException(
            409, "This evidence belongs to another environment."
        )
    lease.base_commit = data.base_commit.casefold()
    lease.head_commit = data.head_commit.casefold()
    lease.ahead_count = data.ahead_count
    lease.behind_count = data.behind_count
    lease.working_tree_clean = data.clean
    lease.run_active = data.run_active
    lease.freshness_at = now()
    lease.updated_at = now()
    if not data.remote_exists or data.error:
        lease.status = "needs_attention"
        lease.last_error = data.error or "The remote branch is unavailable."
    elif not data.clean:
        lease.last_error = "The worktree has uncommitted changes."
    else:
        lease.status = "active" if lease.status != "review" else "review"
        lease.last_error = None


def request_move(
    db: Session,
    lease: BranchLease,
    member: Member,
    data: BranchMoveRequestInput,
) -> None:
    if lease.owner_member_id != member.id:
        raise HTTPException(403, "Only the branch owner can request a move.")
    if (
        lease.status != "active"
        or lease.last_error
        or not lease.working_tree_clean
        or lease.run_active
    ):
        raise HTTPException(
            409, "Resolve this branch before requesting a move."
        )
    normalized = normalize_branch(data.branch)
    if normalized == lease.normalized_branch:
        raise HTTPException(409, "Choose another branch.")
    connection = workspace_repository(db, lease.workspace_id)
    if normalized == normalize_branch(connection.default_branch):
        raise HTTPException(409, "The repository default branch is read-only.")
    if lease.move_request_key:
        if (
            lease.move_request_key != data.request_key
            or lease.normalized_pending_branch != normalized
        ):
            raise HTTPException(409, "Another branch move is already pending.")
        return
    lock_branch(db, lease.workspace_id, lease.repository, normalized)
    collision = db.exec(
        select(BranchLease.id).where(
            BranchLease.workspace_id == lease.workspace_id,
            BranchLease.repository == lease.repository,
            col(BranchLease.status).in_(OPEN_BRANCH_STATUSES),
            BranchLease.id != lease.id,
            (
                (BranchLease.normalized_branch == normalized)
                | (BranchLease.normalized_pending_branch == normalized)
            ),
        )
    ).first()
    if collision is not None:
        raise HTTPException(409, "This branch is already reserved.")
    lease.pending_branch = data.branch
    lease.normalized_pending_branch = normalized
    lease.move_requested_by_id = member.id
    lease.move_approved_by_id = None
    lease.move_request_key = data.request_key
    lease.updated_at = now()


def approve_move(
    lease: BranchLease,
    coordinator: Member,
    data: BranchMoveApprovalInput,
) -> None:
    if coordinator.role != "coordinator":
        raise HTTPException(403, "Coordinator access is required.")
    if (
        not lease.move_request_key
        or lease.move_request_key != data.request_key
        or lease.pending_branch is None
    ):
        raise HTTPException(409, "No matching branch move is pending.")
    if data.approved:
        lease.move_approved_by_id = coordinator.id
    else:
        clear_pending_move(lease)
    lease.updated_at = now()


def confirm_move(
    lease: BranchLease,
    member: Member,
    data: BranchCheckoutConfirmationInput,
) -> None:
    if lease.owner_member_id != member.id:
        raise HTTPException(403, "Only the branch owner can confirm a move.")
    if lease.pending_branch is None or lease.move_approved_by_id is None:
        raise HTTPException(409, "This branch move is not approved.")
    if not data.clean:
        raise HTTPException(409, "Confirm a clean isolated worktree.")
    lease.branch = lease.pending_branch
    lease.normalized_branch = (
        lease.normalized_pending_branch
        or normalize_branch(lease.pending_branch)
    )
    clear_pending_move(lease)
    lease.status = "reserved"
    confirm_checkout(lease, member, data)


def clear_pending_move(lease: BranchLease) -> None:
    lease.pending_branch = None
    lease.normalized_pending_branch = None
    lease.move_requested_by_id = None
    lease.move_approved_by_id = None
    lease.move_request_key = None


def evidence_is_fresh(lease: BranchLease) -> bool:
    return bool(
        lease.freshness_at and now() - lease.freshness_at <= FRESH_EVIDENCE_FOR
    )


def abandon_lease(
    lease: BranchLease,
    coordinator: Member,
    data: BranchAbandonInput,
) -> None:
    if coordinator.role != "coordinator":
        raise HTTPException(403, "Coordinator access is required.")
    if lease.status not in OPEN_BRANCH_STATUSES:
        if lease.status == "abandoned":
            return
        raise HTTPException(409, "This branch lease is already closed.")
    lease.status = "abandoned"
    lease.last_error = data.reason
    lease.closed_at = now()
    lease.updated_at = now()
    clear_pending_move(lease)


def transfer_task_lease(
    db: Session,
    task_id: UUID,
    new_owner_id: UUID,
) -> BranchLease | None:
    lease = db.exec(
        select(BranchLease)
        .where(BranchLease.plan_item_id == task_id)
        .with_for_update()
    ).first()
    if lease is None:
        return None
    if lease.status not in OPEN_BRANCH_STATUSES:
        raise HTTPException(409, "The task branch lease is already closed.")
    lease.owner_member_id = new_owner_id
    lease.environment_key = None
    lease.confirmation_key = None
    lease.status = "reassigned"
    lease.last_error = None
    lease.freshness_at = None
    lease.working_tree_clean = False
    lease.run_active = False
    lease.updated_at = now()
    clear_pending_move(lease)
    db.add(lease)
    return lease
