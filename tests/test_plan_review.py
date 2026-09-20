from copy import deepcopy
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend.app.core.db import engine
from backend.app.integrations.linear import LinearUncertainError
from backend.app.main import app
from backend.app.models import (
    LinearConnection,
    PlanProposal,
    ReviewHandoff,
    TaskClaim,
)
from tests.scenarios import connect_test_github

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
    drew = next(member for member in members if member["name"] == "Drew")
    connect_test_github(drew["id"])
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


def test_promoted_prompt_branch_retargets_to_selected_task(monkeypatch):
    coordinator, _, _, members = setup_team()
    connect_linear(coordinator, members, monkeypatch)
    drew = next(member for member in members if member["name"] == "Drew")
    room = coordinator.post(
        "/api/collaboration-sessions",
        json={
            "session_key": "promoted-branch-room",
            "title": "Promoted branch",
            "workflow": "prompt",
            "permission_mode": "workspace_write",
            "participant_ids": [drew["id"]],
        },
    ).json()
    session_id = room["session"]["id"]
    prompt = coordinator.post(
        f"/api/collaboration-sessions/{session_id}/prompt-requests",
        json={
            "request_key": "promoted-branch-prompt",
            "target_member_id": drew["id"],
            "prompt": "Start the shared implementation branch.",
            "permission_mode": "workspace_write",
        },
    ).json()
    coordinator.post(f"/api/prompt-requests/{prompt['id']}/approve")
    lease = coordinator.post(
        f"/api/prompt-requests/{prompt['id']}/branch-lease",
        json={
            "reservation_key": "promoted-branch-reservation",
            "branch": "codex/promoted-branch",
        },
    ).json()
    coordinator.post(
        f"/api/branch-leases/{lease['id']}/confirm",
        json={
            "confirmation_key": "promoted-branch-confirmation",
            "environment_key": "t3-environment-drew",
            "base_commit": "a" * 40,
            "head_commit": "b" * 40,
            "ahead_count": 1,
            "behind_count": 0,
            "clean": True,
        },
    )
    coordinator.post(f"/api/prompt-requests/{prompt['id']}/cancel")
    detail = coordinator.get(
        f"/api/collaboration-sessions/{session_id}"
    ).json()
    prompt_event_id = next(
        event["id"]
        for event in detail["events"]
        if event["kind"] == "prompt_request"
    )
    promoted = coordinator.post(
        f"/api/collaboration-sessions/{session_id}/promote",
        json={"event_ids": [prompt_event_id], "idea_ids": []},
    )
    assert promoted.status_code == 200

    monkeypatch.setattr(
        "backend.app.plan_sync.create_issue",
        lambda *_args: {
            "id": "linear-promoted-branch",
            "identifier": "PRO-1",
            "url": "https://linear.app/product/issue/PRO-1",
        },
    )
    agent = agent_client(coordinator)
    proposal = agent.post(
        "/api/agent/plans",
        json={
            "submission_key": "promoted-branch-plan",
            "collaboration_session_id": session_id,
            "title": "Promoted branch plan",
            "tasks": [
                {
                    "key": "continue-promoted-branch",
                    "title": "Continue promoted branch",
                    "description": "Continue the approved Prompt work.",
                    "acceptance_criteria": ["Branch provenance is retained."],
                    "suggested_owner_member_id": drew["id"],
                    "owner_rationale": "Owns the Prompt branch.",
                    "context": "Continue the existing implementation.",
                    "contracts": [],
                    "dependencies": [],
                }
            ],
        },
    ).json()
    task_id = proposal["tasks"][0]["id"]
    missing = coordinator.post(f"/api/plans/{proposal['id']}/approve")
    assert missing.status_code == 422
    approved = coordinator.post(
        f"/api/plans/{proposal['id']}/approve",
        json={"continuation_task_id": task_id},
    )
    assert approved.status_code == 200, approved.text
    leases = coordinator.get("/api/branch-leases").json()
    assert leases[0]["id"] == lease["id"]
    assert leases[0]["plan_item_id"] == task_id
    assert leases[0]["prompt_request_id"] is None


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

    monkeypatch.setattr("backend.app.plan_sync.create_issue", create_issue)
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


