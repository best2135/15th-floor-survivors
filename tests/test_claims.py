from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlmodel import Session

from backend.app.core.db import engine
from backend.app.main import app
from backend.app.models import BranchLease
from tests.scenarios import ready_task


def test_owner_claims_and_acknowledges_curated_context(monkeypatch):
    scenario = ready_task(monkeypatch)
    human = scenario.coordinator
    agent = scenario.agent
    session_id = scenario.session_id
    task = scenario.task
    from backend.app.api.routes import claims

    monkeypatch.setattr(
        claims,
        "issue_owner",
        lambda api_key, issue_id: {
            "team_id": "linear-team-1",
            "assignee_id": "linear-drew",
        },
    )
    payload = {"task_id": task["id"]}
    assert (
        agent.post(
            f"/api/agent/work-sessions/{session_id}/claims",
            json={**payload, "branch": "feat/client-choice"},
        ).status_code
        == 422
    )
    claimed = agent.post(
        f"/api/agent/work-sessions/{session_id}/claims", json=payload
    )
    assert claimed.status_code == 201, claimed.text
    claim = claimed.json()
    assert (
        claim["task"]["owner_member_id"]
        == human.get("/api/workspace").json()["current_member"]["id"]
    )
    assert claim["branch"] == "codex/claim-api"
    assert claim["worktree"] == "claim-api"
    assert claim["branch_lease"]["branch"] == "codex/claim-api"
    assert claim["branch_lease"]["status"] == "reserved"
    assert claim["context"]["revision"] == 1
    assert claim["context"]["approved_spec"] == {
        "title": "Claim context",
        "task_description": "Claim synchronized assigned work.",
    }
    assert claim["context"]["acceptance_criteria"] == [
        "Only one work session owns the task."
    ]
    assert claim["context"]["context"] == (
        "Reuse the approved plan and work session."
    )
    assert claim["context"]["contracts"] == [
        "POST /api/agent/claims is idempotent."
    ]
    assert claim["context"]["dependencies"] == []
    assert claim["context"]["upstream_evidence"] == []
    assert claim["context"]["blockers"] == []
    assert claim["context"]["repository_instructions"] == ["AGENTS.md"]
    assert "password_hash" not in str(claim)

    repeated = agent.post(
        f"/api/agent/work-sessions/{session_id}/claims", json=payload
    )
    assert repeated.status_code == 200
    assert repeated.json()["id"] == claim["id"]

    with Session(engine) as db:
        db.exec(
            delete(BranchLease).where(BranchLease.plan_item_id == task["id"])
        )
        db.commit()
    migrated = agent.post(
        f"/api/agent/work-sessions/{session_id}/claims", json=payload
    )
    assert migrated.status_code == 200
    assert migrated.json()["branch_lease"]["branch"] == "codex/claim-api"

    unrelated_revision = str(uuid4())
    assert (
        agent.post(
            f"/api/agent/claims/{claim['id']}/acknowledgments",
            json={"context_revision_id": unrelated_revision},
        ).status_code
        == 409
    )
    acknowledged = agent.post(
        f"/api/agent/claims/{claim['id']}/acknowledgments",
        json={"context_revision_id": claim["context"]["id"]},
    )
    assert acknowledged.status_code == 200, acknowledged.text
    assert acknowledged.json()["acknowledged_context_revision"] == 1

    detail = human.get(f"/api/tasks/{task['id']}")
    assert detail.status_code == 200
    assert detail.json()["claim"]["id"] == claim["id"]
    assert detail.json()["claim"]["acknowledged_context_revision"] == 1


