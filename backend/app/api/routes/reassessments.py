from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlmodel import col, select

from backend.app.api.deps import Coordinator, Db
from backend.app.core.security import decrypt_provider_secret
from backend.app.integrations.linear import LinearAPIError, issue_state
from backend.app.models import (
    LinearConnection,
    LinearMemberMapping,
    PlanItem,
    PlanProposal,
    ReassessmentApprovalInput,
    TaskDetailView,
)
from backend.app.reassessments import (
    approve_reassessment,
    changed_fields,
    create_reassessment,
    parse_linear_description,
    source_key,
    task_state,
)
from backend.app.task_details import task_detail_view

router = APIRouter(tags=["reassessments"])


@router.post(
    "/api/tasks/{task_id}/linear-refresh",
    response_model=TaskDetailView,
)
def refresh_linear_task(
    task_id: UUID,
    coordinator: Coordinator,
    db: Db,
):
    task = db.get(PlanItem, task_id)
    proposal = db.get(PlanProposal, task.proposal_id) if task else None
    connection = (
        db.get(LinearConnection, proposal.workspace_id) if proposal else None
    )
    if (
        task is None
        or proposal is None
        or proposal.workspace_id != coordinator.workspace_id
    ):
        raise HTTPException(404, "Task not found.")
    if (
        proposal.status != "approved"
        or proposal.sync_state != "synced"
        or task.linear_issue_id is None
        or connection is None
    ):
        raise HTTPException(409, "Refresh only synchronized approved work.")
    try:
        state = issue_state(
            decrypt_provider_secret(connection.api_key_ciphertext),
            task.linear_issue_id,
        )
    except LinearAPIError:
        raise HTTPException(503, "Linear task state is unavailable.") from None
    mappings = db.exec(
        select(LinearMemberMapping).where(
            LinearMemberMapping.workspace_id == proposal.workspace_id
        )
    ).all()
    member_by_linear = {
        item.linear_user_id: item.member_id for item in mappings
    }
    owner_id = member_by_linear.get(state["assignee_id"])
    if owner_id is None:
        raise HTTPException(
            409, "Linear assigns this task to an unmapped user."
        )
    items = db.exec(
        select(PlanItem)
        .where(PlanItem.proposal_id == proposal.id)
        .order_by(col(PlanItem.position))
    ).all()
    by_linear = {
        item.linear_issue_id: item
        for item in items
        if item.linear_issue_id is not None
    }
    dependencies = []
    relation_ids = {}
    for issue_id in state["dependency_issue_ids"]:
        prerequisite = by_linear.get(issue_id)
        if prerequisite is None or prerequisite.id == task.id:
            raise HTTPException(
                409,
                "Linear dependencies must reference another approved task.",
            )
        dependencies.append(prerequisite.key)
        relation_id = state["relation_ids"].get(issue_id)
        if relation_id:
            relation_ids[prerequisite.key] = relation_id
    description, criteria = parse_linear_description(
        state["description"],
        task.acceptance_criteria,
    )
    after = task_state(task)
    after.update(
        {
            "title": state["title"],
            "description": description,
            "acceptance_criteria": criteria,
            "owner_member_id": str(owner_id),
            "dependencies": dependencies,
            "relation_ids": relation_ids,
        }
    )
    fields = changed_fields(task_state(task), after)
    if not fields:
        return task_detail_view(db, task.id, coordinator.workspace_id)
    labels = ", ".join(field.replace("_", " ") for field in fields)
    create_reassessment(
        db,
        task,
        after,
        source="linear",
        source_key=source_key(after),
        summary=f"Linear changed {labels} on {task.key}.",
    )
    return task_detail_view(db, task.id, coordinator.workspace_id)


@router.post(
    "/api/reassessments/{reassessment_id}/approve",
    response_model=TaskDetailView,
)
def approve_context_reassessment(
    reassessment_id: UUID,
    data: ReassessmentApprovalInput,
    coordinator: Coordinator,
    db: Db,
):
    reassessment = approve_reassessment(
        db,
        reassessment_id,
        coordinator,
        data.unfinished_work,
    )
    return task_detail_view(
        db,
        reassessment.plan_item_id,
        coordinator.workspace_id,
    )
