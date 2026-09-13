from uuid import UUID

from sqlmodel import Session, col, select

from backend.app.core.db import engine
from backend.app.models import (
    ContextRevision,
    PlanItem,
    Reassessment,
    TaskClaim,
)
from tests.scenarios import ready_claims


def linear_state(
    *,
    description: str,
    assignee_id: str = "linear-drew",
    dependencies: list[str] | None = None,
) -> dict:
    dependency_ids = dependencies or []
    return {
        "title": "Build task reports",
        "description": description,
        "assignee_id": assignee_id,
        "dependency_issue_ids": dependency_ids,
        "relation_ids": {
            issue_id: f"relation-{index}"
            for index, issue_id in enumerate(dependency_ids)
        },
    }


def test_linear_reassessment_is_scoped_idempotent_and_acknowledged(
    monkeypatch,
):
    from backend.app.api.routes import reassessments

    scenario = ready_claims(monkeypatch)
    human = scenario.coordinator
    alice = scenario.teammate
    agent = scenario.agents["Drew"]
    claim = scenario.claims["Drew"]
    other_claim = scenario.claims["Alice"]
    changed_description = (
        "Persist revised claim reports.\n\n"
        "## Acceptance criteria\n"
        "- Reports remain attributable.\n\n"
        "<!-- team-workspace:marker -->"
    )
    state = linear_state(description=changed_description)
    monkeypatch.setattr(reassessments, "issue_state", lambda *_args: state)
    refresh_url = f"/api/tasks/{claim['task']['id']}/linear-refresh"

    refreshed = human.post(refresh_url)
    assert refreshed.status_code == 200, refreshed.text
    detail = refreshed.json()
    assert detail["context"]["valid"] is False
    assert detail["context"]["revision"] == 2
    assert detail["reassessment"]["status"] == "pending"
    assert detail["reassessment"]["source"] == "linear"
    assert detail["context_diff"] == [
        {
            "field": "Description",
            "before": "Persist claim reports.",
            "after": "Persist revised claim reports.",
        }
    ]
    unaffected = human.get(f"/api/tasks/{other_claim['task']['id']}").json()
    assert unaffected["context"]["valid"] is True
    assert unaffected["reassessment"] is None
    assert agent.post(refresh_url).status_code == 401
    assert (
        human.post(refresh_url).json()["reassessment"]["id"]
        == detail["reassessment"]["id"]
    )
    with Session(engine) as db:
        assert len(db.exec(select(Reassessment)).all()) == 1

    approve_url = f"/api/reassessments/{detail['reassessment']['id']}/approve"
    assert alice.post(approve_url, json={}).status_code == 403
    approved = human.post(approve_url, json={})
    assert approved.status_code == 200, approved.text
    approved_detail = approved.json()
    assert approved_detail["context"]["valid"] is True
    assert approved_detail["claim"]["acknowledged_context_revision"] is None
    assert (
        agent.post(
            f"/api/agent/claims/{claim['id']}/acknowledgments",
            json={"context_revision_id": claim["context"]["id"]},
        ).status_code
        == 409
    )
    assert (
        agent.post(
            f"/api/agent/claims/{claim['id']}/review-handoff",
            json={
                "pull_number": 99,
                "verification_evidence": ["pytest: passed"],
            },
        ).status_code
        == 409
    )
    acknowledged = agent.post(
        f"/api/agent/claims/{claim['id']}/acknowledgments",
        json={"context_revision_id": approved_detail["context"]["id"]},
    )
    assert acknowledged.status_code == 200
    assert acknowledged.json()["acknowledged_context_revision"] == 2

    cosmetic = linear_state(
        description=(
            "  Persist   revised claim reports.\n\n"
            "## Acceptance criteria\n"
            "- Reports remain attributable.\n\n"
            "<!-- team-workspace:marker -->"
        )
    )
    monkeypatch.setattr(reassessments, "issue_state", lambda *_args: cosmetic)
    assert human.post(refresh_url).status_code == 200
    with Session(engine) as db:
        assert len(db.exec(select(Reassessment)).all()) == 1

    owner_change = linear_state(
        description=changed_description,
        assignee_id="linear-alice",
    )
    monkeypatch.setattr(
        reassessments,
        "issue_state",
        lambda *_args: owner_change,
    )
    pending_owner = human.post(refresh_url).json()
    owner_approval_url = (
        f"/api/reassessments/{pending_owner['reassessment']['id']}/approve"
    )
    assert human.post(owner_approval_url, json={}).status_code == 409
    owner_approved = human.post(
        owner_approval_url,
        json={"unfinished_work": "Preserve the old branch for reference."},
    )
    assert owner_approved.status_code == 200
    assert owner_approved.json()["owner"]["name"] == "Alice"
    with Session(engine) as db:
        old_claim = db.get(TaskClaim, UUID(claim["id"]))
        assert old_claim is not None and old_claim.status == "invalidated"


def test_linear_refresh_rejects_a_cycle(monkeypatch):
    from backend.app.api.routes import reassessments

    scenario = ready_claims(monkeypatch)
    human = scenario.coordinator
    drew = scenario.claims["Drew"]
    alice = scenario.claims["Alice"]
    with Session(engine) as db:
        alice_task = db.get(PlanItem, UUID(alice["task"]["id"]))
        assert alice_task is not None
        alice_task.dependencies = [drew["task"]["key"]]
        context = db.exec(
            select(ContextRevision)
            .where(ContextRevision.plan_item_id == alice_task.id)
            .order_by(col(ContextRevision.revision).desc())
        ).first()
        assert context is not None
        context.dependencies = alice_task.dependencies
        db.add(alice_task)
        db.add(context)
        db.commit()
    state = linear_state(
        description=(
            "Persist claim reports.\n\n"
            "## Acceptance criteria\n"
            "- Reports remain attributable.\n\n"
            "<!-- team-workspace:marker -->"
        ),
        dependencies=["linear-reports-ui"],
    )
    monkeypatch.setattr(reassessments, "issue_state", lambda *_args: state)
    response = human.post(f"/api/tasks/{drew['task']['id']}/linear-refresh")
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "The proposed revision has invalid dependencies or fields."
    )
