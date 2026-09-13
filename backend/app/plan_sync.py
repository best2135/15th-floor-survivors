from datetime import timedelta

from fastapi import HTTPException
from sqlmodel import Session, col, select

from backend.app.core.security import decrypt_provider_secret
from backend.app.integrations.linear import (
    LinearAPIError,
    LinearUncertainError,
    create_block_relation,
    create_issue,
    find_block_relation,
    find_issue,
)
from backend.app.models import (
    DependencySyncOperation,
    LinearConnection,
    LinearMemberMapping,
    PlanItem,
    PlanProposal,
    SyncOperation,
    now,
)


def update_sync_state(db: Session, proposal: PlanProposal) -> None:
    issue_operations = db.exec(
        select(SyncOperation)
        .join(PlanItem, col(SyncOperation.plan_item_id) == col(PlanItem.id))
        .where(PlanItem.proposal_id == proposal.id)
    ).all()
    dependency_operations = db.exec(
        select(DependencySyncOperation)
        .join(
            PlanItem,
            col(DependencySyncOperation.plan_item_id) == col(PlanItem.id),
        )
        .where(PlanItem.proposal_id == proposal.id)
    ).all()
    states = {
        operation.state
        for operation in [*issue_operations, *dependency_operations]
    }
    if states == {"succeeded"}:
        proposal.sync_state = "synced"
        proposal.sync_error = None
    elif "uncertain" in states:
        proposal.sync_state = "uncertain"
        proposal.sync_error = "Linear did not confirm the complete plan."
    elif "failed" in states:
        proposal.sync_state = "failed"
        proposal.sync_error = "Linear rejected part of the plan."
    elif "running" in states:
        proposal.sync_state = "syncing"
    else:
        proposal.sync_state = "pending"
    db.add(proposal)
    db.commit()


def sync_plan(db: Session, proposal: PlanProposal) -> None:
    connection = db.get(LinearConnection, proposal.workspace_id)
    if connection is None:
        raise HTTPException(409, "Connect Linear before publishing this plan.")
    api_key = decrypt_provider_secret(connection.api_key_ciphertext)
    item_ids = db.exec(
        select(PlanItem.id)
        .where(PlanItem.proposal_id == proposal.id)
        .order_by(col(PlanItem.position))
    ).all()
    for item_id in item_ids:
        operation = db.exec(
            select(SyncOperation)
            .where(SyncOperation.plan_item_id == item_id)
            .with_for_update(skip_locked=True)
        ).first()
        if operation is None or operation.state == "succeeded":
            continue
        stale = operation.state == "running" and (
            operation.started_at is None
            or operation.started_at < now() - timedelta(minutes=5)
        )
        if operation.state == "running" and not stale:
            continue
        reconcile = operation.state in {"uncertain", "running"}
        operation.state = "running"
        operation.attempts += 1
        operation.started_at = now()
        operation.last_error = None
        db.add(operation)
        db.commit()

        item = db.get(PlanItem, item_id)
        if item is None:
            continue
        mapping = db.get(LinearMemberMapping, item.suggested_owner_member_id)
        if mapping is None or mapping.workspace_id != proposal.workspace_id:
            operation.state = "failed"
            operation.last_error = "Task owner is not mapped to Linear."
            db.add(operation)
            db.commit()
            break
        marker = str(item.id)
        try:
            issue = (
                find_issue(api_key, connection.team_id, marker)
                if reconcile
                else None
            )
            if issue is None:
                issue = create_issue(
                    api_key,
                    connection.team_id,
                    item,
                    mapping.linear_user_id,
                    marker,
                )
        except LinearUncertainError:
            operation.state = "uncertain"
            operation.last_error = "Linear did not confirm issue creation."
            db.add(operation)
            db.commit()
            break
        except LinearAPIError:
            operation.state = "uncertain" if reconcile else "failed"
            operation.last_error = "Linear could not publish this issue."
            db.add(operation)
            db.commit()
            break
        item.linear_issue_id = issue["id"]
        item.linear_identifier = issue["identifier"]
        item.linear_url = issue["url"]
        operation.state = "succeeded"
        operation.completed_at = now()
        db.add(item)
        db.add(operation)
        db.commit()
    issue_states = db.exec(
        select(SyncOperation.state)
        .join(PlanItem, col(SyncOperation.plan_item_id) == col(PlanItem.id))
        .where(PlanItem.proposal_id == proposal.id)
    ).all()
    if any(state != "succeeded" for state in issue_states):
        update_sync_state(db, proposal)
        return
    dependency_operations = db.exec(
        select(DependencySyncOperation)
        .join(
            PlanItem,
            col(DependencySyncOperation.plan_item_id) == col(PlanItem.id),
        )
        .where(PlanItem.proposal_id == proposal.id)
    ).all()
    for pending in dependency_operations:
        operation = db.exec(
            select(DependencySyncOperation)
            .where(
                DependencySyncOperation.plan_item_id == pending.plan_item_id,
                DependencySyncOperation.prerequisite_plan_item_id
                == pending.prerequisite_plan_item_id,
            )
            .with_for_update(skip_locked=True)
        ).first()
        if operation is None or operation.state == "succeeded":
            continue
        stale = operation.state == "running" and (
            operation.started_at is None
            or operation.started_at < now() - timedelta(minutes=5)
        )
        if operation.state == "running" and not stale:
            continue
        reconcile = operation.state in {"uncertain", "running"}
        operation.state = "running"
        operation.attempts += 1
        operation.started_at = now()
        operation.last_error = None
        db.add(operation)
        db.commit()

        task = db.get(PlanItem, operation.plan_item_id)
        prerequisite = db.get(
            PlanItem,
            operation.prerequisite_plan_item_id,
        )
        if (
            task is None
            or prerequisite is None
            or task.linear_issue_id is None
            or prerequisite.linear_issue_id is None
        ):
            operation.state = "failed"
            operation.last_error = "Dependency issues are incomplete."
            db.add(operation)
            db.commit()
            break
        try:
            relation_id = (
                find_block_relation(
                    api_key,
                    prerequisite.linear_issue_id,
                    task.linear_issue_id,
                )
                if reconcile
                else None
            )
            if relation_id is None:
                relation_id = create_block_relation(
                    api_key,
                    prerequisite.linear_issue_id,
                    task.linear_issue_id,
                )
        except LinearUncertainError:
            operation.state = "uncertain"
            operation.last_error = (
                "Linear did not confirm dependency creation."
            )
            db.add(operation)
            db.commit()
            break
        except LinearAPIError:
            operation.state = "uncertain" if reconcile else "failed"
            operation.last_error = "Linear could not publish this dependency."
            db.add(operation)
            db.commit()
            break
        operation.linear_relation_id = relation_id
        operation.state = "succeeded"
        operation.completed_at = now()
        db.add(operation)
        db.commit()
    update_sync_state(db, proposal)
