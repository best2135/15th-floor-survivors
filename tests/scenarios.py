from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from backend.app.core.db import engine
from backend.app.main import app
from backend.app.models import GitHubConnection, Member


@dataclass
class WorkspaceScenario:
    coordinator: TestClient
    member: dict


@dataclass
class ClaimScenario:
    coordinator: TestClient
    agent: TestClient
    session_id: str
    task: dict
    token: str


@dataclass
class TeamClaimScenario:
    coordinator: TestClient
    teammate: TestClient
    agents: dict[str, TestClient]
    claims: dict[str, dict]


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


def connect_test_github(member_id: str) -> None:
    with Session(engine) as db:
        member = db.get(Member, UUID(member_id))
        assert member is not None
        db.add(
            GitHubConnection(
                workspace_id=member.workspace_id,
                repository_id="101",
                repository="example/project",
                repository_url="https://github.com/example/project",
                default_branch="main",
                token_ciphertext="test-token-ciphertext",
                connected_by_id=member.id,
            )
        )
        db.commit()


def setup_coordinator() -> WorkspaceScenario:
    coordinator = TestClient(app, headers={"X-Requested-With": "workspace"})
    assert (
        coordinator.post(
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
    member = coordinator.get("/api/workspace").json()["current_member"]
    return WorkspaceScenario(coordinator=coordinator, member=member)


def ready_task(monkeypatch: pytest.MonkeyPatch) -> ClaimScenario:
    from backend.app import plan_sync
    from backend.app.api.routes import plans

    workspace = setup_coordinator()
    human = workspace.coordinator
    member = workspace.member
    connect_test_github(member["id"])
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
    return ClaimScenario(
        coordinator=human,
        agent=agent,
        session_id=session_id,
        task=approved.json()["tasks"][0],
        token=token,
    )


def ready_claims(monkeypatch: pytest.MonkeyPatch) -> TeamClaimScenario:
    from backend.app import plan_sync
    from backend.app.api.routes import claims, plans

    workspace = setup_coordinator()
    human = workspace.coordinator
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
    connect_test_github(drew["id"])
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
            json={"task_id": task["id"]},
        )
        assert response.status_code == 201, response.text
        claimed[name] = response.json()
        owner_client = human if name == "Drew" else alice
        confirmed = owner_client.post(
            f"/api/branch-leases/{claimed[name]['branch_lease']['id']}/confirm",
            json={
                "confirmation_key": f"confirm-{task['key']}",
                "environment_key": f"t3-{name.lower()}",
                "base_commit": "0" * 40,
                "head_commit": ("a" if name == "Drew" else "c") * 40,
                "ahead_count": 1,
                "behind_count": 0,
                "clean": True,
            },
        )
        assert confirmed.status_code == 200, confirmed.text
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
    return TeamClaimScenario(
        coordinator=human,
        teammate=alice,
        agents=agents,
        claims=claimed,
    )
