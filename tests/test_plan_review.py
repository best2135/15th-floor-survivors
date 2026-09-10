from copy import deepcopy
from uuid import UUID

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend.app.core.db import engine
from backend.app.integrations.linear import LinearUncertainError
from backend.app.main import app
from backend.app.models import LinearConnection, PlanProposal

API_KEY = "lin_api_test_key_with_enough_characters"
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
                },
                {
                    "id": "linear-alice",
                    "name": "Alice",
                    "email": "alice@example.com",
                },
                {
                    "id": "linear-bob",
                    "name": "Bob",
                    "email": "bob@example.com",
                },
            ],
        }
    ]
}


def setup_team() -> tuple[TestClient, TestClient, TestClient, list[dict]]:
    coordinator = TestClient(app, headers={"X-Requested-With": "workspace"})
    response = coordinator.post(
        "/api/setup",
        json={
            "setup_key": "test-setup-key-with-at-least-32-characters",
            "workspace_name": "15th Floor",
            "name": "Drew",
            "email": "drew@example.com",
            "password": "correct horse battery staple",
        },
    )
    assert response.status_code == 201
    clients = []
    for name, email in (
        ("Alice", "alice@example.com"),
        ("Bob", "bob@example.com"),
    ):
        token = coordinator.post(
            "/api/invitations", json={"email": email}
        ).json()["token"]
        client = TestClient(app, headers={"X-Requested-With": "workspace"})
        joined = client.post(
            "/api/join",
            json={
                "token": token,
                "name": name,
                "password": f"secure password for {name.lower()}",
            },
        )
        assert joined.status_code == 201
        clients.append(client)
    members = coordinator.get("/api/workspace").json()["members"]
    return coordinator, clients[0], clients[1], members


def connection_payload(members: list[dict]) -> dict:
    linear_ids = {
        "drew@example.com": "linear-drew",
        "alice@example.com": "linear-alice",
        "bob@example.com": "linear-bob",
    }
    return {
        "api_key": API_KEY,
        "team_id": "linear-team-1",
        "mappings": [
            {
                "member_id": member["id"],
                "linear_user_id": linear_ids[member["email"]],
            }
            for member in members
        ],
    }


def connect_linear(
    coordinator: TestClient, members: list[dict], monkeypatch
) -> dict:
    monkeypatch.setattr(
        "backend.app.api.routes.plans.inspect_workspace",
        lambda api_key: INSPECTION,
    )
    response = coordinator.post(
        "/api/linear/connection", json=connection_payload(members)
    )
    assert response.status_code == 200, response.text
    return response.json()


def agent_client(human: TestClient) -> TestClient:
    token = human.post("/api/agent-credentials").json()["token"]
    return TestClient(
        app,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Requested-With": "workspace",
        },
    )


def proposal_payload(members: list[dict], *, dependencies=None) -> dict:
    return {
        "submission_key": "settings-redesign-v1",
        "title": "Settings redesign",
        "tasks": [
            {
                "key": "settings-api",
                "title": "Add settings API",
                "description": "Persist team settings.",
                "acceptance_criteria": ["Settings survive a restart."],
                "suggested_owner_member_id": members[0]["id"],
                "owner_rationale": "Owns the existing API.",
                "context": "Use the current request-scoped session.",
                "contracts": ["GET /api/settings returns the saved value."],
                "dependencies": [],
            },
            {
                "key": "settings-ui",
                "title": "Build settings view",
                "description": "Let members edit team settings.",
                "acceptance_criteria": ["Keyboard editing works."],
                "suggested_owner_member_id": members[1]["id"],
                "owner_rationale": "Owns the frontend flow.",
                "context": "Reuse the existing shadcn form controls.",
                "contracts": [],
                "dependencies": dependencies or [],
            },
        ],
    }


def test_linear_connection_maps_every_member_and_hides_key(monkeypatch):
    coordinator, alice, _, members = setup_team()
    monkeypatch.setattr(
        "backend.app.api.routes.plans.inspect_workspace",
        lambda api_key: INSPECTION,
    )
    assert (
        alice.post(
            "/api/linear/connection", json=connection_payload(members)
        ).status_code
        == 403
    )
    invalid = connection_payload(members)
    invalid["mappings"][1]["linear_user_id"] = "linear-drew"
    invalid_response = coordinator.post("/api/linear/connection", json=invalid)
    assert invalid_response.status_code == 422
    assert API_KEY not in invalid_response.text
    protected = {**connection_payload(members), "team_name": "Spoofed"}
    assert (
        coordinator.post("/api/linear/connection", json=protected).status_code
        == 422
    )
    connected = connect_linear(coordinator, members, monkeypatch)
    assert connected["team"] == {"id": "linear-team-1", "name": "Product"}
    assert len(connected["mappings"]) == 3
    assert API_KEY not in str(connected)
    with Session(engine) as db:
        record = db.exec(select(LinearConnection)).one()
        assert API_KEY not in record.api_key_ciphertext


