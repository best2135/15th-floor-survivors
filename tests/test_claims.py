from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app.main import app

INSPECTION = {
    "teams": [
        {
            "id": "linear-team-1",
            "name": "Product",
            "members": [
                {
                    "id": "linear-drew",
                    "name": "Drew",
                    "email": "drew@example.com",
                }
            ],
        }
    ]
}


def ready_task(monkeypatch):
    from backend.app import plan_sync
    from backend.app.api.routes import plans

    human = TestClient(app, headers={"X-Requested-With": "workspace"})
    assert (
        human.post(
            "/api/setup",
            json={
                "setup_key": "test-setup-key-with-at-least-32-characters",
                "workspace_name": "15th Floor",
                "name": "Drew",
                "email": "drew@example.com",
                "password": "correct horse battery staple",
            },
        ).status_code
        == 201
    )
    member = human.get("/api/workspace").json()["current_member"]
    monkeypatch.setattr(plans, "inspect_workspace", lambda api_key: INSPECTION)
    assert (
        human.post(
            "/api/linear/connection",
            json={
                "api_key": "lin_api_test_key_with_enough_characters",
                "team_id": "linear-team-1",
                "mappings": [
                    {
                        "member_id": member["id"],
                        "linear_user_id": "linear-drew",
                    }
                ],
            },
        ).status_code
        == 200
    )
    monkeypatch.setattr(
        plan_sync,
        "create_issue",
        lambda *args: {
            "id": "linear-issue-1",
            "identifier": "PRO-1",
            "url": "https://linear.app/product/issue/PRO-1",
        },
    )
    token = human.post("/api/agent-credentials").json()["token"]
    agent = TestClient(
        app,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Requested-With": "workspace",
        },
    )
    session_id = str(uuid4())
    assert (
        agent.post(
            "/api/agent/work-sessions",
            json={"id": session_id, "label": "Codex"},
        ).status_code
        == 200
    )
    proposal = agent.post(
        "/api/agent/plans",
        json={
            "submission_key": "claim-context-v1",
            "title": "Claim context",
            "tasks": [
                {
                    "key": "claim-api",
                    "title": "Build task claims",
                    "description": "Claim synchronized assigned work.",
                    "acceptance_criteria": [
                        "Only one work session owns the task."
                    ],
                    "suggested_owner_member_id": member["id"],
                    "owner_rationale": "Owns the coordination backend.",
                    "context": "Reuse the approved plan and work session.",
                    "contracts": ["POST /api/agent/claims is idempotent."],
                    "dependencies": [],
                }
            ],
        },
    ).json()
    approved = human.post(f"/api/plans/{proposal['id']}/approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["sync_state"] == "synced"
    return human, agent, session_id, approved.json()["tasks"][0], token


def test_owner_claims_and_acknowledges_curated_context(monkeypatch):
    human, agent, session_id, task, _ = ready_task(monkeypatch)
    from backend.app.api.routes import claims

    monkeypatch.setattr(
        claims,
        "issue_owner",
        lambda api_key, issue_id: {
            "team_id": "linear-team-1",
            "assignee_id": "linear-drew",
        },
    )
    payload = {
        "task_id": task["id"],
        "branch": "feat/claim-context",
        "worktree": "claim-context",
    }
    assert (
        agent.post(
            f"/api/agent/work-sessions/{session_id}/claims",
            json={**payload, "member_id": str(uuid4())},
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
    assert claim["branch"] == "feat/claim-context"
    assert claim["worktree"] == "claim-context"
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
    human, agent, first_session, task, token = ready_task(monkeypatch)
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
    claim_data = {
        "task_id": task["id"],
        "branch": "feat/claim-context",
        "worktree": "claim-context",
    }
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
                json={
                    **claim_data,
                    "branch": f"feat/{session_id[:8]}",
                    "worktree": session_id[:8],
                },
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
            json={
                "task_id": second_task["id"],
                "branch": "feat/second-task",
                "worktree": "second-task",
            },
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
    human, agent, _, _, _ = ready_task(monkeypatch)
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
    claim_payload = {
        "task_id": draft["tasks"][0]["id"],
        "branch": "feat/unavailable",
        "worktree": "unavailable",
    }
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
