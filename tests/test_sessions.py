from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app.main import app
from tests.scenarios import setup_coordinator


def join_member(coordinator: TestClient, name: str) -> TestClient:
    email = f"{name.lower()}@example.com"
    token = coordinator.post("/api/invitations", json={"email": email}).json()[
        "token"
    ]
    client = TestClient(app, headers={"X-Requested-With": "workspace"})
    response = client.post(
        "/api/join",
        json={
            "token": token,
            "name": name,
            "password": f"secure password for {name.lower()}",
        },
    )
    assert response.status_code == 201
    return client


def test_shared_session_messages_prompts_and_internal_ideas():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    alice = join_member(coordinator, "Alice")
    bob = join_member(coordinator, "Bob")
    members = coordinator.get("/api/workspace").json()["members"]
    member_ids = {member["name"]: member["id"] for member in members}
    payload = {
        "session_key": "shared-room-v1",
        "title": "Improve onboarding",
        "workflow": "prompt",
        "permission_mode": "workspace_write",
        "participant_ids": [member_ids["Drew"], member_ids["Alice"]],
    }
    created = coordinator.post("/api/collaboration-sessions", json=payload)
    assert created.status_code == 201, created.text
    room = created.json()
    session_id = room["session"]["id"]
    assert room["session"]["workflow"] == "prompt"
    assert [event["sequence"] for event in room["events"]] == [1]
    assert (
        coordinator.post(
            "/api/collaboration-sessions", json=payload
        ).status_code
        == 200
    )
    assert (
        coordinator.post(
            "/api/collaboration-sessions",
            json={**payload, "title": "Another room"},
        ).status_code
        == 409
    )
    assert (
        bob.post(
            f"/api/collaboration-sessions/{session_id}/messages",
            json={"event_key": "bob-message", "body": "Can I join?"},
        ).status_code
        == 403
    )
    message = {
        "event_key": "message-one",
        "body": "Let us tighten the onboarding flow.",
    }
    assert (
        alice.post(
            f"/api/collaboration-sessions/{session_id}/messages",
            json=message,
        ).status_code
        == 201
    )
    assert (
        alice.post(
            f"/api/collaboration-sessions/{session_id}/messages",
            json=message,
        ).status_code
        == 200
    )
    assert (
        alice.post(
            f"/api/collaboration-sessions/{session_id}/messages",
            json={**message, "body": "Different content."},
        ).status_code
        == 409
    )
    prompt = coordinator.post(
        f"/api/collaboration-sessions/{session_id}/prompt-requests",
        json={
            "request_key": "review-onboarding",
            "target_member_id": member_ids["Alice"],
            "prompt": "Review the onboarding flow and propose a focused fix.",
            "permission_mode": "read_only",
        },
    )
    assert prompt.status_code == 201
    prompt_id = prompt.json()["id"]
    assert prompt.json()["status"] == "waiting_for_owner"
    assert (
        coordinator.post(
            f"/api/prompt-requests/{prompt_id}/approve"
        ).status_code
        == 404
    )
    approved = alice.post(f"/api/prompt-requests/{prompt_id}/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert (
        alice.post(f"/api/prompt-requests/{prompt_id}/approve").status_code
        == 200
    )
    assert (
        alice.post(f"/api/prompt-requests/{prompt_id}/decline").status_code
        == 409
    )
    idea = alice.post(
        f"/api/collaboration-sessions/{session_id}/ideas",
        json={
            "idea_key": "guided-setup",
            "title": "Guided setup",
            "body": "Show project readiness before the first prompt.",
        },
    )
    assert idea.status_code == 201
    idea_id = idea.json()["id"]
    edited = alice.patch(
        f"/api/ideas/{idea_id}",
        json={
            "title": "Guided project setup",
            "body": "Show repository readiness before the first prompt.",
        },
    )
    assert edited.status_code == 200
    assert edited.json()["revision"] == 2
    sourced_session = {
        "session_key": "guided-setup-room",
        "title": "Guided project setup",
        "workflow": "prompt",
        "permission_mode": "workspace_write",
        "participant_ids": [member_ids["Drew"], member_ids["Alice"]],
        "source_idea_id": idea_id,
    }
    assert (
        coordinator.post(
            "/api/collaboration-sessions", json=sourced_session
        ).status_code
        == 422
    )
    assert (
        bob.patch(
            f"/api/ideas/{idea_id}",
            json={"title": "Taken over", "body": "Another member edit."},
        ).status_code
        == 404
    )
    assert (
        alice.post(
            f"/api/ideas/{idea_id}/status", json={"status": "accepted"}
        ).status_code
        == 403
    )
    accepted = coordinator.post(
        f"/api/ideas/{idea_id}/status", json={"status": "accepted"}
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "accepted"
    assert accepted.json()["revision"] == 2
    assert (
        coordinator.post(
            f"/api/ideas/{idea_id}/status", json={"status": "rejected"}
        ).status_code
        == 409
    )
    converted = coordinator.post(
        "/api/collaboration-sessions", json=sourced_session
    )
    assert converted.status_code == 201, converted.text
    assert converted.json()["source_idea"]["id"] == idea_id
    assert converted.json()["session"]["source_idea_revision"] == 2
    assert converted.json()["events"][0]["data"]["source_idea_id"] == idea_id
    assert (
        coordinator.post(
            "/api/collaboration-sessions", json=sourced_session
        ).status_code
        == 200
    )
    assert (
        alice.patch(
            f"/api/ideas/{idea_id}",
            json={
                "title": "Late edit",
                "body": "Accepted ideas are immutable.",
            },
        ).status_code
        == 409
    )

    def post_message(client, key):
        return client.post(
            f"/api/collaboration-sessions/{session_id}/messages",
            json={"event_key": key, "body": f"Concurrent message {key}."},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda item: post_message(*item),
                (
                    (coordinator, f"parallel-{uuid4().hex[:8]}"),
                    (alice, f"parallel-{uuid4().hex[:8]}"),
                ),
            )
        )
    assert [response.status_code for response in responses] == [201, 201]
    detail = coordinator.get(
        f"/api/collaboration-sessions/{session_id}"
    ).json()
    sequences = [event["sequence"] for event in detail["events"]]
    assert sequences == list(range(1, len(sequences) + 1))
    assert detail["ideas"][0]["status"] == "accepted"
    assert detail["prompt_requests"][0]["status"] == "approved"
    assert len(coordinator.get("/api/collaboration-sessions").json()) == 2