def test_dependencies_publish_and_uncertain_sync_reconciles(monkeypatch):
    coordinator, _, _, members = setup_team()
    connect_linear(coordinator, members, monkeypatch)
    agent = agent_client(coordinator)
    cyclic = proposal_payload(members, dependencies=["settings-api"])
    cyclic["tasks"][0]["dependencies"] = ["settings-ui"]
    cyclic["submission_key"] = "cyclic-plan-v1"
    assert agent.post("/api/agent/plans", json=cyclic).status_code == 422
    related = []
    monkeypatch.setattr(
        "backend.app.plan_sync.create_issue",
        lambda _key, _team, item, _owner, _marker: {
            "id": f"linear-{item.key}",
            "identifier": f"PRO-{item.position + 1}",
            "url": f"https://linear.app/product/issue/PRO-{item.position + 1}",
        },
    )

    def uncertain_relation(_key, prerequisite, dependent):
        related.append((prerequisite, dependent))
        raise LinearUncertainError("Linear did not confirm the relation.")

    monkeypatch.setattr(
        "backend.app.plan_sync.create_block_relation",
        uncertain_relation,
    )
    proposal_with_dependency = agent.post(
        "/api/agent/plans",
        json=proposal_payload(members, dependencies=["settings-api"]),
    ).json()
    response = coordinator.post(
        f"/api/plans/{proposal_with_dependency['id']}/approve"
    )
    assert response.status_code == 200
    assert response.json()["sync_state"] == "uncertain"
    assert related == [("linear-settings-api", "linear-settings-ui")]
    monkeypatch.setattr(
        "backend.app.plan_sync.create_block_relation",
        lambda *_args: (_ for _ in ()).throw(
            AssertionError("uncertain relations must reconcile first")
        ),
    )
    monkeypatch.setattr(
        "backend.app.plan_sync.find_block_relation",
        lambda *_args: "relation-1",
    )
    retried_dependency = coordinator.post(
        f"/api/plans/{proposal_with_dependency['id']}/sync"
    )
    assert retried_dependency.status_code == 200
    assert retried_dependency.json()["sync_state"] == "synced"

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

    monkeypatch.setattr("backend.app.plan_sync.create_issue", create_issue)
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
        "backend.app.plan_sync.create_issue",
        lambda *args: (_ for _ in ()).throw(
            AssertionError("uncertain creates must reconcile first")
        ),
    )
    monkeypatch.setattr(
        "backend.app.plan_sync.find_issue",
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


def test_dependencies_block_release_and_allow_coordinator_early_start(
    monkeypatch,
):
    coordinator, alice, _, members = setup_team()
    connect_linear(coordinator, members, monkeypatch)
    drew = next(member for member in members if member["name"] == "Drew")
    alice_member = next(
        member for member in members if member["name"] == "Alice"
    )
    monkeypatch.setattr(
        "backend.app.plan_sync.create_issue",
        lambda _key, _team, item, _owner, _marker: {
            "id": f"linear-{item.key}",
            "identifier": f"PRO-{item.position + 1}",
            "url": f"https://linear.app/product/issue/PRO-{item.position + 1}",
        },
    )
    monkeypatch.setattr(
        "backend.app.plan_sync.create_block_relation",
        lambda *_args: str(uuid4()),
    )
    from backend.app.api.routes import claims

    owners = {
        "linear-foundation": "linear-drew",
        "linear-parallel-ui": "linear-alice",
        "linear-rollout-ui": "linear-alice",
    }
    monkeypatch.setattr(
        claims,
        "issue_owner",
        lambda _key, issue_id: {
            "team_id": "linear-team-1",
            "assignee_id": owners[issue_id],
        },
    )
    coordinator_agent = agent_client(coordinator)
    alice_agent = agent_client(alice)
    sessions = {"Drew": str(uuid4()), "Alice": str(uuid4())}
    for name, agent in (
        ("Drew", coordinator_agent),
        ("Alice", alice_agent),
    ):
        assert (
            agent.post(
                "/api/agent/work-sessions",
                json={"id": sessions[name], "label": f"{name} Codex"},
            ).status_code
            == 200
        )
    shared_contract = "GET /api/foundation returns the approved schema."
    proposal = coordinator_agent.post(
        "/api/agent/plans",
        json={
            "submission_key": "dependency-batch-v1",
            "title": "Dependency batch",
            "tasks": [
                {
                    "key": "foundation",
                    "title": "Build foundation",
                    "description": "Publish the shared API.",
                    "acceptance_criteria": ["The contract is verified."],
                    "suggested_owner_member_id": drew["id"],
                    "owner_rationale": "Owns the API.",
                    "context": "Publish the shared contract.",
                    "contracts": [shared_contract],
                    "dependencies": [],
                },
                {
                    "key": "parallel-ui",
                    "title": "Build parallel UI",
                    "description": "Use the agreed contract.",
                    "acceptance_criteria": ["The UI uses the contract."],
                    "suggested_owner_member_id": alice_member["id"],
                    "owner_rationale": "Owns the UI.",
                    "context": "Work against the stable contract.",
                    "contracts": [shared_contract],
                    "dependencies": ["foundation"],
                },
                {
                    "key": "rollout-ui",
                    "title": "Roll out the UI",
                    "description": "Use the merged API.",
                    "acceptance_criteria": ["The merged API is used."],
                    "suggested_owner_member_id": alice_member["id"],
                    "owner_rationale": "Owns the UI.",
                    "context": "Wait for merge evidence.",
                    "contracts": [shared_contract],
                    "dependencies": ["foundation"],
                },
            ],
        },
    ).json()
    tasks = coordinator.post(f"/api/plans/{proposal['id']}/approve").json()[
        "tasks"
    ]
    by_key = {task["key"]: task for task in tasks}

    no_work = alice_agent.post(
        f"/api/agent/work-sessions/{sessions['Alice']}/claims/next",
        json={},
    )
    assert no_work.status_code == 200
    assert no_work.json() == {
        "claim": None,
        "reason": "No eligible assigned work remains. Stop this session.",
    }
    blocked_detail = alice.get(
        f"/api/tasks/{by_key['parallel-ui']['id']}"
    ).json()
    assert blocked_detail["eligibility"]["eligible"] is False
    assert blocked_detail["dependencies"][0]["status"] == "waiting"
    early_start_url = (
        f"/api/tasks/{by_key['parallel-ui']['id']}/dependencies/"
        f"{by_key['foundation']['id']}/early-start"
    )
    assert (
        alice.post(
            early_start_url, json={"contract": shared_contract}
        ).status_code
        == 403
    )
    assert (
        coordinator_agent.post(
            early_start_url,
            json={"contract": shared_contract},
        ).status_code
        == 401
    )
    authorized = coordinator.post(
        early_start_url,
        json={"contract": shared_contract},
    )
    assert authorized.status_code == 200
    assert authorized.json()["dependencies"][0]["status"] == "early_start"

    parallel = alice_agent.post(
        f"/api/agent/work-sessions/{sessions['Alice']}/claims/next",
        json={},
    ).json()["claim"]
    assert parallel["task"]["key"] == "parallel-ui"
    assert parallel["context"]["upstream_evidence"] == [
        f"foundation early start: {shared_contract}"
    ]
    foundation = coordinator_agent.post(
        f"/api/agent/work-sessions/{sessions['Drew']}/claims",
        json={"task_id": by_key["foundation"]["id"]},
    ).json()
    with Session(engine) as db:
        parallel_claim = db.get(TaskClaim, UUID(parallel["id"]))
        foundation_claim = db.get(TaskClaim, UUID(foundation["id"]))
        assert parallel_claim is not None and foundation_claim is not None
        parallel_claim.status = "released"
        foundation_claim.status = "released"
        db.add(parallel_claim)
        db.add(foundation_claim)
        db.add(
            ReviewHandoff(
                claim_id=parallel_claim.id,
                context_revision_id=parallel_claim.context_revision_id,
                repository_id="repo-1",
                pull_request_id="pr-parallel",
                pull_number=1,
                pull_request_url="https://github.com/acme/repo/pull/1",
                base_branch="main",
                head_branch=parallel_claim.branch,
                head_sha="parallel-head",
            )
        )
        db.add(
            ReviewHandoff(
                claim_id=foundation_claim.id,
                context_revision_id=foundation_claim.context_revision_id,
                repository_id="repo-1",
                pull_request_id="pr-foundation",
                pull_number=2,
                pull_request_url="https://github.com/acme/repo/pull/2",
                base_branch="main",
                head_branch=foundation_claim.branch,
                head_sha="foundation-head",
                status="merged",
                policy_status="compliant",
                merge_commit_sha="foundation-merge",
            )
        )
        db.commit()

    rollout = alice_agent.post(
        f"/api/agent/work-sessions/{sessions['Alice']}/claims/next",
        json={},
    )
    assert rollout.status_code == 200
    assert rollout.json()["claim"]["task"]["key"] == "rollout-ui"
    assert rollout.json()["claim"]["context"]["upstream_evidence"] == [
        "foundation merged: https://github.com/acme/repo/pull/2"
    ]
