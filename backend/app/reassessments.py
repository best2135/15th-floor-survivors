import json
import re
from hashlib import sha256
from typing import Any, cast
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, text
from sqlmodel import Session, col, select

from backend.app.models import (
    ContextRevision,
    DependencySyncOperation,
    EarlyStartAuthorization,
    Member,
    PlanContent,
    PlanItem,
    PlanItemInput,
    PlanProposal,
    Reassessment,
    TaskClaim,
    TaskReassignment,
    TaskReport,
    WorkSession,
    now,
    public_member,
)

MARKER = re.compile(r"\n*<!-- team-workspace:[^>]+ -->\s*$")
CRITERIA_HEADING = "\n\n## Acceptance criteria\n"


def lock_tasks(db: Session, task_ids: list[UUID]) -> None:
    for key in sorted(task_id.int % (2**63 - 1) for task_id in task_ids):
        db.connection().execute(
            text("SELECT pg_advisory_xact_lock(:key)"),
            {"key": key},
        )


def task_state(task: PlanItem) -> dict[str, Any]:
    return {
        "title": task.title,
        "description": task.description,
        "acceptance_criteria": task.acceptance_criteria,
        "owner_member_id": str(task.suggested_owner_member_id),
        "owner_rationale": task.owner_rationale,
        "context": task.context,
        "contracts": task.contracts,
        "dependencies": task.dependencies,
        "relation_ids": {},
    }


def parse_linear_description(
    value: str,
    current_criteria: list[str],
) -> tuple[str, list[str]]:
    clean = MARKER.sub("", value).strip()
    if CRITERIA_HEADING not in clean:
        return clean, current_criteria
    description, criteria_text = clean.split(CRITERIA_HEADING, 1)
    criteria = [
        line[2:].strip()
        for line in criteria_text.splitlines()
        if line.strip().startswith("- ") and line[2:].strip()
    ]
    if not criteria:
        raise HTTPException(409, "Linear removed every acceptance criterion.")
    return description.strip(), criteria


def normalized(value: Any) -> Any:
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, list):
        return [normalized(item) for item in value]
    return value