def test_agent_submits_draft_and_only_coordinator_approves(monkeypatch):
    coordinator, alice, _, members = setup_team()
    connect_linear(coordinator, members, monkeypatch)
    coordinator_agent = agent_client(coordinator)
    member_agent = agent_client(alice)
    payload = proposal_payload(members)
    assert (
        member_agent.post("/api/agent/plans", json=payload).status_code == 403
    )
    assert (
        coordinator_agent.post(
            "/api/agent/plans", json={**payload, "status": "approved"}
        ).status_code
        == 422
    )
    leaked = deepcopy(payload)
    leaked["submission_key"] = "leaked-plan-v1"
    leaked_secret = "AKIAIOSFODNN7EXAMPLE"
    leaked["tasks"][0]["context"] = leaked_secret
    rejected = coordinator_agent.post("/api/agent/plans", json=leaked)
    assert rejected.status_code == 422
    assert leaked_secret not in rejected.text
    created = coordinator_agent.post("/api/agent/plans", json=payload)
    assert created.status_code == 201, created.text
    proposal = created.json()
    assert alice.get("/api/plans").json() == []
    assert alice.get(f"/api/plans/{proposal['id']}").status_code == 404
    duplicate = coordinator_agent.post("/api/agent/plans", json=payload)
    assert duplicate.status_code == 200
    assert duplicate.json()["id"] == proposal["id"]
    changed = deepcopy(payload)
    changed["title"] = "Different plan"
    assert (
        coordinator_agent.post("/api/agent/plans", json=changed).status_code
        == 409
    )
    assert (
        alice.post(f"/api/plans/{proposal['id']}/approve").status_code == 403
    )

    edited = {
        "title": payload["title"],
        "tasks": payload["tasks"],
        "revision": proposal["revision"],
    }
    edited["tasks"][0]["title"] = "Add secure settings API"
    updated = coordinator.patch(f"/api/plans/{proposal['id']}", json=edited)
    assert updated.status_code == 200, updated.text
    assert updated.json()["revision"] == 2
    assert (
        coordinator.patch(
            f"/api/plans/{proposal['id']}", json=edited
        ).status_code
        == 409
    )

    created_issues = []

    def create_issue(api_key, team_id, item, assignee_id, marker):
        created_issues.append((team_id, item.title, assignee_id, marker))
        number = len(created_issues)
        return {
            "id": f"linear-issue-{number}",
            "identifier": f"PRO-{number}",
            "url": f"https://linear.app/product/issue/PRO-{number}",
        }

    monkeypatch.setattr(
        "backend.app.api.routes.plans.create_issue", create_issue
    )
    approved = coordinator.post(f"/api/plans/{proposal['id']}/approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["sync_state"] == "synced"
    assert alice.get("/api/plans").json()[0]["id"] == proposal["id"]
    assert len(created_issues) == 2
    repeated = coordinator.post(f"/api/plans/{proposal['id']}/approve")
    assert repeated.status_code == 200
    assert len(created_issues) == 2
    assert (
        coordinator.patch(
            f"/api/plans/{proposal['id']}",
            json={**edited, "revision": 2},
        ).status_code
        == 409
    )
    assert (
        coordinator_agent.post(
            f"/api/plans/{proposal['id']}/approve"
        ).status_code
        == 401
    )


def test_dependencies_stay_draft_and_uncertain_sync_reconciles(monkeypatch):
    coordinator, _, _, members = setup_team()
    connect_linear(coordinator, members, monkeypatch)
    agent = agent_client(coordinator)
    cyclic = proposal_payload(members, dependencies=["settings-api"])
    cyclic["tasks"][0]["dependencies"] = ["settings-ui"]
    cyclic["submission_key"] = "cyclic-plan-v1"
    assert agent.post("/api/agent/plans", json=cyclic).status_code == 422
    blocked = agent.post(
        "/api/agent/plans",
        json=proposal_payload(members, dependencies=["settings-api"]),
    ).json()
    response = coordinator.post(f"/api/plans/{blocked['id']}/approve")
    assert response.status_code == 409
    assert (
        coordinator.get(f"/api/plans/{blocked['id']}").json()["status"]
        == "draft"
    )

    payload = proposal_payload(members)
    payload["submission_key"] = "safe-retry-v1"
    proposal = agent.post("/api/agent/plans", json=payload).json()
    calls = []

    def create_issue(api_key, team_id, item, assignee_id, marker):
        calls.append(item.key)
        if item.key == "settings-ui":
            raise LinearUncertainError("Linear did not confirm the request.")
        return {
            "id": "linear-issue-api",
            "identifier": "PRO-1",
            "url": "https://linear.app/product/issue/PRO-1",
        }

    monkeypatch.setattr(
        "backend.app.api.routes.plans.create_issue", create_issue
    )
    first = coordinator.post(f"/api/plans/{proposal['id']}/approve")
    assert first.status_code == 200
    assert first.json()["sync_state"] == "uncertain"
    assert calls == ["settings-api", "settings-ui"]

    changed_mapping = connection_payload(members)
    changed_mapping["mappings"][1]["linear_user_id"] = "linear-bob"
    changed_mapping["mappings"][2]["linear_user_id"] = "linear-alice"
    assert (
        coordinator.post(
            "/api/linear/connection", json=changed_mapping
        ).status_code
        == 409
    )
    rotated_key = connection_payload(members)
    rotated_key["api_key"] = "lin_api_rotated_key_with_enough_characters"
    assert (
        coordinator.post(
            "/api/linear/connection", json=rotated_key
        ).status_code
        == 200
    )

    monkeypatch.setattr(
        "backend.app.api.routes.plans.create_issue",
        lambda *args: (_ for _ in ()).throw(
            AssertionError("uncertain creates must reconcile first")
        ),
    )
    monkeypatch.setattr(
        "backend.app.api.routes.plans.find_issue",
        lambda api_key, team_id, marker: {
            "id": "linear-issue-ui",
            "identifier": "PRO-2",
            "url": "https://linear.app/product/issue/PRO-2",
        },
    )
    retried = coordinator.post(f"/api/plans/{proposal['id']}/sync")
    assert retried.status_code == 200, retried.text
    assert retried.json()["sync_state"] == "synced"
    assert [task["linear_identifier"] for task in retried.json()["tasks"]] == [
        "PRO-1",
        "PRO-2",
    ]
    with Session(engine) as db:
        assert db.get(PlanProposal, UUID(proposal["id"])).status == "approved"
