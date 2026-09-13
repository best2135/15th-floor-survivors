from sqlmodel import Session, col, select

from backend.app.models import (
    EarlyStartAuthorization,
    PlanItem,
    ReviewHandoff,
    TaskClaim,
)


def dependency_views(db: Session, task: PlanItem) -> list[dict]:
    if not task.dependencies:
        return []
    items = {
        item.key: item
        for item in db.exec(
            select(PlanItem).where(PlanItem.proposal_id == task.proposal_id)
        ).all()
    }
    views = []
    for key in task.dependencies:
        prerequisite = items.get(key)
        if prerequisite is None:
            views.append(
                {
                    "task_id": task.id,
                    "key": key,
                    "title": "Missing prerequisite",
                    "linear_identifier": None,
                    "status": "waiting",
                    "reason": "The approved prerequisite is unavailable.",
                    "contract": None,
                    "shared_contracts": [],
                    "evidence_url": None,
                }
            )
            continue
        handoff = db.exec(
            select(ReviewHandoff)
            .join(TaskClaim, col(ReviewHandoff.claim_id) == col(TaskClaim.id))
            .where(
                TaskClaim.plan_item_id == prerequisite.id,
                ReviewHandoff.status == "merged",
            )
            .order_by(col(ReviewHandoff.merged_at).desc())
        ).first()
        authorization = db.get(
            EarlyStartAuthorization,
            (task.id, prerequisite.id),
        )
        if handoff is not None:
            status = "merged"
            reason = f"{prerequisite.key} has confirmed merge evidence."
        elif authorization is not None:
            status = "early_start"
            reason = (
                f"Early start authorized against {authorization.contract}."
            )
        else:
            status = "waiting"
            reason = f"Waiting for {prerequisite.key} to merge."
        views.append(
            {
                "task_id": prerequisite.id,
                "key": prerequisite.key,
                "title": prerequisite.title,
                "linear_identifier": prerequisite.linear_identifier,
                "status": status,
                "reason": reason,
                "contract": (
                    authorization.contract
                    if authorization is not None
                    else None
                ),
                "shared_contracts": sorted(
                    set(task.contracts) & set(prerequisite.contracts)
                ),
                "evidence_url": (
                    handoff.pull_request_url if handoff is not None else None
                ),
            }
        )
    return views


def task_eligibility(db: Session, task: PlanItem) -> dict:
    dependencies = dependency_views(db, task)
    waiting = [item for item in dependencies if item["status"] == "waiting"]
    if waiting:
        return {
            "eligible": False,
            "reason": "; ".join(item["reason"] for item in waiting),
        }
    return {
        "eligible": True,
        "reason": (
            "All prerequisites are satisfied."
            if dependencies
            else "This task has no prerequisites."
        ),
    }