def changed_fields(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    fields = (
        "title",
        "description",
        "acceptance_criteria",
        "owner_member_id",
        "context",
        "contracts",
        "dependencies",
    )
    return [
        field
        for field in fields
        if normalized(before[field]) != normalized(after[field])
    ]


def plan_content(
    proposal: PlanProposal,
    items: list[PlanItem],
    changed_task_id: UUID,
    after: dict[str, Any],
) -> PlanContent:
    tasks = []
    for item in items:
        state = after if item.id == changed_task_id else task_state(item)
        tasks.append(
            PlanItemInput.model_validate(
                {
                    "key": item.key,
                    "title": state["title"],
                    "description": state["description"],
                    "acceptance_criteria": state["acceptance_criteria"],
                    "suggested_owner_member_id": state["owner_member_id"],
                    "owner_rationale": state["owner_rationale"],
                    "context": state["context"],
                    "contracts": state["contracts"],
                    "dependencies": state["dependencies"],
                }
            )
        )
    return PlanContent(title=proposal.title, tasks=tasks)


def affected_items(
    items: list[PlanItem],
    changed: PlanItem,
    fields: list[str],
    before: dict[str, Any],
    after: dict[str, Any],
) -> list[PlanItem]:
    affected_keys = {changed.key}
    if set(fields) & {
        "title",
        "description",
        "acceptance_criteria",
        "context",
        "contracts",
        "dependencies",
    }:
        dependencies = {
            item.key: (
                list(after["dependencies"])
                if item.id == changed.id
                else item.dependencies
            )
            for item in items
        }
        while True:
            downstream = {
                key
                for key, prerequisites in dependencies.items()
                if set(prerequisites) & affected_keys
            }
            expanded = affected_keys | downstream
            if expanded == affected_keys:
                break
            affected_keys = expanded
    if "contracts" in fields:
        contracts = set(before["contracts"]) | set(after["contracts"])
        affected_keys.update(
            item.key for item in items if contracts & set(item.contracts)
        )
    return [item for item in items if item.key in affected_keys]


def create_reassessment(
    db: Session,
    task: PlanItem,
    after: dict[str, Any],
    *,
    source: str,
    source_key: str,
    summary: str,
    affected_task_ids: list[UUID] | None = None,
) -> Reassessment | None:
    proposal = db.exec(
        select(PlanProposal)
        .where(PlanProposal.id == task.proposal_id)
        .with_for_update()
    ).one()
    items = list(
        db.exec(
            select(PlanItem)
            .where(PlanItem.proposal_id == proposal.id)
            .order_by(col(PlanItem.position))
        ).all()
    )
    try:
        plan_content(proposal, items, task.id, after)
    except ValidationError:
        raise HTTPException(
            409, "The proposed revision has invalid dependencies or fields."
        ) from None
    owner = db.get(Member, UUID(str(after["owner_member_id"])))
    if owner is None or owner.workspace_id != proposal.workspace_id:
        raise HTTPException(
            409, "The revised owner is not a workspace member."
        )
    existing = db.exec(
        select(Reassessment).where(
            Reassessment.plan_item_id == task.id,
            Reassessment.source_key == source_key,
        )
    ).first()
    if existing is not None:
        return existing
    before = task_state(task)
    fields = changed_fields(before, after)
    if not fields:
        return None
    affected = (
        [item for item in items if item.id in affected_task_ids]
        if affected_task_ids is not None
        else affected_items(items, task, fields, before, after)
    )
    lock_tasks(db, [item.id for item in affected])
    pending = db.exec(
        select(Reassessment)
        .join(PlanItem, col(Reassessment.plan_item_id) == col(PlanItem.id))
        .where(
            PlanItem.proposal_id == proposal.id,
            Reassessment.status == "pending",
        )
    ).all()
    affected_ids = {str(item.id) for item in affected}
    if any(affected_ids & set(item.affected_task_ids) for item in pending):
        raise HTTPException(409, "Resolve the overlapping reassessment first.")
    reassessment = Reassessment(
        plan_item_id=task.id,
        source_key=source_key,
        source=source,
        summary=summary,
        before_state=before,
        after_state=after,
        changed_fields=fields,
        affected_task_ids=sorted(affected_ids),
        previous_owner_member_id=task.suggested_owner_member_id,
        proposed_owner_member_id=owner.id,
    )
    db.add(reassessment)
    db.flush()
    marker = f"Reassessment pending: {summary}"
    for affected_task in affected:
        current = db.exec(
            select(ContextRevision)
            .where(ContextRevision.plan_item_id == affected_task.id)
            .order_by(col(ContextRevision.revision).desc())
        ).first()
        if current is None:
            raise HTTPException(409, "Approved task context is unavailable.")
        current.valid = False
        state = (
            after if affected_task.id == task.id else task_state(affected_task)
        )
        db.add(current)
        db.add(
            ContextRevision(
                plan_item_id=affected_task.id,
                reassessment_id=reassessment.id,
                revision=current.revision + 1,
                source_plan_revision=proposal.revision + 1,
                approved_spec={
                    "title": proposal.title,
                    "task_title": str(state["title"]),
                    "task_description": str(state["description"]),
                },
                acceptance_criteria=list(state["acceptance_criteria"]),
                context=str(state["context"]),
                contracts=list(state["contracts"]),
                dependencies=list(state["dependencies"]),
                upstream_evidence=[
                    *current.upstream_evidence,
                    f"Reassessment: {summary}",
                ],
                blockers=[*current.blockers, marker],
                valid=False,
            )
        )
    db.commit()
    db.refresh(reassessment)
    return reassessment


def approve_reassessment(
    db: Session,
    reassessment_id: UUID,
    coordinator: Member,
    unfinished_work: str | None = None,
) -> Reassessment:
    reassessment = db.exec(
        select(Reassessment)
        .where(Reassessment.id == reassessment_id)
        .with_for_update()
    ).first()
    task = (
        db.get(PlanItem, reassessment.plan_item_id) if reassessment else None
    )
    proposal = (
        db.exec(
            select(PlanProposal)
            .where(PlanProposal.id == task.proposal_id)
            .with_for_update()
        ).first()
        if task
        else None
    )
    if (
        reassessment is None
        or task is None
        or proposal is None
        or proposal.workspace_id != coordinator.workspace_id
    ):
        raise HTTPException(404, "Reassessment not found.")
    if reassessment.status == "approved":
        return reassessment
    lock_tasks(
        db,
        [UUID(task_id) for task_id in reassessment.affected_task_ids],
    )
    owner_changed = (
        reassessment.previous_owner_member_id
        != reassessment.proposed_owner_member_id
    )
    if owner_changed and not unfinished_work:
        raise HTTPException(
            409, "Describe how unfinished work should be handled."
        )
    items = list(
        db.exec(
            select(PlanItem)
            .where(PlanItem.proposal_id == proposal.id)
            .order_by(col(PlanItem.position))
        ).all()
    )
    try:
        plan_content(proposal, items, task.id, reassessment.after_state)
    except ValidationError:
        raise HTTPException(
            409, "The proposed revision has invalid dependencies or fields."
        ) from None
    candidates = db.exec(
        select(ContextRevision).where(
            ContextRevision.reassessment_id == reassessment.id
        )
    ).all()
    marker = f"Reassessment pending: {reassessment.summary}"
    decision_blocker = None
    if reassessment.source == "decision":
        try:
            report = db.get(TaskReport, UUID(reassessment.source_key))
        except ValueError:
            report = None
        decision_blocker = report.summary if report else None
    proposal.revision += 1
    proposal.approved_revision = proposal.revision
    after = cast(dict[str, Any], reassessment.after_state)
    task.title = str(after["title"])
    task.description = str(after["description"])
    task.acceptance_criteria = list(after["acceptance_criteria"])
    task.suggested_owner_member_id = reassessment.proposed_owner_member_id
    task.owner_rationale = str(after["owner_rationale"])
    task.context = str(after["context"])
    task.contracts = list(after["contracts"])
    task.dependencies = list(after["dependencies"])
    db.exec(
        delete(DependencySyncOperation).where(
            col(DependencySyncOperation.plan_item_id) == task.id
        )
    )
    db.exec(
        delete(EarlyStartAuthorization).where(
            col(EarlyStartAuthorization.plan_item_id) == task.id
        )
    )
    items_by_key = {item.key: item for item in items}
    relation_ids = dict(after.get("relation_ids", {}))
    for dependency in task.dependencies:
        db.add(
            DependencySyncOperation(
                plan_item_id=task.id,
                prerequisite_plan_item_id=items_by_key[dependency].id,
                linear_relation_id=relation_ids.get(dependency),
                state="succeeded",
                completed_at=now(),
            )
        )
    for candidate in candidates:
        candidate.source_plan_revision = proposal.revision
        candidate.blockers = [
            blocker
            for blocker in candidate.blockers
            if blocker not in {marker, decision_blocker}
        ]
        if owner_changed and candidate.plan_item_id == task.id:
            candidate.upstream_evidence = [
                *candidate.upstream_evidence,
                f"Unfinished work: {unfinished_work}",
            ]
        candidate.valid = not candidate.blockers
        db.add(candidate)
        claim = db.exec(
            select(TaskClaim).where(
                TaskClaim.plan_item_id == candidate.plan_item_id,
                TaskClaim.status == "active",
            )
        ).first()
        if claim is None:
            continue
        if owner_changed and candidate.plan_item_id == task.id:
            claim.status = "invalidated"
            session = db.get(WorkSession, claim.work_session_id)
            if session is not None:
                session.superseded = True
                db.add(session)
        else:
            claim.context_revision_id = candidate.id
            claim.acknowledged_context_revision_id = None
            claim.acknowledged_at = None
        db.add(claim)
    if owner_changed:
        db.add(
            TaskReassignment(
                plan_item_id=task.id,
                request_key=f"reassessment-{reassessment.source_key[:24]}",
                previous_owner_member_id=(
                    reassessment.previous_owner_member_id
                ),
                new_owner_member_id=reassessment.proposed_owner_member_id,
                initiated_by_id=coordinator.id,
                unfinished_work=unfinished_work or "",
                state="synced",
                completed_at=now(),
            )
        )
    reassessment.status = "approved"
    reassessment.approved_by_id = coordinator.id
    reassessment.approved_at = now()
    db.add(task)
    db.add(proposal)
    db.add(reassessment)
    db.commit()
    db.refresh(reassessment)
    return reassessment


def reassessment_for_task(db: Session, task_id: UUID) -> Reassessment | None:
    task_key = str(task_id)
    return db.exec(
        select(Reassessment)
        .where(col(Reassessment.affected_task_ids).contains([task_key]))
        .order_by(col(Reassessment.created_at).desc())
    ).first()


def reassessment_view(db: Session, reassessment: Reassessment) -> dict:
    previous_owner = db.get(Member, reassessment.previous_owner_member_id)
    proposed_owner = db.get(Member, reassessment.proposed_owner_member_id)
    if previous_owner is None or proposed_owner is None:
        raise HTTPException(409, "Reassessment owners are unavailable.")
    affected = []
    for task_id in reassessment.affected_task_ids:
        task = db.get(PlanItem, UUID(task_id))
        if task is not None:
            affected.append(
                {"id": task.id, "key": task.key, "title": task.title}
            )
    return {
        "id": reassessment.id,
        "source": reassessment.source,
        "status": reassessment.status,
        "summary": reassessment.summary,
        "changed_fields": reassessment.changed_fields,
        "affected_tasks": affected,
        "previous_owner": public_member(previous_owner),
        "proposed_owner": public_member(proposed_owner),
        "created_at": reassessment.created_at,
        "approved_at": reassessment.approved_at,
    }


def context_diff(db: Session, reassessment: Reassessment | None) -> list[dict]:
    if reassessment is None:
        return []
    labels = {
        "title": "Title",
        "description": "Description",
        "acceptance_criteria": "Acceptance criteria",
        "owner_member_id": "Owner",
        "context": "Task context",
        "contracts": "Contracts",
        "dependencies": "Dependencies",
    }

    def display(field: str, value: object) -> str:
        if field == "owner_member_id":
            try:
                member = db.get(Member, UUID(str(value)))
            except ValueError:
                member = None
            return member.name if member else "Unknown member"
        if isinstance(value, list):
            return "\n".join(str(item) for item in value) or "None"
        return str(value) or "None"

    return [
        {
            "field": labels[field],
            "before": display(field, reassessment.before_state[field]),
            "after": display(field, reassessment.after_state[field]),
        }
        for field in reassessment.changed_fields
    ]


def source_key(after: dict[str, Any]) -> str:
    substantive = {
        key: value for key, value in after.items() if key != "relation_ids"
    }
    value = json.dumps(substantive, sort_keys=True, separators=(",", ":"))
    return sha256(value.encode()).hexdigest()