def test_structured_session_rejects_agent_prompts():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    member = coordinator.get("/api/workspace").json()["current_member"]
    created = coordinator.post(
        "/api/collaboration-sessions",
        json={
            "session_key": "structured-room-v1",
            "title": "Structured release",
            "workflow": "structured",
            "permission_mode": "workspace_write",
            "participant_ids": [member["id"]],
        },
    ).json()
    response = coordinator.post(
        f"/api/collaboration-sessions/{created['session']['id']}/prompt-requests",
        json={
            "request_key": "hidden-prompt",
            "target_member_id": member["id"],
            "prompt": "Skip structured delivery.",
            "permission_mode": "workspace_write",
        },
    )
    assert response.status_code == 409


def test_prompt_session_promotes_only_after_requests_settle():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    member = coordinator.get("/api/workspace").json()["current_member"]
    room = coordinator.post(
        "/api/collaboration-sessions",
        json={
            "session_key": "promotion-room-v1",
            "title": "Promote this work",
            "workflow": "prompt",
            "permission_mode": "workspace_write",
            "participant_ids": [member["id"]],
        },
    ).json()
    session_id = room["session"]["id"]
    prompt = coordinator.post(
        f"/api/collaboration-sessions/{session_id}/prompt-requests",
        json={
            "request_key": "promotion-prompt-v1",
            "target_member_id": member["id"],
            "prompt": "Plan an API contract change that spans several owners.",
            "permission_mode": "workspace_write",
        },
    ).json()
    coordinator.post(f"/api/prompt-requests/{prompt['id']}/approve")
    warning = coordinator.get(
        f"/api/collaboration-sessions/{session_id}"
    ).json()["warnings"]
    assert warning == [
        "The discussion may change a shared contract or dependency."
    ]
    context = coordinator.get(
        f"/api/collaboration-sessions/{session_id}"
    ).json()
    selected_event = next(
        event["id"]
        for event in context["events"]
        if event["kind"] == "prompt_request"
    )
    selection = {"event_ids": [selected_event], "idea_ids": []}
    assert (
        coordinator.post(
            f"/api/collaboration-sessions/{session_id}/promote",
            json=selection,
        ).status_code
        == 409
    )
    cancelled = coordinator.post(f"/api/prompt-requests/{prompt['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    promoted = coordinator.post(
        f"/api/collaboration-sessions/{session_id}/promote",
        json=selection,
    )
    assert promoted.status_code == 200
    assert promoted.json()["session"]["workflow"] == "structured"
    assert promoted.json()["promotion"]["event_ids"] == [selected_event]
    assert (
        promoted.json()["promotion"]["context"]["messages"][0]["body"]
        == "Plan an API contract change that spans several owners."
    )
    assert (
        coordinator.post(
            f"/api/collaboration-sessions/{session_id}/promote",
            json=selection,
        ).status_code
        == 200
    )
    assert (
        coordinator.post(
            f"/api/collaboration-sessions/{session_id}/prompt-requests",
            json={
                "request_key": "post-promotion-prompt",
                "target_member_id": member["id"],
                "prompt": "Bypass structured delivery.",
                "permission_mode": "workspace_write",
            },
        ).status_code
        == 409
    )
    token = coordinator.post("/api/agent-credentials").json()["token"]
    agent = TestClient(
        app,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Requested-With": "workspace",
        },
    )
    plan = agent.post(
        "/api/agent/plans",
        json={
            "submission_key": "promoted-plan-v1",
            "collaboration_session_id": session_id,
            "title": "Promoted plan",
            "tasks": [
                {
                    "key": "promoted-task",
                    "title": "Deliver promoted work",
                    "description": "Implement the curated session outcome.",
                    "acceptance_criteria": ["The selected context is used."],
                    "suggested_owner_member_id": member["id"],
                    "owner_rationale": "Owns the promoted session.",
                    "context": "Use the curated promotion context.",
                    "contracts": [],
                    "dependencies": [],
                }
            ],
        },
    )
    assert plan.status_code == 201, plan.text
    assert plan.json()["collaboration_session_id"] == session_id
