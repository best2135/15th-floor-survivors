from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app.main import app


def ready_claims(monkeypatch):
    from backend.app import plan_sync
    from backend.app.api.routes import claims, plans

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
    invite = human.post(
        "/api/invitations", json={"email": "alice@example.com"}
    ).json()["token"]
    alice = TestClient(app, headers={"X-Requested-With": "workspace"})
    assert (
        alice.post(
            "/api/join",
            json={
                "token": invite,
                "name": "Alice",
                "password": "secure member password",
            },
        ).status_code
        == 201
    )
    members = human.get("/api/workspace").json()["members"]
    drew = next(member for member in members if member["name"] == "Drew")
    alice_member = next(
        member for member in members if member["name"] == "Alice"
    )
    monkeypatch.setattr(
        plans,
        "inspect_workspace",
        lambda api_key: {
            "teams": [
                {
                    "id": "linear-team-1",
                    "name": "Product",
                    "members": [
                        {
                            "id": "linear-drew",
                            "name": "Drew",
                            "email": "drew@example.com",
                        },
                        {
                            "id": "linear-alice",
                            "name": "Alice",
                            "email": "alice@example.com",
                        },
                    ],
                }
            ]
        },
    )
    assert (
        human.post(
            "/api/linear/connection",
            json={
                "api_key": "lin_api_test_key_with_enough_characters",
                "team_id": "linear-team-1",
                "mappings": [
                    {
                        "member_id": drew["id"],
                        "linear_user_id": "linear-drew",
                    },
                    {
                        "member_id": alice_member["id"],
                        "linear_user_id": "linear-alice",
                    },
                ],
            },
        ).status_code
        == 200
    )

    def create_issue(api_key, team_id, item, assignee_id, marker):
        return {
            "id": f"linear-{item.key}",
            "identifier": f"PRO-{item.position + 1}",
            "url": f"https://linear.app/product/issue/PRO-{item.position + 1}",
        }

    monkeypatch.setattr(plan_sync, "create_issue", create_issue)
    tokens = {
        "Drew": human.post("/api/agent-credentials").json()["token"],
        "Alice": alice.post("/api/agent-credentials").json()["token"],
    }
    agents = {
        name: TestClient(
            app,
            headers={
                "Authorization": f"Bearer {token}",
                "X-Requested-With": "workspace",
            },
        )
        for name, token in tokens.items()
    }
    sessions = {name: str(uuid4()) for name in agents}
    for name, agent in agents.items():
        assert (
            agent.post(
                "/api/agent/work-sessions",
                json={"id": sessions[name], "label": f"{name} Codex"},
            ).status_code
            == 200
        )
    proposal = (
        agents["Drew"]
        .post(
            "/api/agent/plans",
            json={
                "submission_key": "decision-queue-v1",
                "title": "Decision queue",
                "tasks": [
                    {
                        "key": "reports-api",
                        "title": "Build task reports",
                        "description": "Persist claim reports.",
                        "acceptance_criteria": [
                            "Reports remain attributable."
                        ],
                        "suggested_owner_member_id": drew["id"],
                        "owner_rationale": "Owns the API.",
                        "context": "Coordinate the report contract.",
                        "contracts": ["GET /shared"],
                        "dependencies": [],
                    },
                    {
                        "key": "reports-ui",
                        "title": "Show task reports",
                        "description": "Display reports and decisions.",
                        "acceptance_criteria": ["Warnings are visible."],
                        "suggested_owner_member_id": alice_member["id"],
                        "owner_rationale": "Owns the UI.",
                        "context": "Use the report contract.",
                        "contracts": ["GET /shared"],
                        "dependencies": [],
                    },
                ],
            },
        )
        .json()
    )
    tasks = human.post(f"/api/plans/{proposal['id']}/approve").json()["tasks"]
    owners = {
        "linear-reports-api": "linear-drew",
        "linear-reports-ui": "linear-alice",
    }
    monkeypatch.setattr(
        claims,
        "issue_owner",
        lambda api_key, issue_id: {
            "team_id": "linear-team-1",
            "assignee_id": owners[issue_id],
        },
    )
    claimed = {}
    for name, task in zip(("Drew", "Alice"), tasks, strict=True):
        response = agents[name].post(
            f"/api/agent/work-sessions/{sessions[name]}/claims",
            json={
                "task_id": task["id"],
                "branch": f"feat/{task['key']}",
                "worktree": task["key"],
            },
        )
        assert response.status_code == 201, response.text
        claimed[name] = response.json()
        assert (
            agents[name]
            .post(
                f"/api/agent/claims/{claimed[name]['id']}/reports",
                json={
                    "report_key": "before-acknowledgment",
                    "kind": "progress",
                    "summary": "Reporting before reading context.",
                },
            )
            .status_code
            == 409
        )
        acknowledged = agents[name].post(
            f"/api/agent/claims/{claimed[name]['id']}/acknowledgments",
            json={"context_revision_id": claimed[name]["context"]["id"]},
        )
        assert acknowledged.status_code == 200
    return human, alice, agents, claimed