def test_claim_race_and_owner_boundaries(monkeypatch):
    scenario = ready_task(monkeypatch)
    human = scenario.coordinator
    agent = scenario.agent
    first_session = scenario.session_id
    task = scenario.task
    token = scenario.token
    from backend.app import plan_sync
    from backend.app.api.routes import claims

    monkeypatch.setattr(
        claims,
        "issue_owner",
        lambda api_key, issue_id: {
            "team_id": "linear-team-1",
            "assignee_id": "linear-someone-else",
        },
    )
    claim_data = {"task_id": task["id"]}
    assert (
        agent.post(
            f"/api/agent/work-sessions/{first_session}/claims",
            json=claim_data,
        ).status_code
        == 409
    )
    monkeypatch.setattr(
        claims,
        "issue_owner",
        lambda api_key, issue_id: {
            "team_id": "linear-team-1",
            "assignee_id": "linear-drew",
        },
    )
    second_session = str(uuid4())
    assert (
        agent.post(
            "/api/agent/work-sessions",
            json={"id": second_session, "label": "Second Codex"},
        ).status_code
        == 200
    )

    def claim(session_id):
        with TestClient(
            app,
            headers={
                "Authorization": f"Bearer {token}",
                "X-Requested-With": "workspace",
            },
        ) as client:
            return session_id, client.post(
                f"/api/agent/work-sessions/{session_id}/claims",
                json=claim_data,
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim, (first_session, second_session)))
    assert sorted(response.status_code for _, response in results) == [
        201,
        409,
    ]
    winning_session, winning_response = next(
        result for result in results if result[1].status_code == 201
    )
    claim_id = winning_response.json()["id"]

    monkeypatch.setattr(
        plan_sync,
        "create_issue",
        lambda *args: {
            "id": "linear-issue-2",
            "identifier": "PRO-2",
            "url": "https://linear.app/product/issue/PRO-2",
        },
    )
    member_id = human.get("/api/workspace").json()["current_member"]["id"]
    proposal = agent.post(
        "/api/agent/plans",
        json={
            "submission_key": "second-claim-v1",
            "title": "Second claim",
            "tasks": [
                {
                    "key": "second-task",
                    "title": "Second task",
                    "description": "Verify one active claim per session.",
                    "acceptance_criteria": ["The second claim is rejected."],
                    "suggested_owner_member_id": member_id,
                    "owner_rationale": "Owns both tasks.",
                    "context": "Use the active session.",
                    "contracts": [],
                    "dependencies": [],
                }
            ],
        },
    ).json()
    second_task = human.post(f"/api/plans/{proposal['id']}/approve").json()[
        "tasks"
    ][0]
    assert (
        agent.post(
            f"/api/agent/work-sessions/{winning_session}/claims",
            json={"task_id": second_task["id"]},
        ).status_code
        == 409
    )

    invitation = human.post(
        "/api/invitations", json={"email": "alice@example.com"}
    ).json()["token"]
    alice = TestClient(app, headers={"X-Requested-With": "workspace"})
    assert (
        alice.post(
            "/api/join",
            json={
                "token": invitation,
                "name": "Alice",
                "password": "secure member password",
            },
        ).status_code
        == 201
    )
    alice_token = alice.post("/api/agent-credentials").json()["token"]
    alice_agent = TestClient(
        app,
        headers={
            "Authorization": f"Bearer {alice_token}",
            "X-Requested-With": "workspace",
        },
    )
    alice_session = str(uuid4())
    alice_agent.post(
        "/api/agent/work-sessions",
        json={"id": alice_session, "label": "Alice Codex"},
    )
    assert (
        alice_agent.post(
            f"/api/agent/work-sessions/{alice_session}/claims",
            json=claim_data,
        ).status_code
        == 403
    )
    assert (
        alice_agent.post(
            f"/api/agent/claims/{claim_id}/acknowledgments",
            json={
                "context_revision_id": winning_response.json()["context"]["id"]
            },
        ).status_code
        == 404
    )


def test_draft_and_unsynchronized_tasks_are_not_claimable(monkeypatch):
    scenario = ready_task(monkeypatch)
    human = scenario.coordinator
    agent = scenario.agent
    from backend.app import plan_sync
    from backend.app.api.routes import claims
    from backend.app.integrations.linear import LinearUncertainError

    member_id = human.get("/api/workspace").json()["current_member"]["id"]

    def proposal(submission_key):
        return agent.post(
            "/api/agent/plans",
            json={
                "submission_key": submission_key,
                "title": "Unavailable task",
                "tasks": [
                    {
                        "key": f"{submission_key}-task",
                        "title": "Unavailable task",
                        "description": "Keep unavailable work unclaimable.",
                        "acceptance_criteria": ["The claim is rejected."],
                        "suggested_owner_member_id": member_id,
                        "owner_rationale": "Owns the coordination backend.",
                        "context": "Wait for synchronized approval.",
                        "contracts": [],
                        "dependencies": [],
                    }
                ],
            },
        ).json()

    session_id = str(uuid4())
    agent.post(
        "/api/agent/work-sessions",
        json={"id": session_id, "label": "Codex"},
    )
    draft = proposal("draft-plan")
    claim_payload = {"task_id": draft["tasks"][0]["id"]}
    assert (
        agent.post(
            f"/api/agent/work-sessions/{session_id}/claims",
            json=claim_payload,
        ).status_code
        == 409
    )

    monkeypatch.setattr(
        plan_sync,
        "create_issue",
        lambda *args: (_ for _ in ()).throw(
            LinearUncertainError("Linear did not confirm the request.")
        ),
    )
    unsynced = proposal("unsynced-plan")
    approved = human.post(f"/api/plans/{unsynced['id']}/approve")
    assert approved.json()["sync_state"] == "uncertain"
    monkeypatch.setattr(
        claims,
        "issue_owner",
        lambda *args: (_ for _ in ()).throw(
            AssertionError("unsynchronized tasks must not query ownership")
        ),
    )
    assert (
        agent.post(
            f"/api/agent/work-sessions/{session_id}/claims",
            json={
                **claim_payload,
                "task_id": unsynced["tasks"][0]["id"],
            },
        ).status_code
        == 409
    )