def test_reports_overlap_decisions_and_authorization(monkeypatch):
    human, alice, agents, claims = ready_claims(monkeypatch)
    drew_claim = claims["Drew"]
    alice_claim = claims["Alice"]
    progress = {
        "report_key": "progress-1",
        "kind": "progress",
        "summary": "Implemented the report endpoint.",
        "changed_files": ["backend/app/models.py"],
        "contracts": ["GET /shared"],
        "evidence": ["https://github.com/example/repo/actions/1"],
    }
    assert (
        agents["Alice"]
        .post(
            f"/api/agent/claims/{drew_claim['id']}/reports",
            json=progress,
        )
        .status_code
        == 404
    )
    assert (
        agents["Drew"]
        .post(
            f"/api/agent/claims/{drew_claim['id']}/reports",
            json={**progress, "member_id": str(uuid4())},
        )
        .status_code
        == 422
    )
    created = agents["Drew"].post(
        f"/api/agent/claims/{drew_claim['id']}/reports", json=progress
    )
    assert created.status_code == 201, created.text
    report = created.json()
    assert report["author"]["name"] == "Drew"
    assert report["freshness"] == "recent"
    assert report["overlaps"][0]["task_id"] == alice_claim["task"]["id"]
    assert report["overlaps"][0]["reasons"] == ["Shared contract: GET /shared"]
    repeated = agents["Drew"].post(
        f"/api/agent/claims/{drew_claim['id']}/reports", json=progress
    )
    assert repeated.status_code == 200
    assert repeated.json()["id"] == report["id"]
    assert (
        agents["Drew"]
        .post(
            f"/api/agent/claims/{drew_claim['id']}/reports",
            json={**progress, "summary": "Different content."},
        )
        .status_code
        == 409
    )
    alice_progress = agents["Alice"].post(
        f"/api/agent/claims/{alice_claim['id']}/reports",
        json={
            "report_key": "progress-1",
            "kind": "progress",
            "summary": "Editing the shared model.",
            "changed_files": ["backend/app/models.py"],
        },
    )
    assert alice_progress.status_code == 201
    assert alice_progress.json()["overlaps"][0]["reasons"] == [
        "Changed file: backend/app/models.py"
    ]
    assert human.get("/api/decisions").json() == []
    local_blocker = agents["Alice"].post(
        f"/api/agent/claims/{alice_claim['id']}/reports",
        json={
            "report_key": "implementation-blocker",
            "kind": "blocker",
            "blocker_kind": "implementation",
            "summary": (
                "The component needs an ordinary implementation choice."
            ),
        },
    )
    assert local_blocker.status_code == 201
    assert human.get("/api/decisions").json() == []
    blocker = {
        "report_key": "contract-blocker",
        "kind": "blocker",
        "blocker_kind": "contract",
        "summary": "The shared response shape must change.",
        "contracts": ["GET /shared"],
        "evidence": ["https://github.com/example/repo/pull/10"],
    }
    blocked = agents["Drew"].post(
        f"/api/agent/claims/{drew_claim['id']}/reports", json=blocker
    )
    assert blocked.status_code == 201, blocked.text
    assert (
        agents["Drew"]
        .post(f"/api/agent/claims/{drew_claim['id']}/reports", json=blocker)
        .status_code
        == 200
    )
    decisions = human.get("/api/decisions").json()
    assert len(decisions) == 1
    decision = decisions[0]
    assert decision["kind"] == "contract"
    assert decision["status"] == "open"
    assert decision["reported_by"]["name"] == "Drew"
    assert {task["id"] for task in decision["affected_tasks"]} == {
        drew_claim["task"]["id"],
        alice_claim["task"]["id"],
    }
    assert (
        agents["Alice"]
        .get(f"/api/agent/claims/{alice_claim['id']}/decisions")
        .json()[0]["id"]
        == decision["id"]
    )
    assert (
        alice.post(
            f"/api/decisions/{decision['id']}/resolve",
            json={"resolution": "Keep the approved response shape."},
        ).status_code
        == 403
    )
    resolved = human.post(
        f"/api/decisions/{decision['id']}/resolve",
        json={"resolution": "Keep the approved response shape."},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolved_by"]["name"] == "Drew"
    assert (
        human.post(
            f"/api/decisions/{decision['id']}/resolve",
            json={"resolution": "Keep the approved response shape."},
        ).status_code
        == 200
    )
    assert (
        human.post(
            f"/api/decisions/{decision['id']}/resolve",
            json={"resolution": "Use a different response shape."},
        ).status_code
        == 409
    )
    for claim in (drew_claim, alice_claim):
        detail = human.get(f"/api/tasks/{claim['task']['id']}").json()
        assert detail["context"]["valid"] is False
        assert detail["decisions"][0]["status"] == "resolved"
    assert (
        agents["Drew"]
        .post(
            f"/api/agent/claims/{drew_claim['id']}/reports",
            json={
                "report_key": "progress-after-blocker",
                "kind": "progress",
                "summary": "Continuing without reassessment.",
            },
        )
        .status_code
        == 409
    )
